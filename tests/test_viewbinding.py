"""
ViewBinding: every way of using a generated binding class must keep its layout.
Each case is a small project with two layouts, only one of which is used.
"""

import unittest

from parsers.gradle_parser import _flag
from parsers.layout_parser import layout_to_binding_class
from tests.fixtures import MiniProjectTestCase

LAYOUT = "<FrameLayout NS />"


class TestBindingClassNames(unittest.TestCase):

    def test_generated_names(self):
        for layout, binding in {
            "activity_main": "ActivityMainBinding",
            "main": "MainBinding",
            "item_2_columns": "Item2ColumnsBinding",
            "item_2columns": "Item2columnsBinding",
            "dialog_v2": "DialogV2Binding",
            "row__double": "RowDoubleBinding",
            "fragmentHome": "FragmentHomeBinding",
        }.items():
            self.assertEqual(layout_to_binding_class(layout), binding)


class TestViewBindingUsage(MiniProjectTestCase):

    def check_code(self, code: str, extension: str = "kt", layout: str = "item_2_columns"):
        self.analyze_files({
            f"res/layout/{layout}.xml": LAYOUT,
            "res/layout/other_screen.xml": LAYOUT,
            f"java/com/app/Screen.{extension}": "package com.app\n" + code
            if extension == "kt" else "package com.app;\n" + code,
        })
        self.assertUsed(f"R.layout.{layout}")
        self.assertUnused("R.layout.other_screen")
        self.assertHasDependency(self.idx, "class:com.app.Screen", f"R.layout.{layout}")

    def test_inflate(self):
        self.check_code("class Screen { val b = Item2ColumnsBinding.inflate(inflater) }")

    def test_bind(self):
        self.check_code("class Screen { val b = Item2ColumnsBinding.bind(view) }")

    def test_method_reference(self):
        self.check_code("class Screen : Base<Any>(Item2ColumnsBinding::inflate)")

    def test_type_reference(self):
        self.check_code("class Screen { private var b: Item2ColumnsBinding? = null }")

    def test_generic_argument(self):
        self.check_code("class Screen : BaseFragment<String, Item2ColumnsBinding>()")

    def test_function_parameter(self):
        self.check_code("class Screen { fun render(b: Item2ColumnsBinding) = Unit }")

    def test_cast(self):
        self.check_code("class Screen { val b = any as Item2ColumnsBinding }")

    def test_class_literal(self):
        self.check_code("class Screen { val type = Item2ColumnsBinding::class.java }")

    def test_import(self):
        self.check_code("import com.app.databinding.Item2ColumnsBinding\nclass Screen")

    def test_import_alias(self):
        self.check_code("import com.app.databinding.Item2ColumnsBinding as Row\n"
                        "class Screen { val b = Row.inflate(inflater) }")

    def test_wildcard_import(self):
        self.check_code("import com.app.databinding.*\n"
                        "class Screen { val b = Item2ColumnsBinding.inflate(inflater) }")

    def test_fully_qualified_name(self):
        self.check_code("class Screen { val b: com.app.databinding.Item2ColumnsBinding }")

    def test_delegate_with_bind(self):
        self.check_code("class Screen { val b by viewBinding(Item2ColumnsBinding::bind) }")

    def test_delegate_with_type(self):
        self.check_code("class Screen { val b by viewBinding<Item2ColumnsBinding>() }")

    def test_delegate_with_inferred_type(self):
        self.check_code("class Screen { val b: Item2ColumnsBinding by viewBinding() }")

    def test_java(self):
        self.check_code("import com.app.databinding.Item2ColumnsBinding;\n"
                        "class Screen { private Item2ColumnsBinding b; }", "java")

    def test_top_level_function(self):
        self.analyze_files({
            "res/layout/item_row.xml": LAYOUT,
            "java/com/app/Rows.kt": "package com.app\nfun ItemRowBinding.show() = Unit",
        })
        self.assertUsed("R.layout.item_row")

    def test_comment_and_string_do_not_count(self):
        self.analyze_files({
            "res/layout/item_row.xml": LAYOUT,
            "java/com/app/Screen.kt": 'package com.app\n// ItemRowBinding.inflate(inflater)\n'
                                      '/* ItemRowBinding */ class Screen { val s = "ItemRowBinding" }',
        })
        self.assertUnused("R.layout.item_row")

    def test_binding_used_in_another_module(self):
        self.analyze_files({
            "ui/build.gradle": "android { namespace 'com.ui' }",
            "ui/src/main/res/layout/view_card.xml": LAYOUT,
            "java/com/app/Screen.kt": "package com.app\nimport com.ui.databinding.ViewCardBinding\n"
                                      "class Screen",
        })
        self.assertUsed("R.layout.view_card")


class TestLayoutFeatures(MiniProjectTestCase):

    def test_view_binding_ignore(self):
        """No class is generated: another class with that name proves nothing."""
        self.analyze_files({
            "res/layout/item_row.xml": '<FrameLayout NS tools:viewBindingIgnore="true" />',
            "java/com/app/Screen.kt": "package com.app\nimport other.ItemRowBinding\nclass Screen",
        })
        self.assertUnused("R.layout.item_row")

    def test_view_binding_ignore_still_used_by_id(self):
        self.analyze_files({
            "res/layout/item_row.xml": '<FrameLayout NS tools:viewBindingIgnore="true" />',
            "java/com/app/Screen.kt": "package com.app\nclass Screen : Base(R.layout.item_row)",
        })
        self.assertUsed("R.layout.item_row")

    def test_ignored_in_one_variant_only(self):
        self.analyze_files({
            "res/layout/item_row.xml": '<FrameLayout NS tools:viewBindingIgnore="true" />',
            "res/layout-land/item_row.xml": LAYOUT,
            "java/com/app/Screen.kt": "package com.app\nclass Screen(val b: ItemRowBinding)",
        })
        self.assertUsed("R.layout.item_row")

    def test_include_and_merge(self):
        self.analyze_files({
            "res/layout/screen.xml":
                '<LinearLayout NS><include android:id="@+id/tool_bar" layout="@layout/part" />'
                '</LinearLayout>',
            "res/layout/part.xml": '<merge NS><TextView android:text="@string/title" /></merge>',
            "res/values/strings.xml": '<resources><string name="title">T</string></resources>',
            "java/com/app/Screen.kt":
                "package com.app\nclass Screen(b: ScreenBinding) { val t = b.toolBar.title }",
        })
        self.assertHasDependency(self.idx, "R.layout.screen", "R.layout.part")
        self.assertUsed("R.layout.part", "R.string.title")

    def test_merge_layout_bound_directly(self):
        self.analyze_files({
            "res/layout/view_header.xml": "<merge NS />",
            "java/com/app/Header.kt": "package com.app\n"
                                      "class Header { val b = ViewHeaderBinding.inflate(i, this) }",
        })
        self.assertUsed("R.layout.view_header")

    def test_view_id_used_as_property(self):
        """binding.userName comes from @+id/user_name, also declared in ids.xml."""
        self.analyze_files({
            "res/layout/screen.xml": '<TextView NS android:id="@id/user_name" />',
            "res/values/ids.xml": '<resources>\n<item name="user_name" type="id" />\n'
                                  '<item name="old_name" type="id" />\n</resources>',
            "java/com/app/Screen.kt":
                "package com.app\nclass Screen(b: ScreenBinding) { val t = b.userName.text }",
        })
        self.assertUsed("R.id.user_name")
        self.assertUnused("R.id.old_name")

    def test_variants_are_all_considered(self):
        """A resource used only by one variant is used, whatever the variants are."""
        strings = "".join(f'<string name="{n}">x</string>\n' for n in ("port", "land", "wide"))
        self.analyze_files({
            "res/layout/screen.xml": '<TextView NS android:text="@string/port" />',
            "res/layout-land/screen.xml": '<TextView NS android:text="@string/land" />',
            "res/layout-sw600dp/screen.xml": '<TextView NS android:text="@string/wide" />',
            "res/values/strings.xml": f"<resources>\n{strings}</resources>",
            "java/com/app/Screen.kt": "package com.app\nclass Screen(b: ScreenBinding)",
        })
        self.assertUsed("R.string.port", "R.string.land", "R.string.wide")

    def test_layout_without_default_variant(self):
        self.analyze_files({
            "res/layout-land/screen.xml": '<TextView NS android:text="@string/a" />',
            "res/layout-sw600dp/screen.xml": '<TextView NS android:text="@string/b" />',
            "res/values/strings.xml": '<resources>\n<string name="a">x</string>\n'
                                      '<string name="b">x</string>\n</resources>',
            "java/com/app/Screen.kt": "package com.app\nclass Screen(b: ScreenBinding)",
        })
        self.assertUsed("R.string.a", "R.string.b")

    def test_unused_layout_deletes_every_variant(self):
        plan = self.analyze_files({
            "res/layout/old.xml": LAYOUT,
            "res/layout-land/old.xml": LAYOUT,
        })["plan"]
        self.assertEqual([a.target_file for a in plan.of_type("delete_file")],
                         ["src/main/res/layout-land/old.xml", "src/main/res/layout/old.xml"])


class TestBuildFeatures(MiniProjectTestCase):

    def test_flag_syntaxes(self):
        for script, expected in {
            "buildFeatures { viewBinding true }": True,
            "buildFeatures { viewBinding = true }": True,
            "buildFeatures.viewBinding = true": True,
            "viewBinding { enabled = true }": True,
            "viewBinding { enabled true }": True,
            "viewBinding {\n    isEnabled = true\n}": True,
            "viewBinding.isEnabled = true": True,
            "buildFeatures { viewBinding = false }": False,
            "buildFeatures { compose = true }": None,
        }.items():
            self.assertIs(_flag(script, "viewBinding"), expected, script)

    def test_flags_are_read_per_module(self):
        self.analyze_files({
            "build.gradle.kts": "android { buildFeatures { viewBinding = true\n dataBinding = true } }",
            "lib/build.gradle": "android { buildFeatures { viewBinding true } } // dataBinding true",
            "lib/src/main/AndroidManifest.xml": "<manifest NS />",
        })
        self.assertEqual(self.idx.modules[""], {"view_binding": True, "data_binding": True})
        self.assertEqual(self.idx.modules["lib"]["view_binding"], True)

    def test_missing_flag_does_not_hide_a_usage(self):
        """The flag may come from a convention plugin the analyzer cannot follow."""
        self.analyze_files({
            "res/layout/screen.xml": LAYOUT,
            "java/com/app/Screen.kt": "package com.app\nclass Screen(b: ScreenBinding)",
        })
        self.assertUsed("R.layout.screen")


if __name__ == "__main__":
    unittest.main()
