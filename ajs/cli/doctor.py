"""`ajs doctor`: environment and data home report. Never installs anything."""

from __future__ import annotations

import argparse
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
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
OPTIONAL = [
    ("httpx", "httpx", "tests and HTTP job-board sources"),
    ("playwright", "playwright", "browser module: form filling, PDF CVs without LaTeX"),
]
HOOKS_MIN_PYTHON = (3, 8)  # .claude/hooks run with the system `python3 -I`, before any virtual environment exists
CHROMIUM_HINT = "uv run playwright install chromium"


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


def _venv_bin_dirs() -> set[Path]:
    """Script folders of the active virtual environment (`uv run` puts .venv/bin first on PATH)."""
    prefixes = {os.environ.get("VIRTUAL_ENV") or ""}
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        prefixes.add(sys.prefix)
    dirs = set()
    for prefix in filter(None, prefixes):
        for name in ("bin", "Scripts"):
            try:
                dirs.add((Path(prefix) / name).resolve())
            except OSError:
                continue
    return dirs


def _system_python3() -> dict[str, Any]:
    """The `python3` the Claude Code hooks will run: first on PATH outside the virtual environment, 3.8 or newer."""
    skip = _venv_bin_dirs()
    entries = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        try:
            if entry and Path(entry).resolve() not in skip:
                entries.append(entry)
        except OSError:
            continue
    path = shutil.which("python3", path=os.pathsep.join(entries))
    info: dict[str, Any] = {"available": path is not None, "path": path, "version": None, "ok": False,
                            "minimum": ".".join(map(str, HOOKS_MIN_PYTHON))}
    if not path:
        return info
    try:
        out = subprocess.run(
            [path, "-I", "-c", "import sys; print('.'.join(map(str, sys.version_info[:3])))"],
            capture_output=True, text=True, timeout=10,
        )
        version = (out.stdout or "").strip().splitlines()[0] if (out.stdout or "").strip() else ""
        numbers = tuple(int(part) for part in version.split(".")[:2])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        info["error"] = "could not read its version"
        return info
    info["version"] = f"Python {version}"
    info["ok"] = len(numbers) == 2 and numbers >= HOOKS_MIN_PYTHON
    return info


def _chromium_build() -> dict[str, Any]:
    """Whether the Chromium build of the browser module is installed (Playwright itself may be)."""
    info: dict[str, Any] = {"available": False, "path": None, "error": None}
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            path = pw.chromium.executable_path
    except Exception as exc:  # noqa: BLE001 - a broken optional module is reported, never fatal
        info["error"] = (str(exc).splitlines() or [type(exc).__name__])[0][:200]
        return info
    info["path"] = path
    info["available"] = bool(path) and Path(path).is_file()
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
    playwright = next(r for r in optional if r["package"] == "playwright")
    chromium = _chromium_build() if playwright["ok"] else None
    playwright["chromium"] = chromium
    browser_ready = bool(chromium and chromium["available"])
    tools = {
        "git": _tool("git", "--version"),
        "pdflatex": _tool("pdflatex", "--version"),
        "uv": _tool("uv", "--version"),
        # The Claude Code safety hooks (.claude/hooks) run with the system `python3`, not the one in .venv.
        "python3": _system_python3(),
    }
    home = _data_home()
    problems = []
    if not python_ok:
        problems.append(f"Python 3.11 or newer is needed (found {sys.version.split()[0]})")
    problems += [f"missing package {r['package']} (run `uv sync`)" for r in required if not r["ok"]]
    if not tools["python3"]["available"]:
        problems.append(
            "no system `python3` on PATH (outside the project's .venv): the Claude Code safety hooks cannot run, "
            "so the guard is off. Install Python 3 system-wide (on Windows, use WSL2)."
        )
    elif not tools["python3"]["ok"]:
        problems.append(
            f"the system `python3` ({tools['python3']['path']}, {tools['python3']['version'] or 'unknown version'}) "
            f"is too old for the Claude Code safety hooks: they need Python {tools['python3']['minimum']} or newer. "
            "Install a newer Python 3 system-wide."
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
    if playwright["ok"] and not browser_ready:
        hints.append(f"The browser module is installed but its Chromium build is missing: run `{CHROMIUM_HINT}`.")
    if not tools["pdflatex"]["available"]:
        if browser_ready:
            hints.append("pdflatex not found (optional): PDF CVs are printed with the browser module (Chromium) instead.")
        else:
            hints.append(
                "pdflatex not found (optional). For PDF CVs: install LaTeX, or install the browser module "
                f"(`uv sync --extra browser` and `{CHROMIUM_HINT}`) and render again, or open the HTML CV in a browser, "
                "Print → Save as PDF, and register it with `ajs cv attach-pdf VERSION FILE`."
            )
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
        for r in optional:
            lines.append(f"{mark(r['ok'])}{r['package']} (optional: {r['purpose']})")
            if r.get("chromium") is not None:
                lines.append(f"{mark(browser_ready)}chromium build for the browser module"
                             + ("" if browser_ready else f" (missing: `{CHROMIUM_HINT}`)"))
        lines += [f"{mark(t.get('ok', t['available']))}{name}" + (f" ({t['version']})" if t["version"] else "") for name, t in tools.items()]
        lines.append(f"data home: {home['path']} (from {home['source']})" + (" - initialized" if home["initialized"] else " - not initialized"))
        lines += [f"PROBLEM: {p}" for p in problems]
        lines += [f"hint: {h}" for h in hints]
        return "\n".join(lines)

    emit(args, data, text)
    return EXIT_OK if not problems else EXIT_USER_ERROR
