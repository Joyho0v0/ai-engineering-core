"""Exercise the actual vendored entry point against disposable project files."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TEMPLATE = Path(__file__).resolve().parents[1] / "templates/project"
RUNNER = TEMPLATE / "scripts/common/checks.py"


def command(name, snippet, **options):
    return dict(name=name, command=[sys.executable, "-c", snippet], **options)


class CheckTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.policy = self.root / "engineering/checks.json"
        self.policy.parent.mkdir()

    def check(self, expected, *args):
        result = subprocess.run([sys.executable, str(RUNNER), *args], cwd=self.root,
                                text=True, capture_output=True)
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, log)
        self.assertIn(["PASS", "BLOCK", "NOT_READY", "APPROVAL"][expected], log)
        if expected:
            self.assertNotIn("PASS ", log)
        return log

    def configure(self, **stages):
        self.policy.write_text(json.dumps(dict(schema_version=1, stages=stages)))

    def test_bootstrap_and_inapplicable_are_not_success(self):
        self.policy.write_bytes((TEMPLATE / "engineering/checks.json").read_bytes())
        self.check(2)
        self.configure(quick=[command("unit", "pass", min_risk="R1")])
        self.check(2, "--risk", "R0")

    def test_risk_and_stage_are_independent(self):
        self.configure(quick=[command("format", "print('checked')"),
                              command("contract", "raise SystemExit(6)", min_risk="R2")],
                       integration=[command("db", "raise SystemExit(5)")])
        self.assertIn("checked", self.check(0, "--risk", "R0"))
        self.assertNotIn("RUN contract", self.check(0))
        self.assertIn("exited 6", self.check(1, "--risk", "R2"))
        self.assertIn("exited 6", self.check(1, "--risk", "R3"))
        self.assertIn("exited 5", self.check(1, "--stage", "integration"))
        self.check(2, "--stage", "smoke")

    def test_required_files_checked_before_execution(self):
        self.configure(quick=[command("first", "print('ran early')"),
                              command("second", "pass", requires=["tests/test_*.py"])])
        self.assertNotIn("ran early", self.check(1))
        self.configure(quick=[dict(name="script", command=["./missing"])])
        self.check(1)

    def test_empty_skipped_failed_and_passing_suite(self):
        case = self.root / "test_example.py"
        self.configure(quick=[dict(name="unit", requires=["test_*.py"],
                                   command=[sys.executable, "-B", "-m", "unittest", "discover"])])
        case.write_text("")
        self.assertIn("no executed", self.check(1))
        suite = "import unittest\nclass Example(unittest.TestCase):\n    def test_it(self):\n        "
        case.write_text(suite + "self.skipTest('unavailable')")
        self.assertIn("no executed", self.check(1))
        case.write_text(suite + "self.assertEqual(2 + 2, 3)")
        self.assertIn("AssertionError", self.check(1))
        case.write_text(suite + "self.assertEqual(2 + 2, 4)")
        self.check(0)

    def test_invalid_policy_cannot_weaken_checks(self):
        self.check(1)
        self.policy.write_text("{")
        self.check(1)
        for invalid in [command("bad", "pass", min_rsk="R2"), command("bad", "pass", min_risk="R4"),
                        dict(name="bad", command="echo success"), dict(name="empty", command=[]),
                        command("bad", "pass", requires=["../outside"])]:
            with self.subTest(invalid=invalid):
                self.configure(quick=[invalid])
                self.check(1)

    def test_release_requires_separate_authority(self):
        self.configure(release=[command("restore", "raise SystemExit(1)")])
        self.check(1, "--stage", "release", "--risk", "R3")
        self.configure(release=[command("restore", "print('restored')")])
        self.assertIn("restored", self.check(3, "--stage", "release", "--risk", "R3"))


if __name__ == "__main__":
    unittest.main()
