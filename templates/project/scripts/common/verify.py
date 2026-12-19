"""Offline project integrity checks. A trusted Git revision anchors the lock."""
import hashlib
import json
from pathlib import Path
import re
import sys

MANAGED = ("scripts/common/checks.py", "scripts/common/verify.py")
NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
RELEASE = r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.-]+)?"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def safe(root, rel):
    parts = rel.split("/")
    require(all(s not in ("", ".", "..", ".git") for s in parts), f"Unsafe path {rel}")
    p = root
    for part in parts:
        require(not p.exists() or p.is_dir(), f"Invalid parent in {rel}")
        p = p / part
        require(not p.is_symlink(), f"Symlink in {rel}")
    return p


def digest(rel, content):
    return "sha256:" + hashlib.sha256(rel.encode() + b"\0" + content).hexdigest()


def config(data):
    require(isinstance(data, dict) and set(data) == {"schema_version", "project", "release", "skills"}
            and type(data["schema_version"]) is int and data["schema_version"] == 1,
            "Expected schema_version 1, project, release and skills")
    for k, pattern in (("project", NAME), ("release", RELEASE)):
        require(isinstance(data[k], str) and re.fullmatch(pattern, data[k]), f"Invalid {k}")
    names = data["skills"]
    require(isinstance(names, list) and all(isinstance(n, str) and re.fullmatch(NAME, n)
            and not n.startswith("project-") for n in names) and len(set(names)) == len(names),
            "Invalid or duplicate skills")
    return data


def destinations(cfg):
    return set(MANAGED) | {f".agents/skills/{n}/SKILL.md" for n in cfg["skills"]}


def check_skills(root, external, selected):
    base = safe(root, ".agents/skills")
    for n in external:
        require(not safe(root, f".agents/skills/{n}").exists(), f"External skill conflict: {n}")
    for folder in base.iterdir() if base.is_dir() else ():
        if not folder.is_dir():
            continue
        skill = safe(root, f".agents/skills/{folder.name}/SKILL.md")
        if not skill.is_file():
            continue
        header = skill.read_text().split("---", 2)
        names = re.findall(r"""^name:[ \t]*['"]?([a-z0-9-]+)['"]?[ \t]*(?:#.*)?$""",
                           header[1] if len(header) == 3 else "", re.M)
        require(names == [folder.name], f"Skill name conflict: {folder.name}")
    for directory in (Path.home() / ".agents/skills", Path.home() / ".codex/skills"):
        for name in selected:
            require(not (directory / name / "SKILL.md").is_file(), f"User skill conflict: {name}")


def check(root):
    cfg = config(json.loads(safe(root, "engineering.yaml").read_text()))
    lock = json.loads(safe(root, "engineering.lock").read_text())
    require(isinstance(lock, dict) and set(lock) == {"schema_version", "selection", "commit", "external", "assets"}
            and type(lock["schema_version"]) is int and lock["schema_version"] == 1
            and lock["selection"] == cfg and re.fullmatch("[a-f0-9]{40}", lock["commit"]),
            "Invalid lock or changed selection. Use explicit update")
    external = lock["external"]
    require(isinstance(external, list) and all(re.fullmatch(NAME, n) for n in external)
            and len(set(external)) == len(external), "Invalid external names")
    check_skills(root, external, cfg["skills"])
    assets = lock["assets"]
    require(isinstance(assets, dict) and set(assets) == destinations(cfg), "Incomplete asset list")
    for rel, item in assets.items():
        src = "templates/project/" + rel if rel in MANAGED else "skills/general/" + rel.split("/", 2)[2]
        require(isinstance(item, dict) and set(item) == {"source", "ownership", "digest"}
                and item["source"] == src and item["ownership"] == "core-managed", f"Invalid source for {rel}")
        require(item["digest"] == digest(rel, safe(root, rel).read_bytes()), f"Managed change: {rel}")
    return lock


if __name__ == "__main__":
    try:
        lock = check(Path.cwd())
        print("Verified", lock["selection"]["release"], lock["commit"])
    except (ValueError, TypeError, OSError, KeyError) as error:
        sys.exit(f"BLOCK: {error}")
