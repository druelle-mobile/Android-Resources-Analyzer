"""
DataBinding: what a <layout> file declares and uses must be kept, as well as
the code that only generated classes call.
"""

import unittest

from tests.fixtures import MiniProjectTestCase


def layout(data: str = "", view: str = "", root: str = "") -> str:
    return f"<layout NS {root}><data>{data}</data><TextView {view} /></layout>"


VALUES = """<resources>
<string name="hello">Hello %s</string>
<string name="other">Other</string>
<string name="unused">Unused</string>
<dimen name="big">8dp</dimen>
<dimen name="small">4dp</dimen>
<color name="red">#f00</color>
<bool name="flag">true</bool>
<integer name="max">3</integer>
<plurals name="items"><item quantity="other">%d</item></plurals>
<string-array name="names"><item>a</item></string-array>
<integer-array name="numbers"><item>1</item></integer-array>
</resources>"""


class DataBindingTestCase(MiniProjectTestCase):

    def analyze_layout(self, content: str, files: dict | None = None):
        """The layout is always used, so what it uses must be too."""
        self.analyze_files({
            "res/layout/screen.xml": content,
            "res/values/values.xml": VALUES,
            "java/com/app/Main.kt": "package com.app\nclass Main { val layout = R.layout.screen }",
            "java/com/app/Unused.kt": "package com.app\nclass Unused",
            **(files or {}),
        })
        self.assertUsed("R.layout.screen")
        self.assertUnused("R.string.unused", "class:com.app.Unused")


class TestBindingClass(DataBindingTestCase):

    def check_class(self, data_class: str, code: str):
        self.analyze_files({
            "res/layout/screen.xml": f'<layout NS><data class="{data_class}" /><View /></layout>',
            "java/com/app/Main.kt": f"package com.app\n{code}",
        })
        self.assertUsed("R.layout.screen")

    def test_default_name(self):
        self.analyze_files({
            "res/layout/screen_two.xml": "<layout NS><View /></layout>",
            "java/com/app/Main.kt": "package com.app\n"
                                    "class Main { val b = ScreenTwoBinding.inflate(i) }",
        })
        self.assertUsed("R.layout.screen_two")

    def test_custom_name(self):
        self.check_class("ContactItem", "import com.app.databinding.ContactItem\nclass Main")

    def test_custom_name_in_module_package(self):
        self.check_class(".ContactItem", "class Main { val b = ContactItem.inflate(i) }")

    def test_custom_name_in_other_package(self):
        self.check_class("com.other.ContactItem", "import com.other.ContactItem\nclass Main")

    def test_custom_name_replaces_the_default_one(self):
        self.analyze_files({
            "res/layout/screen.xml": '<layout NS><data class="Custom" /><View /></layout>',
            "java/com/app/Main.kt": "package com.app\nimport x.ScreenBinding\nclass Main",
        })
        self.assertUnused("R.layout.screen")

    def test_data_binding_util(self):
        for call in ("DataBindingUtil.setContentView(this, R.layout.screen)",
                     "DataBindingUtil.inflate<ViewDataBinding>(i, R.layout.screen, null, false)"):
            self.analyze_files({
                "res/layout/screen.xml": "<layout NS><View /></layout>",
                "java/com/app/Main.kt": f"package com.app\nclass Main {{ val b = {call} }}",
            })
            self.assertUsed("R.layout.screen")


class TestVariablesAndImports(DataBindingTestCase):

    USER = {"java/com/app/model/User.kt": "package com.app.model\nclass User"}

    def test_class_used_only_from_a_layout(self):
        self.analyze_layout(layout('<variable name="user" type="com.app.model.User" />'), self.USER)
        self.assertUsed("class:com.app.model.User")
        self.assertHasDependency(self.idx, "R.layout.screen", "class:com.app.model.User")

    def test_variable_with_generic_type(self):
        self.analyze_layout(layout(
            '<variable name="m" type="java.util.Map&lt;String, com.app.model.User&gt;" />'), self.USER)
        self.assertUsed("class:com.app.model.User")

    def test_import(self):
        self.analyze_layout(layout('<import type="com.app.model.User" />'
                                   '<variable name="user" type="User" />'), self.USER)
        self.assertUsed("class:com.app.model.User")

    def test_import_alias(self):
        self.analyze_layout(layout('<import type="com.app.model.User" alias="Person" />'
                                   '<variable name="l" type="java.util.List&lt;Person&gt;" />'),
                            self.USER)
        self.assertUsed("class:com.app.model.User")

    def test_nested_class(self):
        files = {"java/com/app/Screen.kt":
                 "package com.app\nclass Screen { interface Listener\n interface Dead }"}
        for type_name in ("com.app.Screen.Listener", "com.app.Screen$Listener"):
            self.analyze_layout(layout(f'<variable name="l" type="{type_name}" />'), files)
            self.assertUsed("class:com.app.Screen.Listener", "class:com.app.Screen")
            self.assertUnused("class:com.app.Screen.Dead")

    def test_static_call_through_import(self):
        self.analyze_layout(
            layout('<import type="com.app.TextKt" alias="Text" />',
                   'android:text="@{Text.shout(`hi`)}"'),
            {"java/com/app/Text.kt": "package com.app\nfun shout(s: String) = s"})
        self.assertUsed("class:com.app.TextKt")

    def test_fully_qualified_class_in_expression(self):
        self.analyze_layout(layout(view='android:text="@{com.app.Format.date(1)}"'),
                            {"java/com/app/Format.java": "package com.app; class Format {}"})
        self.assertUsed("class:com.app.Format")

    def test_unused_layout_cascades_to_its_variable(self):
        self.analyze_files({
            "res/layout/screen.xml": layout('<variable name="u" type="com.app.model.User" />'),
            **self.USER})
        self.assertUnused("R.layout.screen", "class:com.app.model.User")


class TestExpressions(DataBindingTestCase):

    def check_expression(self, expression: str, *refs: str, attribute="android:text"):
        self.analyze_layout(layout('<variable name="x" type="int" />',
                                   f'{attribute}="{expression}"'))
        self.assertUsed(*refs)

    def test_resource_types(self):
        for expression, ref in {
            "@{@string/hello(x)}": "R.string.hello",
            "@{@plurals/items(x, x)}": "R.plurals.items",
            "@{@dimen/big + x}": "R.dimen.big",
            "@{@dimenOffset/big}": "R.dimen.big",
            "@{@dimenSize/big}": "R.dimen.big",
            "@{@color/red}": "R.color.red",
            "@{@bool/flag}": "R.bool.flag",
            "@{@integer/max}": "R.integer.max",
            "@{@stringArray/names}": "R.array.names",
            "@{@intArray/numbers}": "R.array.numbers",
            "@{@typedArray/names}": "R.array.names",
        }.items():
            with self.subTest(expression):
                self.check_expression(expression, ref)

    def test_drawables(self):
        self.analyze_layout(
            layout(view='android:background="@{x ? @drawable/on : @drawable/off}"'),
            {"res/drawable/on.xml": "<shape NS />", "res/drawable/off.9.png": b"png"})
        self.assertUsed("R.drawable.on", "R.drawable.off")

    def test_color_state_list_and_animators(self):
        self.analyze_layout(
            layout(view='a="@{@colorStateList/tint}" b="@{@stateListAnimator/raise}"'),
            {"res/color/tint.xml": "<selector NS />", "res/animator/raise.xml": "<selector NS />"})
        self.assertUsed("R.color.tint", "R.animator.raise")

    def test_ternary_and_null_coalescing(self):
        self.check_expression("@{x > 1 ? @dimen/big : @dimen/small}", "R.dimen.big", "R.dimen.small")
        self.check_expression("@{x ?? @string/other}", "R.string.other")

    def test_method_called_on_a_resource(self):
        self.check_expression("@{@string/other.length()}", "R.string.other")

    def test_two_way_expression(self):
        self.check_expression("@={x ?? @string/other}", "R.string.other")

    def test_default_value(self):
        self.check_expression("@{x, default=@string/other}", "R.string.other")

    def test_listener_and_method_references(self):
        """Handlers are found through the type of their variable."""
        for expression in ("@{handler::onClick}", "@{() -> handler.onClick(x)}"):
            self.analyze_layout(
                layout('<variable name="handler" type="com.app.Handler" />',
                       f'android:onClick="{expression}"'),
                {"java/com/app/Handler.kt": "package com.app\nclass Handler { fun onClick() {} }"})
            self.assertUsed("class:com.app.Handler")

    def test_variable_passed_to_include(self):
        self.analyze_layout(
            '<layout NS xmlns:bind="http://schemas.android.com/apk/res-auto"><FrameLayout>'
            '<include layout="@layout/part" bind:user="@{user}" /></FrameLayout></layout>',
            {"res/layout/part.xml": layout('<variable name="user" type="String" />')})
        self.assertUsed("R.layout.part")


class TestAdapters(DataBindingTestCase):
    """Binding adapters are only called by generated code."""

    def check_adapter(self, code: str, ref: str, attribute: str, package="package com.app\n",
                      path="java/com/app/Adapters.kt"):
        files = {path: package + code}
        self.analyze_layout(layout(view=f'{attribute}="@{{x}}"'), files)
        self.assertUsed(ref)
        # Without a layout using the attribute, the adapter is dead code
        self.analyze_layout(layout(view='app:somethingElse="@{x}"'), files)
        self.assertUnused(ref)

    def test_top_level_adapter(self):
        self.check_adapter('@BindingAdapter("imageUrl")\nfun load(v: ImageView, url: String) {}',
                           "class:com.app.AdaptersKt", "app:imageUrl")

    def test_adapter_with_namespace(self):
        self.check_adapter('@BindingAdapter("app:imageUrl")\nfun load(v: ImageView, url: String) {}',
                           "class:com.app.AdaptersKt", "app:imageUrl")

    def test_adapter_with_several_attributes(self):
        self.check_adapter('@BindingAdapter(value = ["imageUrl", "error"], requireAll = false)\n'
                           'fun load(v: ImageView, url: String, e: Drawable) {}',
                           "class:com.app.AdaptersKt", "app:error")

    def test_adapter_in_object(self):
        self.check_adapter('object Adapters {\n@JvmStatic @BindingAdapter("imageUrl")\n'
                           'fun load(v: ImageView, url: String) {} }',
                           "class:com.app.Adapters", "app:imageUrl")

    def test_java_adapter(self):
        self.check_adapter('class Adapters { @BindingAdapter({"imageUrl"})\n'
                           'public static void load(ImageView v, String url) {} }',
                           "class:com.app.Adapters", "app:imageUrl",
                           "package com.app;\n", "java/com/app/Adapters.java")

    def test_inverse_adapter(self):
        self.check_adapter('object Adapters {\n@InverseBindingAdapter(attribute = "time")\n'
                           'fun time(v: Clock) = v.time }', "class:com.app.Adapters", "app:time")

    def test_binding_methods(self):
        self.check_adapter('@BindingMethods(BindingMethod(type = ImageView::class, '
                           'attribute = "app:tintIt", method = "setImageTint"))\nclass Adapters',
                           "class:com.app.Adapters", "app:tintIt")

    def test_conversion_is_always_kept(self):
        """Nothing in a layout shows that a conversion is applied."""
        self.analyze_layout(layout(), {
            "java/com/app/Convert.kt": "package com.app\n@BindingConversion\n"
                                       "fun toInt(b: Boolean) = if (b) 1 else 0"})
        self.assertUsed("class:com.app.ConvertKt")

    def test_attribute_named_by_a_constant(self):
        self.analyze_layout(layout(), {
            "java/com/app/Adapters.kt": "package com.app\n@BindingAdapter(ATTRIBUTE)\n"
                                        "fun load(v: ImageView, url: String) {}"})
        self.assertUsed("class:com.app.AdaptersKt")

    def test_resources_used_by_an_adapter(self):
        self.analyze_layout(layout(view='app:state="@{x}"'), {
            "java/com/app/Adapters.kt": 'package com.app\n@BindingAdapter("state")\n'
                                        "fun state(v: View, on: Boolean) = v.show(R.string.other)"})
        self.assertUsed("R.string.other")


class TestBindable(DataBindingTestCase):

    def test_bindable_and_br(self):
        self.analyze_layout(
            layout('<variable name="form" type="com.app.Form" />', 'android:text="@{form.name}"'),
            {"java/com/app/Form.kt":
             "package com.app\nimport com.app.BR\nclass Form : BaseObservable() {\n"
             "@get:Bindable var name = \"\"\n set(v) { field = v; notifyPropertyChanged(BR.name) } }"})
        self.assertUsed("class:com.app.Form")
        self.assertEqual(self.idx.parse_errors, [])

    def test_set_variable_with_br(self):
        """Generic adapters know a layout id and a BR constant only."""
        self.analyze_files({
            "res/layout/item_row.xml": layout('<variable name="item" type="com.app.Row" />'),
            "java/com/app/Row.kt": "package com.app\nclass Row",
            "java/com/app/Main.kt": "package com.app\nclass Main { val layout = R.layout.item_row\n"
                                    "fun bind(b: ViewDataBinding) = b.setVariable(BR.item, row) }",
        })
        self.assertUsed("R.layout.item_row", "class:com.app.Row")


if __name__ == "__main__":
    unittest.main()
