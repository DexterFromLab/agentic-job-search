"""`ajs doctor`: environment and data home report. Never installs anything."""

from __future__ import annotations

import argparse
import importlib
import shutil
import subprocess
import sys
from typing import Any

from ._common import EXIT_OK, EXIT_USER_ERROR, add_parser, emit

REQUIRED = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("sqlmodel", "sqlmodel"),
    ("alembic", "alembic"),
    ("jinja2", "jinja2"),
    ("python-multipart", "multipart"),
    ("markdown-it-py", "markdown_it"),
    ("pyyaml", "yaml"),
    ("pypdf", "pypdf"),
]
OPTIONAL = [("httpx", "httpx", "tests and HTTP job-board sources"), ("playwright", "playwright", "optional browser module")]


def register(subparsers: Any) -> None:
    parser = add_parser(subparsers, "doctor", help="check Python, dependencies and the data home")
    parser.set_defaults(func=run)


def _module_version(import_name: str) -> tuple[bool, str | None]:
    try:
        module = importlib.import_module(import_name)
    except Exception:
        return False, None
    return True, getattr(module, "__version__", None) or getattr(module, "VERSION", None)


def _tool(name: str, *version_args: str) -> dict[str, Any]:
    path = shutil.which(name)
    info: dict[str, Any] = {"available": path is not None, "path": path, "version": None}
    if path and version_args:
        try:
            out = subprocess.run([path, *version_args], capture_output=True, text=True, timeout=10)
            info["version"] = (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else None
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def _data_home() -> dict[str, Any]:
    from ..config import home_source
    from ..paths import enclosing_git_worktree, resolve_home

    home = resolve_home()
    tree = enclosing_git_worktree(home)
    info: dict[str, Any] = {
        "path": str(home),
        "source": home_source(),
        "exists": home.is_dir(),
        "inside_git_repo": str(tree) if tree else None,
        "initialized": False,
        "db_revision": None,
        "db_head": None,
        "profile_ok": None,
    }
    if tree:
        return info
    from ..db import current_revision, head_revision
    from ..paths import DataPaths

    paths = DataPaths(home)
    info["initialized"] = paths.is_initialized()
    info["db_revision"] = current_revision(paths.db_file)
    try:
        info["db_head"] = head_revision()
    except Exception:
        info["db_head"] = None
    if paths.profile_file.is_file():
        from ..services.profile import validate_file

        errors, _ = validate_file(paths)
        info["profile_ok"] = not errors
        info["profile_errors"] = errors
    return info


def run(args: argparse.Namespace) -> int:
    python_ok = sys.version_info >= (3, 11)
    required = []
    for package, import_name in REQUIRED:
        ok, version = _module_version(import_name)
        required.append({"package": package, "ok": ok, "version": version})
    optional = []
    for package, import_name, purpose in OPTIONAL:
        ok, version = _module_version(import_name)
        optional.append({"package": package, "ok": ok, "version": version, "purpose": purpose})
    tools = {
        "git": _tool("git", "--version"),
        "pdflatex": _tool("pdflatex", "--version"),
        "uv": _tool("uv", "--version"),
        # The Claude Code safety hooks (.claude/hooks) run with the system `python3`.
        "python3": _tool("python3", "--version"),
    }
    home = _data_home()
    problems = []
    if not python_ok:
        problems.append(f"Python 3.11 or newer is needed (found {sys.version.split()[0]})")
    problems += [f"missing package {r['package']} (run `uv sync`)" for r in required if not r["ok"]]
    if not tools["python3"]["available"]:
        problems.append(
            "`python3` is not on PATH: the Claude Code safety hooks cannot run, so the guard is off. "
            "Install Python 3 system-wide (on Windows, use WSL2)."
        )
    if home["inside_git_repo"]:
        problems.append(f"data home {home['path']} is inside the git repository {home['inside_git_repo']}; choose another folder")
    hints = []
    if not home["initialized"] and not home["inside_git_repo"]:
        hints.append("Data home not initialized yet: run `ajs init` (or `ajs init --home PATH`).")
    elif home["db_revision"] and home["db_head"] and home["db_revision"] != home["db_head"]:
        hints.append("Database schema is older than the code: run `ajs db migrate` (a backup is a good idea first).")
    if home.get("profile_ok") is False:
        hints.append("profile.yaml has problems: run `ajs profile validate`.")
    if not tools["pdflatex"]["available"]:
        hints.append("pdflatex not found: PDF CVs will use the HTML renderer (optional).")
    data = {
        "ok": not problems,
        "python": {"version": sys.version.split()[0], "ok": python_ok, "executable": sys.executable},
        "required": required,
        "optional": optional,
        "tools": tools,
        "data_home": home,
        "problems": problems,
        "hints": hints,
    }

    def text() -> str:
        mark = lambda ok: "ok " if ok else "-- "  # noqa: E731
        lines = [f"{mark(python_ok)}Python {data['python']['version']}"]
        lines += [f"{mark(r['ok'])}{r['package']} {r['version'] or ''}".rstrip() for r in required]
        lines += [f"{mark(r['ok'])}{r['package']} (optional: {r['purpose']})" for r in optional]
        lines += [f"{mark(t['available'])}{name}" + (f" ({t['version']})" if t["version"] else "") for name, t in tools.items()]
        lines.append(f"data home: {home['path']} (from {home['source']})" + (" - initialized" if home["initialized"] else " - not initialized"))
        lines += [f"PROBLEM: {p}" for p in problems]
        lines += [f"hint: {h}" for h in hints]
        return "\n".join(lines)

    emit(args, data, text)
    return EXIT_OK if not problems else EXIT_USER_ERROR
