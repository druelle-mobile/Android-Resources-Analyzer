"""
Shared test fixtures for the Android Resource Analyzer test suite.
Provides pre-analyzed indexes for both the main test project and edge-case project.
"""

import os
import sys
import tempfile
import unittest

# Ensure the analyzer package is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.resource import ProjectIndex, ResourceEntry, ResourceCategory, UsageStatus
from collector import collect_project
from reference_resolver import build_dependency_graph
from class_analyzer import analyze_classes
from usage_marker import mark_usage
from deletion_generator import generate_deletion_plan, DeletionPlan


# ─── Cached analysis results (run once, share across tests) ──────────────────

_CACHE = {}

def project_path(project_name: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "projects", project_name)


def analyze(project_root: str) -> dict:
    """Run all phases on a project."""
    idx = collect_project(project_root, verbose=False)
    build_dependency_graph(idx, verbose=False)
    analyze_classes(idx, verbose=False)
    result = mark_usage(idx, verbose=False)
    plan = generate_deletion_plan(idx, verbose=False)
    return {"index": idx, "result": result, "plan": plan}


def _get_analyzed(project_name: str):
    """Run all phases on a project, caching the result."""
    if project_name in _CACHE:
        return _CACHE[project_name]

    _CACHE[project_name] = analyze(project_path(project_name))
    return _CACHE[project_name]


def get_main_project():
    return _get_analyzed("test_project")


def get_edge_project():
    return _get_analyzed("edge_test_project")


class AnalyzerTestCase(unittest.TestCase):
    """Base test case with helper assertion methods."""

    def assertEntryExists(self, index: ProjectIndex, ref: str, msg=None):
        entry = index.get(ref)
        self.assertIsNotNone(entry, msg or f"Entry '{ref}' should exist in index")
        return entry

    def assertEntryStatus(self, index: ProjectIndex, ref: str, status: UsageStatus, msg=None):
        entry = self.assertEntryExists(index, ref)
        self.assertEqual(
            entry.status, status,
            msg or f"Entry '{ref}' should be {status.value}, got {entry.status.value}"
        )

    def assertHasDependency(self, index: ProjectIndex, from_ref: str, to_ref: str):
        entry = self.assertEntryExists(index, from_ref)
        self.assertIn(
            to_ref, entry.depends_on,
            f"'{from_ref}' should depend on '{to_ref}'. "
            f"Actual deps: {entry.depends_on}"
        )

    def assertIsUsedBy(self, index: ProjectIndex, ref: str, user_ref: str):
        entry = self.assertEntryExists(index, ref)
        self.assertIn(
            user_ref, entry.used_by,
            f"'{ref}' should be used by '{user_ref}'. "
            f"Actual users: {entry.used_by}"
        )

    def assertCategoryCount(self, index: ProjectIndex, category: ResourceCategory, expected: int):
        actual = len(index.get_by_category(category))
        self.assertEqual(
            actual, expected,
            f"Category {category.value}: expected {expected} entries, got {actual}"
        )


ANDROID_NS = ('xmlns:android="http://schemas.android.com/apk/res/android" '
              'xmlns:app="http://schemas.android.com/apk/res-auto" '
              'xmlns:tools="http://schemas.android.com/tools"')


class MiniProjectTestCase(AnalyzerTestCase):
    """
    For tests describing a small project inline. Paths starting with "res/",
    "assets/" or "java/" are placed in src/main. In XML, NS stands for the
    usual namespace declarations.
    """

    GRADLE = "android { namespace = \"com.app\" }"

    def write_project(self, root: str, files: dict):
        files = {"build.gradle.kts": self.GRADLE, **files}
        for path, content in files.items():
            if path.startswith(("res/", "assets/", "java/")) or path == "AndroidManifest.xml":
                path = "src/main/" + path
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            if isinstance(content, str):
                content = content.replace(" NS", " " + ANDROID_NS).encode("utf-8")
            with open(full, "wb") as f:
                f.write(content)

    def analyze_files(self, files: dict) -> dict:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.write_project(tmp.name, files)
        self.data = analyze(tmp.name)
        self.idx = self.data["index"]
        return self.data

    def assertUsed(self, *refs):
        for ref in refs:
            self.assertEntryStatus(self.idx, ref, UsageStatus.USED)

    def assertUnused(self, *refs):
        for ref in refs:
            self.assertIn(self.assertEntryExists(self.idx, ref).status,
                          (UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE), ref)
