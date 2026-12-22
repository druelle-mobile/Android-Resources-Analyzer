"""
The generated bash script, actually executed on temporary projects.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

from deletion_generator import _merge_ranges, generate_shell_script, posix_cksum
from tests.fixtures import MiniProjectTestCase, analyze


def find_bash() -> str | None:
    """Git Bash on Windows, where plain "bash" may be the WSL launcher."""
    if os.name == "nt":
        git = shutil.which("git")
        root = os.path.dirname(os.path.dirname(git)) if git else r"C:\Program Files\Git"
        for path in (os.path.join(root, "bin", "bash.exe"), r"C:\Program Files\Git\bin\bash.exe"):
            if os.path.isfile(path):
                return path
        return None
    return shutil.which("bash")


BASH = find_bash()

STRINGS = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="used">Used</string>
    <string name="dead">Dead</string>
    <!-- <string name="dead">commented</string> -->
    <string
        name="dead_long">
        Several lines
    </string>
    <string name="dead_a">A</string><string name="used_b">B</string>
    <declare-styleable name="DeadView">
        <attr name="deadAttr" format="color" />
    </declare-styleable>
    <string name="last">Last</string>
</resources>
"""
CLEANED = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="used">Used</string>
    <!-- <string name="dead">commented</string> -->
    <string name="dead_a">A</string><string name="used_b">B</string>
    <string name="last">Last</string>
</resources>
"""


class TestHelpers(unittest.TestCase):

    def test_cksum_matches_posix(self):
        # Reference values from `printf '' | cksum` and `printf 123456789 | cksum`
        self.assertEqual(posix_cksum(b""), "4294967295 0")
        self.assertEqual(posix_cksum(b"123456789"), "930766865 9")

    def test_merge_ranges(self):
        self.assertEqual(_merge_ranges([(5, 5), (3, 8), (10, 12), (1, 1)]),
                         [(1, 1), (3, 8), (10, 12)])


@unittest.skipUnless(BASH, "bash not available")
class TestScriptExecution(MiniProjectTestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        # A folder name that would break an unquoted or double-quoted script
        self.root = os.path.join(self.tmp, "it's $(touch pwned) `id` project")
        os.makedirs(self.root)

    def script(self, files: dict, dry_run: bool) -> str:
        self.write_project(self.root, files)
        data = analyze(self.root)
        path = os.path.join(self.tmp, "cleanup.sh")
        generate_shell_script(data["plan"], data["index"], path, dry_run=dry_run)
        return path

    def run_script(self, path: str) -> subprocess.CompletedProcess:
        result = subprocess.run([BASH, path], cwd=self.tmp, capture_output=True,
                                text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def snapshot(self) -> dict:
        content = {}
        for folder, _, names in os.walk(self.root):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    content[os.path.relpath(path, self.root).replace(os.sep, "/")] = f.read()
        return content

    FILES = {
        "res/values/strings.xml": STRINGS,
        "res/drawable/dead.xml": "<shape NS />",
        "assets/$(touch pwned).txt": "x",
        "assets/-rf it's.txt": "x",
        "java/com/app/Main.kt": "package com.app\nclass Main { val a = listOf("
                                "R.string.used, R.string.used_b, R.string.last) }",
    }

    def test_execute(self):
        script = self.script(self.FILES, dry_run=False)
        self.run_script(script)
        after = self.snapshot()
        self.assertEqual(after["src/main/res/values/strings.xml"].decode(), CLEANED)
        self.assertNotIn("src/main/res/drawable/dead.xml", after)
        self.assertFalse([p for p in after if "assets" in p], "unusual names are deleted too")
        for folder, _, names in os.walk(self.tmp):
            self.assertNotIn("pwned", names, "a file name was executed")

        # Running it again must not remove other lines
        again = self.run_script(script)
        self.assertIn("SKIPPED", again.stderr)
        self.assertEqual(self.snapshot(), after)

    def test_dry_run_changes_nothing(self):
        script = self.script(self.FILES, dry_run=True)
        before = self.snapshot()
        result = self.run_script(script)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Would delete ./src/main/res/drawable/dead.xml", result.stdout)
        self.assertIn("Would remove lines", result.stdout)

    def test_file_changed_since_analysis_is_skipped(self):
        script = self.script(self.FILES, dry_run=False)
        path = os.path.join(self.root, "src/main/res/values/strings.xml")
        with open(path, "a", encoding="utf-8") as f:
            f.write("<!-- edited -->\n")
        before = self.snapshot()["src/main/res/values/strings.xml"]
        self.assertIn("SKIPPED", self.run_script(script).stderr)
        self.assertEqual(self.snapshot()["src/main/res/values/strings.xml"], before)

    def test_windows_line_endings(self):
        crlf = STRINGS.replace("\n", "\r\n").encode()
        self.run_script(self.script({**self.FILES, "res/values/strings.xml": crlf}, dry_run=False))
        self.assertEqual(self.snapshot()["src/main/res/values/strings.xml"],
                         CLEANED.replace("\n", "\r\n").encode())


if __name__ == "__main__":
    unittest.main()
