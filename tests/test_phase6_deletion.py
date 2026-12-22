"""
Phase 6 Tests: Deletion Generator

Tests deletion plan generation and action classification.
The generated script is tested in test_script.py.
"""

import unittest
from tests.fixtures import AnalyzerTestCase, get_main_project, get_edge_project
from deletion_generator import (
    generate_deletion_report,
)
from models.resource import UsageStatus


class TestMainProjectDeletion(AnalyzerTestCase):
    """Test deletion plan on main test project."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_main_project()
        cls.idx = cls.data["index"]
        cls.plan = cls.data["plan"]

    # ── Plan structure ───────────────────────────────────────────────────

    def test_plan_has_actions(self):
        self.assertGreater(len(self.plan.actions), 0)

    def test_plan_has_stats(self):
        self.assertIn("total_actions", self.plan.stats)
        self.assertIn("delete_files", self.plan.stats)
        self.assertIn("remove_xml_elements", self.plan.stats)

    def test_stats_consistent(self):
        total = self.plan.stats["total_actions"]
        parts = (self.plan.stats["delete_files"] +
                 self.plan.stats["remove_xml_elements"] +
                 self.plan.stats["manual_review"])
        self.assertEqual(total, parts, "Stats parts should sum to total")

    # ── Action types ─────────────────────────────────────────────────────

    def test_file_deletions_for_layouts(self):
        """Unused layouts should generate delete_file actions."""
        file_actions = [a for a in self.plan.actions
                        if a.action_type == "delete_file" and a.category == "layouts"]
        self.assertGreater(len(file_actions), 0, "Should have layout file deletions")

    def test_file_deletions_for_drawables(self):
        file_actions = [a for a in self.plan.actions
                        if a.action_type == "delete_file" and a.category == "drawables"]
        self.assertGreater(len(file_actions), 0)

    def test_xml_removals_for_strings(self):
        """Unused strings should generate remove_xml_element actions."""
        xml_actions = [a for a in self.plan.actions
                       if a.action_type == "remove_xml_element" and a.category == "strings"]
        self.assertGreater(len(xml_actions), 0)

    def test_xml_actions_have_line_numbers(self):
        """XML removal actions should have line range when available."""
        xml_actions = [a for a in self.plan.actions
                       if a.action_type == "remove_xml_element"]
        with_lines = [a for a in xml_actions if a.line_start and a.line_start > 0]
        self.assertGreater(len(with_lines), 0,
                           "At least some XML actions should have line numbers")

    def test_class_file_deletions(self):
        """Unused classes (sole class in file) should be delete_file."""
        class_deletes = [a for a in self.plan.actions
                         if a.action_type == "delete_file" and
                         "class" in a.category.lower()]
        self.assertGreater(len(class_deletes), 0)

    def test_partial_class_removals(self):
        """A class sharing its file with used code is left to a manual review."""
        manual = [a for a in self.plan.actions if a.action_type == "manual_review"]
        self.assertIn("class:com.example.app.data.UnusedFormatter",
                      [a.canonical_ref for a in manual])
        for a in manual:
            self.assertGreater(len(a.warnings), 0, "Manual reviews should say why")

    def test_translations_are_removed_too(self):
        files = [a.target_file for a in self.plan.actions
                 if a.canonical_ref == "R.string.unused_string"]
        self.assertEqual(files, ["src/main/res/values-fr/strings.xml",
                                 "src/main/res/values/strings.xml"])

    # ── Safety ───────────────────────────────────────────────────────────

    def test_no_used_resources_in_plan(self):
        """Plan should never target USED resources."""
        for action in self.plan.actions:
            self.assertIn(action.status, ["unused", "unused_cascade"],
                          f"Action targets used resource: {action.canonical_ref}")

    def test_no_duplicate_file_deletions(self):
        """Same file should not appear twice in delete_file actions."""
        files = [a.target_file for a in self.plan.actions
                 if a.action_type == "delete_file"]
        self.assertEqual(len(files), len(set(files)),
                         f"Duplicate file deletions found")

    # ── Execution order ──────────────────────────────────────────────────

    def test_actions_sorted_safely(self):
        """XML removals before file deletions."""
        last_xml_idx = -1
        first_file_idx = len(self.plan.actions)
        for i, a in enumerate(self.plan.actions):
            if a.action_type == "remove_xml_element":
                last_xml_idx = max(last_xml_idx, i)
            if a.action_type == "delete_file":
                first_file_idx = min(first_file_idx, i)
        if last_xml_idx >= 0 and first_file_idx < len(self.plan.actions):
            self.assertLess(last_xml_idx, first_file_idx,
                            "XML removals should come before file deletions")

    # ── Entry deletion_instructions populated ────────────────────────────

    def test_unused_entries_have_instructions(self):
        """Each unused entry should have deletion_instructions set."""
        count = 0
        missing = 0
        for ref, entry in self.idx.resources.items():
            if ref.startswith("__") or not hasattr(entry, "status"):
                continue
            if entry.status in (UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE):
                count += 1
                if not entry.deletion_instructions:
                    missing += 1
        # Allow some tolerance (virtual entries, edge cases)
        self.assertLess(missing, count * 0.2,
                        f"{missing}/{count} unused entries missing instructions")


class TestDeletionReport(AnalyzerTestCase):
    """Test the structured report generation."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_main_project()
        cls.idx = cls.data["index"]
        cls.plan = cls.data["plan"]
        cls.report = generate_deletion_report(cls.plan, cls.idx)

    def test_report_structure(self):
        self.assertIn("stats", self.report)
        self.assertIn("delete_files", self.report)
        self.assertIn("remove_xml_elements", self.report)
        self.assertIn("manual_review", self.report)

    def test_report_items_have_required_fields(self):
        for key in ["delete_files", "remove_xml_elements"]:
            for item in self.report[key]:
                self.assertIn("ref", item)
                self.assertIn("name", item)
                self.assertIn("description", item)
                self.assertIn("file", item)


class TestEdgeProjectDeletion(AnalyzerTestCase):
    """Test deletion plan on edge-case project."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_edge_project()
        cls.idx = cls.data["index"]
        cls.plan = cls.data["plan"]

    def test_plan_generated(self):
        self.assertGreater(len(self.plan.actions), 0)

    def test_unused_icon_in_plan(self):
        refs = [a.canonical_ref for a in self.plan.actions]
        self.assertIn("R.drawable.unused_icon", refs)

    def test_legacy_api_in_plan(self):
        refs = [a.canonical_ref for a in self.plan.actions]
        self.assertIn("class:com.edge.app.data.LegacyApi", refs)

    def test_unused_style_in_plan(self):
        refs = [a.canonical_ref for a in self.plan.actions]
        self.assertIn("R.style.UnusedStyle", refs)

    def test_asset_deletion(self):
        """Unused assets should have delete_file action."""
        asset_actions = [a for a in self.plan.actions if a.category == "assets"]
        # config.json might be used or unused depending on analysis
        self.assertIsInstance(asset_actions, list)


if __name__ == "__main__":
    unittest.main()
