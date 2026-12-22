"""
Parser for file-based resources in res/ subdirectories.
Handles: drawable, mipmap, font, menu, navigation, anim, animator,
raw, xml, color (state lists), transition, interpolator.
Layouts have their own parser.

XML files are searched for resource and class references. Binary files
(PNG, WebP, TTF, OTF...) are only registered.
"""

import os
from pathlib import Path

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceDefinition,
    ResourceEntry,
    ResourceLocation,
)
from utils.helpers import (
    find_res_dirs,
    module_of,
    parse_res_dir_name,
    relative_path,
    resource_name_from_file,
    safe_parse_xml,
)
from utils.xml_utils import TOOLS_NS, XmlRefs, refs_from_broken_xml


# Map base directory name -> ResourceCategory
DIR_CATEGORY_MAP = {
    "drawable": ResourceCategory.DRAWABLE,
    "mipmap": ResourceCategory.MIPMAP,
    "font": ResourceCategory.FONT,
    "menu": ResourceCategory.MENU,
    "navigation": ResourceCategory.NAVIGATION,
    "anim": ResourceCategory.ANIM,
    "animator": ResourceCategory.ANIMATOR,
    "raw": ResourceCategory.RAW,
    "xml": ResourceCategory.XML,
    "color": ResourceCategory.COLOR,
    "transition": ResourceCategory.ANIM,
    "interpolator": ResourceCategory.ANIM,
}


def _keep_rules(value: str) -> list[str]:
    """tools:keep="@layout/used_*,@drawable/icon" -> refs, possibly with wildcards."""
    rules = []
    for item in value.split(","):
        item = item.strip().lstrip("@")
        if "/" in item:
            res_type, name = item.split("/", 1)
            rules.append(f"R.{res_type}.{name}")
    return rules


def parse_file_resource(
    file_path: str,
    dir_name: str,
    project_root: str,
    index: ProjectIndex,
):
    """Parse a single file-based resource."""
    base_type, qualifiers = parse_res_dir_name(dir_name)
    category = DIR_CATEGORY_MAP.get(base_type)
    if category is None:
        return

    rel_path = relative_path(file_path, project_root)
    name = resource_name_from_file(file_path)
    ref = f"R.{base_type}.{name}"
    deps = []
    metadata = {}

    if file_path.lower().endswith(".xml"):
        root = safe_parse_xml(file_path)
        if root is None:
            index.parse_errors.append(f"Failed to parse XML: {rel_path}")
            deps = refs_from_broken_xml(file_path)
        else:
            refs = XmlRefs().collect(root)
            deps = refs.unique_resources
            metadata["root_tag"] = root.tag
            index.xml_class_names.extend((ref, c, module_of(rel_path)) for c in refs.classes)
            index.xml_literals.extend((ref, text) for text in refs.literals)

            keep = root.get(f"{TOOLS_NS}keep")
            if keep:
                # Resource shrinker rules: the file itself is meant to stay
                index.external_refs.append(("tools:keep", ref))
                index.external_refs.extend(("tools:keep", rule) for rule in _keep_rules(keep))
    else:
        metadata["binary"] = True
        metadata["file_size"] = os.path.getsize(file_path)

    index.add(ResourceEntry(
        name=name,
        category=category,
        resource_type=base_type,
        location=ResourceLocation(rel_path),
        file_path=rel_path,
        file_extension=Path(file_path).suffix.lower(),
        qualifiers=qualifiers,
        depends_on=deps,
        metadata=metadata,
        definitions=[ResourceDefinition(rel_path, "file", qualifiers)],
    ))


def parse_all_file_resources(project_root: str, index: ProjectIndex):
    """Parse all file-based resources across all res directories."""
    for res_dir in find_res_dirs(project_root):
        for dir_name in sorted(os.listdir(res_dir)):
            dir_path = os.path.join(res_dir, dir_name)
            if dir_name.split("-")[0] not in DIR_CATEGORY_MAP or not os.path.isdir(dir_path):
                continue
            for filename in sorted(os.listdir(dir_path)):
                file_path = os.path.join(dir_path, filename)
                if os.path.isfile(file_path) and not filename.startswith("."):
                    parse_file_resource(file_path, dir_name, project_root, index)
