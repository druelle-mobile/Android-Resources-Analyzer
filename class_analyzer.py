"""
Phase 3: Class Analyzer

Adds the class-to-class edges of the graph.

A class is used by every declaration whose code contains its name: as a type,
a constructor call, an annotation, a generic argument, a parent, a static
access... Comments and strings are excluded. Matching names rather than a list
of syntactic patterns is deliberate: when in doubt, the class is kept.

Top-level functions and properties follow Kotlin visibility rules: they are
used by files that import them or live in the same package.
"""

import re
import time

from models.resource import ProjectIndex, ResourceCategory, ResourceEntry
from parsers.source_parser import ClassDecl, SourceFile


CLASS_CATEGORIES = (ResourceCategory.KOTLIN_CLASS, ResourceCategory.JAVA_CLASS)


def _class_entries(index: ProjectIndex) -> list[ResourceEntry]:
    return [e for category in CLASS_CATEGORIES for e in index.get_by_category(category)]


def analyze_imports(index: ProjectIndex):
    """An imported class is used, as well as the class that contains it."""
    for source in index.source_files.values():
        for imported, _ in source.imports:
            name = imported[:-2] if imported.endswith(".*") else imported
            for target in index.resolve_class_name(name, allow_members=True):
                for owner in source.refs:
                    index.add_edge(owner, target)


def analyze_class_names(index: ProjectIndex):
    """Link each declaration to the classes named in its code."""
    for source in index.source_files.values():
        # alias or simple name -> imported class
        imported = {}
        for name, alias in source.imports:
            if f"class:{name}" in index.resources:
                imported[alias or name.rsplit(".", 1)[-1]] = f"class:{name}"

        for token, owners in source.tokens.items():
            if token in imported and token not in source.qualified_tokens:
                targets = [imported[token]]
            else:
                # Several classes may share the name: keep them all
                targets = index.classes_named(token)
                if token.startswith("Dagger"):  # generated from the @Component
                    targets = targets + index.classes_named(token[len("Dagger"):])
            for target in targets:
                for owner in owners:
                    index.add_edge(owner, target)


def analyze_top_level_declarations(index: ProjectIndex):
    """Link files to the Kotlin files whose functions or properties they use."""
    declared: dict[tuple[str, str], list[str]] = {}  # (package, name) -> file refs
    for source in index.source_files.values():
        for name in source.top_level:
            declared.setdefault((source.package, name), []).append(source.file_ref)
    if not declared:
        return

    for source in index.source_files.values():
        packages = {source.package}
        for imported, _ in source.imports:
            package, _, name = imported.rpartition(".")
            if name == "*":
                packages.add(package)
            for target in declared.get((package, name), ()):
                for owner in source.refs:
                    index.add_edge(owner, target)
        for token, owners in source.tokens.items():
            for package in packages:
                for target in declared.get((package, token), ()):
                    for owner in owners:
                        index.add_edge(owner, target)


def _parent_names(source: SourceFile, decl: ClassDecl) -> list[str]:
    """Simple names of the types a class extends or implements."""
    header = source.code[decl.name_pos + len(decl.name):decl.body_start]
    # Remove nested (...) and <...>
    previous = None
    while previous != header:
        previous = header
        header = re.sub(r"\([^()]*\)|<[^<>]*>", " ", header)
    if source.is_kotlin:
        header = re.sub(r"\b(?:where|by)\b.*", "", header.partition(":")[2], flags=re.DOTALL)
    else:
        header = re.sub(r"\b(?:extends|implements)\b", ",", header)
    names = (part.strip().rsplit(".", 1)[-1] for part in header.split(","))
    return [n for n in names if re.fullmatch(r"[A-Za-z_]\w*", n)]


def analyze_hierarchy(index: ProjectIndex):
    """Record parents, nesting and sealed variants."""
    for source in index.source_files.values():
        for decl in source.classes:
            entry = index.get(decl.ref)
            if decl.outer:
                index.add_edge(decl.ref, decl.outer)
            parents = entry.metadata.setdefault("parents", [])
            names = set(_parent_names(source, decl))
            for dep in entry.depends_on:
                parent = index.get(dep)
                if dep.startswith("class:") and parent.name in names and dep not in parents:
                    parents.append(dep)
                    if parent.class_kind == "sealed":
                        # `when` expressions must cover every variant
                        entry.metadata["sealed_parent"] = dep


def analyze_classes(index: ProjectIndex, verbose: bool = True) -> dict:
    """
    Main Phase 3 entry point.
    Runs all class analysis steps in order and returns statistics.
    """
    steps = [
        ("Analyzing imports...", analyze_imports),
        ("Analyzing class names in code...", analyze_class_names),
        ("Analyzing top-level functions and properties...", analyze_top_level_declarations),
        ("Analyzing inheritance and nesting...", analyze_hierarchy),
    ]
    total_start = time.time()
    for step_name, analyzer_fn in steps:
        if verbose:
            print(f"  {step_name}", end="", flush=True)
        start = time.time()
        analyzer_fn(index)
        if verbose:
            print(f" done ({time.time() - start:.3f}s)")

    entries = _class_entries(index)
    kinds: dict[str, int] = {}
    for entry in entries:
        kinds[entry.class_kind] = kinds.get(entry.class_kind, 0) + 1
    stats = {
        "total_classes": len(entries),
        "kotlin_classes": len(index.get_by_category(ResourceCategory.KOTLIN_CLASS)),
        "java_classes": len(index.get_by_category(ResourceCategory.JAVA_CLASS)),
        "by_kind": kinds,
    }

    if verbose:
        print(f"\n{'='*60}")
        print(f"Class analysis complete in {time.time() - total_start:.2f}s")
        print(f"  Kotlin: {stats['kotlin_classes']}, Java: {stats['java_classes']}")
        print("  " + ", ".join(f"{kind}: {count}" for kind, count in sorted(kinds.items())))

    return stats
