from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess

import progress
from dashboard import write


def probe(key):
    try:
        runs = progress.cli("issue", "runs", key, "--active")
        wakes = progress.cli("issue", "wakeup", "list", key)
        if not isinstance(runs, list) or not isinstance(wakes, list):
            raise ValueError()
        return dict(active=bool(runs), pending=any(w["enabled"] for w in wakes),
                    last_ids=[w["last_task_id"] for w in wakes if w.get("last_task_id")])
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return dict(active=None, pending=None)


def record(ledger, item):
    if not item:
        return
    if isinstance(item, str):
        try:
            item = json.loads(item)
        except ValueError:
            item = None
    if not isinstance(item, dict) or not all(progress.text(item.get(k)) for k in ("id","proof","result")):
        ledger["uncertain"] = True
        return
    if item["result"] not in ("progress", "unchanged"):
        ledger["uncertain"] = True
        return
    entries = ledger.setdefault("attempts", {})
    uid = progress.text(item["id"])
    outcome = {k:progress.text(item.get(k)) for k in ("proof","result","condition")}
    if uid in entries:
        if entries[uid] != outcome:
            ledger["uncertain"] = True
        return
    entries[uid] = outcome
    if outcome["condition"] and outcome["condition"] == ledger.get("pending_condition"):
        ledger.pop("pending_condition")
    if outcome["result"] == "progress":
        if any(a["proof"] == outcome["proof"] for k,a in entries.items() if k != uid):
            ledger["uncertain"] = True
            return
        ledger["failures"] = 0
    else:
        ledger["failures"] = ledger.get("failures",0) + 1


def guard(task, ledger, live):
    failures = ledger.get("failures",0)
    if failures >= 2:
        return "stop", "两次无进展，停止重试，复核可行性或替换方案"
    if task["ask"]:
        return "wait", "等待明确决定，仅保留受影响范围"
    if live.get("active") or live.get("pending") or ledger.get("pending_condition"):
        return "wait", "已有执行或唤醒，复用现有路径"
    if ledger.get("uncertain") or any(k not in ledger.get("attempts",{}) for k in live.get("last_ids",[])):
        return "verify", "先核实历史执行结果，不重复唤醒"
    if failures:
        return "diagnose", "首次无进展，先诊断并确认新条件，禁止原样重试"
    if live.get("active") is not False or live.get("pending") is not False:
        return "verify", "执行或唤醒状态未知，核对前不重试"
    if task["status"] == "in_review":
        return "verify", "核对候选版本、独立评审人和接收回执"
    return "wait", "核实根因和解除条件，禁止无变化重试"


def reserve(task, ledger, live, condition, diagnosis):
    if (not condition.strip() or task["roots"] or task["ask"] or not task["owner"]
            or task["status"] not in ("in_progress", "testing", "blocked", "in_review")
            or live.get("active") is not False or live.get("pending") is not False
            or ledger.get("pending_condition") or ledger.get("uncertain") or ledger.get("failures",0) >= 2
            or (ledger.get("failures") and not diagnosis.strip())):
        return False
    attempts = ledger.get("attempts",{})
    if any(key not in attempts for key in live.get("last_ids",[])):
        return False
    if condition in ledger.get("used",[]) or any(condition == a["condition"] for a in attempts.values()):
        return False
    ledger.setdefault("used",[]).append(condition)
    ledger["pending_condition"] = condition
    return True


def inspect(rows, ledger, evidence, live, now, hours, assess=None):
    tasks = progress.analyze(rows,now,hours)
    opened = [t for t in tasks if t["status"] not in ("done","cancelled")]
    ready = [t for t in opened if t["ready"]]
    active = [t for t in opened if t["status"] in ("in_progress","testing","in_review") and not t["roots"] and not t["ask"]]
    eligible = [t for t in ready if "需错开共享资源" not in t["flags"]]
    for t in opened:
        item = evidence.get(t["id"])
        if item:
            for attempt in item if isinstance(item,list) else [item]:
                record(ledger.setdefault("issues",{}).setdefault(t["id"],{}),attempt)
    stalled = sorted(t["id"] for t in eligible) if not active else []
    possible_idle = bool(stalled and stalled == ledger.get("idle"))
    ledger["idle"] = stalled
    watch = [t for t in opened if any("共享资源" in f for f in t["flags"]) or
             not t["roots"] and (t["status"]=="blocked" or
             t["flags"] or t["ask"] or t["id"] in ledger.get("issues",{}) or
             (possible_idle and t["id"] in stalled))]
    probes = {}
    if live:
        ids = [t["id"] for t in watch if t["status"] in ("in_progress","in_review","testing","blocked","todo")]
        with ThreadPoolExecutor(3) as pool:
            probes = dict(zip(ids,pool.map(probe,ids)))
    findings = []
    cycles = set()
    for t in opened:
        if t["roots"] and any(flag in t["flags"] for flag in ("循环依赖","依赖待核实","依赖已取消")):
            group = tuple(t["roots"])
            if group not in cycles:
                cycles.add(group)
                findings.append(dict(id=t["id"],action="verify",reason="核对依赖关系 · "+"、".join(group),impact=t["impact"]))
    for t in watch:
        key = t["id"]
        facts = ledger.get("issues",{}).get(key,{})
        state = probes.get(key,{})
        action, reason = guard(t,facts,state)
        if state.get("active") and not facts.get("failures") and not t["ask"] and not t["flags"] and t["status"]!="blocked":
            continue
        if "共享资源冲突" in t["flags"] and action!="stop":
            action,reason="verify","共享资源冲突，协调独占范围或错开执行"
        findings.append(dict(id=key,action=action,reason=reason,impact=t["impact"],owner=t["owner"],
                             status=t["status"],flags=t["flags"],cause=t["reason"],check_at=t["check_at"],
                             recovery=t["recovery"],next=t["next"],failures=facts.get("failures",0)))
    findings.sort(key=lambda t:(t["action"]!="stop",-t["impact"],t["id"]))
    fingerprint = hashlib.sha256(json.dumps(findings,sort_keys=True).encode()).hexdigest()
    if fingerprint != ledger.get("fingerprint"):
        ledger["fingerprint"] = fingerprint
        ledger["opinion"] = ""
        if findings and assess:
            try:
                ledger["opinion"] = assess(findings[:12])
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                ledger["opinion"] = "本轮模型分析不可用，以下为规则检查结果。"
    upcoming = now.replace(second=0,microsecond=0) + timedelta(minutes=15-now.minute%15)
    return dict(checked=now.isoformat(),next=upcoming.isoformat(),
                total=len(tasks),unfinished=len(opened),ready=len(ready),active=len(active),
                conflicts=sum(any("共享资源" in f for f in t["flags"]) for t in opened),
                idle=possible_idle,alerts=len(findings),stopped=sum(f["action"]=="stop" for f in findings),
                opinion=ledger["opinion"],items=[{k:t[k] for k in ("id","reason","action","impact")} for t in findings[:20]])


def patrol(state, assess=None):
    root = state/"health"
    root.mkdir(exist_ok=True,mode=0o700)
    failed = []
    with (root/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        batch = {}
        for config in sorted((state/"boards").glob("*/config.json")):
            cfg = {}
            folder = config.parent
            if (folder/"paused").exists():
                continue
            try:
                cfg = json.loads(config.read_text())
                source = cfg["source"]
                project = Path(cfg["project"])
                identity = source or str(project.resolve())
                if identity not in batch:
                    path = root/(hashlib.sha256(identity.encode()).hexdigest()+".json")
                    ledger = json.loads(path.read_text()) if path.exists() else {}
                    evidence = {}
                    if source:
                        rows = progress.multica(source,evidence)
                    else:
                        entries = project/"engineering/progress.json"
                        if not (project/"engineering.yaml").is_file() or entries.is_symlink() or entries.parent.is_symlink():
                            raise ValueError("Unexpected project")
                        if not entries.exists():
                            write(folder/"patrol.json",dict(missing=True,source=source,checked=progress.now()))
                            continue
                        rows = json.loads(entries.read_text()).get("tasks",[])
                        evidence = {r["id"]:r.get("board_attempt") for r in rows}
                    batch[identity] = inspect(rows,ledger,evidence,bool(source),datetime.now(timezone.utc),cfg["hours"],assess)
                    write(path,ledger)
                write(folder/"patrol.json",dict(batch[identity],source=source))
            except Exception as exc:
                failed.append([folder.name,type(exc).__name__])
                write(folder/"patrol.json",dict(error=True,checked=progress.now(),source=cfg.get("source")))
    if failed:
        raise RuntimeError(str(failed))
