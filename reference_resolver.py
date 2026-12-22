"""
Phase 2: Reference Resolver

Turns the facts collected in Phase 1 into the edges of the dependency graph:
- XML references between resources
- R.* references in code, including aliased and static imports of R
- binding classes (ViewBinding, DataBinding) -> layouts
- binding adapters <- DataBinding layouts using their attribute
- classes named in XML: custom views, fragments, DataBinding variables...
- strings in code or XML naming an asset, a resource or a class
- getIdentifier() calls
- manifest, Gradle and tools:keep references, which are entry points

Every edge exists in both directions: depends_on and used_by.
Class-to-class edges are added by Phase 3 (class_analyzer.py).
"""

import fnmatch
import os
import re
import time

from models.resource import ProjectIndex, ResourceCategory
from parsers.source_parser import GET_IDENTIFIER, SourceFile
from utils.lexer import TEMPLATE, matching_close


# "raw/intro", "android.resource://com.app/drawable/logo", "@string/title"
RESOURCE_TYPES = (r"(anim|animator|array|bool|color|dimen|drawable|font|integer|interpolator|"
                  r"layout|menu|mipmap|navigation|plurals|raw|string|style|xml)")
RESOURCE_PATH = re.compile(rf"(?:^|[/:@]){RESOURCE_TYPES}/([A-Za-z_][\w.]*)$")
# "android.resource://$pkg/raw/$name", or the same path ending before "+ name"
COMPUTED_RESOURCE_PATH = re.compile(rf"(?:^|/){RESOURCE_TYPES}/{TEMPLATE}?$")
QUOTED = re.compile(r"[\"']([\w./-]+)[\"']")
CLASS_IN_TEXT = re.compile(r"(?:[A-Za-z_]\w*\.)+[A-Z]\w*(?:[.$][A-Z]\w*)*")

TEXT_FILES = {".html", ".htm", ".css", ".js", ".json", ".xml", ".svg"}


def _namespace(index: ProjectIndex, module: str) -> str:
    return index.modules.get(module, {}).get("namespace", "")


def _mark_entry_point(index: ProjectIndex, ref: str, reason: str):
    index.resources[ref].metadata.setdefault("entry_point", reason)


def resolve_xml_references(index: ProjectIndex):
    """Resolve the resource references found in XML, dropping those not in the project."""
    for ref, entry in list(index.resources.items()):
        targets = [index.resolve_resource(dep) for dep in entry.depends_on]
        entry.depends_on = []
        for target in targets:
            if target:
                index.add_edge(ref, target)

    for owner, name, module in index.xml_class_names:
        for target in index.resolve_class_name(name, _namespace(index, module), allow_members=True):
            index.add_edge(owner, target)


def _resolve_r_references(index: ProjectIndex, source: SourceFile):
    def link(owner: str, res_type: str, name: str):
        targets = (index.resolve_styleable(name) if res_type == "styleable"
                   else [index.resolve_resource(f"R.{res_type}.{name}")])
        for target in targets:
            if target:
                index.add_edge(owner, target)

    r_names = {"R", "R2"}
    for imported, alias in source.imports:
        head, _, tail = imported.partition(".R.")
        if imported.endswith(".R") and alias:
            r_names.add(alias)                      # import com.lib.R as LibR
        elif tail.endswith(".*"):                   # import static com.app.R.layout.*
            res_type = tail[:-2]
            for token, owners in source.tokens.items():
                if f"R.{res_type}.{token}" in index.resources:
                    for owner in owners:
                        link(owner, res_type, token)
        elif tail.count(".") == 1:                  # import com.app.R.layout.main
            for owner in source.refs:
                link(owner, *tail.split("."))
        elif tail:                                  # import com.app.R.string [as S]
            for m in re.finditer(rf"\b{alias or tail}\s*\.\s*(\w+)", source.code):
                link(source.owner_at(m.start()), tail, m.group(1))
        # Kotlin synthetics: import kotlinx.android.synthetic.main.<layout>.*
        if imported.startswith("kotlinx.android.synthetic."):
            for owner in source.refs:
                link(owner, "layout", imported.split(".")[4])

    pattern = re.compile(rf"(?<!android\.)\b(?:{'|'.join(map(re.escape, r_names))})"
                         r"\s*\.\s*(\w+)\s*\.\s*(\w+)")
    for m in pattern.finditer(source.code):
        link(source.owner_at(m.start()), m.group(1), m.group(2))


def _split_arguments(code: str, open_pos: int) -> list[tuple[int, int]]:
    """Positions of the top-level arguments of a call."""
    end = matching_close(code, open_pos) - 1
    arguments, depth, start = [], 0, open_pos + 1
    for i in range(open_pos + 1, end):
        if code[i] in "([{":
            depth += 1
        elif code[i] in ")]}":
            depth -= 1
        elif code[i] == "," and depth == 0:
            arguments.append((start, i))
            start = i + 1
    return arguments + [(start, end)]


def _string_pattern(source: SourceFile, start: int, end: int) -> tuple[str, bool]:
    """
    Regex matching the values of a string expression, and whether it contains
    any known text: "ic_" + name -> ("ic_.*", True), name -> (".*", False).
    """
    literals = [(pos, text) for pos, text in source.literals if start <= pos < end]
    known = "".join(text for _, text in literals).replace(TEMPLATE, "")
    pattern, cursor = "", start
    for pos, text in literals:
        if pos > cursor and source.code[cursor:pos].strip(" \n\r\t+"):
            pattern += ".*"
        pattern += ".*".join(re.escape(part) for part in text.split(TEMPLATE))
        # Template expressions stay in the code: skip them up to the next "+"
        plus = source.code.find("+", pos, end)
        cursor = end if plus == -1 else plus
        if TEMPLATE not in text and plus == -1 and source.code[pos:end].strip():
            pattern += ".*"
    if not literals or (cursor < end and source.code[cursor:end].strip(" \n\r\t+")):
        pattern += ".*"
    return pattern, bool(known)


def _resolve_get_identifier(index: ProjectIndex, source: SourceFile):
    """
    getIdentifier("name", "type", package). A computed name marks every
    resource it could match; a fully unknown one is recorded, so that the
    deletion plan holds back resources of that type.
    """
    for m in GET_IDENTIFIER.finditer(source.code):
        arguments = _split_arguments(source.code, m.end() - 1)
        if len(arguments) < 2:
            continue
        if len(arguments) > 2 and any(text == "android" for pos, text in source.literals
                                      if arguments[2][0] <= pos < arguments[2][1]):
            continue  # framework resource
        name_pattern, name_known = _string_pattern(source, *arguments[0])
        type_pattern, type_known = _string_pattern(source, *arguments[1])
        if not name_known:
            index.dynamic_lookups.append({
                "type": type_pattern if type_known else ".*",
                "file": source.path,
                "line": source.line_at(m.start()),
            })
            continue
        name_regex = re.compile(name_pattern.replace(r"\.", "[._]"))
        type_regex = re.compile(type_pattern)
        for ref, entry in index.resources.items():
            if (ref.startswith("R.") and type_regex.fullmatch(entry.resource_type)
                    and name_regex.fullmatch(entry.name)):
                index.add_edge(source.owner_at(m.start()), ref)
                entry.metadata["reflection_usage"] = True


def resolve_source_references(index: ProjectIndex):
    """References from code to resources and layouts."""
    binding_layouts: dict[str, list[str]] = {}
    for layout_ref, info in index.layouts.items():
        for binding_class in info["binding_classes"]:
            binding_layouts.setdefault(binding_class, []).append(layout_ref)

    for source in index.source_files.values():
        _resolve_r_references(index, source)
        _resolve_get_identifier(index, source)

        # Any mention of a binding class counts: inflate, bind, inflate(), type,
        # generic argument, delegate, import with or without alias...
        for token, owners in source.tokens.items():
            for layout_ref in binding_layouts.get(token, ()):
                for owner in owners:
                    index.add_edge(owner, layout_ref)
        for imported, _ in source.imports:
            for layout_ref in binding_layouts.get(imported.rsplit(".", 1)[-1], ()):
                for owner in source.refs:
                    index.add_edge(owner, layout_ref)


def resolve_binding_adapters(index: ProjectIndex):
    """
    Binding adapters are never called by hand: a DataBinding layout using their
    attribute is what makes them used.
    """
    layouts = {ref: info for ref, info in index.layouts.items() if info["data_binding"]}
    for ref, entry in index.resources.items():
        if not ref.startswith("class:"):
            continue
        if entry.metadata.get("binding_implicit") and layouts:
            _mark_entry_point(index, ref, "DataBinding conversion")
        for attribute in entry.metadata.get("binding_attributes", ()):
            for layout_ref, info in layouts.items():
                if attribute in info["attributes"]:
                    index.add_edge(layout_ref, ref)


def _read_text(index: ProjectIndex, entry) -> str:
    """Content of a text file in assets/ or res/raw/, empty for anything else."""
    if entry.file_extension not in TEXT_FILES or entry.metadata["file_size"] > 2_000_000:
        return ""
    try:
        with open(os.path.join(index.project_root, entry.file_path),
                  encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _resolve_dynamic_names(index: ProjectIndex, literals: list[tuple[str, str]]):
    """
    When some code loads resources by computed name, a string equal to the
    name of a resource of that type is most likely the name in question:
    playSound("beep") with "android.resource://$pkg/raw/$name".
    """
    types = {lookup["type"] for lookup in index.dynamic_lookups}
    if not types:
        return
    raw = index.get_by_category(ResourceCategory.RAW) + index.get_by_category(ResourceCategory.ASSET)
    names = literals + [(entry.canonical_ref, name) for entry in raw
                        for name in set(QUOTED.findall(_read_text(index, entry)))]
    owners: dict[str, set[str]] = {}
    for owner, text in names:
        owners.setdefault(text.lower(), set()).add(owner)
    pattern = re.compile("|".join(f"(?:{t})" for t in types))
    for ref, entry in index.resources.items():
        if ref.startswith("R.") and pattern.fullmatch(entry.resource_type):
            for owner in owners.get(entry.name.lower(), ()):
                index.add_edge(owner, ref)


def resolve_strings(index: ProjectIndex):
    """Strings that name an asset, a resource or a class."""
    literals = []
    for source in index.source_files.values():
        for pos, text in source.literals:
            literals.append((source.owner_at(pos), text))
            m = COMPUTED_RESOURCE_PATH.search(text)
            if m:
                index.dynamic_lookups.append({"type": m.group(1), "file": source.path,
                                              "line": source.line_at(pos)})
    literals += index.xml_literals
    literals = list(dict.fromkeys(literals))
    _resolve_dynamic_names(index, literals)

    # Tests often read res/raw files directly: "response.json"
    raw_files = {d.file_path.rsplit("/", 1)[-1]: entry.canonical_ref
                 for entry in index.get_by_category(ResourceCategory.RAW)
                 for d in entry.definitions if d.kind == "file"}

    for owner, text in literals:
        file_ref = raw_files.get(text.rsplit("/", 1)[-1])
        if file_ref:
            index.add_edge(owner, file_ref)
        if "/" in text:
            m = RESOURCE_PATH.search(text)
            target = m and index.resolve_resource(f"R.{m.group(1)}.{m.group(2)}")
            if target:
                index.add_edge(owner, target)
        if "." in text:
            for m in CLASS_IN_TEXT.finditer(text):
                for target in index.resolve_class_name(m.group(), allow_members=True):
                    index.add_edge(owner, target)

    # An asset is used when a string contains its file name, names one of its
    # folders, or is a template that could produce its path.
    assets = index.get_by_category(ResourceCategory.ASSET)
    if not assets:
        return
    paths = [(owner, text) for owner, text in literals if text.strip(TEMPLATE + " ")]
    exact: dict[str, list[str]] = {}
    for owner, text in paths:
        exact.setdefault(text.strip("/"), []).append(owner)
    templates = [
        (owner, re.compile("(?:.*/)?" + ".*".join(map(re.escape, text.split(TEMPLATE))) + "$"))
        for owner, text in paths if TEMPLATE in text and re.search(r"\.\w|\w/", text)
    ]
    haystack = "\n".join(text for _, text in paths)
    contents = [(entry.canonical_ref, _read_text(index, entry)) for entry in assets]

    for asset in assets:
        file_name = asset.name.rsplit("/", 1)[-1]
        if file_name in haystack:
            for owner, text in paths:
                if file_name in text:
                    index.add_edge(owner, asset.canonical_ref)
        folder = asset.name
        while "/" in folder:
            folder = folder.rsplit("/", 1)[0]
            for owner in exact.get(folder, ()):
                index.add_edge(owner, asset.canonical_ref)
        for owner, pattern in templates:
            if pattern.match(asset.name):
                index.add_edge(owner, asset.canonical_ref)
        for other, content in contents:  # a page loading its scripts and images
            if other != asset.canonical_ref and file_name in content:
                index.add_edge(other, asset.canonical_ref)


def resolve_entry_points(index: ProjectIndex):
    """Manifest, Gradle scripts, public.xml, tools:keep and tools:ignore."""
    for manifest in index.manifests:
        namespace = manifest["package"] or _namespace(index, manifest["module"])
        targets = [t for name in manifest["class_names"]
                   for t in index.resolve_class_name(name, namespace)]
        for target in targets:
            index.resources[target].metadata["manifest_entry_point"] = True
        targets += filter(None, map(index.resolve_resource, manifest["resource_refs"]))
        for target in targets:
            used_by = index.resources[target].used_by
            if "manifest" not in used_by:
                used_by.append("manifest")

    for reason, ref in index.external_refs:
        if ref.startswith("class:"):
            targets = index.resolve_class_name(ref[len("class:"):])
        elif "*" in ref:
            targets = fnmatch.filter([r for r in index.resources if r.startswith("R.")], ref)
        else:
            target = index.resolve_resource(ref)
            targets = [target] if target else []
        for target in targets:
            _mark_entry_point(index, target, reason)


def build_dependency_graph(index: ProjectIndex, verbose: bool = True):
    """
    Main Phase 2 entry point.
    Runs all reference resolvers in order and builds the complete graph.
    """
    steps = [
        ("Resolving XML references...", resolve_xml_references),
        ("Resolving source code references (R.*, bindings, getIdentifier)...",
         resolve_source_references),
        ("Resolving DataBinding adapters...", resolve_binding_adapters),
        ("Resolving strings (assets, resource paths, class names)...", resolve_strings),
        ("Resolving entry points (manifest, Gradle, tools:keep)...", resolve_entry_points),
    ]

    total_start = time.time()
    for step_name, resolver_fn in steps:
        if verbose:
            print(f"  {step_name}", end="", flush=True)
        start = time.time()
        resolver_fn(index)
        if verbose:
            print(f" done ({time.time() - start:.3f}s)")

    if verbose:
        entries = index.resources.values()
        print(f"\n{'='*60}")
        print(f"Dependency graph built in {time.time() - total_start:.2f}s")
        print(f"  Total edges:              {sum(len(e.depends_on) for e in entries)}")
        print(f"  Entries with dependencies: {sum(1 for e in entries if e.depends_on)}")
        print(f"  Entries with usages:       {sum(1 for e in entries if e.used_by)}")

    return index
