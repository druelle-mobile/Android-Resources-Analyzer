"""
Parser for Gradle build files, Groovy (build.gradle) and Kotlin DSL
(build.gradle.kts). Extracts:
- resValue and buildConfigField definitions
- the namespace and the viewBinding / dataBinding flags of each module
- resources and classes named in the scripts (manifest placeholders, test
  runner, plugin classes...), which count as used
"""

import os
import re

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceEntry,
    ResourceLocation,
)
from utils.helpers import find_gradle_files, relative_path
from utils.xml_utils import resource_refs


# resValue "string", "name", "value"   /   resValue("string", "name", "value")
RESVALUE = re.compile(
    r"""resValue\s*\(?\s*["'](\w+)["']\s*,\s*["'](\w+)["']\s*,\s*(?:"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|([^\n]*))""",
)
# buildConfigField "String", "NAME", '"value"'   /   buildConfigField("String", "NAME", "\"value\"")
BUILDCONFIG = re.compile(
    r"""buildConfigField\s*\(?\s*["']([^"']+)["']\s*,\s*["'](\w+)["']\s*,\s*(?:"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|([^\n]*))""",
)

NAMESPACE = re.compile(r"""\bnamespace\s*(?:=|\(|\s)\s*["']([\w.]+)["']""")
STRING = re.compile(r""""((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'""")
COMMENT = re.compile(r"/\*.*?\*/|(?m:^[ \t]*//[^\n]*)", re.DOTALL)
CLASS_IN_STRING = re.compile(r"(?:[A-Za-z_]\w*\.)*[A-Z]\w*$")


def _flag(content: str, feature: str) -> bool | None:
    """
    Value of a build feature, in any of its usual forms:
    viewBinding true / viewBinding = true / viewBinding { enabled = true } /
    viewBinding.isEnabled = true. None when the script does not mention it.
    """
    m = re.search(
        rf"\b{feature}\b\s*(?:\{{\s*|\.\s*)?(?:(?:isEnabled|enabled)\b)?\s*=?\s*\(?\s*(true|false)\b",
        content,
    )
    return None if m is None else m.group(1) == "true"


def parse_gradle_file(file_path: str, project_root: str, index: ProjectIndex):
    """Parse a single Gradle file."""
    rel_path = relative_path(file_path, project_root)
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        index.parse_errors.append(f"Failed to read Gradle file: {rel_path}")
        return
    # Blank comments but keep line numbers
    content = COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), content)

    for pattern, source in ((RESVALUE, "resValue"), (BUILDCONFIG, "buildConfigField")):
        for m in pattern.finditer(content):
            declared_type, name = m.group(1), m.group(2)
            line = content.count("\n", 0, m.start()) + 1
            index.add(ResourceEntry(
                name=name,
                category=ResourceCategory.GRADLE_RES,
                resource_type=declared_type if source == "resValue" else source,
                location=ResourceLocation(rel_path, line, line),
                value=next((g for g in m.groups()[2:] if g is not None), ""),
                metadata={"source": source, "field_type": declared_type,
                          "gradle_file": rel_path},
            ))

    module = index.modules.setdefault(os.path.dirname(rel_path), {})
    namespace = NAMESPACE.search(content)
    if namespace:
        module["namespace"] = namespace.group(1)
    for key, feature in (("view_binding", "viewBinding"), ("data_binding", "dataBinding")):
        value = _flag(content, feature)
        if value is not None:
            module[key] = value

    for m in STRING.finditer(content):
        text = m.group(1) if m.group(1) is not None else m.group(2)
        index.external_refs.extend((rel_path, ref) for ref in resource_refs(text))
        if CLASS_IN_STRING.match(text):
            index.external_refs.append((rel_path, f"class:{text}"))


def parse_all_gradle(project_root: str, index: ProjectIndex):
    """Parse all Gradle files of the project."""
    for gradle_file in find_gradle_files(project_root):
        parse_gradle_file(gradle_file, project_root, index)
