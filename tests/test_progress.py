from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import progress


class HealthTests(unittest.TestCase):
    def test_resource_contention_and_follow_up(self):
        def task(key, status, resource, **extra):
            return dict(id=key, title=key, status=status, resource=resource, **extra)
        rows = [task("A", "testing", "store"), task("B", "todo", "store"),
                task("C", "todo", "api"), task("D", "todo", "api"),
                task("E", "in_review", "env", due="2026-02-01"), task("F", "todo", "env"),
                task("G", "done", "old", ask="obsolete", risk="old", recovery="old", check_at="old")]
        result = {t["id"]: t for t in progress.analyze(rows, datetime(2026, 3, 1, tzinfo=timezone.utc), 24)}
        self.assertEqual([k for k,t in result.items() if t["ready"]], ["C", "D"])
        self.assertIn("需错开共享资源", result["C"]["flags"])
        self.assertIn("共享资源占用", result["F"]["flags"])
        self.assertIn("超过计划日", result["E"]["flags"])
        self.assertFalse(any(result["G"][k] for k in ("ask","risk","recovery","check_at")))

    def test_project_milestones_and_live_issue_allowlist(self):
        meta = dict(board_check_at="2026-06-20T01:00:00Z", board_risk="delay",
                    board_recovery="retest", board_debug="private")
        row = dict(project_id="p", id="1", identifier="A", title="A", status="blocked", metadata=meta)
        spec = dict(tasks=[dict(title="private")], milestones=[dict(title="Launch", task="A",
                    planned="2026-06-20", private="private")])
        with tempfile.TemporaryDirectory() as tmp, patch.object(progress, "cli", return_value={"issues":[row]}):
            project = Path(tmp)
            (project/"engineering").mkdir()
            (project/"engineering/progress.json").write_text(json.dumps(spec))
            data = progress.snapshot(project, "p", 24)
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(data["milestones"][0]["task"], "A")
        self.assertEqual(data["tasks"][0]["risk"], "delay")
        self.assertEqual(data["tasks"][0]["recovery"], "retest")
        self.assertEqual(data["tasks"][0]["check_at"], meta["board_check_at"])
