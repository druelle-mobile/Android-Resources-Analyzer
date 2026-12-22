"""
Phase 5 Tests: Flask REST API

Tests all API endpoints for correct responses, filtering, search,
and error handling.
"""

import unittest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import app, run_analysis
from tests.fixtures import project_path


def _setup_app():
    """Initialize the Flask app with test project data."""
    run_analysis(project_path("test_project"), verbose=False)


class TestApiEndpoints(unittest.TestCase):
    """Test all REST API endpoints."""

    @classmethod
    def setUpClass(cls):
        _setup_app()
        cls.client = app.test_client()

    # ── GET / ────────────────────────────────────────────────────────────

    def test_index_returns_html(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"<!DOCTYPE html>", r.data)

    def test_index_contains_app_title(self):
        r = self.client.get("/")
        self.assertIn(b"Android Resource Analyzer", r.data)

    # ── GET /api/summary ─────────────────────────────────────────────────

    def test_summary_returns_json(self):
        r = self.client.get("/api/summary")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIsNotNone(data)

    def test_summary_has_required_fields(self):
        data = self.client.get("/api/summary").get_json()
        self.assertIn("stats", data)
        self.assertIn("tabs", data)
        stats = data["stats"]
        self.assertIn("total", stats)
        self.assertIn("used", stats)
        self.assertIn("unused", stats)

    def test_summary_tabs_non_empty(self):
        data = self.client.get("/api/summary").get_json()
        self.assertGreater(len(data["tabs"]), 5)

    def test_summary_counts_consistent(self):
        data = self.client.get("/api/summary").get_json()
        stats = data["stats"]
        self.assertEqual(stats["total"], stats["used"] + stats["unused"] + stats["unused_cascade"])

    # ── GET /api/entries ─────────────────────────────────────────────────

    def test_entries_returns_dict_with_entries(self):
        r = self.client.get("/api/entries?category=strings")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("entries", data)
        self.assertIsInstance(data["entries"], list)

    def test_entries_filter_by_category(self):
        data = self.client.get("/api/entries?category=strings").get_json()
        for entry in data["entries"]:
            self.assertEqual(entry["category"], "strings")

    def test_entries_filter_by_status(self):
        data = self.client.get("/api/entries?status=unused").get_json()
        for entry in data["entries"]:
            self.assertIn(entry["status"], ["unused", "unused_cascade"])

    def test_entries_search(self):
        data = self.client.get("/api/entries?search=unused&category=strings").get_json()
        for entry in data["entries"]:
            self.assertIn("unused", entry["name"].lower())

    def test_entries_sort_by_name(self):
        data = self.client.get("/api/entries?category=strings&sort=name&order=asc").get_json()
        entries = data["entries"]
        if len(entries) >= 2:
            names = [e["name"] for e in entries]
            self.assertEqual(names, sorted(names))

    def test_entries_empty_category(self):
        """Non-existent category should return empty entries list."""
        data = self.client.get("/api/entries?category=nonexistent").get_json()
        self.assertEqual(data["entries"], [])

    def test_entries_has_required_fields(self):
        data = self.client.get("/api/entries?category=layouts").get_json()
        if data["entries"]:
            entry = data["entries"][0]
            for field in ["canonical_ref", "name", "category", "status"]:
                self.assertIn(field, entry, f"Entry missing field: {field}")

    # ── GET /api/entry/<ref> ─────────────────────────────────────────────

    def test_entry_detail(self):
        r = self.client.get("/api/entry/R.string.app_name")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["canonical_ref"], "R.string.app_name")

    def test_entry_detail_has_deps(self):
        r = self.client.get("/api/entry/R.layout.activity_main")
        data = r.get_json()
        self.assertIn("depends_on", data)
        self.assertIn("used_by", data)

    def test_entry_detail_resolved_deps(self):
        """Dependency details should include name and status."""
        r = self.client.get("/api/entry/R.layout.activity_main")
        data = r.get_json()
        if data.get("depends_on_details"):
            dep = data["depends_on_details"][0]
            self.assertIn("name", dep)
            self.assertIn("status", dep)

    def test_entry_not_found(self):
        r = self.client.get("/api/entry/R.string.nonexistent")
        self.assertEqual(r.status_code, 404)

    # ── GET /api/dependency-tree ─────────────────────────────────────────

    def test_dependency_tree(self):
        r = self.client.get("/api/dependency-tree/R.layout.activity_main")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("ref", data)
        self.assertIn("children", data)

    def test_dependency_tree_depth_limit(self):
        r = self.client.get("/api/dependency-tree/R.layout.activity_main?depth=1")
        data = r.get_json()
        # Children should exist but their children should be empty (depth=1)
        for child in data.get("children", []):
            self.assertEqual(len(child.get("children", [])), 0)

    # ── GET /api/usage-tree ──────────────────────────────────────────────

    def test_usage_tree(self):
        r = self.client.get("/api/usage-tree/R.string.app_name")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("ref", data)

    # ── GET /api/unused ──────────────────────────────────────────────────

    def test_unused_endpoint(self):
        r = self.client.get("/api/unused")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("by_category", data)
        self.assertIn("total_unused", data)
        self.assertGreater(data["total_unused"], 0)

    # ── GET /api/cascade-chains ──────────────────────────────────────────

    def test_cascade_chains(self):
        r = self.client.get("/api/cascade-chains")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("chains", data)
        self.assertIsInstance(data["chains"], list)

    # ── GET /api/deletion-plan ───────────────────────────────────────────

    def test_deletion_plan(self):
        r = self.client.get("/api/deletion-plan")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("stats", data)
        self.assertIn("delete_files", data)
        self.assertIn("remove_xml_elements", data)

    def test_deletion_plan_stats(self):
        data = self.client.get("/api/deletion-plan").get_json()
        stats = data["stats"]
        self.assertIn("total_actions", stats)
        self.assertGreater(stats["total_actions"], 0)

    # ── GET /api/deletion-script ─────────────────────────────────────────

    def test_deletion_script_dry_run(self):
        r = self.client.get("/api/deletion-script?mode=dry_run")
        self.assertEqual(r.status_code, 200)
        content = r.data.decode()
        self.assertIn("#!/bin/bash", content)
        self.assertIn("DRY RUN", content)

    def test_deletion_script_execute(self):
        r = self.client.get("/api/deletion-script?mode=execute")
        self.assertEqual(r.status_code, 200)
        content = r.data.decode()
        self.assertIn("#!/bin/bash", content)
        self.assertNotIn("DRY RUN", content[:200])
        self.assertIn("rm -f", content)
        self.assertIn("sed ", content)

    def test_deletion_script_content_disposition(self):
        r = self.client.get("/api/deletion-script?mode=dry_run")
        self.assertIn("attachment", r.headers.get("Content-Disposition", ""))

    # ── Robustness ───────────────────────────────────────────────────────

    def test_invalid_depth_is_ignored(self):
        for depth in ("abc", "-1", "9999"):
            r = self.client.get(f"/api/dependency-tree/R.layout.activity_main?depth={depth}")
            self.assertEqual(r.status_code, 200)

    def test_page_makes_no_external_request(self):
        """The interface must work offline and not tell anyone it is open."""
        self.assertNotIn(b"https://", self.client.get("/").data)


if __name__ == "__main__":
    unittest.main()
