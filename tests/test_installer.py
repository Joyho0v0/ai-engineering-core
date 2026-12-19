"""Exercise the public installer against a disposable local release history."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CORE = Path(__file__).resolve().parents[1]
SKILL = "reconcile-engineering-upgrade"
SKILL_PATH = Path(".agents/skills") / SKILL / "SKILL.md"
CHECKS = Path("scripts/common/checks.py")
FIRST, SECOND = "v1.0.0", "v1.1.0"


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "pilot"
        self.project.mkdir()
        self.core = self.root / "engineering/core"
        for subtree in ("scripts", "templates", "skills", "catalog"):
            shutil.copytree(CORE / subtree, self.core / subtree,
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.env = dict({k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                        AI_WORKSPACE_ROOT=str(self.root),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        PYTHONDONTWRITEBYTECODE="1")
        self.git("init", "-q")
        self.git("config", "user.name", "Test Maintainer")
        self.git("config", "user.email", "test@example.invalid")
        self.first = self.tag(FIRST)
        with (self.core / "templates/project" / CHECKS).open("a") as f:
            f.write("\n# Second release\n")
        self.second = self.tag(SECOND)

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], cwd=cwd or self.core,
                                       env=self.env, text=True).strip()

    def tag(self, release):
        self.git("add", ".")
        self.git("commit", "-qm", release)
        self.git("tag", release)
        return self.git("rev-parse", "HEAD")

    def execute(self, args, *, fail=False, cwd=None):
        result = subprocess.run([sys.executable, *args], cwd=cwd or self.project,
                                capture_output=True, env=self.env, text=True, timeout=20)
        self.assertEqual(result.returncode, 1 if fail else 0, result.stdout + result.stderr)
        if fail:
            self.assertIn("BLOCK", result.stderr)
        return result.stdout

    def cli(self, *args, **kwargs):
        return self.execute([self.core / "scripts/engineering.py", *args], **kwargs)

    def test_preview_idempotence_pinning_and_offline_worktree(self):
        args = ("init", "--release", FIRST, "--skill", SKILL)
        self.cli(*args, "--dry-run")
        self.assertFalse(files(self.project))
        self.assertFalse((self.root / "engineering/cache").exists())
        self.cli(*args)
        old = files(self.project)
        self.assertEqual(self.first, json.loads(old[Path("engineering.lock")])["commit"])
        self.cli(*args)
        other = self.root / "other"
        other.mkdir()
        self.cli("init", "--release", SECOND, cwd=other)
        self.assertIn(self.second, self.cli("check", cwd=other))
        self.assertNotEqual(old[CHECKS], (other / CHECKS).read_bytes())
        self.assertEqual(old, files(self.project))
        tree = self.root / "checkout"
        self.git("init", "-q", cwd=self.project)
        self.git("add", ".", cwd=self.project)
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "Pilot", cwd=self.project)
        self.git("worktree", "add", "-q", "--detach", str(tree), cwd=self.project)
        self.core.parent.rename(self.root / "unavailable")
        self.assertEqual(old[SKILL_PATH], (tree / SKILL_PATH).read_bytes())
        self.execute(["scripts/common/verify.py"], cwd=tree)
        (tree / CHECKS).unlink()
        self.execute(["scripts/common/verify.py"], cwd=tree, fail=True)

    def test_cache_damage_does_not_propagate(self):
        self.cli("init", "--release", FIRST)
        snapshot = self.root / "engineering/cache" / self.first / "templates/project" / CHECKS
        snapshot.chmod(0o600)
        snapshot.write_bytes(b"corrupt")
        self.cli("check", fail=True)
        self.execute(["scripts/common/verify.py"])
        other = self.root / "other"
        other.mkdir()
        self.cli("init", "--release", FIRST, cwd=other, fail=True)
        self.assertEqual(files(other), {})

    def test_conflicts_leave_owners_and_outside_paths_untouched(self):
        args = ("init", "--release", FIRST, "--skill", SKILL)
        managed = self.project / SKILL_PATH
        managed.parent.mkdir(parents=True)
        managed.write_text("local draft")
        self.cli(*args, fail=True)
        self.assertEqual(files(self.project), {SKILL_PATH: b"local draft"})
        managed.unlink()
        external = self.project / ".agents/skills/project-extra/SKILL.md"
        external.parent.mkdir()
        external.write_text("---\nname: trace-handoff\ndescription: Duplicate\n---\n")
        self.cli(*args, fail=True)
        external.unlink()
        self.cli("init", "--release", FIRST, "--skill", "trace-handoff", fail=True)
        self.cli("init", "--release", FIRST, "--skill", "../outside", fail=True)
        self.cli("init", "--release", "v9.9.9", fail=True)
        outside = self.root / "outside"
        outside.mkdir()
        (self.project / "scripts").symlink_to(outside)
        self.cli(*args, fail=True)
        self.assertFalse(files(outside))
        self.assertFalse(files(self.project))

    def test_lock_source_and_selection_tampering(self):
        self.cli("init", "--release", FIRST)
        lock = self.project / "engineering.lock"
        config = self.project / "engineering.yaml"
        data = json.loads(lock.read_text())
        source = data["assets"][str(CHECKS)]
        source["source"] = "../outside"
        lock.write_text(json.dumps(data))
        self.execute(["scripts/common/verify.py"], fail=True)
        source["source"] = "templates/project/" + str(CHECKS)
        data["selection"]["release"] = SECOND
        config.write_text(json.dumps(data["selection"]))
        lock.write_text(json.dumps(data))
        self.cli("check", fail=True)

    def test_remove_only_unchanged_managed_files_and_preserve_seeds(self):
        custom = self.project / ".agents/skills/project-triage/SKILL.md"
        custom.parent.mkdir(parents=True)
        custom.write_text("---\nname: project-triage\ndescription: Project triage\n---\n")
        seeds = {custom: custom.read_bytes(), self.project / "Makefile": b"# local\n"}
        for path, data in seeds.items():
            path.write_bytes(data)
        self.cli("init", "--release", FIRST, "--skill", SKILL)
        selection = self.root / "next.json"
        selection.write_text(json.dumps({"schema_version": 1, "project": "pilot",
                                         "skills": [], "release": SECOND}))
        args = ("update", "--release", SECOND, "--config", str(selection))
        old = files(self.project)
        self.assertIn("remove", self.cli(*args, "--dry-run"))
        self.assertEqual(old, files(self.project))
        target = self.project / SKILL_PATH
        target.write_text("local edit")
        self.cli(*args, fail=True)
        self.assertEqual(old | {SKILL_PATH: b"local edit"}, files(self.project))
        target.write_bytes(old[SKILL_PATH])
        self.cli(*args)
        self.assertFalse(target.exists())
        self.assertIn(self.second, self.cli("check"))
        self.assertNotEqual(old[CHECKS], (self.project / CHECKS).read_bytes())
        for path, data in seeds.items():
            self.assertEqual(data, path.read_bytes())

    def test_lock_write_failure_rolls_back_project(self):
        self.cli("init", "--release", FIRST)
        before = files(self.project)
        # Inject one failing file replacement after the changed helper and selection.
        injection = """
import sys
sys.path.insert(0, sys.argv.pop(1))
import engineering as e
write = e.atomic
def fail_lock(path, data):
    if path.name == 'engineering.lock':
        raise OSError('injected lock failure')
    write(path, data)
e.atomic = fail_lock
e.main()
"""
        self.execute(["-c", injection, str(self.core / "scripts"),
                      "update", "--release", SECOND], fail=True)
        self.assertEqual(before, files(self.project))
        self.assertIn(self.first, self.cli("check"))



class ProjectBoardTests(unittest.TestCase):
    """The launcher is also used outside the workspace and on linked worktrees."""

    def test_roots_parallelism_and_stale_claims(self):
        from scripts.progress import analyze
        from datetime import datetime, timezone
        clock = datetime(2026, 5, 2, tzinfo=timezone.utc)
        def task(key, status, *deps, **kwargs):
            return dict(id=key, title=key, status=status, depends=list(deps),
                        updated="2026-04-30T01:02:03.63436Z", **kwargs)
        rows = [task("root", "in_progress", resource="api"),
                task("mid", "todo", "root"), task("end", "todo", "mid"),
                task("sibling", "todo"), task("busy", "todo", resource="api"),
                task("loop", "todo", "loop"), task("absent", "todo", "missing"),
                task("old", "cancelled"), task("lost", "todo", "old"),
                task("accepted", "done", ask="obsolete"), task("follow", "todo", "accepted")]
        result = {t["id"]: t for t in analyze(rows, clock, 24)}
        self.assertEqual(result["end"]["roots"], ["root"])
        self.assertEqual(result["root"]["impact"], 2)
        self.assertIn("进展待确认", result["root"]["flags"])
        self.assertEqual({k for k,t in result.items() if t["ready"]}, {"sibling","follow"})
        self.assertTrue(result["loop"]["flags"])
        self.assertEqual(result["absent"]["roots"], ["missing"])
        self.assertFalse(result["accepted"]["ask"])

    def test_read_only_pagination_and_minimal_fields(self):
        from scripts import progress
        from unittest.mock import patch
        row = dict(project_id="p", status="todo", assignee_id="u", assignee_type="agent",
                   title="Work", metadata={"board_ask": "Confirm delivery date", "internal": "private"})
        pages = [{"issues":[dict(row,id="a",identifier="A")],"has_more":True},
                 {"issues":[dict(row,id="b",identifier="B",blocked_by=[dict(identifier="A",status="todo")])]},
                 [dict(id="u",name="Operator")]]
        with patch.object(progress, "cli", side_effect=pages) as cli:
            tasks = progress.multica("p")
        self.assertEqual([c.args[:2] for c in cli.call_args_list],
                         [("issue","list"),("issue","list"),("agent","list")])
        self.assertEqual(tasks[1]["depends"], ["A"])
        self.assertEqual(tasks[0]["owner"], "Operator")
        self.assertNotIn("private", json.dumps(tasks))

    def test_launch_reuse_data_and_stop(self):
        import urllib.request
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "elsewhere" / "example"
            (project / "engineering").mkdir(parents=True)
            (project / "engineering.yaml").write_text("{}")
            (project / "engineering/progress.json").write_text(json.dumps({
                "name":"Sample", "tasks":[dict(id="T",title="Review",status="todo")]}))
            cmd = [sys.executable, str(CORE / "scripts/engineering.py"), "--state", str(root / "state")]
            def run(action,*args):
                return subprocess.check_output(cmd+[action,"--project",str(project),*args],
                                               timeout=12, text=True).strip()
            try:
                url = run("start").split()[-1]
                self.assertEqual(run("start").split()[-1], url)
                self.assertEqual(run("start","--",sys.executable,"-c","import os; print(os.getcwd())")
                                 .splitlines()[-1],str(project))
                http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with http.open(url+"progress.json",timeout=3) as stream:
                    self.assertTrue(json.load(stream)["tasks"][0]["ready"])
                with http.open(url,timeout=3) as stream:
                    self.assertIn("交付看板",stream.read().decode())
                with self.assertRaises(urllib.error.HTTPError):
                    http.open(url+"engineering.yaml",timeout=3)
            finally:
                run("stop")


if __name__ == "__main__":
    unittest.main()
