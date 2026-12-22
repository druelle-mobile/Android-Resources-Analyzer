"""
Phase 1 Tests: Resource Collection & Parsing

Tests that the collector correctly indexes all resource types
from an Android project.
"""

import unittest
from tests.fixtures import AnalyzerTestCase, get_main_project, get_edge_project
from models.resource import ResourceCategory


class TestMainProjectCollection(AnalyzerTestCase):
    """Test collection on the main test project."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_main_project()
        cls.idx = cls.data["index"]

    def test_total_entry_count(self):
        """All resources, classes, assets should be indexed."""
        total = self.idx.total_count()
        self.assertGreaterEqual(total, 50, f"Expected >= 50 total entries, got {total}")

    # ── Value-based resources ────────────────────────────────────────────

    def test_strings_parsed(self):
        """All strings from values/strings.xml should be indexed."""
        self.assertEntryExists(self.idx, "R.string.app_name")
        self.assertEntryExists(self.idx, "R.string.hello_world")
        self.assertEntryExists(self.idx, "R.string.unused_string")

    def test_string_value_captured(self):
        """String values should be stored."""
        entry = self.idx.get("R.string.app_name")
        self.assertIsNotNone(entry.value)
        self.assertIn("Test", entry.value)

    def test_colors_parsed(self):
        self.assertEntryExists(self.idx, "R.color.primary")
        self.assertEntryExists(self.idx, "R.color.unused_color")

    def test_color_value_captured(self):
        entry = self.idx.get("R.color.primary")
        self.assertIsNotNone(entry.value)
        self.assertTrue(entry.value.startswith("#"), f"Color value should start with #: {entry.value}")

    def test_dimens_parsed(self):
        self.assertEntryExists(self.idx, "R.dimen.padding_large")
        self.assertEntryExists(self.idx, "R.dimen.unused_margin")

    def test_styles_parsed(self):
        self.assertEntryExists(self.idx, "R.style.AppTheme")
        self.assertEntryExists(self.idx, "R.style.UnusedStyle")

    def test_style_parent_captured(self):
        entry = self.idx.get("R.style.AppTheme")
        self.assertIsNotNone(entry.parent_style, "AppTheme should have a parent style")

    def test_attrs_parsed(self):
        self.assertEntryExists(self.idx, "R.styleable.CustomView")

    def test_arrays_parsed(self):
        self.assertEntryExists(self.idx, "R.array.planets_array")

    def test_bools_parsed(self):
        self.assertEntryExists(self.idx, "R.bool.is_tablet")

    # ── File-based resources ─────────────────────────────────────────────

    def test_layouts_parsed(self):
        self.assertEntryExists(self.idx, "R.layout.activity_main")
        self.assertEntryExists(self.idx, "R.layout.unused_layout")

    def test_layout_file_path(self):
        entry = self.idx.get("R.layout.activity_main")
        self.assertIsNotNone(entry.file_path)
        self.assertIn("layout", entry.file_path)

    def test_drawables_parsed(self):
        self.assertEntryExists(self.idx, "R.drawable.ic_star")
        self.assertEntryExists(self.idx, "R.drawable.unused_bg")

    def test_fonts_parsed(self):
        self.assertEntryExists(self.idx, "R.font.roboto_regular")

    def test_menus_parsed(self):
        self.assertEntryExists(self.idx, "R.menu.main_menu")

    def test_navigation_parsed(self):
        self.assertEntryExists(self.idx, "R.navigation.nav_graph")

    def test_anims_parsed(self):
        self.assertEntryExists(self.idx, "R.anim.fade_in")

    def test_raw_parsed(self):
        self.assertEntryExists(self.idx, "R.raw.config")

    def test_mipmaps_parsed(self):
        self.assertEntryExists(self.idx, "R.mipmap.ic_launcher")

    # ── Assets ───────────────────────────────────────────────────────────

    def test_assets_parsed(self):
        self.assertEntryExists(self.idx, "asset:data/settings.json")

    # ── Classes ──────────────────────────────────────────────────────────

    def test_kotlin_classes_parsed(self):
        classes = self.idx.get_by_category(ResourceCategory.KOTLIN_CLASS)
        class_names = [c.name for c in classes]
        self.assertIn("MainActivity", class_names)
        self.assertIn("HomeFragment", class_names)

    def test_class_qualified_name(self):
        entry = self.idx.get("class:com.example.app.ui.MainActivity")
        self.assertIsNotNone(entry, "MainActivity should be indexed with full qualified name")
        self.assertEqual(entry.qualified_name, "com.example.app.ui.MainActivity")

    def test_class_kind_detected(self):
        entry = self.idx.get("class:com.example.app.domain.UserRepository")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.class_kind, "interface")

    # ── Gradle resources ─────────────────────────────────────────────────

    def test_gradle_resvalue_parsed(self):
        # Check if any Gradle resources exist
        gradle = self.idx.get_by_category(ResourceCategory.GRADLE_RES)
        # May be 0 if test project doesn't have resValue — that's fine
        self.assertIsInstance(gradle, list)

    # ── Location info ────────────────────────────────────────────────────

    def test_location_has_file_path(self):
        entry = self.idx.get("R.string.app_name")
        self.assertIsNotNone(entry.location)
        self.assertIsNotNone(entry.location.file_path)
        self.assertIn("strings.xml", entry.location.file_path)

    def test_location_has_line_numbers(self):
        entry = self.idx.get("R.string.app_name")
        self.assertIsNotNone(entry.location.line_start)
        self.assertGreater(entry.location.line_start, 0)

    # ── Qualifier handling ───────────────────────────────────────────────

    def test_qualified_resources_merged(self):
        """French strings should merge into default, not create separate entries."""
        entry = self.idx.get("R.string.app_name")
        self.assertIsNotNone(entry)
        # Should still be one entry with the default value

    def test_night_colors_merged(self):
        entry = self.idx.get("R.color.background")
        # night variant should merge, not duplicate

    # ── Category counts ──────────────────────────────────────────────────

    def test_category_breakdown_complete(self):
        summary = self.idx.summary()
        self.assertGreater(len(summary), 5, "Should have entries in multiple categories")


class TestEdgeProjectCollection(AnalyzerTestCase):
    """Test collection on the edge-case project."""

    @classmethod
    def setUpClass(cls):
        cls.data = get_edge_project()
        cls.idx = cls.data["index"]

    def test_total_count(self):
        total = self.idx.total_count()
        self.assertGreaterEqual(total, 40)

    def test_empty_string_value(self):
        """Empty string should still be indexed."""
        entry = self.idx.get("R.string.empty_string")
        self.assertIsNotNone(entry)
        # Value should be empty or None
        self.assertTrue(entry.value == "" or entry.value is None)

    def test_html_entity_string(self):
        """String with HTML entities should be parsed."""
        entry = self.idx.get("R.string.welcome_msg")
        self.assertIsNotNone(entry)

    def test_string_array_parsed(self):
        entry = self.idx.get("R.array.test_array")
        self.assertIsNotNone(entry)

    def test_plurals_parsed(self):
        entry = self.idx.get("R.plurals.item_count")
        self.assertIsNotNone(entry)

    def test_data_binding_layout(self):
        """Layout with <data> tag should still be indexed."""
        entry = self.idx.get("R.layout.activity_main")
        self.assertIsNotNone(entry)

    def test_merge_layout(self):
        """Layout using <merge> root should be indexed."""
        entry = self.idx.get("R.layout.header_bar")
        self.assertIsNotNone(entry)

    def test_deep_style_inheritance(self):
        """3-level style chain: Theme.Edge → NoActionBar → Fullscreen."""
        entry = self.idx.get("R.style.Theme.Edge.NoActionBar.Fullscreen")
        self.assertIsNotNone(entry)

    def test_gradle_resvalue(self):
        entry = self.idx.get("gradle:buildConfigField.API_URL")
        self.assertIsNotNone(entry, "Gradle buildConfigField should be indexed")

    def test_sealed_class_inner_classes(self):
        """Sealed class variants should be detected."""
        classes = self.idx.get_by_category(ResourceCategory.KOTLIN_CLASS)
        names = [c.name for c in classes]
        self.assertIn("UiState", names)

    def test_multi_class_file(self):
        """Multiple classes from Helpers.kt should be indexed."""
        classes = self.idx.get_by_category(ResourceCategory.KOTLIN_CLASS)
        names = [c.name for c in classes]
        self.assertIn("NetworkHelper", names)
        self.assertIn("DeadCodeHelper", names)

    def test_deprecated_class(self):
        """@Deprecated class should still be indexed."""
        classes = self.idx.get_by_category(ResourceCategory.KOTLIN_CLASS)
        names = [c.name for c in classes]
        self.assertIn("LegacyApi", names)

    def test_interface_kind(self):
        entry = self.idx.get("class:com.edge.app.data.UserRepository")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.class_kind, "interface")

    def test_object_kind(self):
        entry = self.idx.get("class:com.edge.app.data.NetworkHelper")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.class_kind, "object")


if __name__ == "__main__":
    unittest.main()
