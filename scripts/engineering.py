#!/usr/bin/env python3
"""Install selected assets from local, tagged core releases. No remote operations."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import learning
import dashboard

CORE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CORE / "templates/project/scripts/common"))
import verify as v

ROOT = Path(os.environ.get("AI_WORKSPACE_ROOT", CORE.parent.parent)).resolve()
SEEDS = ("AGENTS.md", "Makefile", "engineering/checks.json")


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", "-C", str(CORE), *args], stderr=subprocess.PIPE)


def resolve(release):
    v.require(re.fullmatch(v.RELEASE, release), "Use a release tag such as v1.0.0")
    try:
        return git("rev-parse", "--verify", f"refs/tags/{release}^{{commit}}").decode().strip()
    except subprocess.CalledProcessError as e:
        raise ValueError(f"Unknown local release {release}") from e


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def snapshot(sha, source, dry):
    path = v.safe(ROOT, f"engineering/cache/{sha}/{source}")
    record = git("ls-tree", sha, "--", source)
    v.require(record.startswith(b"100644 blob "), f"Missing or unsafe source {source}")
    content = git("show", f"{sha}:{source}")
    if path.exists():
        v.require(path.read_bytes() == content, f"Damaged snapshot: {source}")
    elif not dry:
        atomic(path, content)
        path.chmod(0o444)
    return content


def load_config(path):
    raw = path.read_text()
    try:
        return v.config(json.loads(raw))
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError as e:
            raise ValueError("Use JSON-compatible YAML or install PyYAML to import block YAML") from e
        return v.config(yaml.safe_load(raw))


def check_source(lock):
    sha = lock["commit"]
    v.require(resolve(lock["selection"]["release"]) == sha, "Tag and lock disagree")
    catalog = json.loads(snapshot(sha, "catalog/skills.yaml", True))
    for n in lock["selection"]["skills"]:
        v.require(catalog["installable"].get(n) == f"skills/general/{n}/SKILL.md", "Catalog mismatch")
    v.require(lock["external"] == catalog["external"], "External catalog drift")
    for rel, item in lock["assets"].items():
        actual = snapshot(sha, item["source"], True)
        v.require(v.digest(rel, actual) == item["digest"], f"Source mismatch: {rel}")


def apply(root, changes):
    # All file conflicts are checked before the first replacement. Write the lock last.
    undo = []
    try:
        for rel, data in changes.items():
            p = v.safe(root, rel)
            old = p.read_bytes() if p.exists() else None
            if data is None:
                p.unlink()
            else:
                atomic(p, data)
            undo.append((p, old))
        v.check(root)
    except BaseException:
        for p, old in reversed(undo):
            if old is None:
                p.unlink(missing_ok=True)
            else:
                atomic(p, old)
        raise


def project(args):
    root = args.project.resolve(strict=True)
    v.require(root.is_dir() and root != CORE and CORE not in root.parents, "Use an independent project")
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_project(root, args)
    finally:
        os.close(fd)


def run_project(root, args):
    old = None
    if v.safe(root, "engineering.lock").exists():
        old = v.check(root)
        check_source(old)
    if args.command == "check":
        v.require(old, "Missing engineering.lock")
        print("Verified", old["selection"]["release"], old["commit"])
        return
    update = args.command == "update"
    v.require(not update or old, "Initialize before updating")
    cfgpath = v.safe(root, "engineering.yaml")
    if args.config:
        cfg = load_config(args.config)
    elif cfgpath.exists():
        cfg = v.config(json.loads(cfgpath.read_text()))
    else:
        cfg = {"schema_version": 1, "project": args.project_id or root.name,
               "release": args.release, "skills": []}
    if args.release:
        cfg["release"] = args.release
    if args.skill:
        cfg["skills"] = args.skill
    v.config(cfg)
    if getattr(args, "project_id", None):
        v.require(args.project_id == cfg["project"], "Project ID conflicts with configuration")
    if old:
        v.require(old["selection"]["project"] == cfg["project"], "Project identity mismatch")
        if not update:
            v.require(old["selection"] == cfg, "Existing install. Use update")
            print("Unchanged", old["commit"])
            return
    elif cfgpath.exists():
        v.require(json.loads(cfgpath.read_text()) == cfg, "Existing engineering.yaml conflicts with input")
    sha = resolve(cfg["release"])
    if old and cfg["release"] == old["selection"]["release"]:
        v.require(sha == old["commit"], "Release tag moved")
    fetch = lambda source: snapshot(sha, source, args.dry_run)
    catalog = json.loads(fetch("catalog/skills.yaml"))
    external = catalog["external"]
    v.check_skills(root, external, cfg["skills"])
    sources = {rel: "templates/project/" + rel for rel in v.MANAGED}
    for n in cfg["skills"]:
        v.require(n not in external and n in catalog["installable"], f"External or unknown skill: {n}")
        src = catalog["installable"][n]
        v.require(src == f"skills/general/{n}/SKILL.md", "Unexpected catalog source")
        sources[f".agents/skills/{n}/SKILL.md"] = src
    previous = old["assets"] if old else {}
    assets, changes = {}, {}
    for rel, src in sources.items():
        path = v.safe(root, rel)
        if rel not in previous:
            v.require(not path.exists(), f"Unmanaged conflict: {rel}")
            if rel.startswith(".agents/") and path.parent.exists():
                v.require(not any(path.parent.iterdir()), f"Skill directory conflict: {rel}")
        data = fetch(src)
        assets[rel] = dict(source=src, ownership="core-managed", digest=v.digest(rel, data))
        if not path.exists() or path.read_bytes() != data:
            changes[rel] = data
    for rel in sorted(set(previous) - set(assets)):
        changes[rel] = None
    if not old:
        for rel in SEEDS:
            if not v.safe(root, rel).exists():
                changes[rel] = fetch("templates/project/" + rel)
    lock = dict(schema_version=1, selection=cfg, commit=sha, external=external, assets=assets)
    for rel, value in [("engineering.yaml", cfg), ("engineering.lock", lock)]:
        p = v.safe(root, rel)
        if not p.exists() or json.loads(p.read_text()) != value:
            changes[rel] = encoded(value)
    print("Preview" if args.dry_run else "Install", sha)
    for rel, data in changes.items():
        print("remove" if data is None else "modify" if (root / rel).exists() else "add", rel)
    if not args.dry_run:
        apply(root, changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / "engineering-state")
    sub = parser.add_subparsers(dest="command", required=True)
    learning.add_commands(sub)
    dashboard.register(sub)
    for command in ("init", "update", "check"):
        p = sub.add_parser(command)
        p.set_defaults(handler=project)
        p.add_argument("--project", type=Path, default=Path.cwd())
        if command != "check":
            p.add_argument("--config", type=Path, help="Desired selection, separate from the installed file for changes")
            p.add_argument("--release", required=command == "update")
            p.add_argument("--skill", action="append", help="Replace selection with these names")
            p.add_argument("--dry-run", action="store_true")
            if command == "init":
                p.add_argument("--project-id")
    args = parser.parse_args()
    try:
        if args.command == "start" and args.release:
            project(argparse.Namespace(command="init", project=args.project, release=args.release,
                                       project_id=args.project_id, config=None, skill=None, dry_run=False))
        args.handler(args)
    except (TypeError, KeyError, ValueError, OSError, subprocess.CalledProcessError) as e:
        parser.exit(1, f"BLOCK: {e}\n")


if __name__ == "__main__":
    main()
