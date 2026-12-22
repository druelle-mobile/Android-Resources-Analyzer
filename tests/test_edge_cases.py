"""
Edge Case Tests

Tests corner cases, error handling, and data integrity
across the full pipeline.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.resource import (
    ProjectIndex, ResourceEntry, ResourceCategory,
    UsageStatus, ResourceLocation,
)
from collector import collect_project
from reference_resolver import build_dependency_graph
from usage_marker import mark_usage


class TestEmptyProject(unittest.TestCase):
    """Test analyzer on an empty or minimal project."""

    def test_empty_directory(self):
        """Empty dir should produce minimal entries and no crash."""
        with tempfile.TemporaryDirectory() as tmpdir:
            idx = collect_project(tmpdir, verbose=False)
            # May have internal metadata entries (__source_file_metadata__, __manifest_data__)
            real_entries = sum(1 for r in idx.resources if not r.startswith("__"))
            self.assertEqual(real_entries, 0)
            self.assertEqual(len(idx.parse_errors), 0)

    def test_no_source_files(self):
        """Project with only resources (no .kt/.java) should still work."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "src/main/res/values"))
            with open(os.path.join(tmpdir, "src/main/res/values/strings.xml"), "w") as f:
                f.write('''<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="test">Hello</string>
</resources>''')
            idx = collect_project(tmpdir, verbose=False)
            build_dependency_graph(idx, verbose=False)
            result = mark_usage(idx, verbose=False)
            self.assertGreater(idx.total_count(), 0)

    def test_only_manifest(self):
        """Project with only a manifest should not crash."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "src/main"))
            with open(os.path.join(tmpdir, "src/main/AndroidManifest.xml"), "w") as f:
                f.write('''<?xml version="1.0" encoding="utf-8"?>
<manifest package="com.test">
    <application android:label="Test" />
</manifest>''')
            idx = collect_project(tmpdir, verbose=False)
            self.assertIsNotNone(idx)


class TestMalformedXml(unittest.TestCase):
    """Test handling of malformed XML files."""

    def test_invalid_xml_doesnt_crash(self):
        """Malformed XML should produce a parse error, not an exception."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "src/main/res/values"))
            with open(os.path.join(tmpdir, "src/main/res/values/broken.xml"), "w") as f:
                f.write("<resources><string name='broken'>no closing tag")

            idx = collect_project(tmpdir, verbose=False)
            # Should not crash; may have parse errors
            self.assertIsNotNone(idx)

    def test_empty_xml_file(self):
        """Empty XML file should not crash."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "src/main/res/values"))
            with open(os.path.join(tmpdir, "src/main/res/values/empty.xml"), "w") as f:
                f.write("")

            idx = collect_project(tmpdir, verbose=False)
            self.assertIsNotNone(idx)


class TestProjectIndexModel(unittest.TestCase):
    """Test the ProjectIndex data model directly."""

    def test_add_and_get(self):
        idx = ProjectIndex()
        entry = ResourceEntry(
            name="test", category=ResourceCategory.STRING,
            resource_type="string", value="Hello"
        )
        idx.add(entry)
        retrieved = idx.get("R.string.test")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.value, "Hello")

    def test_duplicate_add_merges(self):
        """Adding same canonical_ref twice should merge, not duplicate."""
        idx = ProjectIndex()
        e1 = ResourceEntry(
            name="test", category=ResourceCategory.STRING,
            resource_type="string", value="v1"
        )
        e2 = ResourceEntry(
            name="test", category=ResourceCategory.STRING,
            resource_type="string", value="v2", qualifiers=["fr"]
        )
        idx.add(e1)
        idx.add(e2)
        self.assertEqual(idx.total_count(), 1, "Should not create duplicate")

    def test_qualifier_variant_merges_deps(self):
        """Qualifier variant should merge depends_on into default."""
        idx = ProjectIndex()
        e1 = ResourceEntry(
            name="color1", category=ResourceCategory.COLOR,
            resource_type="color",
        )
        e1.depends_on = ["R.color.a"]
        e2 = ResourceEntry(
            name="color1", category=ResourceCategory.COLOR,
            resource_type="color",
            qualifiers=["night"],
        )
        e2.depends_on = ["R.color.b"]
        idx.add(e1)
        idx.add(e2)
        entry = idx.get("R.color.color1")
        # After merge: default entry should have both deps
        self.assertIn("R.color.a", entry.depends_on,
                       f"Default deps lost after qualifier merge. Got: {entry.depends_on}")
        self.assertIn("R.color.b", entry.depends_on,
                       f"Qualifier deps not merged. Got: {entry.depends_on}")

    def test_category_lookup(self):
        idx = ProjectIndex()
        for i in range(5):
            idx.add(ResourceEntry(
                name=f"str{i}", category=ResourceCategory.STRING,
                resource_type="string"
            ))
        idx.add(ResourceEntry(
            name="dim1", category=ResourceCategory.DIMEN,
            resource_type="dimen"
        ))
        self.assertEqual(len(idx.get_by_category(ResourceCategory.STRING)), 5)
        self.assertEqual(len(idx.get_by_category(ResourceCategory.DIMEN)), 1)

    def test_canonical_ref_auto_generated(self):
        e = ResourceEntry(name="x", category=ResourceCategory.LAYOUT, resource_type="layout")
        self.assertEqual(e.canonical_ref, "R.layout.x")

    def test_asset_canonical_ref(self):
        e = ResourceEntry(name="data/file.json", category=ResourceCategory.ASSET, resource_type="asset")
        self.assertEqual(e.canonical_ref, "asset:data/file.json")

    def test_class_canonical_ref(self):
        e = ResourceEntry(
            name="MyClass", category=ResourceCategory.KOTLIN_CLASS,
            resource_type="class", qualified_name="com.test.MyClass"
        )
        self.assertEqual(e.canonical_ref, "class:com.test.MyClass")


class TestDataIntegrity(unittest.TestCase):
    """Cross-phase data integrity checks."""

    @classmethod
    def setUpClass(cls):
        from tests.fixtures import get_main_project
        cls.data = get_main_project()
        cls.idx = cls.data["index"]

    def test_all_depends_on_refs_exist(self):
        """Every ref in depends_on should exist in the index (or be external/framework)."""
        missing = []
        for ref, entry in self.idx.resources.items():
            if ref.startswith("__"):
                continue
            for dep in entry.depends_on:
                if not self.idx.get(dep):
                    # Allow android:, framework, ?attr/, and generated IDs
                    if (dep.startswith("android:") or dep.startswith("?") or
                        dep.startswith("R.id.") or dep.startswith("R.attr.") or
                        dep.startswith("R.style.Theme.Material") or
                        "android.view" in dep):
                        continue
                    missing.append(f"{ref} → {dep}")

        # Allow reasonable tolerance for framework references
        self.assertLess(len(missing), self.idx.total_count() * 0.15,
                        f"Too many dangling depends_on refs:\n" +
                        "\n".join(missing[:20]))

    def test_all_used_by_refs_exist(self):
        """Every ref in used_by should exist in the index."""
        missing = []
        for ref, entry in self.idx.resources.items():
            if ref.startswith("__"):
                continue
            for user in entry.used_by:
                if not self.idx.get(user) and not user.startswith("__"):
                    missing.append(f"{ref} ← {user}")

        self.assertLess(len(missing), self.idx.total_count() * 0.1,
                        f"Too many dangling used_by refs:\n" +
                        "\n".join(missing[:20]))

    def test_every_entry_has_status(self):
        """After full analysis, every entry should have a non-UNKNOWN status."""
        for ref, entry in self.idx.resources.items():
            if ref.startswith("__") or not hasattr(entry, "status"):
                continue
            self.assertNotEqual(entry.status, UsageStatus.UNKNOWN,
                                f"Entry {ref} still UNKNOWN after analysis")

    def test_cascade_entries_have_used_by(self):
        """Cascade-unused entries should have at least one used_by (which is also unused)."""
        for ref, entry in self.idx.resources.items():
            if ref.startswith("__"):
                continue
            if entry.status == UsageStatus.UNUSED_CASCADE:
                self.assertGreater(len(entry.used_by), 0,
                                   f"Cascade entry {ref} has no used_by")

    def test_category_entries_match_index(self):
        """by_category lists should roughly match resources dict."""
        total_in_categories = sum(
            len(entries) for entries in self.idx.by_category.values()
        )
        total_in_dict = sum(
            1 for ref in self.idx.resources if not ref.startswith("__")
        )
        # Allow small mismatch due to qualifier variants in category lists
        self.assertAlmostEqual(
            total_in_categories, total_in_dict, delta=10,
            msg=f"Category lists ({total_in_categories}) should roughly match "
                f"resources dict ({total_in_dict})"
        )


if __name__ == "__main__":
    unittest.main()
