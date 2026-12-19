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

    def finish(self, outcome="retained"):
        batch = self.invoke("retrospective")
        f = self.root / "results.json"
        f.write_text(json.dumps({p["proposal_id"]: dict(outcome=outcome, reference="PR #7")
                                 for p in batch["proposals"]}))
        self.invoke("retrospective", "--complete", batch["batch_id"], "--outcomes", str(f))

    def test_release_projection_is_idempotent_and_preserves_history(self):
        self.capture(record_id="old")
        self.finish()
        originals = {p: p.read_bytes() for p in self.state.rglob("*.json")}
        observed = dict(state="merged", number=7)
        def inspect(**kw):
            return learning.reconcile(self.state, lambda row: observed, {}, None, **kw)
        ref = "pilot/old.json"
        preview, changed = inspect(dry_run=True)
        self.assertTrue(changed)
        self.assertEqual({}, self.invoke("retrospective", "--current"))
        self.assertEqual("merged", preview["active"][ref]["state"])
        inspect()
        observed = dict(state="released", number=7, release="v2.0.0")
        view, changed = inspect()
        self.assertTrue(changed)
        self.assertFalse(view["active"])
        self.assertEqual(observed, view["retired"][ref])
        self.assertEqual(view, self.invoke("retrospective", "--current"))
        self.assertFalse(inspect()[1])
        self.assertFalse(self.invoke("retrospective", "--dry-run")["proposals"])
        for path, content in originals.items():
            self.assertEqual(content, path.read_bytes())

    def test_reviewed_correction_is_local_and_pending_cannot_retire(self):
        self.capture(record_id="first")
        self.capture("second", record_id="first")
        self.finish()
        self.capture(record_id="bad", supersedes="first", verification=[])
        self.capture(record_id="replacement", supersedes="first")
        with self.assertRaises(ValueError):
            self.capture("third", record_id="invalid", supersedes="first")
        def inspect():
            return learning.reconcile(self.state, lambda row: None, {}, None)[0]
        self.assertEqual(3, len(inspect()["active"]))
        self.finish("incorporated")
        view = inspect()
        self.assertEqual(["second/first.json"], list(view["active"]))
        self.assertIn("replacement", view["retired"]["pilot/first.json"])
        self.assertNotIn("pilot/bad.json", view["retired"])

    def test_rule_review_requires_independent_evidence_and_invalidates_on_edit(self):
        rules = {"routing": "Original"}
        calls = []
        def assess(*args):
            calls.append(args)
            return dict(decision="simplify", summary="Remove repeated questions after an accepted decision.")
        def inspect(**kw):
            return learning.reconcile(self.state, None, rules, assess, **kw)
        def example(task, proof, project="pilot"):
            self.capture(project, task_id=task, evidence=[proof], target_assets=["routing"])
        example("one", "receipt")
        example("one", "another")
        example("two", "receipt")
        example("three", "other-project", "other")
        self.assertFalse(inspect()[0]["reviews"])
        example("three", "third")
        inspect(dry_run=True)
        self.assertFalse(calls)
        first = inspect()[0]
        self.assertEqual("simplify", next(iter(first["reviews"].values()))["decision"])
        self.assertFalse(inspect()[1])
        self.assertEqual(1, len(calls))
        self.capture(task_id="three", evidence=["third"], target_assets=["routing"],
                     record_id="duplicate", observed_at="2031-10-21T00:00:00Z")
        self.assertEqual(first["reviews"], inspect()[0]["reviews"])
        self.assertEqual(1, len(calls))
        example("four", "independent")
        more = inspect()[0]
        self.assertEqual(2, len(calls))
        example("four", "receipt")
        self.assertEqual(more["reviews"], inspect()[0]["reviews"])
        self.assertEqual(2, len(calls))
        rules["routing"] = "Edited"
        self.assertTrue(inspect()[1])
        self.assertEqual(3, len(calls))
        self.assertEqual(1, len(inspect()[0]["reviews"]))

    def test_backdated_replay_does_not_steal_evidence(self):
        def add(task, proof, year):
            self.capture(task_id=task, evidence=[proof], target_assets=["shared", "routing"],
                         observed_at=f"{year}-01-01T00:00:00Z")
        def inspect():
            return learning.reconcile(self.state, None, {"routing": "rule"}, None, dry_run=True)[0]
        add("A", "x", 2023)
        add("A", "y", 2024)
        learning.reconcile(self.state, None, {"routing": "rule"}, None)
        add("B", "x", 2021)
        self.assertFalse(inspect()["reviews"])
        add("B", "z", 2022)
        self.assertEqual(1, len(inspect()["reviews"]))

    def test_ambiguous_proofs_on_first_import(self):
        def add(task, proof, year):
            self.capture(task_id=task, evidence=[proof], target_assets=["routing"],
                         observed_at=f"{year}-01-01T00:00:00Z")
        def inspect():
            return learning.reconcile(self.state, None, {"routing": "rule"}, None)
        add("A", "x", 2023)
        add("A", "y", 2024)
        add("B", "x", 2021)
        self.assertFalse(inspect()[0]["reviews"])
        self.assertFalse(inspect()[1])
        add("B", "z", 2022)
        view, _ = learning.reconcile(self.state, None, {"routing": "rule"}, None, dry_run=True)
        self.assertEqual(1, len(view["reviews"]))

    def test_failed_lookup_keeps_previous_view(self):
        self.capture()
        self.finish()
        old, _ = learning.reconcile(self.state, lambda row: None, {}, None)
        def unavailable(row):
            raise OSError("offline")
        with self.assertRaises(OSError):
            learning.reconcile(self.state, unavailable, {}, None)
        self.assertEqual(old, self.invoke("retrospective", "--current"))
