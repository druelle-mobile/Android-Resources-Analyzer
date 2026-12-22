"""
Parser for AndroidManifest.xml files.
Extracts the class names and resources used by the system: components,
application class, meta-data, icons, themes, labels...
"""

from models.resource import ProjectIndex
from utils.helpers import find_manifest_files, module_of, relative_path, safe_parse_xml
from utils.xml_utils import CLASS_NAME, refs_from_broken_xml, resource_refs


ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

# Attributes holding a class name, possibly without any package
CLASS_ATTRIBUTES = {
    f"{ANDROID_NS}{name}" for name in (
        "name", "targetActivity", "parentActivityName", "backupAgent",
        "appComponentFactory", "zygotePreloadName", "manageSpaceActivity",
    )
}
COMPONENT_TAGS = {
    "application", "activity", "activity-alias", "service", "receiver",
    "provider", "instrumentation",
}


def parse_manifest(file_path: str, project_root: str, index: ProjectIndex) -> dict:
    """
    Returns {"class_names", "resource_refs", "package", "module", "file_path"}.
    `package` is empty in recent projects: the namespace is then in Gradle.
    """
    rel_path = relative_path(file_path, project_root)
    data = {"class_names": [], "resource_refs": [], "package": "",
            "module": module_of(rel_path), "file_path": rel_path}

    root = safe_parse_xml(file_path)
    if root is None:
        index.parse_errors.append(f"Failed to parse manifest: {rel_path}")
        data["resource_refs"] = refs_from_broken_xml(file_path)
        return data

    data["package"] = root.get("package", "")
    for elem in root.iter():
        for attr, value in elem.attrib.items():
            data["resource_refs"].extend(resource_refs(value))
            if CLASS_NAME.match(value) or (
                    elem.tag in COMPONENT_TAGS and attr in CLASS_ATTRIBUTES):
                data["class_names"].append(value)

    data["class_names"] = list(dict.fromkeys(data["class_names"]))
    data["resource_refs"] = list(dict.fromkeys(data["resource_refs"]))
    return data


def parse_all_manifests(project_root: str, index: ProjectIndex):
    """Parse all manifests into index.manifests."""
    for manifest_path in find_manifest_files(project_root):
        data = parse_manifest(manifest_path, project_root, index)
        index.manifests.append(data)
        module = index.modules.setdefault(data["module"], {})
        if data["package"] and not module.get("namespace"):
            module["namespace"] = data["package"]
