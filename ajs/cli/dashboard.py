"""`ajs dashboard start|stop|status`: the local dashboard as a detached process.

Binds to 127.0.0.1 only. The pid file and the log live in the data home
(``run/dashboard.json``, ``logs/dashboard.log``). ``stop`` only stops the process
recorded in the pid file, after checking that it really is this dashboard.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, require_initialized

MARKER = "ajs.main"


def register(subparsers: Any) -> None:
    actions = group(subparsers, "dashboard", "start, stop or check the local dashboard (http://127.0.0.1)")
    start = add_parser(actions, "start", help="start in the background and print the address")
    start.add_argument("--port", type=int, default=None, help="port (default 8765)")
    start.set_defaults(func=run_start)
    add_parser(actions, "stop", help="stop the dashboard started by `ajs dashboard start`").set_defaults(func=run_stop)
    add_parser(actions, "status", help="is the dashboard running?").set_defaults(func=run_status)


def _pidfile(paths: Any) -> Path:
    return paths.run_dir / "dashboard.json"


def _read_pidfile(paths: Any) -> dict[str, Any] | None:
    try:
        return json.loads(_pidfile(paths).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _cmdline(pid: int) -> str | None:
    proc = Path(f"/proc/{pid}/cmdline")
    if proc.exists():
        try:
            return proc.read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            return None
    try:  # macOS and other systems without /proc
        out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _is_ours(info: dict[str, Any] | None) -> bool:
    if not info or not isinstance(info.get("pid"), int):
        return False
    cmd = _cmdline(info["pid"])
    return bool(cmd and MARKER in cmd)


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _responds(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url + "api/meta", timeout=timeout) as response:  # noqa: S310 - local URL only
            return response.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def run_start(args: argparse.Namespace) -> int:
    from ..config import DEFAULT_PORT, HOST

    paths = get_paths()
    require_initialized(paths)
    info = _read_pidfile(paths)
    if _is_ours(info):
        data = {"running": True, "already_running": True, **(info or {})}
        emit(args, data, f"The dashboard is already running: {info['url']}")  # type: ignore[index]
        return 0
    port = args.port or DEFAULT_PORT
    if not _port_free(port):
        fail(f"Port {port} is already in use. Try `ajs dashboard start --port {port + 1}`.")
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    paths.logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = paths.logs_dir / "dashboard.log"
    env = {**os.environ, "AJS_HOME": str(paths.home)}
    with open(log_path, "ab") as log:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            [sys.executable, "-m", MARKER, "--port", str(port)],
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
            close_fds=True,
        )
    url = f"http://{HOST}:{port}/"
    info = {"pid": process.pid, "port": port, "url": url, "log": str(log_path), "started_at": time.time()}
    _pidfile(paths).write_text(json.dumps(info), encoding="utf-8")
    deadline = time.time() + 15
    while time.time() < deadline:
        if process.poll() is not None:
            _pidfile(paths).unlink(missing_ok=True)
            fail(f"The dashboard stopped right after starting. See the log: {log_path}")
        if _responds(url):
            emit(args, {"running": True, **info}, f"Dashboard running: {url}\n(stop it with `ajs dashboard stop`)")
            return 0
        time.sleep(0.25)
    emit(args, {"running": True, "responding": False, **info}, f"Dashboard started but not answering yet: {url} (log: {log_path})")
    return 0


def run_stop(args: argparse.Namespace) -> int:
    paths = get_paths()
    info = _read_pidfile(paths)
    if info is None:
        emit(args, {"stopped": False, "running": False}, "The dashboard is not running (no pid file).")
        return 0
    if not _is_ours(info):
        _pidfile(paths).unlink(missing_ok=True)
        emit(args, {"stopped": False, "running": False, "stale_pidfile_removed": True}, "The dashboard was not running; removed the stale pid file.")
        return 0
    pid = info["pid"]
    os.kill(pid, signal.SIGTERM)
    for _ in range(40):
        if not _is_ours(info):
            break
        time.sleep(0.25)
    else:
        os.kill(pid, signal.SIGKILL)
    _pidfile(paths).unlink(missing_ok=True)
    emit(args, {"stopped": True, "pid": pid}, "Dashboard stopped.")
    return 0


def run_status(args: argparse.Namespace) -> int:
    paths = get_paths()
    info = _read_pidfile(paths)
    running = _is_ours(info)
    data = {"running": running, **(info or {})}
    if running:
        data["responding"] = _responds(info["url"])  # type: ignore[index]
        emit(args, data, f"Dashboard running: {info['url']}")  # type: ignore[index]
    else:
        emit(args, data, "The dashboard is not running. Start it with `ajs dashboard start`.")
    return 0
