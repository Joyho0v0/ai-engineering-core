"""Private, file-based learning inbox. No network or repository mutations."""
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import re
import tempfile


SCHEMA = Path(__file__).resolve().parents[1] / "schemas/lesson-record.schema.json"
# A local guard against accidental disclosure. Human review is still required.
SENSITIVE = re.compile(
    r"(?i)bearer\s+|(?:token|secret|password|api[_-]?key)\s*[:=]|private key|"
    r"gh[pousr]_|github_pat_|sk-[a-z0-9_-]{12,}|[\w.+-]+@[\w.-]+\.\w+|"
    r"://[^/\s]*@|/(?:home|media|Users)/|```"
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _digest(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()[:32]


def _read(path):
    if path.is_symlink():
        raise ValueError("Expected a regular JSON file")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _save(path, data):
    """Callers hold the state lock, including across the existence check."""
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(data, out, ensure_ascii=False, indent=2, sort_keys=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


@contextmanager
def _locked(state):
    fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for name in ("learning-inbox", "retrospective", "processed"):
            if (state / name).is_symlink():
                raise ValueError("State directories cannot be symlinks")
        yield
    finally:
        os.close(fd)


def _summary(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 600
            or any(ord(c) < 32 for c in value) or SENSITIVE.search(value)):
        raise ValueError("Provide a short, single-line, sanitized summary")


def _validate(row):
    schema = _read(SCHEMA)
    if set(row) - schema["properties"].keys() or set(schema["required"]) - row.keys():
        raise ValueError("Unknown or missing lesson fields")
    if type(row["schema_version"]) is not int or row["schema_version"] != 1:
        raise ValueError("Unsupported lesson schema")
    for key in ("project_id", "record_id", "supersedes"):
        if key not in row:
            continue
        _summary(row[key])
        if not re.fullmatch(schema["$defs"]["id"]["pattern"], row[key]):
            raise ValueError(f"Invalid {key}")
    for key in ("scope_candidate", "status"):
        if row[key] not in schema["properties"][key]["enum"]:
            raise ValueError(f"Invalid {key}")
    for key in ("problem", "root_cause", "resolution", "observed_at", "task_id"):
        if key in row:
            _summary(row[key])
    try:
        timestamp = row["observed_at"]
        if timestamp.endswith("Z"):
            timestamp = timestamp[:-1] + "+00:00"
        if "T" not in timestamp or datetime.fromisoformat(timestamp).tzinfo is None:
            raise ValueError
    except ValueError:
        raise ValueError("Use an ISO timestamp with timezone") from None
    for key in ("target_assets", "verification", "evidence"):
        if not isinstance(row[key], list) or len(row[key]) > 12:
            raise ValueError(f"Invalid {key}")
        for item in row[key]:
            _summary(item)
    if (not row["verification"] or not row["evidence"] or any(
            re.search(r"(?i)\b(pending|unverified|not[ _-]verified|not[ _-]run)\b|待验证", v)
            for v in row["verification"])):
        row["status"] = "pending"


def record(args):
    data = _read(args.input)
    row = dict(schema_version=1, project_id=args.project_id, scope_candidate="project",
               status="candidate", evidence=[], verification=[], target_assets=[])
    row.update(data)
    if row["project_id"] != args.project_id:
        raise ValueError("Project mismatch")
    # Replaying the same input after a failed acknowledgment is idempotent.
    row.setdefault("record_id", _digest(row))
    row.setdefault("observed_at", _now())
    _validate(row)
    args.state.mkdir(parents=True, mode=0o700, exist_ok=True)
    with _locked(args.state):
        inbox = args.state / "learning-inbox"
        inbox.mkdir(mode=0o700, exist_ok=True)
        folder = inbox / args.project_id
        if folder.is_symlink():
            raise ValueError("Unsafe project folder")
        if "supersedes" in row:
            prior = folder / (row["supersedes"] + ".json")
            if row["record_id"] == prior.stem or not prior.is_file():
                raise ValueError("Correction needs an earlier record in this project")
        path = folder / (row["record_id"] + ".json")
        if path.exists() or path.is_symlink():
            old = _read(path)
            if "observed_at" not in data:
                row["observed_at"] = old["observed_at"]
            if row != old:
                raise ValueError("Record ID conflict. Supply a new ID for new evidence.")
        else:
            _save(path, row)
    print(json.dumps({"record_id": row["record_id"], "status": row["status"]}))


def _plan(state):
    excluded = set()
    for p in sorted((state / "retrospective").glob("*.json")):
        batch = _read(p)
        if not (state / "processed" / p.name).exists():
            return batch  # Resume before collecting later arrivals.
        for item in batch["proposals"]:
            excluded.update(item["records"])
    groups, pending = {}, 0
    inbox = state / "learning-inbox"
    for p in sorted(inbox.glob("*/*.json")):
        if p.parent.is_symlink():
            raise ValueError("Unsafe project folder")
        ref = p.relative_to(inbox).as_posix()
        if ref in excluded:
            continue
        row = _read(p)
        _validate(row)
        if row["status"] == "pending":
            pending += 1
            continue
        scope = row["scope_candidate"]
        boundary = "" if scope in ("general", "domain") else row["project_id"]
        cause = " ".join(row["root_cause"].casefold().split())
        identity = [scope, boundary, cause, sorted(set(row["target_assets"]))]
        if row.get("supersedes"):
            identity.extend([row["project_id"], row["supersedes"]])
        key = _digest(identity)
        item = groups.setdefault(key, {"proposal_id": key, "scope": scope, "records": []})
        item["records"].append(ref)
    proposals = list(groups.values())
    return {"batch_id": _digest(proposals) if proposals else None,
            "proposals": proposals, "pending": pending}


def _complete(args):
    if not re.fullmatch("[a-f0-9]{32}", args.complete):
        raise ValueError("Invalid batch ID")
    filename = args.complete + ".json"
    batch = _read(args.state / "retrospective" / filename)
    results = _read(args.outcomes)
    if set(results) != {p["proposal_id"] for p in batch["proposals"]}:
        raise ValueError("Provide exactly one outcome for each proposal")
    for item in results.values():
        if (not isinstance(item, dict) or set(item) != {"outcome", "reference"}
                or item["outcome"] not in ("retained", "discarded", "incorporated")):
            raise ValueError("Expected retained, discarded or incorporated and a reference")
        _summary(item["reference"])
    path = args.state / "processed" / filename
    if path.exists() or path.is_symlink():
        if _read(path)["outcomes"] != results:
            raise ValueError("Completed batch is immutable")
    else:
        _save(path, {"batch_id": args.complete, "completed_at": _now(), "outcomes": results})
    return {"completed": args.complete}


def _inputs(state):
    rows = {}
    inbox = state / "learning-inbox"
    for path in sorted(inbox.glob("*/*.json")):
        if path.parent.is_symlink():
            raise ValueError("Unsafe project folder")
        row = _read(path)
        _validate(row)
        ref = path.relative_to(inbox).as_posix()
        if ref != f"{row['project_id']}/{row['record_id']}.json":
            raise ValueError("Lesson identity mismatch")
        if row["status"] == "candidate":
            rows[ref] = row
    for path in sorted((state / "retrospective").glob("*.json")):
        done = state / "processed" / path.name
        if done.exists():
            outcomes = _read(done)["outcomes"]
            for item in _read(path)["proposals"]:
                for ref in item["records"]:
                    if ref in rows:
                        rows[ref]["review"] = outcomes[item["proposal_id"]]
    return rows


def _current(state):
    path = state / "processed/current.json"
    return _read(path) if path.exists() else {}


def reconcile(state, resolve, rules, assess, dry_run=False):
    if not state.exists():
        return {}, False
    with _locked(state):
        rows, previous = _inputs(state), _current(state)
    retired, active, reviews, groups = {}, {}, {}, {}
    for ref, row in rows.items():
        outcome = row.get("review", {}).get("outcome")
        if outcome == "discarded" or row["scope_candidate"] == "discard":
            retired[ref] = "discarded"
        elif outcome == "incorporated" and row.get("supersedes"):
            old = f"{row['project_id']}/{row['supersedes']}.json"
            if old in rows:
                retired[old] = "superseded by " + ref
    for ref, row in rows.items():
        if ref in retired:
            continue
        review = row.get("review", {})
        if review.get("outcome") == "incorporated":
            retired[ref] = "incorporated"
            continue
        fact = resolve(row) if review else None
        if fact and fact["state"] == "released":
            retired[ref] = fact
            continue
        active[ref] = dict(fact) if fact else {"state": review.get("outcome", "candidate")}
        for asset in set(row["target_assets"]).intersection(rules):
            groups.setdefault((row["project_id"], asset), []).append(ref)
    existing = previous.get("active", {})
    generation = 1 + max((v["order"] for v in existing.values()), default=0)
    for ref in active:
        active[ref]["order"] = existing.get(ref, {}).get("order", generation)
    for (project, asset), refs in sorted(groups.items()):
        owners, examples = {}, {}
        ordered = sorted(refs, key=lambda r: (active[r]["order"], rows[r]["observed_at"], r))
        for ref in ordered:
            task = rows[ref].get("task_id")
            if not task:
                continue
            for proof in rows[ref]["evidence"]:
                first, tasks = owners.setdefault(proof, (active[ref]["order"], set()))
                if active[ref]["order"] == first:
                    tasks.add(task)
        seen = set()
        for ref in ordered:
            task = rows[ref].get("task_id")
            if task and any(owners[p][1] == {task} and p not in seen for p in rows[ref]["evidence"]):
                examples[task] = ref
                seen.update(rows[ref]["evidence"])
        if len(examples) < 2:
            continue
        sample = sorted(examples.values(), key=lambda r: rows[r]["observed_at"])[-4:]
        key = _digest([project, asset, rules[asset], sorted(
            (rows[r]["task_id"], sorted(rows[r]["evidence"])) for r in sample)])
        if key in previous.get("reviews", {}):
            reviews[key] = dict(previous["reviews"][key], records=sample)
            continue
        entry = dict(project=project, asset=asset, records=sample)
        if dry_run:
            entry["decision"] = "would-assess"
        else:
            result = assess(asset, rules[asset], [
                {k: rows[r][k] for k in ("problem", "root_cause", "resolution", "verification")}
                for r in sample])
            _summary(result["summary"])
            if result["decision"] not in ("keep", "simplify"):
                raise ValueError("Unexpected rule verdict")
            entry.update(decision=result["decision"], summary=result["summary"])
        reviews[key] = entry
    view = dict(active=active, retired=retired, reviews=reviews)
    changed = view != previous and bool(previous or rows)
    if changed and not dry_run:
        with _locked(state):
            if rows != _inputs(state) or previous != _current(state):
                raise ValueError("Lessons changed during inspection. Retry with fresh evidence.")
            _save(state / "processed/current.json", view)
    return view, changed


def retrospective(args):
    if args.current:
        if args.complete or args.outcomes or args.dry_run:
            raise ValueError("Use --current alone")
        if args.state.exists():
            with _locked(args.state):
                print(json.dumps(_current(args.state), ensure_ascii=False))
        else:
            print("{}")
        return
    if bool(args.complete) != bool(args.outcomes) or (args.complete and args.dry_run):
        raise ValueError("Use --complete BATCH --outcomes FILE together without --dry-run")
    if not args.state.exists() and not args.complete:
        print(json.dumps({"batch_id": None, "proposals": [], "pending": 0}))
        return
    with _locked(args.state):
        if args.complete:
            result = _complete(args)
        else:
            result = _plan(args.state)
            if result["batch_id"] and not args.dry_run and "created_at" not in result:
                result["created_at"] = _now()
                _save(args.state / "retrospective" / (result["batch_id"] + ".json"), result)
    print(json.dumps(result))


def add_commands(subparsers):
    capture = subparsers.add_parser("record", help="Capture a private, sanitized lesson")
    capture.add_argument("--project-id", required=True)
    capture.add_argument("--input", type=Path, required=True, help="JSON lesson file")
    capture.set_defaults(handler=record)
    review = subparsers.add_parser("retrospective", help="Group lessons or record human-reviewed outcomes")
    review.add_argument("--current", action="store_true", help="Read the last reconciled view without processing a batch")
    review.add_argument("--dry-run", action="store_true")
    review.add_argument("--complete", metavar="BATCH")
    review.add_argument("--outcomes", type=Path, metavar="FILE", help="JSON keyed by proposal ID")
    review.set_defaults(handler=retrospective)
