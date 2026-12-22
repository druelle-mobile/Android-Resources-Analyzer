"""
Parser for res/layout/ XML files.

Besides resource references, it records what the Android build tools generate
from each layout:

- ViewBinding: activity_main.xml -> ActivityMainBinding, unless every variant
  of the layout has tools:viewBindingIgnore="true" on its root.
- DataBinding (<layout> root): the same class, or the one named by
  <data class="...">; <variable> and <import> types; classes and resources
  used in @{...} and @={...} expressions.
"""

import os
import re
import xml.etree.ElementTree as ET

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


# @{...} or @={...}
DATABINDING_EXPR = re.compile(r"@=?\{(.*)\}", re.DOTALL)
# Backquoted or quoted text inside an expression
EXPR_STRING = re.compile(r"`[^`]*`|\"[^\"]*\"|'[^']*'")
# A possibly qualified name: user, com.app.Utils, Map.Entry, Outer$Inner
NAME = re.compile(r"[A-Za-z_][\w$]*(?:\.[A-Za-z_][\w$]*)*")
RES_IN_EXPR = re.compile(r"@[\w.:]+/\w+")


def layout_to_binding_class(layout_name: str) -> str:
    """
    Name of the generated binding class, as the Android build tools compute it:
    activity_main -> ActivityMainBinding, item_2_columns -> Item2ColumnsBinding.
    """
    return "".join(p[:1].upper() + p[1:] for p in layout_name.split("_")) + "Binding"


def _parse_data_block(root: ET.Element) -> tuple[str | None, list[dict], dict[str, str]]:
    """Returns (custom binding class, [{name, type}], {import alias: type})."""
    custom_class, variables, imports = None, [], {}
    data = root.find("data")
    if data is not None:
        custom_class = data.get("class") or None
        for imported in data.findall("import"):
            type_name = imported.get("type")
            if type_name:
                alias = imported.get("alias") or re.split(r"[.$]", type_name)[-1]
                imports[alias] = type_name
        for variable in data.findall("variable"):
            if variable.get("name") and variable.get("type"):
                variables.append({"name": variable.get("name"), "type": variable.get("type")})
    return custom_class, variables, imports


def _types_in(text: str, imports: dict[str, str]) -> list[str]:
    """
    Class names used in a type or an expression. Handles generics
    (Map<String, com.app.User>), imports and aliases, and static calls.
    """
    names = []
    for m in NAME.finditer(text):
        first, _, rest = m.group().partition(".")
        if first in imports:
            names.append(imports[first] + (f".{rest}" if rest else ""))
        elif rest or first[0].isupper():
            names.append(m.group())
    return names


def parse_layout_file(file_path: str, project_root: str, index: ProjectIndex):
    """Parse a single layout XML and add its entry to the index."""
    rel_path = relative_path(file_path, project_root)
    name = resource_name_from_file(file_path)
    ref = f"R.layout.{name}"
    module = module_of(rel_path)
    _, qualifiers = parse_res_dir_name(os.path.basename(os.path.dirname(file_path)))

    root = safe_parse_xml(file_path)
    metadata = {}
    info = index.layouts.setdefault(ref, {
        "data_binding": False,
        "binding_classes": set(),
        "attributes": set(),
    })

    if root is None:
        # Keep the entry: dropping it would also drop everything it uses
        index.parse_errors.append(f"Failed to parse layout: {rel_path}")
        deps = refs_from_broken_xml(file_path)
        info["binding_classes"].add(layout_to_binding_class(name))
    else:
        refs = XmlRefs().collect(root)
        deps = refs.unique_resources
        index.xml_class_names.extend((ref, c, module) for c in refs.classes)
        index.xml_literals.extend((ref, text) for text in refs.literals)

        if root.tag == "layout":
            custom_class, variables, imports = _parse_data_block(root)
            metadata["databinding"] = True
            metadata["databinding_variables"] = variables
            info["data_binding"] = True
            info["attributes"] |= refs.attributes

            class_names = list(imports.values())
            for variable in variables:
                class_names += _types_in(variable["type"], imports)
            for elem in root.iter():
                for value in elem.attrib.values():
                    m = DATABINDING_EXPR.search(value)
                    if m:
                        expression = RES_IN_EXPR.sub(" ", EXPR_STRING.sub(" ", m.group(1)))
                        class_names += _types_in(expression, imports)
            index.xml_class_names.extend((ref, c, module) for c in dict.fromkeys(class_names))

            # "Foo", ".Foo" and "com.app.Foo" only differ by the package
            binding_class = (custom_class.rsplit(".", 1)[-1] if custom_class
                             else layout_to_binding_class(name))
            info["binding_classes"].add(binding_class)
        elif root.get(f"{TOOLS_NS}viewBindingIgnore") != "true":
            binding_class = layout_to_binding_class(name)
            info["binding_classes"].add(binding_class)
        else:
            binding_class = None
        if binding_class:
            metadata["viewbinding_class"] = binding_class

    index.add(ResourceEntry(
        name=name,
        category=ResourceCategory.LAYOUT,
        resource_type="layout",
        location=ResourceLocation(rel_path),
        file_path=rel_path,
        file_extension=".xml",
        qualifiers=qualifiers,
        depends_on=deps,
        metadata=metadata,
        definitions=[ResourceDefinition(rel_path, "file", qualifiers)],
    ))


def parse_all_layouts(project_root: str, index: ProjectIndex):
    """Parse all layout files across all res directories."""
    for res_dir in find_res_dirs(project_root):
        for dir_name in sorted(os.listdir(res_dir)):
            layout_dir = os.path.join(res_dir, dir_name)
            if dir_name.split("-")[0] != "layout" or not os.path.isdir(layout_dir):
                continue
            for xml_file in sorted(os.listdir(layout_dir)):
                if xml_file.endswith(".xml"):
                    parse_layout_file(os.path.join(layout_dir, xml_file), project_root, index)
