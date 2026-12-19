"""Run one project-defined verification stage from the repository root."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

STAGES = ("quick", "integration", "e2e", "smoke", "release")
RISKS = ("R0", "R1", "R2", "R3")


def strings(value):
    return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)


def select(config, stage, risk):
    if (not isinstance(config, dict) or set(config) != {"schema_version", "stages"}
            or type(config["schema_version"]) is not int or config["schema_version"] != 1
            or not isinstance(config["stages"], dict) or config["stages"].keys() - set(STAGES)):
        raise ValueError("invalid checks.json structure or stage name")
    entries = config["stages"].get(stage, [])
    if not isinstance(entries, list):
        raise ValueError(f"{stage} must be a list")
    selected = []
    names = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() - {"name", "command", "requires", "min_risk"}:
            raise ValueError(f"invalid {stage} check fields")
        name, argv = entry.get("name"), entry.get("command")
        minimum, required = entry.get("min_risk", "R0"), entry.get("requires", [])
        if (not strings([name]) or name in names or not strings(argv) or not argv
                or minimum not in RISKS or not strings(required)):
            raise ValueError(f"invalid or duplicate check in {stage}: {name!r}")
        names.add(name)
        if RISKS.index(minimum) > RISKS.index(risk):
            continue
        for pattern in required:
            if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
                raise ValueError(f"{name}: expected a relative file pattern")
            if not any(path.is_file() and path.resolve().is_relative_to(Path.cwd())
                       for path in Path(".").glob(pattern)):
                raise ValueError(f"{name}: missing required file(s) {pattern}")
        selected.append((name, argv))
    return selected


def execute(name, argv):
    print(f"RUN {name}", flush=True)
    unittest = any(argv[i:i+2] == ["-m", "unittest"] for i in range(len(argv)))
    total, skipped = None, 0
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            if unittest:
                if match := re.match(r"^Ran (\d+) tests? in ", line):
                    total = int(match[1])
                if match := re.match(r"^OK \(.*?skipped=(\d+)", line):
                    skipped = int(match[1])
        code = process.wait()
    if code:
        raise ValueError(f"{name}: command exited {code}")
    if unittest and (total is None or total <= skipped):
        raise ValueError(f"{name}: no executed unittest cases")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=STAGES, default="quick")
    parser.add_argument("--risk", choices=RISKS, default="R1")
    args = parser.parse_args()
    try:
        policy = json.loads(Path("engineering/checks.json").read_text(encoding="utf-8"))
        checks = select(policy, args.stage, args.risk)
        if not checks:
            print(f"NOT_READY {args.stage} {args.risk}: no applicable checks", file=sys.stderr)
            return 2
        for name, command in checks:
            execute(name, command)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"BLOCK {args.stage} {args.risk}: {error}", file=sys.stderr)
        return 1
    if args.stage == "release":
        print("APPROVAL release checks succeeded. Production authorization is external.")
        return 3
    print(f"PASS {args.stage} {args.risk}: {len(checks)} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
