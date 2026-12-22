"""
Parser for XML resources defined in res/values/ directories.
Handles: strings, dimens, colors, styles, attrs, declare-styleable, arrays,
plurals, integers, bools, ids, fractions, and <item type="..."> entries,
including aliases such as <item type="layout" name="main">@layout/main_wide</item>.
"""

import os
import xml.etree.ElementTree as ET

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceDefinition,
    ResourceEntry,
    ResourceLocation,
)
from parsers.file_resource_parser import DIR_CATEGORY_MAP
from utils.helpers import find_res_dirs, module_of, parse_res_dir_name, relative_path, safe_parse_xml
from utils.xml_utils import TOOLS_NS, XmlRefs, element_spans, refs_from_broken_xml


# Map XML tags to (resource_type, ResourceCategory)
TAG_MAP = {
    "string": ("string", ResourceCategory.STRING),
    "dimen": ("dimen", ResourceCategory.DIMEN),
    "color": ("color", ResourceCategory.COLOR),
    "style": ("style", ResourceCategory.STYLE),
    "bool": ("bool", ResourceCategory.BOOL),
    "integer": ("integer", ResourceCategory.INTEGER),
    "plurals": ("plurals", ResourceCategory.PLURAL),
    "string-array": ("array", ResourceCategory.ARRAY),
    "integer-array": ("array", ResourceCategory.ARRAY),
    "array": ("array", ResourceCategory.ARRAY),
    "attr": ("attr", ResourceCategory.ATTR),
    "declare-styleable": ("styleable", ResourceCategory.ATTR),
    "fraction": ("fraction", ResourceCategory.DIMEN),
    "id": ("id", ResourceCategory.ID),
    "layout": ("layout", ResourceCategory.LAYOUT),
    **{name: (name, category) for name, category in DIR_CATEGORY_MAP.items()
       if name != "color"},
}


def _style_parent(element: ET.Element) -> tuple[str | None, list[str]]:
    """Returns (parent attribute, [parent style refs]), explicit or by dot notation."""
    parent = element.get("parent")
    if parent is None:
        name = element.get("name", "")
        return None, [f"R.style.{name.rsplit('.', 1)[0]}"] if "." in name else []
    if not parent or parent.lstrip("@*").startswith("android:"):
        return parent, []
    return parent, [f"R.style.{parent.rsplit('/', 1)[-1]}"]


def _attr_names(styleable: ET.Element) -> list[tuple[int, ET.Element]]:
    """(position, element) of the project attributes declared in a styleable."""
    return [(i, child) for i, child in enumerate(styleable)
            if child.tag == "attr" and child.get("name") and ":" not in child.get("name")]


def _definition(rel_path, qualifiers, span) -> ResourceDefinition:
    return ResourceDefinition(rel_path, "element", qualifiers,
                              span.line_start, span.line_end, span.exclusive)


def _element_value(element: ET.Element) -> str | None:
    if element.text and element.text.strip():
        return element.text.strip()
    if element.tag in ("string-array", "integer-array", "array"):
        return str([item.text for item in element.findall("item") if item.text])
    return None


def parse_values_xml(file_path: str, project_root: str, index: ProjectIndex):
    """Parse a single values XML file and add entries to the index."""
    rel_path = relative_path(file_path, project_root)
    root = safe_parse_xml(file_path)
    if root is None:
        index.parse_errors.append(f"Failed to parse XML: {rel_path}")
        index.external_refs.extend((f"unparsed file {rel_path}", ref)
                                   for ref in refs_from_broken_xml(file_path))
        return

    _, qualifiers = parse_res_dir_name(os.path.basename(os.path.dirname(file_path)))
    elements = [e for e in root if isinstance(e.tag, str)]

    for element, span in zip(elements, element_spans(file_path)):
        name = element.get("name")
        if not name:
            continue
        type_name = element.get("type") if element.tag in ("item", "public") else element.tag

        # <public> lists the API of a library: other projects may use it
        if element.tag == "public":
            index.external_refs.append(("public.xml", f"R.{type_name}.{name}"))
            continue
        if type_name not in TAG_MAP:
            continue
        res_type, category = TAG_MAP[type_name]
        ref = f"R.{res_type}.{name}"

        refs = XmlRefs().collect(element)
        deps = refs.unique_resources
        parent_style = None

        if type_name == "style":
            parent_style, parent_refs = _style_parent(element)
            deps += parent_refs
            deps += [f"R.attr.{item.get('name')}" for item in element.findall("item")
                     if item.get("name") and ":" not in item.get("name")]

        if type_name == "declare-styleable":
            for position, attr in _attr_names(element):
                attr_ref = f"R.attr.{attr.get('name')}"
                deps.append(attr_ref)
                attr_deps = []
                if attr.get("format") or len(attr):
                    # This styleable holds the format: the attribute needs it
                    attr_deps.append(ref)
                index.add(ResourceEntry(
                    name=attr.get("name"),
                    category=ResourceCategory.ATTR,
                    resource_type="attr",
                    location=ResourceLocation(rel_path, span.children[position].line_start,
                                              span.children[position].line_end),
                    qualifiers=qualifiers,
                    depends_on=attr_deps,
                    definitions=[_definition(rel_path, qualifiers, span.children[position])],
                ))

        if "UnusedResources" in (element.get(f"{TOOLS_NS}ignore") or ""):
            index.external_refs.append(("tools:ignore", ref))

        module = module_of(rel_path)
        index.xml_class_names.extend((ref, c, module) for c in refs.classes)
        index.xml_literals.extend((ref, text) for text in refs.literals)

        index.add(ResourceEntry(
            name=name,
            category=category,
            resource_type=res_type,
            location=ResourceLocation(rel_path, span.line_start, span.line_end),
            value=_element_value(element),
            parent_style=parent_style,
            qualifiers=qualifiers,
            depends_on=list(dict.fromkeys(deps)),
            definitions=[_definition(rel_path, qualifiers, span)],
        ))


def parse_all_values(project_root: str, index: ProjectIndex):
    """Parse all values XML files across all res directories."""
    for res_dir in find_res_dirs(project_root):
        for dir_name in sorted(os.listdir(res_dir)):
            values_dir = os.path.join(res_dir, dir_name)
            if dir_name.split("-")[0] != "values" or not os.path.isdir(values_dir):
                continue
            for xml_file in sorted(os.listdir(values_dir)):
                if xml_file.endswith(".xml"):
                    parse_values_xml(os.path.join(values_dir, xml_file), project_root, index)
