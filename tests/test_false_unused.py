"""
Regression tests for entries once reported unused although they are used.
A false "unused" is the worst mistake: the tool generates deletion scripts.
"""

import unittest

from tests.fixtures import MiniProjectTestCase
from utils.lexer import lex_source


class TestResources(MiniProjectTestCase):

    def test_dotted_style_names(self):
        self.analyze_files({
            "res/values/styles.xml": """<resources>
<style name="Theme.App" parent="@style/Base.Theme" />
<style name="Base.Theme" parent="android:Theme" />
<style name="Text.Title.Big" />
<style name="Overlay.Dialog" />
<style name="Dead.Style" />
</resources>""",
            "AndroidManifest.xml": '<manifest NS><application android:theme="@style/Theme.App" /></manifest>',
            "res/layout/screen.xml": '<TextView NS style="@style/Text.Title.Big" />',
            "java/com/app/Main.kt": "package com.app\nclass Main { val a = R.style.Overlay_Dialog\n"
                                    "val b = R.layout.screen }",
        })
        self.assertUsed("R.style.Theme.App", "R.style.Base.Theme", "R.style.Text.Title.Big",
                        "R.style.Overlay.Dialog")
        self.assertUnused("R.style.Dead.Style")

    def test_nine_patch(self):
        self.analyze_files({
            "res/drawable-hdpi/bubble.9.png": b"png",
            "java/com/app/Main.kt": "package com.app\nclass Main { val a = R.drawable.bubble }"})
        self.assertUsed("R.drawable.bubble")

    def test_styleable_and_custom_attributes(self):
        self.analyze_files({
            "res/values/attrs.xml": """<resources>
<declare-styleable name="Gauge_View">
    <attr name="needle_color" format="color" />
    <attr name="android:text" />
</declare-styleable>
<attr name="fromLayout" format="string" />
<attr name="dead" format="string" />
</resources>""",
            "res/layout/screen.xml": '<View NS app:fromLayout="x" />',
            "java/com/app/Main.kt": "package com.app\nclass Main { val l = R.layout.screen\n"
                                    "val a = R.styleable.Gauge_View_needle_color }"})
        self.assertUsed("R.styleable.Gauge_View", "R.attr.needle_color", "R.attr.fromLayout")
        self.assertUnused("R.attr.dead")

    def test_layout_alias_in_values(self):
        self.analyze_files({
            "res/layout/main.xml": "<View NS />",
            "res/layout/main_two_panes.xml": "<View NS />",
            "res/values-sw600dp/layouts.xml":
                '<resources>\n<item name="main" type="layout">@layout/main_two_panes</item>\n</resources>',
            "java/com/app/Main.kt": "package com.app\nclass Main { val l = R.layout.main }"})
        self.assertUsed("R.layout.main_two_panes")

    def test_r_import_forms(self):
        for code in ("import com.lib.R as LibR\nclass Main { val a = LibR.string.a }",
                     "import com.lib.R.string.a\nclass Main",
                     "import com.lib.R.string as S\nclass Main { val x = S.a }",
                     "class Main { val x = com.lib.R\n    .string\n    .a }"):
            self.analyze_files({
                "res/values/s.xml": '<resources>\n<string name="a">a</string>\n</resources>',
                "java/com/app/Main.kt": "package com.app\n" + code})
            self.assertUsed("R.string.a")

    def test_java_static_import(self):
        self.analyze_files({
            "res/values/s.xml": '<resources>\n<string name="a">a</string>\n'
                                '<string name="b">b</string>\n</resources>',
            "java/com/app/Main.java": "package com.app;\nimport static com.app.R.string.*;\n"
                                      "class Main { int x = a; }"})
        self.assertUsed("R.string.a")
        self.assertUnused("R.string.b")

    def test_plurals_and_nested_items(self):
        self.analyze_files({
            "res/values/s.xml": '<resources>\n<string name="one">1</string>\n<plurals name="p">'
                                '<item quantity="one">@string/one</item></plurals>\n</resources>',
            "java/com/app/Main.kt": "package com.app\nclass Main { val p = R.plurals.p }"})
        self.assertUsed("R.string.one")

    def test_same_resource_in_two_source_sets(self):
        self.analyze_files({
            "res/drawable/icon.xml": '<layer-list NS a="@color/a" />',
            "src/debug/res/drawable/icon.xml": '<layer-list NS a="@color/b" />',
            "res/values/c.xml": '<resources>\n<color name="a">#000</color>\n'
                                '<color name="b">#000</color>\n</resources>',
            "java/com/app/Main.kt": "package com.app\nclass Main { val i = R.drawable.icon }"})
        self.assertUsed("R.color.a", "R.color.b")

    def test_gradle_manifest_placeholder(self):
        self.analyze_files({
            "build.gradle": 'android { defaultConfig { manifestPlaceholders = [icon: "@mipmap/ic_beta"]\n'
                            'testInstrumentationRunner "com.app.Runner" } }',
            "res/mipmap/ic_beta.png": b"png",
            "java/com/app/Runner.kt": "package com.app\nclass Runner"})
        self.assertUsed("R.mipmap.ic_beta", "class:com.app.Runner")

    def test_tools_keep(self):
        self.analyze_files({
            "res/raw/keep.xml": '<resources NS tools:keep="@drawable/flag_*,@string/a" />',
            "res/drawable/flag_fr.png": b"", "res/drawable/other.png": b"",
            "res/values/s.xml": '<resources>\n<string name="a">a</string>\n</resources>'})
        self.assertUsed("R.raw.keep", "R.drawable.flag_fr", "R.string.a")
        self.assertUnused("R.drawable.other")

    def test_broken_xml_still_counts(self):
        self.analyze_files({
            "res/layout/screen.xml": '<View NS android:text="@string/a">',
            "res/values/s.xml": '<resources>\n<string name="a">a</string>\n</resources>',
            "java/com/app/Main.kt": "package com.app\nclass Main { val l = R.layout.screen }"})
        self.assertUsed("R.string.a")
        self.assertEqual(len(self.idx.parse_errors), 1)


class TestNamesInStrings(MiniProjectTestCase):

    def test_get_identifier_with_prefix(self):
        for argument in ('"flag_" + code', '"flag_$code"', '"flag_${user.code}"'):
            self.analyze_files({
                "res/drawable/flag_fr.png": b"", "res/drawable/other.png": b"",
                "java/com/app/Main.kt": "package com.app\nclass Main { val i = res.getIdentifier("
                                        + argument + ', "drawable", packageName) }'})
            self.assertUsed("R.drawable.flag_fr")
            self.assertUnused("R.drawable.other")

    def test_get_identifier_with_computed_name(self):
        """Names found in strings are used; the others are not in the script."""
        plan = self.analyze_files({
            "res/drawable/pin_a.png": b"", "res/drawable/pin_b.png": b"",
            "res/drawable/other.png": b"", "res/raw/map.json": '{"icon": "pin_b"}',
            "java/com/app/Main.kt": "package com.app\nclass Main { val m = R.raw.map\n"
                                    "val i = icon(\"pin_a\")\nfun icon(name: String) = "
                                    'res.getIdentifier(name, "drawable", packageName) }'})["plan"]
        self.assertUsed("R.drawable.pin_a", "R.drawable.pin_b")
        self.assertUnused("R.drawable.other")
        self.assertNotIn("R.drawable.other",
                         [a.canonical_ref for a in plan.of_type("delete_file")])
        self.assertIn("Main.kt", plan.of_type("manual_review")[0].warnings[0])

    def test_android_resource_uri(self):
        self.analyze_files({
            "res/raw/beep.ogg": b"", "res/raw/intro.mp4": b"",
            "java/com/app/Main.kt": 'package com.app\nclass Main { val u = "android.resource://com.app/raw/intro"\n'
                                    'val s = play("beep")\n'
                                    'fun play(n: String) = "android.resource://$pkg/raw/$n" }'})
        self.assertUsed("R.raw.beep", "R.raw.intro")

    def test_assets(self):
        self.analyze_files({
            **{f"assets/{p}": "x" for p in (
                "fonts/a.ttf", "web/index.html", "lang/fr.json", "lang/en.json", "anim.json",
                "icons/x.svg", "dead/dead.txt")},
            "assets/web/page.html": '<script src="app.js"></script>', "assets/web/app.js": "",
            "res/layout/screen.xml": '<View NS app:lottie_fileName="anim.json" />',
            "java/com/app/Main.kt": 'package com.app\nclass Main { val l = R.layout.screen\n'
                                    'val f = Typeface.createFromAsset(assets, "fonts/a.ttf")\n'
                                    'val p = "file:///android_asset/web/page.html"\n'
                                    'val j = assets.open("lang/$code.json")\n'
                                    'val i = assets.list("icons") }'})
        self.assertUsed("asset:fonts/a.ttf", "asset:web/page.html", "asset:web/app.js",
                        "asset:lang/fr.json", "asset:lang/en.json", "asset:anim.json",
                        "asset:icons/x.svg")
        self.assertUnused("asset:dead/dead.txt", "asset:web/index.html")

    def test_class_for_name(self):
        self.analyze_files({
            "java/com/app/Plugin.kt": "package com.app\nclass Plugin",
            "java/com/app/Main.kt": 'package com.app\nclass Main { val c = Class.forName("com.app.Plugin") }'})
        self.assertUsed("class:com.app.Plugin")

    def test_library_override_is_not_in_the_script(self):
        plan = self.analyze_files({
            "res/values/c.xml": '<resources>\n<color name="abc_search">#000</color>\n</resources>'})["plan"]
        self.assertEqual(plan.stats["remove_xml_elements"], 0)
        self.assertEqual(plan.stats["manual_review"], 1)


class TestClasses(MiniProjectTestCase):

    def test_manifest_without_package(self):
        """Since AGP 8 the package is only in Gradle, possibly in a variable."""
        files = {
            "AndroidManifest.xml": '<manifest NS><application android:name="App">'
                                   '<activity android:name=".ui.Home" /></application></manifest>',
            "java/com/app/App.kt": "package com.app\nclass App",
            "java/com/app/ui/Home.kt": "package com.app.ui\nclass Home"}
        for gradle in ('android { namespace = "com.app" }', "android { namespace 'com.app' }",
                       "android { namespace = libs.versions.id.get() }"):
            self.analyze_files({**files, "build.gradle.kts": gradle})
            self.assertUsed("class:com.app.App", "class:com.app.ui.Home")

    def test_classes_named_in_xml(self):
        self.analyze_files({
            "res/layout/screen.xml":
                '<FrameLayout NS><com.app.Gauge /><view class="com.app.Outer$Inner" />'
                '<fragment android:name="com.app.Home" />'
                '<View app:layout_behavior="@string/behavior" /></FrameLayout>',
            "res/xml/prefs.xml": '<PreferenceScreen NS><Preference app:fragment="com.app.Prefs" />'
                                 '</PreferenceScreen>',
            "res/values/s.xml": '<resources>\n<string name="behavior">com.app.Behavior</string>\n</resources>',
            "java/com/app/Views.kt": "package com.app\nclass Gauge\nclass Outer { class Inner }\n"
                                     "class Home\nclass Prefs\nclass Behavior\nclass Dead",
            "java/com/app/Main.kt": "package com.app\nclass Main { val l = R.layout.screen\n"
                                    "val x = R.xml.prefs }"})
        self.assertUsed("class:com.app.Gauge", "class:com.app.Outer.Inner", "class:com.app.Home",
                        "class:com.app.Prefs", "class:com.app.Behavior")
        self.assertUnused("class:com.app.Dead")

    def test_annotation_processors_and_tests(self):
        self.analyze_files({
            "java/com/app/Di.kt": "package com.app\n@Module\n@InstallIn(SingletonComponent::class)\n"
                                  "object NetworkModule {\n@Provides fun api() = Api() }\nclass Api",
            "src/test/java/com/app/ApiTest.kt": "package com.app\nclass ApiTest"})
        self.assertUsed("class:com.app.NetworkModule", "class:com.app.Api", "class:com.app.ApiTest")

    def test_names_like_common_types(self):
        """Project classes may be called Result, Color, Db..."""
        self.analyze_files({
            "java/com/app/Types.kt": "package com.app\nclass Result\nclass Color\nclass Db",
            "java/com/app/Main.kt": "package com.app\nclass Main { val a: Result; val b: Color; val c: Db }"})
        self.assertUsed("class:com.app.Result", "class:com.app.Color", "class:com.app.Db")

    def test_java_declarations(self):
        self.analyze_files({
            "java/com/app/A.java": "package com.app; public class A {}",
            "java/com/app/B.java": "package com.app; public class B extends Exception {}",
            "java/com/app/Main.java": "package com.app; class Main { private A a; void f() throws B {}\n"
                                      "static class Holder {} }"})
        self.assertUsed("class:com.app.A", "class:com.app.B")
        self.assertUnused("class:com.app.Main.Holder")

    def test_code_after_url_or_mime_type(self):
        """'//' and '/*' inside strings do not start a comment."""
        self.analyze_files({
            "java/com/app/A.kt": "package com.app\nclass A\nclass B",
            "java/com/app/Main.kt": 'package com.app\nclass Main { val u = "https://x" + A()\n'
                                    'val m = "image/*"\nval b = B() }'})
        self.assertUsed("class:com.app.A", "class:com.app.B")

    def test_same_name_in_two_classes(self):
        """Nested classes of the same name are separate entries."""
        self.analyze_files({
            "java/com/app/A.kt": "package com.app\nclass A { class Holder(val x: Int = R.string.a) }",
            "java/com/app/B.kt": "package com.app\nclass B { class Holder(val x: Int = R.string.b) }",
            "res/values/s.xml": '<resources>\n<string name="a">a</string>\n<string name="b">b</string>\n</resources>'})
        self.assertUsed("R.string.a", "R.string.b")

    def test_top_level_function_in_file_with_unused_class(self):
        """The file must not be deleted: its function is used."""
        plan = self.analyze_files({
            "java/com/app/util/Text.kt": "package com.app.util\nclass Dead\n"
                                         "fun <T : Any> List<T>.shout(): String = \"\"\nconst val MAX = 3",
            "java/com/app/Main.kt": "package com.app\nimport com.app.util.shout\nclass Main { val x = y.shout() }"})["plan"]
        self.assertUsed("class:com.app.util.TextKt")
        self.assertUnused("class:com.app.util.Dead")
        self.assertNotIn("src/main/java/com/app/util/Text.kt",
                         [a.target_file for a in plan.of_type("delete_file")])

    def test_top_level_names_through_wildcard_import(self):
        self.analyze_files({
            "java/com/app/util/Text.kt": "package com.app.util\nval Int.dp get() = this\nconst val MAX = 3",
            "java/com/app/util/Dead.kt": "package com.app.util\nfun dead() = 0",
            "java/com/app/Main.kt": "package com.app\nimport com.app.util.*\nclass Main { val x = 3.dp }"})
        self.assertUsed("class:com.app.util.TextKt")
        self.assertUnused("class:com.app.util.DeadKt")

    def test_nested_modules(self):
        self.analyze_files({
            "feature/home/build.gradle.kts": "",
            "feature/home/src/main/java/com/home/Home.kt": "package com.home\nimport com.app.Core\nclass Home",
            "java/com/app/Core.kt": "package com.app\nclass Core"})
        self.assertUsed("class:com.app.Core")
        self.assertEqual(self.idx.get("class:com.home.Home").file_path,
                         "feature/home/src/main/java/com/home/Home.kt")

    def test_unused_class_with_nested_class(self):
        """A class and its nested classes do not keep each other alive."""
        self.analyze_files({
            "java/com/app/Dead.kt": "package com.app\nclass Dead { val s = State()\n class State }"})
        self.assertUnused("class:com.app.Dead", "class:com.app.Dead.State")


class TestLexer(unittest.TestCase):

    def test_positions_are_preserved(self):
        text = 'val a = "x // y" // z\n/* a /* nested */ b */ val c = \'"\' + """raw "q" $d"""\nfun e() {}'
        lexed = lex_source(text, True)
        self.assertEqual(len(lexed.code), len(text))
        self.assertEqual(lexed.code.count("\n"), text.count("\n"))
        for word in ("val a", "val c", "fun e", " d"):
            self.assertIn(word, lexed.code)
        for word in ("nested", "raw", "x //", "z"):
            self.assertNotIn(word, lexed.code)

    def test_templates_are_code(self):
        lexed = lex_source('"a ${if (x) "b ${Foo.y}" else Bar} $baz c"', True)
        for word in ("if (x)", "Foo.y", "Bar", "baz"):
            self.assertIn(word, lexed.code)

    def test_java_has_no_templates(self):
        self.assertNotIn("Foo", lex_source('"${Foo}"', False).code)

    def test_unterminated_input(self):
        for text in ('"abc', '"""abc', "/* abc", '"${a', "'"):
            self.assertEqual(len(lex_source(text, True).code), len(text))


if __name__ == "__main__":
    unittest.main()
