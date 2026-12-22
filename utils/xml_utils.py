"""
Shared XML helpers: reference extraction and exact element positions.

Every parser uses the same extraction rules, so a reference recognised in a
layout is also recognised in a style, a menu or a drawable.
"""

import re
import xml.etree.ElementTree as ET
import xml.parsers.expat
from dataclasses import dataclass, field

TOOLS_NS = "{http://schemas.android.com/tools}"

# @string/x, @+id/x, @com.example:string/x, @style/Theme.App.Dialog
RESOURCE_REF = re.compile(r"@\+?\*?(?:([A-Za-z_][\w.]*):)?([A-Za-z]\w*)/([A-Za-z_][\w.]*)")
# ?colorPrimary, ?attr/colorPrimary, ?com.example:attr/x (whole value)
ATTR_VALUE = re.compile(r"\?(?:([A-Za-z_][\w.]*):)?(?:attr/)?([A-Za-z_][\w.]*)$")
# ?attr/x anywhere, for DataBinding expressions
ATTR_INLINE = re.compile(r"\?attr/([A-Za-z_][\w.]*)")
# com.example.Foo, com.example.Outer$Inner, .ui.Foo
CLASS_NAME = re.compile(r"\.?[A-Za-z_]\w*(?:[.$][A-Za-z_]\w*)+$|\.[A-Za-z_]\w*$")

# DataBinding expressions use their own names for some resource types.
EXPRESSION_TYPES = {
    "stringArray": "array", "intArray": "array", "typedArray": "array",
    "colorStateList": "color", "stateListAnimator": "animator",
    "dimenOffset": "dimen", "dimenSize": "dimen", "text": "string",
}


def resource_refs(value: str) -> list[str]:
    """Resource references found anywhere in an attribute value or text."""
    if not value or ("@" not in value and "?" not in value):
        return []
    refs = []
    for m in RESOURCE_REF.finditer(value):
        package, res_type, name = m.groups()
        if package == "android":
            continue
        res_type = EXPRESSION_TYPES.get(res_type, res_type)
        refs.append(f"R.{res_type}.{name.rstrip('.')}")
    m = ATTR_VALUE.match(value.strip())
    if m and m.group(1) != "android":
        refs.append(f"R.attr.{m.group(2)}")
    refs.extend(f"R.attr.{m.group(1)}" for m in ATTR_INLINE.finditer(value))
    return refs


@dataclass
class XmlRefs:
    resources: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)      # candidate class names
    attributes: set[str] = field(default_factory=set)     # local names of all attributes
    literals: list[str] = field(default_factory=list)     # plain values and texts

    def _value(self, value: str):
        self.resources.extend(resource_refs(value))
        stripped = value.strip()
        if CLASS_NAME.match(stripped):
            self.classes.append(stripped)
        if stripped and stripped[0] not in "@?#":
            self.literals.append(stripped)

    def collect(self, root: ET.Element) -> "XmlRefs":
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            if "." in elem.tag and not elem.tag.startswith("{"):
                self.classes.append(elem.tag)  # custom view, custom preference...
            for raw_name, value in elem.attrib.items():
                namespace, _, local = raw_name.rpartition("}")
                self.attributes.add(local)
                if (namespace and "/apk/res" in namespace
                        and not namespace.endswith("/apk/res/android")):
                    self.resources.append(f"R.attr.{local}")
                if raw_name != "name":  # name="..." in values files is a definition
                    self._value(value)
            for text in (elem.text, elem.tail):
                if text and text.strip():
                    self._value(text)
        return self

    @property
    def unique_resources(self) -> list[str]:
        return list(dict.fromkeys(self.resources))


@dataclass
class ElementSpan:
    """Lines of an element; `exclusive` means it shares them with nothing else."""
    tag: str
    line_start: int
    line_end: int
    exclusive: bool
    children: list["ElementSpan"] = field(default_factory=list)


_TAG_AT = re.compile(rb"""<(?:[^"'>]|"[^"]*"|'[^']*')*>""")


def element_spans(file_path: str) -> list[ElementSpan]:
    """
    Exact line spans of the children of the root element, in document order
    (the same order as iterating over the ElementTree root).
    """
    with open(file_path, "rb") as f:
        data = f.read()
    utf16 = b"\0" in data[:200]

    spans: list[ElementSpan] = []
    stack: list[tuple[str, int, list[ElementSpan]]] = []
    parser = xml.parsers.expat.ParserCreate()

    def on_start(tag, _attrs):
        stack.append((tag, parser.CurrentByteIndex, []))

    def on_end(_tag):
        tag, start, children = stack.pop()
        depth = len(stack)
        if depth not in (1, 2):
            return
        index = parser.CurrentByteIndex
        m = _TAG_AT.match(data, index)
        end = m.end() if m else index
        line_start = data.count(b"\n", 0, start) + 1
        line_end = data.count(b"\n", 0, end) + 1
        before = data[data.rfind(b"\n", 0, start) + 1:start]
        after = data[end:].split(b"\n", 1)[0]
        exclusive = not utf16 and not before.strip() and not after.strip()
        span = ElementSpan(tag, line_start, line_end, exclusive, children)
        (spans if depth == 1 else stack[-1][2]).append(span)

    parser.StartElementHandler = on_start
    parser.EndElementHandler = on_end
    parser.Parse(data, True)
    return spans


def refs_from_broken_xml(file_path: str) -> list[str]:
    """Last resort when a file does not parse: its references still count."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            return list(dict.fromkeys(resource_refs(f.read())))
    except OSError:
        return []
