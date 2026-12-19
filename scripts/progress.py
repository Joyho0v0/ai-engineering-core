"""Project snapshots for the static delivery board. Multica access is read-only."""
from collections import Counter
from datetime import datetime, timezone
import json
import re
import subprocess

STATES = {"backlog", "todo", "in_progress", "in_review", "testing", "blocked", "done", "cancelled", "unknown"}
FIELDS = "id,identifier,title,status,status_category,assignee_id,assignee_type,blocked_by,updated_at,last_activity_at,metadata,due_date,project_id"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cli(*args):
    result = subprocess.run(["multica", *args, "--output", "json"], check=True, timeout=30,
                            capture_output=True, text=True)
    return json.loads(result.stdout)


def text(value, limit=180):
    return value.strip()[:limit] if isinstance(value, str) else ""


def multica(project_id, recovery=None):
    issues, seen = [], set()
    while True:
        page = cli("issue", "list", "--project", project_id, "--fields", FIELDS,
                   "--limit", "100", "--offset", str(len(issues)))
        rows = page["issues"]
        for row in rows:
            if row["project_id"] != project_id or row["id"] in seen:
                raise ValueError("Unstable page or incorrect project")
            seen.add(row["id"])
            issues.append(row)
        if not page.get("has_more"):
            break
        if not rows:
            raise ValueError("Pagination stalled")
    owners = {}
    for kind in ("agent", "squad"):
        if any(r.get("assignee_type") == kind for r in issues):
            owners.update({a["id"]: a["name"] for a in cli(kind, "list")})
    result = []
    for row in issues:
        meta = row.get("metadata") or {}
        if recovery is not None:
            recovery[row["identifier"]] = meta.get("board_attempt")
        status = row["status"]
        if status not in STATES:
            status = row.get("status_category", "unknown")
        result.append(dict(id=row["identifier"], title=text(meta.get("board_title")) or row["title"],
                           status=status, owner=owners.get(row.get("assignee_id"),
                           "已指派成员" if row.get("assignee_id") else ""),
                           depends=[d.get("identifier") or d["id"] for d in row.get("blocked_by") or []
                                    if d.get("status") != "done"],
                           updated=meta.get("board_at") or row.get("last_activity_at") or row.get("updated_at"),
                           due=row.get("due_date"), module=meta.get("board_module"),
                           next=meta.get("board_next"), reason=meta.get("board_reason"),
                           ask=meta.get("board_ask"), resource=meta.get("board_resource"),
                           check_at=meta.get("board_check_at"), risk=meta.get("board_risk"),
                           recovery=meta.get("board_recovery")))
    return result


def analyze(rows, clock, hours):
    """Trace unresolved edges, including missing, cancelled and cyclic prerequisites."""
    tasks = {}
    for raw in rows:
        task = {k: text(raw.get(k)) for k in
                ("id", "title", "module", "owner", "next", "reason", "ask", "updated", "due", "resource",
                 "check_at", "risk", "recovery")}
        key = task["id"]
        deps = raw.get("depends", [])
        if not key or key in tasks or not task["title"] or not isinstance(deps, list) or not all(
                isinstance(d, str) and d for d in deps):
            raise ValueError("Expected unique task IDs, titles and dependency arrays")
        status = raw["status"]
        task["status"] = status if status in STATES else "unknown"
        task["depends"] = sorted(set(deps))
        task["roots"], task["flags"] = [], []
        task["age"] = None
        if task["updated"]:
            # Python 3.10 accepts only three or six fractional digits.
            value = re.sub(r"\.(\d+)(?=Z|[+-])", lambda m: "." + m[1][:6].ljust(6, "0"), task["updated"])
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("Use timezone-aware task timestamps")
            task["age"] = max(0, int((clock - stamp).total_seconds() / 60))
        tasks[key] = task

    pending = {k: [d for d in t["depends"] if tasks.get(d, {}).get("status") != "done"]
               for k, t in tasks.items()}
    active = {"in_progress", "in_review", "testing"}
    occupied = Counter(t["resource"] for t in tasks.values() if t["resource"] and t["status"] in active)
    for key, task in tasks.items():
        status = task["status"]
        if status in ("done", "cancelled"):
            for field in ("ask", "risk", "recovery", "check_at"):
                task[field] = ""
            continue
        flags = task["flags"]
        roots, visited = set(), set()
        stack = [(key, ())]
        while stack:
            node, path = stack.pop()
            if node in path:
                roots.update(path[path.index(node):])
                flags.append("循环依赖")
                continue
            if node in visited:
                continue
            visited.add(node)
            if node not in tasks or tasks[node]["status"] == "cancelled":
                roots.add(node)
                flags.append("依赖已取消" if node in tasks else "依赖待核实")
            elif not pending[node]:
                roots.add(node)
            else:
                if node != key and tasks[node]["ask"]:
                    roots.add(node)
                stack.extend((d, path + (node,)) for d in pending[node])
        if pending[key]:
            task["roots"] = sorted(roots)
        if status == "blocked" and not pending[key] and not task["reason"] and not task["ask"]:
            flags.append("核查解阻条件")
        if status in ("in_progress", "in_review", "testing", "blocked", "todo"):
            if not task["owner"] and not pending[key]:
                flags.append("缺负责人")
            if task["age"] is not None and task["age"] >= hours * 60:
                flags.append("进展待确认")
            if not task["updated"]:
                flags.append("缺更新时间")
        if status in active and occupied[task["resource"]] > 1:
            flags.append("共享资源冲突")
        if task["resource"] in occupied and status == "todo":
            flags.append("共享资源占用")
        if task["due"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", task["due"]) and task["due"] < clock.date().isoformat():
            flags.append("超过计划日")
        if status == "unknown":
            flags.append("状态待确认")
        task["flags"] = sorted(set(flags))
    for key, task in tasks.items():
        task["impact"] = sum(key in t["roots"] for k, t in tasks.items() if k != key)
        if task["impact"] and task["status"] == "backlog":
            task["flags"].append("前置尚未排期")
        task["ready"] = (task["status"] == "todo" and not task["roots"] and not task["ask"]
                         and task["resource"] not in occupied)
    resources = Counter(t["resource"] for t in tasks.values() if t["ready"] and t["resource"])
    for task in tasks.values():
        if task["ready"] and resources[task["resource"]] > 1:
            task["flags"].append("需错开共享资源")
    return list(tasks.values())


def milestones(spec):
    return [{key: text(row.get(key)) for key in ("title", "owner", "planned", "actual", "task")}
            for row in spec.get("milestones", []) if isinstance(row, dict) and text(row.get("title"))]


def snapshot(project, source, hours):
    path = project / "engineering/progress.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Expected a project-owned regular file")
    spec = json.loads(path.read_text()) if path.exists() else {}
    data = {k: text(spec.get(k)) for k in ("name", "goal", "stage", "target")}
    data["name"] = data["name"] or project.name
    data["missing"] = not source and not path.exists()
    data["milestones"] = milestones(spec)
    data["source"] = "Multica" if source else "项目记录"
    rows = multica(source) if source else spec.get("tasks", [])
    data["tasks"] = analyze(rows, datetime.now(timezone.utc), hours)
    data["synced"] = now()
    data["hours"] = hours
    return data
