"""
Phase 6: Deletion Generator

Builds the deletion plan for every unused entry, and a bash script that
applies it.

- File resources and assets: every variant is deleted (layout/, layout-land/...).
- Value resources: their lines are removed from every values file, translations
  included.
- Kotlin and Java files: deleted when everything they declare is unused.
- Anything else is left to a manual review and never touched by the script:
  a class sharing its file with used code, an element sharing its line with
  another one, a resource that may be loaded by a computed name, or whose name
  suggests that it overrides a library resource.

Safety features of the script:
- dry-run by default
- paths are quoted, so that a file name can never be run as a command
- a values file is skipped if it changed since the analysis, because line
  numbers would no longer match. This also makes a second run harmless.
"""

import os
import re
import shlex
import time
from dataclasses import dataclass, field
from typing import Optional

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceEntry,
    UsageStatus,
)


UNUSED_STATUSES = (UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE)
CLASS_CATEGORIES = (ResourceCategory.KOTLIN_CLASS, ResourceCategory.JAVA_CLASS)

# A project may define a resource only to override the one of a library. The
# analyzer does not see libraries, so these well-known names are held back.
LIBRARY_RESOURCE = re.compile(
    r"(?:abc|mtrl|m3|exo|com_facebook|facebook|common_google|google|gcm|firebase|"
    r"default_web_client)_")
# Too common in the names of an app's own strings
LIBRARY_RESOURCE_NOT_STRING = re.compile(
    r"(?:design|material|preference|notification_action|compat)_|config_material")


@dataclass
class DeletionAction:
    """A single deletion action."""
    canonical_ref: str
    name: str
    category: str
    status: str  # unused or unused_cascade
    action_type: str  # delete_file, remove_xml_element, manual_review
    target_file: str  # path relative to the project root
    description: str  # human-readable description
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class DeletionPlan:
    """Complete deletion plan for the project."""
    actions: list[DeletionAction] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def of_type(self, action_type: str) -> list[DeletionAction]:
        return [a for a in self.actions if a.action_type == action_type]


def _risks(entry: ResourceEntry, index: ProjectIndex) -> list[str]:
    """Reasons why an entry reported unused might still be used."""
    risks = []
    if not entry.canonical_ref.startswith("R."):
        return risks
    lookups = [d for d in index.dynamic_lookups
               if re.fullmatch(d["type"], entry.resource_type)
               and not index.source_files[d["file"]].is_test]
    if lookups:
        first = lookups[0]
        risks.append(f"'{entry.resource_type}' resources are loaded by computed name in "
                     f"{first['file']}:{first['line']}")
    if LIBRARY_RESOURCE.match(entry.name) or (
            entry.category != ResourceCategory.STRING
            and LIBRARY_RESOURCE_NOT_STRING.match(entry.name)):
        risks.append(f"'{entry.name}' may override a resource of a library")
    return risks


def _unused_files(index: ProjectIndex) -> set[str]:
    """Source files whose declarations are all unused."""
    alive, dead = set(), set()
    for category in CLASS_CATEGORIES:
        for entry in index.get_by_category(category):
            target = dead if entry.status in UNUSED_STATUSES else alive
            target.update(d.file_path for d in entry.definitions)
    return dead - alive


def generate_deletion_plan(index: ProjectIndex, verbose: bool = True) -> DeletionPlan:
    """
    Main Phase 6 entry point.
    Generates a complete deletion plan for all unused entries.
    """
    start = time.time()
    plan = DeletionPlan()
    deletable_sources = _unused_files(index)
    planned_files = set()

    for ref, entry in index.resources.items():
        if entry.status not in UNUSED_STATUSES:
            continue
        risks = _risks(entry, index)
        is_class = entry.category in CLASS_CATEGORIES
        descriptions = []

        for definition in entry.definitions:
            path = definition.file_path
            lines = (definition.line_start, definition.line_end)
            warnings = list(risks)

            if is_class and path not in deletable_sources:
                warnings.append("the file also contains used code")
                lines = ((entry.location.line_start, entry.location.line_end)
                         if entry.location.file_path == path else (None, None))
                what = "top-level declarations" if entry.class_kind == "file" else f"'{entry.name}'"
                description = f"Remove {what} from {path}"
            elif definition.kind == "file":
                description = f"Delete {path}"
                lines = (None, None)
            else:
                description = f"Remove {ref} (lines {lines[0]}-{lines[1]}) from {path}"
                if not definition.exclusive:
                    warnings.append("the element shares its line with something else")

            if warnings:
                action_type = "manual_review"
            elif definition.kind == "file":
                action_type = "delete_file"
            else:
                action_type = "remove_xml_element"
            descriptions.append(description)

            if action_type == "delete_file":
                if path in planned_files:
                    continue  # several classes in one file
                planned_files.add(path)
            plan.actions.append(DeletionAction(
                canonical_ref=ref,
                name=entry.name,
                category=entry.category.value,
                status=entry.status.value,
                action_type=action_type,
                target_file=path,
                description=description,
                line_start=lines[0],
                line_end=lines[1],
                warnings=warnings,
            ))
        entry.deletion_instructions = "\n".join(descriptions)

    order = {"remove_xml_element": 0, "delete_file": 1, "manual_review": 2}
    plan.actions.sort(key=lambda a: (order[a.action_type], a.target_file, a.line_start or 0))
    plan.stats = {
        "total_actions": len(plan.actions),
        "delete_files": len(plan.of_type("delete_file")),
        "remove_xml_elements": len(plan.of_type("remove_xml_element")),
        "manual_review": len(plan.of_type("manual_review")),
    }

    if verbose:
        print(f"\n{'='*60}")
        print(f"Deletion plan generated in {time.time() - start:.2f}s")
        print(f"  Files to delete:       {plan.stats['delete_files']}")
        print(f"  XML entries to remove: {plan.stats['remove_xml_elements']}")
        print(f"  Left to manual review: {plan.stats['manual_review']}")

    return plan


# ─── Shell script ────────────────────────────────────────────────────────────

def _crc_table() -> list[int]:
    table = []
    for i in range(256):
        crc = i << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7 if crc & 0x80000000 else crc << 1) & 0xFFFFFFFF
        table.append(crc)
    return table


_CRC_TABLE = _crc_table()


def posix_cksum(data: bytes) -> str:
    """Same output as `cksum < file`, available on Linux, macOS and Git Bash."""
    crc = 0
    length = len(data)
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC_TABLE[(crc >> 24) ^ byte]
    while length:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC_TABLE[(crc >> 24) ^ (length & 0xFF)]
        length >>= 8
    return f"{crc ^ 0xFFFFFFFF} {len(data)}"


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """An attribute and the styleable around it overlap: merge them."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _comment(text: str) -> str:
    """Text safe to put after '#': a file name may contain a line break."""
    return re.sub(r"[\x00-\x1f\x7f]", "?", text)


_DRY_RUN_FUNCTIONS = '''\
# DRY RUN: nothing is modified, the script only prints what it would do.

remove_lines() {
  printf '[DRY RUN] Would remove lines %s from %s\\n' "$3" "$1"
}

delete_file() {
  printf '[DRY RUN] Would delete %s\\n' "$1"
}
'''

_EXECUTE_FUNCTIONS = '''\
# On Windows, sed drops the CR of line endings unless told otherwise
SED=(sed)
if sed -b p < /dev/null > /dev/null 2>&1; then SED=(sed -b); fi

# remove_lines <file> <expected checksum> <sed program>
remove_lines() {
  if [ ! -f "$1" ] || [ "$(cksum < "$1")" != "$2" ]; then
    printf 'SKIPPED, changed since the analysis: %s\\n' "$1" >&2
    return 0
  fi
  local tmp
  tmp="$(mktemp)"
  "${SED[@]}" "$3" < "$1" > "$tmp"
  cat "$tmp" > "$1"
  rm -f "$tmp"
  printf 'Edited %s\\n' "$1"
}

delete_file() {
  [ -f "$1" ] || return 0
  rm -f "$1"
  printf 'Deleted %s\\n' "$1"
}
'''


def generate_shell_script(
    plan: DeletionPlan,
    index: ProjectIndex,
    output_path: Optional[str] = None,
    dry_run: bool = True,
) -> str:
    """
    Generate the bash script applying the plan, and write it to output_path
    if given. Returns its content.
    """
    root = os.path.abspath(index.project_root).replace(os.sep, "/")
    lines = [
        "#!/bin/bash",
        "#",
        "# Android Resource Cleanup Script" + (" (DRY RUN)" if dry_run else ""),
        f"# Generated for: {_comment(root)}",
        "#",
        "# Review this script before running it, on a project committed to version",
        "# control, then build the project and run its tests.",
        "",
        "set -euo pipefail",
        "",
        f"PROJECT_ROOT={shlex.quote(root)}",
        'cd "$PROJECT_ROOT"',
        "",
        _DRY_RUN_FUNCTIONS if dry_run else _EXECUTE_FUNCTIONS,
    ]

    # A leading "./" keeps a path starting with "-" from being read as an option
    def quoted(path: str) -> str:
        return shlex.quote("./" + path)

    xml_by_file: dict[str, list[DeletionAction]] = {}
    for action in plan.of_type("remove_xml_element"):
        xml_by_file.setdefault(action.target_file, []).append(action)
    if xml_by_file:
        lines += ["# ─── Remove unused XML elements ────────────────────", ""]
    for path, actions in sorted(xml_by_file.items()):
        with open(os.path.join(index.project_root, path), "rb") as f:
            checksum = posix_cksum(f.read())
        lines += [f"# {_comment(a.canonical_ref)}" for a in actions]
        ranges = _merge_ranges([(a.line_start, a.line_end) for a in actions])
        program = ";".join(f"{start},{end}d" for start, end in ranges)
        lines += [f"remove_lines {quoted(path)} '{checksum}' '{program}'", ""]

    files = plan.of_type("delete_file")
    if files:
        lines += ["# ─── Delete unused files ───────────────────────────", ""]
        lines += [f"delete_file {quoted(a.target_file)}" for a in files]
        lines.append("")

    manual = plan.of_type("manual_review")
    if manual:
        lines += ["# ─── Left to manual review (not done by this script) ───", ""]
        lines += [_comment(f"# {a.description}: {'; '.join(a.warnings)}") for a in manual]
        lines.append("")

    lines.append("echo 'Dry run complete, nothing was modified.'" if dry_run
                 else "echo 'Cleanup complete.'")
    content = "\n".join(lines) + "\n"

    if output_path:
        with open(output_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.chmod(output_path, 0o755)
    return content


def generate_deletion_report(plan: DeletionPlan, index: ProjectIndex) -> dict:
    """Structured version of the deletion plan for the API and the interface."""
    def items(action_type: str) -> list[dict]:
        return [{
            "ref": a.canonical_ref,
            "name": a.name,
            "category": a.category,
            "status": a.status,
            "file": a.target_file,
            "description": a.description,
            "line_start": a.line_start,
            "line_end": a.line_end,
            "warnings": a.warnings,
        } for a in plan.of_type(action_type)]

    return {
        "stats": plan.stats,
        "warnings": list(dict.fromkeys(w for a in plan.actions for w in a.warnings)),
        "delete_files": items("delete_file"),
        "remove_xml_elements": items("remove_xml_element"),
        "manual_review": items("manual_review"),
    }
