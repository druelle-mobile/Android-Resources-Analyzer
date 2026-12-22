"""
Phase 1: Project Collector
Orchestrates all parsers to build a complete ProjectIndex of the Android project.
"""

import os
import sys
import json
import time
from dataclasses import asdict

from models.resource import ProjectIndex
from parsers.values_parser import parse_all_values
from parsers.layout_parser import parse_all_layouts
from parsers.file_resource_parser import parse_all_file_resources
from parsers.asset_parser import parse_all_assets
from parsers.gradle_parser import parse_all_gradle
from parsers.manifest_parser import parse_all_manifests
from parsers.source_parser import parse_all_sources
from utils.helpers import clear_caches, find_android_modules, relative_path, use_utf8_output


def collect_project(project_root: str, verbose: bool = True) -> ProjectIndex:
    """
    Run all Phase 1 parsers on the given Android project directory.
    Returns a fully populated ProjectIndex.
    """
    if not os.path.isdir(project_root):
        raise FileNotFoundError(f"Project directory not found: {project_root}")

    clear_caches()
    modules = find_android_modules(project_root)
    if not modules:
        print(f"Warning: No Android module (src/<source set>/...) found in {project_root}")
    elif verbose and len(modules) > 1:
        print(f"  Multi-module project: {len(modules)} modules")
        for module in modules:
            print(f"    → {relative_path(module, project_root)}/")

    index = ProjectIndex(project_root=os.path.abspath(project_root))
    total_start = time.time()

    steps = [
        ("Values (strings, dimens, colors, styles, attrs...)", parse_all_values),
        ("Layouts", parse_all_layouts),
        ("File resources (drawables, fonts, menus, anims...)", parse_all_file_resources),
        ("Assets", parse_all_assets),
        ("Gradle (resValue, buildConfigField)", parse_all_gradle),
        ("AndroidManifest.xml", parse_all_manifests),
        ("Source files (Kotlin & Java)", parse_all_sources),
    ]

    for step_name, parser_fn in steps:
        if verbose:
            print(f"  Parsing: {step_name}...", end="", flush=True)
        start = time.time()
        parser_fn(project_root, index)
        elapsed = time.time() - start
        if verbose:
            print(f" done ({elapsed:.2f}s)")

    total_elapsed = time.time() - total_start

    if verbose:
        print(f"\n{'='*60}")
        print(f"Project indexing complete in {total_elapsed:.2f}s")
        print(f"Total entries: {index.total_count()}")
        print(f"\nBreakdown by category:")
        for cat, count in sorted(index.summary().items(), key=lambda x: -x[1]):
            print(f"  {cat:25s} {count:>6d}")
        if index.parse_errors:
            print(f"\nParse errors: {len(index.parse_errors)}")
            for err in index.parse_errors[:10]:
                print(f"  - {err}")
            if len(index.parse_errors) > 10:
                print(f"  ... and {len(index.parse_errors) - 10} more")

    return index


def export_index_json(index: ProjectIndex, output_path: str):
    """Export the index to a JSON file for inspection or debugging."""
    data = {
        "project_root": index.project_root,
        "total_entries": index.total_count(),
        "summary": index.summary(),
        "parse_errors": index.parse_errors,
        "entries": [],
    }

    for entry in index.resources.values():
        data["entries"].append({
            "canonical_ref": entry.canonical_ref,
            "name": entry.name,
            "category": entry.category.value,
            "resource_type": entry.resource_type,
            "file_path": entry.file_path,
            "location": {
                "file": entry.location.file_path,
                "line_start": entry.location.line_start,
                "line_end": entry.location.line_end,
            } if entry.location else None,
            "qualifiers": entry.qualifiers,
            "value": entry.value,
            "parent_style": entry.parent_style,
            "qualified_name": entry.qualified_name,
            "class_kind": entry.class_kind,
            "status": entry.status.value,
            "definitions": [asdict(d) for d in entry.definitions],
            "depends_on": entry.depends_on,
            "used_by": entry.used_by,
            "metadata": {k: v for k, v in entry.metadata.items()
                         if isinstance(v, (str, int, float, bool, list, type(None)))},
        })

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"Index exported to {output_path}")


if __name__ == "__main__":
    use_utf8_output()
    if len(sys.argv) < 2:
        print("Usage: python collector.py <path_to_android_module>")
        print("  Example: python collector.py /path/to/app")
        sys.exit(1)

    project_path = sys.argv[1]
    idx = collect_project(project_path)

    # Optionally export
    if len(sys.argv) >= 3:
        export_index_json(idx, sys.argv[2])
    else:
        export_index_json(idx, "index_output.json")
