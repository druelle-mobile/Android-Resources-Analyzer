"""
Parser for Kotlin (.kt) and Java (.java) source files.

Indexes every class, nested ones included (com.app.Outer.Inner), and one
"file" entry per Kotlin file with top-level functions or properties
(com.app.StringExtensionsKt, the name the compiler gives it).

What the code uses is stored in index.source_files and turned into graph edges
by the next phases. Comments are ignored; strings are kept apart from code.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceDefinition,
    ResourceEntry,
    ResourceLocation,
)
from utils.helpers import find_all_files, find_source_dirs, is_test_path, relative_path
from utils.lexer import lex_source, matching_close


PACKAGE_DECL = re.compile(r"^[ \t]*package\s+([\w.`]+)[ \t]*;?", re.MULTILINE)
IMPORT_DECL = re.compile(
    r"^[ \t]*import\s+(?:static\s+)?([\w`]+(?:\.[\w`]+)*(?:\.\*)?)(?:[ \t]+as[ \t]+(\w+))?[ \t]*;?",
    re.MULTILINE,
)

KT_CLASS = re.compile(r"(?<![\w:.$`])(class|interface|object|typealias)\s+(`?[A-Za-z_]\w*`?)")
JAVA_CLASS = re.compile(
    r"(?<![\w.$])(class|interface|enum|@\s*interface|record(?=\s+\w+\s*[<(]))\s+([A-Za-z_]\w*)")
MODIFIERS_BEFORE = re.compile(r"((?:\b[a-z]+[ \t\r\n]+)*)$")
ANNOTATION = re.compile(r"@(?:[a-z]+:)?\[?\s*(?:[a-z_]\w*\.)*([A-Z]\w*(?:\.[A-Z]\w*)*)")

KT_TOP_FUN = re.compile(r"((?:\b[a-z]+\s+)*)\bfun\b([^({=]*)\(")
KT_TOP_PROPERTY = re.compile(r"\b(?:val|var)\s+(?:<[^>]*>\s*)?([\w.<>?, *`]+?)\s*(?=[:=\n{]|\bby\b|\bget\b|$)")
LAST_NAME = re.compile(r"`?(\w+)`?\s*$")

IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
GET_IDENTIFIER = re.compile(r"\bgetIdentifier\s*\(")


@dataclass
class ClassDecl:
    name: str
    qualified_name: str
    kind: str
    start: int       # start of its annotations and modifiers
    name_pos: int
    body_start: int
    end: int
    outer: str | None = None

    @property
    def ref(self) -> str:
        return f"class:{self.qualified_name}"


@dataclass
class SourceFile:
    path: str
    package: str
    is_kotlin: bool
    is_test: bool
    code: str                                  # without comments and strings
    literals: list[tuple[int, str]]            # (position, text)
    imports: list[tuple[str, str | None]]      # (qualified name, alias)
    classes: list[ClassDecl]
    file_ref: str | None                       # entry for top-level declarations
    top_level: list[str] = field(default_factory=list)
    # identifier -> refs of the declarations whose code contains it
    tokens: dict[str, set[str]] = field(default_factory=dict)
    # identifiers seen at least once after a dot (Outer.Inner)
    qualified_tokens: set[str] = field(default_factory=set)
    _starts: list[int] = field(default_factory=list)

    @property
    def refs(self) -> list[str]:
        """Entries owning the file-level code (imports)."""
        top = [c.ref for c in self.classes if c.outer is None]
        return top + ([self.file_ref] if self.file_ref else [])

    def owner_at(self, pos: int) -> str:
        """Ref of the innermost declaration containing a position."""
        i = bisect_right(self._starts, pos) - 1
        while i >= 0:
            if pos < self.classes[i].end:
                return self.classes[i].ref
            i -= 1
        return self.file_ref or self.refs[0]

    def line_at(self, pos: int) -> int:
        return self.code.count("\n", 0, pos) + 1


def _class_kind(keyword: str, modifiers: str, is_kotlin: bool) -> str:
    words = set(modifiers.split())
    if keyword.startswith("@") or "annotation" in words:
        return "annotation"
    if keyword == "enum" or "enum" in words:
        return "enum"
    if "sealed" in words:
        return "sealed"
    if keyword == "record" or (is_kotlin and "data" in words and keyword == "class"):
        return "data_class"
    if keyword == "class" and "abstract" in words:
        return "abstract_class"
    return keyword


def _declaration_end(code: str, pos: int, is_kotlin: bool) -> tuple[int, int]:
    """(body start, end) of the class whose name ends at pos."""
    i, n = pos, len(code)
    while i < n:
        ch = code[i]
        if ch == "(":
            i = matching_close(code, i)
            continue
        if ch == "{":
            return i, matching_close(code, i)
        if ch in ";}":
            return i, i
        if ch == "\n" and is_kotlin:
            # A Kotlin class may have no body: does the header go on?
            previous = code[pos:i].rstrip()[-1:]
            following = code[i:].lstrip()[:200]
            goes_on = previous in (":", ",", "<") or re.match(
                r"[:{(,<]|where\b|by\b|"
                r"(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:private|internal|protected|public)\s+)*constructor\b",
                following)
            if not goes_on:
                return i, i
        i += 1
    return n, n


def _annotations(code: str) -> list[tuple[int, int, str]]:
    """(start, end including arguments, simple name) of each annotation use."""
    result = []
    for m in ANNOTATION.finditer(code):
        end = m.end()
        if code[end:end + 1] == "(":
            end = matching_close(code, end)
        result.append((m.start(), end, m.group(1).rsplit(".", 1)[-1]))
    return result


def _find_classes(code: str, package: str, is_kotlin: bool,
                  annotations: list[tuple[int, int, str]]) -> list[ClassDecl]:
    found = []
    for m in (KT_CLASS if is_kotlin else JAVA_CLASS).finditer(code):
        keyword = re.sub(r"\s", "", m.group(1))
        name = m.group(2).strip("`")
        modifiers = MODIFIERS_BEFORE.search(code, max(0, m.start() - 200), m.start()).group(1)
        if "companion" in modifiers.split():
            continue  # part of its class, even when it has a name
        if keyword == "typealias":
            end = code.find("\n", m.end())
            body_start = end = len(code) if end == -1 else end
        else:
            body_start, end = _declaration_end(code, m.end(), is_kotlin)
        found.append(ClassDecl(name, name, _class_kind(keyword, modifiers, is_kotlin),
                               m.start() - len(modifiers), m.start(2), body_start, end))

    # Annotations written before a class belong to it
    by_start = {d.start: d for d in found}
    for start, end, _ in reversed(annotations):
        nxt = re.compile(r"[\s\]]*").match(code, end).end()
        if nxt in by_start:
            by_start[start] = by_start[nxt]
            by_start[start].start = start

    found.sort(key=lambda d: d.start)
    open_decls: list[ClassDecl] = []
    for decl in found:
        while open_decls and open_decls[-1].end <= decl.start:
            open_decls.pop()
        if open_decls:
            decl.outer = open_decls[-1].ref
            decl.qualified_name = f"{open_decls[-1].qualified_name}.{decl.name}"
        elif package:
            decl.qualified_name = f"{package}.{decl.name}"
        open_decls.append(decl)
    return found


def _top_level_names(code: str, classes: list[ClassDecl]) -> tuple[list[str], bool]:
    """
    Names of the top-level functions and properties of a Kotlin file.
    The flag is True when some are called without being named: main(),
    operators, or a declaration this parser cannot read.
    """
    chars = list(code)
    for decl in classes:
        if decl.outer is None:
            chars[decl.start:decl.end] = " " * (decl.end - decl.start)
    top, depth = [], 0
    for ch in chars:
        if ch == "}":
            depth = max(0, depth - 1)
        top.append(ch if depth == 0 or ch == "\n" else " ")
        if ch == "{":
            depth += 1
    text = "".join(top)

    names, implicit = [], False
    for m in KT_TOP_FUN.finditer(text):
        name = LAST_NAME.search(m.group(2))
        if not name or "operator" in m.group(1).split() or name.group(1) == "main":
            implicit = True
        if name:
            names.append(name.group(1))
    properties = [LAST_NAME.search(m.group(1)) for m in KT_TOP_PROPERTY.finditer(text)]
    names += [name.group(1) for name in properties if name]
    if len(list(filter(None, properties))) < len(re.findall(r"\b(?:val|var)\s", text)):
        implicit = True
    return list(dict.fromkeys(names)), implicit


# --- Annotations that make a declaration used without any reference to it ---

# The annotated class is found by an annotation processor or by the system
ENTRY_POINT_ANNOTATIONS = frozenset({
    # Dagger / Hilt
    "Module", "InstallIn", "EntryPoint", "HiltAndroidApp", "DefineComponent",
    "ContributesTo", "ContributesBinding", "ContributesMultibinding",
    "ContributesAndroidInjector", "TestInstallIn",
    # Koin annotations
    "ComponentScan", "KoinViewModel", "Single", "Factory",
    # Others
    "AutoService", "GlideModule", "GlideExtension", "Keep",
    # Tests, including those living in src/main of a test module
    "Test", "RunWith", "ParameterizedTest", "HiltAndroidTest",
})

# Called by the code generated from DataBinding layouts
BINDING_ATTRIBUTE_ANNOTATIONS = frozenset({
    "BindingAdapter", "InverseBindingAdapter", "BindingMethods", "InverseBindingMethods",
})
BINDING_IMPLICIT_ANNOTATIONS = frozenset({"BindingConversion", "InverseMethod", "Untaggable"})


def _record_annotations(source: SourceFile, annotations, index: ProjectIndex):
    for start, end, name in annotations:
        if name not in (ENTRY_POINT_ANNOTATIONS | BINDING_ATTRIBUTE_ANNOTATIONS
                        | BINDING_IMPLICIT_ANNOTATIONS):
            continue
        entry = index.get(source.owner_at(start))
        if entry is None:
            continue
        if name in ENTRY_POINT_ANNOTATIONS:
            entry.metadata.setdefault("entry_point", f"@{name}")
        elif name in BINDING_IMPLICIT_ANNOTATIONS:
            entry.metadata["binding_implicit"] = True
        else:
            attributes = [text.rsplit(":", 1)[-1] for pos, text in source.literals
                          if start < pos < end]
            if attributes:
                entry.metadata.setdefault("binding_attributes", []).extend(attributes)
            else:  # attribute named by a constant
                entry.metadata["binding_implicit"] = True


def parse_source_file(file_path: str, project_root: str, index: ProjectIndex):
    """Parse a single Kotlin or Java source file."""
    rel_path = relative_path(file_path, project_root)
    try:
        with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    except OSError:
        index.parse_errors.append(f"Failed to read source file: {rel_path}")
        return

    is_kotlin = file_path.endswith(".kt")
    lexed = lex_source(text, is_kotlin)
    code = lexed.code

    package = ""
    m = PACKAGE_DECL.search(code)
    if m:
        package = m.group(1).replace("`", "")
        code = code[:m.start()] + " " * (m.end() - m.start()) + code[m.end():]
    imports = [(m.group(1).replace("`", ""), m.group(2)) for m in IMPORT_DECL.finditer(code)]
    code = IMPORT_DECL.sub(lambda m: " " * len(m.group()), code)

    annotations = _annotations(code)
    classes = _find_classes(code, package, is_kotlin, annotations)
    top_level, implicit = _top_level_names(code, classes) if is_kotlin else ([], False)

    source = SourceFile(rel_path, package, is_kotlin, is_test_path(rel_path), code,
                        lexed.literals, imports, classes, None, top_level)
    source._starts = [c.start for c in classes]

    category = ResourceCategory.KOTLIN_CLASS if is_kotlin else ResourceCategory.JAVA_CLASS
    prefix = f"{package}." if package else ""
    test_metadata = {"entry_point": "test source set"} if source.is_test else {}

    for decl in classes:
        index.add(ResourceEntry(
            name=decl.name,
            category=category,
            resource_type="typealias" if decl.kind == "typealias" else "class",
            location=ResourceLocation(rel_path, source.line_at(decl.start),
                                      source.line_at(max(decl.start, decl.end - 1))),
            file_path=rel_path,
            file_extension=Path(file_path).suffix,
            qualified_name=decl.qualified_name,
            class_kind=decl.kind,
            metadata={"package": package, "is_inner": decl.outer is not None,
                      "outer_class": decl.outer, **test_metadata},
            definitions=[ResourceDefinition(rel_path, "file")],
        ))

    if top_level or implicit or not classes:
        name = stem = Path(file_path).stem
        if is_kotlin:
            m = re.search(r"@file\s*:\s*\[?\s*JvmName\b", code)
            named = [t for pos, t in lexed.literals if m and pos > m.start()]
            name = named[0] if named else stem[:1].upper() + stem[1:] + "Kt"
        entry = ResourceEntry(
            name=name,
            category=category,
            resource_type="file",
            location=ResourceLocation(rel_path),
            file_path=rel_path,
            file_extension=Path(file_path).suffix,
            qualified_name=prefix + name,
            class_kind="file",
            metadata={"package": package, "top_level_names": top_level, **test_metadata},
            definitions=[ResourceDefinition(rel_path, "file")],
        )
        if implicit:
            entry.metadata.setdefault("entry_point", "implicit call (main, operator)")
        elif not top_level:
            entry.metadata.setdefault("entry_point", "no declaration")
        index.add(entry)
        source.file_ref = entry.canonical_ref

    name_positions = {c.name_pos for c in classes}
    for m in IDENTIFIER.finditer(code):
        if m.start() in name_positions:
            continue
        token = m.group()
        source.tokens.setdefault(token, set()).add(source.owner_at(m.start()))
        if code[m.start() - 1:m.start()] == ".":
            source.qualified_tokens.add(token)

    _record_annotations(source, annotations, index)
    index.source_files[rel_path] = source


def parse_all_sources(project_root: str, index: ProjectIndex):
    """Parse all Kotlin and Java source files."""
    for source_dir in find_source_dirs(project_root):
        for file_path in find_all_files(source_dir, extensions={".kt", ".java"}):
            parse_source_file(file_path, project_root, index)
