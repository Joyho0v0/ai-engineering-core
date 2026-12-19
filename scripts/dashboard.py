"""Serve only the static board and a field-limited project snapshot over loopback."""
import argparse
import fcntl
import hashlib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from uuid import UUID

import progress

ASSETS = Path(__file__).resolve().parent / "board"


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        json.dump(data, out, ensure_ascii=False)
    os.replace(out.name, path)


def serve(folder):
    cfg = json.loads((folder / "config.json").read_text())
    token = secrets.token_urlsafe()
    root = Path(cfg["project"])
    source = cfg["source"]
    cache = {"loading": True}
    last_view = time.monotonic()
    initialized = threading.Event()

    def refresh():
        nonlocal cache
        while True:
            try:
                cache = progress.snapshot(root, source, cfg["hours"])
            except Exception as error:
                cache = {**cache, "loading": False, "error": type(error).__name__}
            initialized.set()
            time.sleep(90 if source else 10)
            while time.monotonic() - last_view > 180:
                time.sleep(3)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal last_view
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self.send_error(403)
            route = self.path.split("?", 1)[0]
            prefix = "/" + cfg["link"] + "/"
            if not route.startswith(prefix):
                return self.send_error(404)
            route = route[len(prefix)-1:]
            files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                     "/style.css": ("style.css", "text/css")}
            if route in files:
                name, mime = files[route]
                body = (ASSETS / name).read_bytes()
            elif route == "/example.json":
                mime = "application/json"
                demo = json.loads((ASSETS / "example-source.json").read_text())
                demo["milestones"] = progress.milestones(demo)
                for row in demo["tasks"]:
                    row.setdefault("updated", "2026-06-21T02:00:00+00:00")
                demo["tasks"] = progress.analyze(demo["tasks"], datetime(2026, 6, 21, 6, tzinfo=timezone.utc), 24)
                body = json.dumps(demo, ensure_ascii=False).encode()
            elif route == "/progress.json":
                last_view = time.monotonic()
                view = cache.copy()
                report = folder / "patrol.json"
                if (folder / "paused").exists():
                    view["patrol"] = {"paused": True}
                elif report.exists():
                    try:
                        health = json.loads(report.read_text())
                        if health.get("source") == source:
                            view["patrol"] = health
                    except (ValueError, OSError):
                        view["patrol"] = {"error": True}
                mime, body = "application/json", json.dumps(view, ensure_ascii=False).encode()
            elif route == "/health":
                mime, body = "text/plain", b"engineering-board"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/" + cfg["link"] + "/stop" or self.headers.get("X-Board-Control") != token:
                return self.send_error(403)
            self.send_response(204)
            self.end_headers()
            threading.Thread(target=server.shutdown).start()

    with ThreadingHTTPServer(("127.0.0.1", cfg["port"]), Handler) as server:
        port = server.server_port
        threading.Thread(target=refresh, daemon=True).start()
        if not source:
            initialized.wait(timeout=1)
        write(folder / "live.json", {"url": f"http://127.0.0.1:{port}/{cfg['link']}/", "token": token})
        server.serve_forever()


def control(live, stop=False):
    try:
        info = json.loads(live.read_text())
        url = info["url"]
        req = urllib.request.Request(url + ("stop" if stop else "health"),
                                     headers={"X-Board-Control": info["token"]} if stop else {},
                                     method="POST" if stop else "GET")
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=2) as res:
            if (stop and res.status == 204) or res.read() == b"engineering-board":
                return url
    except (OSError, ValueError):
        pass


def launch(args):
    root = args.project.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a project directory")
    key = hashlib.sha256(os.fsencode(root)).hexdigest()[:24]
    folder = args.state.resolve() / "boards" / key
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    live, settings = folder / "live.json", folder / "config.json"
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "stop":
            if control(live, True):
                for _ in range(30):
                    if not control(live):
                        break
                    time.sleep(.05)
                live.unlink(missing_ok=True)
            print("Board stopped or already offline")
            return
        if not (root / "engineering.yaml").is_file():
            raise ValueError("Initialize the project first or start with --release")
        old = json.loads(settings.read_text()) if settings.exists() else {}
        source = args.multica or (None if args.local else old.get("source"))
        cfg = dict(project=str(root), source=source, hours=args.stale_hours if args.stale_hours is not None else old.get("hours", 24),
                   port=args.port if args.port is not None else old.get("port", 0),
                   link=old.get("link") or secrets.token_urlsafe(16))
        if cfg["hours"] <= 0 or not 0 <= cfg["port"] <= 65535:
            raise ValueError("Expected positive stale hours and a valid port")
        url = control(live)
        if url and cfg != old:
            raise ValueError("Stop the running board before changing its source or port")
        if not url:
            live.unlink(missing_ok=True)
            write(settings, cfg)
            with (folder / "server.log").open("w") as log:
                proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(folder)],
                                        cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        start_new_session=True)
            for _ in range(80):
                if proc.poll() is not None:
                    break
                if live.exists() and (url := control(live)):
                    break
                time.sleep(.05)
            if not url:
                raise ValueError(f"Board startup failed. See {folder / 'server.log'}")
        print("Project board:", url, flush=True)
    if args.run:
        if args.run[0] != "--" or len(args.run) < 2:
            raise ValueError("Use -- followed by the project command")
        os.chdir(root)
        os.execvp(args.run[1], args.run[1:])


def register(sub):
    for name in ("start", "stop"):
        p = sub.add_parser(name, help=f"{name.title()} the project progress board")
        p.add_argument("--project", type=Path, default=Path.cwd())
        p.set_defaults(handler=launch)
        if name == "start":
            p.add_argument("--port", type=int)
            p.add_argument("--stale-hours", type=int)
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--multica", type=lambda s: str(UUID(s)), help="Read issues from this project UUID")
            mode.add_argument("--local", action="store_true", help="Use engineering/progress.json")
            p.add_argument("--release", help="Initialize a new project before starting the board")
            p.add_argument("--project-id")
            p.add_argument("run", nargs=argparse.REMAINDER, help="Optionally run the project command after --")


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
