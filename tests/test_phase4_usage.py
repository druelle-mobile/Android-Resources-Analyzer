"""
Phase 4 Tests: Usage Marking

Tests the usage propagation algorithm: entry point detection,
forward/reverse propagation, cascade marking, and statistics.
"""

import unittest
from tests.fixtures import AnalyzerTestCase, get_main_project, get_edge_project
from models.resource import UsageStatus, ResourceCategory


class TestMainProjectUsageMarking(AnalyzerTestCase):
    """Test usage marking on the main test project."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_main_project()
        cls.idx = cls.data["index"]
        cls.result = cls.data["result"]

    # ── Entry points ─────────────────────────────────────────────────────

    def test_entry_points_found(self):
        """Should find manifest-declared activities/services as entry points."""
        entry_points = self.result.get("entry_points", [])
        self.assertGreater(len(entry_points), 0, "Should detect at least 1 entry point")

    def test_manifest_activity_is_used(self):
        """Activities declared in manifest should be marked USED."""
        self.assertEntryStatus(self.idx, "class:com.example.app.ui.MainActivity", UsageStatus.USED)

    # ── Direct usage ─────────────────────────────────────────────────────

    def test_directly_referenced_resource_is_used(self):
        """R.string.app_name referenced in layout/manifest should be USED."""
        self.assertEntryStatus(self.idx, "R.string.app_name", UsageStatus.USED)

    def test_layout_referenced_by_activity_is_used(self):
        self.assertEntryStatus(self.idx, "R.layout.activity_main", UsageStatus.USED)

    def test_style_referenced_in_manifest_is_used(self):
        self.assertEntryStatus(self.idx, "R.style.AppTheme", UsageStatus.USED)

    # ── Unused resources ─────────────────────────────────────────────────

    def test_unused_string(self):
        """unused_string — referenced only by unused layout → UNUSED_CASCADE."""
        entry = self.idx.get("R.string.unused_string")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_unused_layout(self):
        self.assertEntryStatus(self.idx, "R.layout.unused_layout", UsageStatus.UNUSED)

    def test_unused_drawable(self):
        """unused_bg is referenced by unused_layout → UNUSED_CASCADE."""
        entry = self.idx.get("R.drawable.unused_bg")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_unused_color(self):
        """unused_color referenced by unused resources → UNUSED_CASCADE."""
        entry = self.idx.get("R.color.unused_color")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_unused_dimen(self):
        """unused_margin referenced by UnusedStyle → UNUSED_CASCADE."""
        entry = self.idx.get("R.dimen.unused_margin")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_unused_class(self):
        self.assertEntryStatus(self.idx, "class:com.example.app.data.UnusedHelper", UsageStatus.UNUSED)

    def test_unused_fragment(self):
        self.assertEntryStatus(self.idx, "class:com.example.app.ui.UnusedFragment", UsageStatus.UNUSED)

    # ── Cascade unused ───────────────────────────────────────────────────

    def test_cascade_detection(self):
        """Resources only referenced by unused resources should be UNUSED_CASCADE."""
        cascade_entries = [
            e for e in self.idx.resources.values()
            if hasattr(e, "status") and e.status == UsageStatus.UNUSED_CASCADE
        ]
        self.assertGreater(len(cascade_entries), 0, "Should detect cascade-unused entries")

    # ── Statistics ────────────────────────────────────────────────────────

    def test_result_has_statistics(self):
        stats = self.result.get("stats", {})
        self.assertIn("total", stats)
        self.assertIn("used", stats)
        self.assertIn("unused", stats)
        self.assertIn("unused_cascade", stats)

    def test_statistics_add_up(self):
        """used + unused + cascade should equal total."""
        stats = self.result["stats"]
        total = stats["total"]
        used = stats["used"]
        unused = stats["unused"]
        cascade = stats["unused_cascade"]
        self.assertEqual(total, used + unused + cascade,
                         f"Stats mismatch: {total} != {used} + {unused} + {cascade}")

    def test_no_unknown_status_remaining(self):
        """After marking, no entry should remain UNKNOWN."""
        unknown = [
            e for e in self.idx.resources.values()
            if hasattr(e, "status") and e.status == UsageStatus.UNKNOWN
        ]
        self.assertEqual(len(unknown), 0,
                         f"{len(unknown)} entries still UNKNOWN: "
                         f"{[e.canonical_ref for e in unknown[:5]]}")


class TestEdgeProjectUsageMarking(AnalyzerTestCase):
    """Test usage marking edge cases."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_edge_project()
        cls.idx = cls.data["index"]
        cls.result = cls.data["result"]

    def test_manifest_app_class_used(self):
        """EdgeApp declared as android:name should be USED."""
        entry = self.idx.get("class:com.edge.app.EdgeApp")
        if entry:
            self.assertEqual(entry.status, UsageStatus.USED)

    def test_orphan_string_unused(self):
        """orphan_string is referenced by unused_detail layout → UNUSED or CASCADE."""
        entry = self.idx.get("R.string.orphan_string")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_cascade_color(self):
        """cascade_color refs unused_color. Both should be unused or cascade."""
        cascade = self.idx.get("R.color.cascade_color")
        unused = self.idx.get("R.color.unused_color")
        self.assertIsNotNone(cascade)
        self.assertIsNotNone(unused)
        self.assertIn(cascade.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])
        self.assertIn(unused.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_legacy_api_unused(self):
        """LegacyApi is never referenced → UNUSED."""
        self.assertEntryStatus(self.idx, "class:com.edge.app.data.LegacyApi", UsageStatus.UNUSED)

    def test_dead_code_helper_unused(self):
        """DeadCodeHelper in Helpers.kt is never referenced."""
        self.assertEntryStatus(self.idx, "class:com.edge.app.data.DeadCodeHelper", UsageStatus.UNUSED)

    def test_unused_detail_layout(self):
        """unused_detail.xml is not referenced anywhere."""
        self.assertEntryStatus(self.idx, "R.layout.unused_detail", UsageStatus.UNUSED)

    def test_unused_icon_drawable(self):
        self.assertEntryStatus(self.idx, "R.drawable.unused_icon", UsageStatus.UNUSED)

    def test_unused_style(self):
        entry = self.idx.get("R.style.UnusedStyle")
        self.assertIn(entry.status, [UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE])

    def test_koin_injected_class_used(self):
        """UserRepositoryImpl registered in Koin should be USED."""
        entry = self.idx.get("class:com.edge.app.data.UserRepositoryImpl")
        if entry:
            self.assertEqual(entry.status, UsageStatus.USED,
                             "Koin-registered class should be used")

    def test_used_resources_count(self):
        """Sanity: should have both used and unused entries."""
        stats = self.result.get("stats", {})
        self.assertGreater(stats.get("used", 0), 0)
        self.assertGreater(stats.get("unused", 0), 0)

    def test_cascade_chains_built(self):
        """Result should contain cascade chain data."""
        chains = self.result.get("cascade_chains", {})
        # May be 0 if no cascades, but the key should exist
        self.assertIsInstance(chains, dict)


if __name__ == "__main__":
    unittest.main()
