import argparse
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest

from scripts import learning


class LearningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state"
        self.parser = argparse.ArgumentParser()
        learning.add_commands(self.parser.add_subparsers(required=True))
        self.lesson = {"problem": "Empty suite passed", "root_cause": "Missing count",
                       "resolution": "Assert test count", "scope_candidate": "general",
                       "evidence": ["run-1"], "verification": ["Regression passed"]}

    def invoke(self, *argv):
        args = self.parser.parse_args(argv)
        args.state = self.state
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            args.handler(args)
        return json.loads(stdout.getvalue())

    def capture(self, project="pilot", **overrides):
        source = self.root / "input.json"
        source.write_text(json.dumps(self.lesson | overrides))
        return self.invoke("record", "--project-id", project, "--input", str(source))

    def test_empty_pending_and_dry_run(self):
        self.assertIsNone(self.invoke("retrospective")["batch_id"])
        self.assertFalse(self.state.exists())
        for override in ({"evidence": []}, {"verification": ["pending"]}):
            self.assertEqual("pending", self.capture(**override)["status"])
        self.assertEqual(2, self.invoke("retrospective")["pending"])
        self.capture()
        plan = self.invoke("retrospective", "--dry-run")
        self.assertFalse((self.state / "retrospective").exists())
        self.assertEqual(plan["batch_id"], self.invoke("retrospective")["batch_id"])

    def test_idempotent_capture_group_resume_complete(self):
        first = self.capture()
        self.assertEqual(first, self.capture())
        with self.assertRaises(ValueError):
            self.capture(record_id=first["record_id"], problem="Changed claim")
        self.capture("second", root_cause="MISSING   count")
        batch = self.invoke("retrospective")
        proposal, = batch["proposals"]
        self.assertEqual(2, len(proposal["records"]))
        self.assertNotIn("Missing count", json.dumps(batch))
        self.capture("third", scope_candidate="project")
        self.assertEqual(batch, self.invoke("retrospective"))
        f = self.root / "outcomes.json"
        cmd = ("retrospective", "--complete", batch["batch_id"], "--outcomes", str(f))
        f.write_text("{}")
        with self.assertRaises(ValueError):
            self.invoke(*cmd)
        item = {"outcome": "retained", "reference": "Reviewed by maintainer"}
        f.write_text(json.dumps({proposal["proposal_id"]: item}))
        self.assertEqual(self.invoke(*cmd), self.invoke(*cmd))
        item["outcome"] = "discarded"
        f.write_text(json.dumps({proposal["proposal_id"]: item}))
        with self.assertRaises(ValueError):
            self.invoke(*cmd)
        nxt = self.invoke("retrospective")
        self.assertNotEqual(batch["batch_id"], nxt["batch_id"])
        self.assertEqual(1, len(nxt["proposals"][0]["records"]))

    def test_reject_disclosure_traversal_and_malformed_data(self):
        for override in ({"record_id": "../bad"}, {"project_id": "other"},
                         {"problem": "token=secret"}, {"raw_chat": "body"},
                         {"verification": ["someone@example.org"]}, {"status": "verified"},
                         {"evidence": "not a list"}, {"schema_version": True},
                         {"observed_at": "yesterday"}):
            with self.subTest(keys=override.keys()), self.assertRaises(ValueError):
                self.capture(**override)
        with self.assertRaises(ValueError):
            self.capture("../escaped")
        self.assertFalse(self.state.exists())
        self.state.mkdir()
        (self.state / "learning-inbox").symlink_to(self.root)
        with self.assertRaises(ValueError):
            self.capture()
        self.assertFalse((self.root / "pilot").exists())

    def test_parallel_immutable_files_and_one_batch(self):
        code = """import argparse,sys
from pathlib import Path
from scripts import learning
p=argparse.ArgumentParser()
learning.add_commands(p.add_subparsers())
a=p.parse_args(sys.argv[2:])
a.state=Path(sys.argv[1])
a.handler(a)"""

        def run(*args):
            return json.loads(subprocess.check_output(
                [sys.executable, "-c", code, str(self.state), *args],
                cwd=Path(__file__).resolve().parents[1]))

        def capture(i):
            f = self.root / f"lesson-{i}.json"
            f.write_text(json.dumps(self.lesson | {"task_id": str(i % 4)}))
            return run("record", "--project-id", "pilot", "--input", str(f))

        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(capture, range(8)))
            plans = list(pool.map(run, ["retrospective"] * 4))
        self.assertEqual(4, len({row["record_id"] for row in rows}))
        self.assertEqual(4, len(plans[0]["proposals"][0]["records"]))
        self.assertTrue(all(result == plans[0] for result in plans))
        for p in self.state.rglob("*.json"):
            self.assertEqual(0, p.stat().st_mode & 0o077)
