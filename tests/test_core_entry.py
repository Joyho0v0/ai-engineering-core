from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PASS = "import unittest\nclass Example(unittest.TestCase):\n    def test_one(self): pass\n"


class CoreEntryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "scripts").mkdir()
        for rel in ("Makefile", "scripts/check_core.py"):
            shutil.copyfile(ROOT / rel, self.root / rel)
        self.tests = self.root / "tests"
        self.tests.mkdir()
        for source in (ROOT / "tests").glob("test_*.py"):
            (self.tests / source.name).write_text(PASS)

    def check(self):
        return subprocess.run(["make", "check"], cwd=self.root, capture_output=True, text=True)

    def test_empty_missing_and_skipped(self):
        self.assertEqual(self.check().returncode, 0)
        path = self.tests / "test_checks.py"
        for body in ("", None, PASS.replace("pass", "self.skipTest('skip')")):
            if body is None:
                path.unlink()
            else:
                path.write_text(body)
            result = self.check()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("BLOCK", result.stderr)
            self.assertIn("test_checks", result.stderr)

    def test_new_suite_included(self):
        (self.tests / "test_extra.py").write_text(PASS.replace("pass", "self.fail('unexpected')"))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected", result.stderr)

    def test_reexport_does_not_mask_empty_discovery(self):
        (self.tests / "test_checks.py").write_text(PASS + "def load_tests(*args): return unittest.TestSuite()\n")
        (self.tests / "test_extra.py").write_text("from test_checks import Example\n")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("test_checks", result.stderr)

    def test_skipped_subtests_do_not_hide_success(self):
        (self.tests / "test_checks.py").write_text(PASS + """
    def test_partial(self):
        for i in range(3):
            with self.subTest(i=i):
                self.skipTest('optional')
""")
        self.assertEqual(self.check().returncode, 0)
