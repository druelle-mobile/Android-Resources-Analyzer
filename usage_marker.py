"""
Phase 4: Usage Marker

Classifies every entry:
- USED: reachable from an entry point by following depends_on edges
- UNUSED: not reachable, and nothing refers to it
- UNUSED_CASCADE: not reachable, but referred to by other unused entries

Entry points are:
- what the manifest names
- what an annotation, a test source set, a Gradle script or a tools:keep rule
  keeps alive (metadata "entry_point")
- Gradle resValue and buildConfigField
- anything used by the code of another class, even if that class is itself
  unused. This errs on the side of keeping too much: a wrong "used" costs a
  few kilobytes, a wrong "unused" breaks the app.
"""

import time
from collections import deque

from models.resource import ProjectIndex, ResourceCategory, UsageStatus

# Limits for the explanation chains shown in the interface
MAX_CHAINS = 5
MAX_CHAIN_LENGTH = 12


def _same_family(a: str, b: str) -> bool:
    """True for a class and a class nested in it: they do not keep each other alive."""
    return a.startswith(b + ".") or b.startswith(a + ".")


def _find_entry_points(index: ProjectIndex) -> set[str]:
    entry_points = set()
    for ref, entry in index.resources.items():
        if (entry.metadata.get("entry_point")
                or entry.category == ResourceCategory.GRADLE_RES
                or "manifest" in entry.used_by
                or any(user.startswith("class:") and not _same_family(user, ref)
                       for user in entry.used_by)):
            entry_points.add(ref)
    return entry_points


def _reachable(index: ProjectIndex, entry_points: set[str]) -> set[str]:
    """Everything reachable from the entry points."""
    variants: dict[str, list[str]] = {}
    for ref, entry in index.resources.items():
        sealed_parent = entry.metadata.get("sealed_parent")
        if sealed_parent:
            variants.setdefault(sealed_parent, []).append(ref)

    visited = set()
    queue = deque(entry_points)
    while queue:
        ref = queue.popleft()
        if ref in visited or ref not in index.resources:
            continue
        visited.add(ref)
        queue.extend(index.resources[ref].depends_on)
        queue.extend(variants.get(ref, ()))
    return visited


def _build_cascade_chains(index: ProjectIndex) -> dict[str, list[list[str]]]:
    """
    For each UNUSED_CASCADE entry, a few chains [root, ..., entry] explaining
    why it is unused. Shortest chains first.
    """
    chains = {}
    for ref, entry in index.resources.items():
        if entry.status != UsageStatus.UNUSED_CASCADE:
            continue
        found, seen = [], {ref}
        queue = deque([[ref]])
        while queue and len(found) < MAX_CHAINS:
            path = queue.popleft()
            users = [u for u in index.resources[path[0]].used_by if u not in seen]
            if not users or len(path) >= MAX_CHAIN_LENGTH:
                found.append(path)
                continue
            seen.update(users)
            queue.extend([user] + path for user in users)
        chains[ref] = found
    return chains


def _compute_statistics(index: ProjectIndex) -> dict:
    """Compute usage statistics for reporting."""
    stats = {"total": 0, "used": 0, "unused": 0, "unused_cascade": 0, "by_category": {}}
    for entry in index.resources.values():
        category = stats["by_category"].setdefault(
            entry.category.value, {"total": 0, "used": 0, "unused": 0, "unused_cascade": 0})
        for counters in (stats, category):
            counters["total"] += 1
            counters[entry.status.value] += 1
    return stats


def mark_usage(index: ProjectIndex, verbose: bool = True) -> dict:
    """
    Main Phase 4 entry point.
    Runs the marking algorithm and returns statistics + cascade chains.
    """
    total_start = time.time()
    entry_points = _find_entry_points(index)
    used = _reachable(index, entry_points)

    for ref, entry in index.resources.items():
        if ref in used:
            entry.status = UsageStatus.USED
        elif any(user != ref for user in entry.used_by):
            entry.status = UsageStatus.UNUSED_CASCADE
        else:
            entry.status = UsageStatus.UNUSED

    cascade_chains = _build_cascade_chains(index)
    for ref, chains in cascade_chains.items():
        index.resources[ref].metadata["cascade_chains"] = chains

    stats = _compute_statistics(index)

    if verbose:
        print(f"  Entry points: {len(entry_points)}")
        print(f"\n{'='*60}")
        print(f"Usage marking complete in {time.time() - total_start:.2f}s")
        print(f"  Total entries: {stats['total']}")
        print(f"  ✅ Used:            {stats['used']}")
        print(f"  ❌ Unused:          {stats['unused']}")
        print(f"  ⛓️  Unused cascade:  {stats['unused_cascade']}")
        print("\n  By category:")
        for name, c in sorted(stats["by_category"].items()):
            print(f"    {name:25s} {c['total']:>5d} total, {c['unused']:>4d} unused, "
                  f"{c['unused_cascade']:>4d} cascade")

    return {
        "stats": stats,
        "cascade_chains": cascade_chains,
        "entry_points": sorted(entry_points),
    }
