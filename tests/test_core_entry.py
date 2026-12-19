"""Verify the same Make target used by CI fails when test discovery silently empties."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CoreEntryTests(unittest.TestCase):
    def test_empty_suite_fails_even_after_success(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for rel in ("Makefile", "engineering/checks.json", "templates/project/scripts/common/checks.py"):
                dest = root / rel
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(ROOT / rel, dest)
            (root / "tests").mkdir()
            for source in (ROOT / "tests").glob("test_*.py"):
                (root / "tests" / source.name).touch()
            (root / "tests/test_installer.py").write_text(
                "import unittest\nclass TestOne(unittest.TestCase):\n    def test_one(self): pass\n")
            result = subprocess.run(["make", "check"], cwd=root, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Ran 1 test", result.stdout)
            self.assertIn("Ran 0 tests", result.stdout)
            self.assertIn("BLOCK", result.stderr)
