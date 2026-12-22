#!/usr/bin/env python3
"""
Explains the status of a class or resource: where it is defined, what keeps it
alive, and where its name appears in the project.

Usage: python3 diagnose.py /path/to/project UserRepository
       python3 diagnose.py /path/to/project R.layout.activity_main
"""

import argparse
import os
import re

from class_analyzer import analyze_classes
from collector import collect_project
from reference_resolver import build_dependency_graph
from usage_marker import mark_usage
from utils.helpers import SKIPPED_DIRS, relative_path, use_utf8_output

SEARCHED = (".kt", ".java", ".xml", ".gradle", ".kts")


def diagnose(project_path: str, name: str):
    index = collect_project(project_path, verbose=False)
    build_dependency_graph(index, verbose=False)
    analyze_classes(index, verbose=False)
    mark_usage(index, verbose=False)

    entries = [e for ref, e in index.resources.items() if name in (ref, e.name, e.qualified_name)]
    if not entries:
        print(f"'{name}' is not in the index. Modules analyzed:")
        for module in sorted(index.modules):
            print(f"  {module or '.'}")
    for entry in entries:
        print(f"{entry.canonical_ref}: {entry.status.value}")
        for definition in entry.definitions:
            line = f":{definition.line_start}" if definition.line_start else ""
            print(f"  defined in  {definition.file_path}{line}")
        if entry.metadata.get("entry_point"):
            print(f"  kept by     {entry.metadata['entry_point']}")
        for user in entry.used_by:
            status = f" ({index.resources[user].status.value})" if user in index.resources else ""
            print(f"  used by     {user}{status}")
        for dependency in entry.depends_on:
            print(f"  depends on  {dependency}")
        print()

    # Independent from the analysis: a plain text search
    simple_name = re.split(r"[./:]", name)[-1]
    word = re.compile(rf"\b{re.escape(simple_name)}\b")
    print(f"Text search for '{simple_name}':")
    for folder, dirs, files in os.walk(project_path):
        dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS and not d.startswith(".")]
        for file_name in files:
            if file_name.endswith(SEARCHED):
                path = os.path.join(folder, file_name)
                with open(path, encoding="utf-8", errors="replace") as f:
                    for number, line in enumerate(f, 1):
                        if word.search(line):
                            print(f"  {relative_path(path, project_path)}:{number}  {line.strip()[:120]}")


if __name__ == "__main__":
    use_utf8_output()
    parser = argparse.ArgumentParser(description="Explain why an entry is used or unused")
    parser.add_argument("project", help="Path to the Android project")
    parser.add_argument("name", help="Class name, resource name or canonical ref")
    args = parser.parse_args()
    diagnose(args.project, args.name)
