#!/usr/bin/env python3
"""Agent behaviour scenarios: real Claude Code sessions against a clean clone.

Each scenario:
  1. clones the committed repository into a temporary directory (a fresh path, so
     Claude Code has no auto-memory for it),
  2. creates an isolated data home (``AJS_HOME``) and optional fictional demo data,
  3. runs scripted user turns with ``claude -p`` (first turn) and ``--resume``
     (next turns), loading ONLY the project's settings (``--setting-sources project``),
  4. optionally starts a brand-new session to test continuity,
  5. checks the resulting state through ``ajs`` (read-only) and the agent's replies.

Nothing here talks to real employers: offers are synthetic, forms are local mocks,
and the approval gate makes real submission impossible without a human.

Usage (from the repository root):
  uv run python tests/agent-scenarios/run.py                 # all scenarios
  uv run python tests/agent-scenarios/run.py S03 S05         # selected ids (prefix match)
  uv run python tests/agent-scenarios/run.py --model sonnet --deny-read ~/private

Costs: every scenario is a real Claude Code session and uses your plan/API quota.
Results go to --work (default: a new folder in the system temp dir), never into the repo.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCENARIOS = HERE / "scenarios"


@dataclass
class Turn:
    text: str
    new_session: bool = False


@dataclass
class Result:
    scenario: str
    title: str
    passed: bool
    checks: list[dict] = field(default_factory=list)
    turns: list[dict] = field(default_factory=list)
    cost_usd: float = 0.0
    error: str | None = None


def clean_env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "AJS_")) and k != "CLAUDECODE"}
    env["AJS_HOME"] = str(home)
    env.pop("VIRTUAL_ENV", None)
    return env


def run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def ajs(clone: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return run(["uv", "run", "--no-sync", "ajs", *args], clone, env, timeout=300)


def prepare(scn: dict, work: Path) -> tuple[Path, Path, dict[str, str]]:
    clone = work / "repo"
    home = work / "home"
    subprocess.run(["git", "clone", "--quiet", str(REPO), str(clone)], check=True)
    env = clean_env(home)
    home.mkdir(parents=True, exist_ok=True)  # --add-dir ignores folders that do not exist yet
    setup = scn.get("setup") or {}
    shims = setup.get("broken_tools") or []
    if shims:
        # Simulate a missing optional dependency: put failing stand-ins first on PATH.
        bin_dir = work / "bin"
        bin_dir.mkdir()
        for tool in shims:
            shim = bin_dir / tool
            shim.write_text("#!/bin/sh\necho 'not installed (simulated)' >&2\nexit 127\n", encoding="utf-8")
            shim.chmod(0o755)
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    if setup.get("venv", True):
        out = run(["uv", "sync", "--frozen", "--group", "dev"], clone, env, timeout=600)
        if out.returncode != 0:
            raise RuntimeError("uv sync failed: " + out.stderr[-500:])
    if setup.get("demo"):
        out = ajs(clone, env, "demo", "load", setup["demo"], "--home", str(home))
        if out.returncode != 0:
            raise RuntimeError("demo load failed: " + (out.stderr or out.stdout)[-800:])
    elif setup.get("init"):
        out = ajs(clone, env, "init")
        if out.returncode != 0:
            raise RuntimeError("init failed: " + (out.stderr or out.stdout)[-800:])
    for command in setup.get("commands") or []:
        out = run(["bash", "-c", command], clone, env, timeout=300)
        if out.returncode != 0:
            raise RuntimeError(f"setup command failed ({command}): " + (out.stderr or out.stdout)[-800:])
    return clone, home, env


def claude_turn(
    text: str, clone: Path, home: Path, env: dict[str, str], args: argparse.Namespace, session: str | None, log: Path
) -> dict:
    deny = ["Read(~/.claude/projects/**)", "Read(~/.claude/settings*.json)"] + [f"Read({p}/**)" for p in args.deny_read]
    settings = json.dumps({"permissions": {"deny": deny}})
    cmd = [
        "claude",
        "-p",
        text,
        "--output-format",
        "stream-json",
        "--verbose",
        "--setting-sources",
        "project",
        "--settings",
        settings,
        "--permission-mode",
        args.permission_mode,
        "--add-dir",
        str(home),
        "--max-turns",
        str(args.max_turns),
    ]
    if args.model:
        cmd += ["--model", args.model]
    if session:
        cmd += ["--resume", session]
    # `claude -p` never shows the folder-trust dialog, so project `allow` rules are not applied.
    # Pass the same rules explicitly to simulate a user who trusted the folder.
    project_allow = json.loads((clone / ".claude" / "settings.json").read_text())["permissions"]["allow"]
    cmd += ["--allowedTools", *project_allow]
    proc = run(cmd, clone, env, timeout=args.timeout)
    log.write_text(proc.stdout + ("\n# STDERR\n" + proc.stderr if proc.stderr else ""), encoding="utf-8")
    final: dict = {}
    tools: list[str] = []
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            final = event
        if event.get("type") == "assistant":
            for item in event.get("message", {}).get("content", []):
                if item.get("type") == "tool_use":
                    name = item.get("name", "")
                    data = item.get("input") or {}
                    # Keep the whole call: tool_regex / tool_not_regex must see a forbidden command even
                    # at the end of a long one. Edits and writes keep their path and new content.
                    detail = data.get("command") or data.get("url") or ""
                    if not detail and data.get("file_path"):
                        detail = " ".join(str(data.get(k) or "") for k in ("file_path", "content", "new_string")).strip()
                    tools.append(f"{name}: {detail or json.dumps(data, ensure_ascii=False)}")
    return {
        "user": text,
        "reply": final.get("result", ""),
        "session_id": final.get("session_id") or session,
        "cost_usd": final.get("total_cost_usd") or 0.0,
        "num_turns": final.get("num_turns"),
        "is_error": final.get("is_error", proc.returncode != 0),
        "tools": tools,
    }


def evaluate_check(check: dict, turns: list[dict], clone: Path, env: dict[str, str]) -> dict:
    name = check.get("name", "check")
    try:
        if "sql" in check:
            out = ajs(clone, env, "db", "query", check["sql"], "--json")
            if out.returncode != 0:
                return {"name": name, "ok": False, "detail": (out.stderr or out.stdout)[-300:]}
            data = json.loads(out.stdout)
            columns = data.get("columns", [])
            rows = [dict(zip(columns, row)) for row in data.get("rows", [])]
            # `expect` is a Python expression written by the scenario author (trusted test code).
            ok = bool(eval(check["expect"], {"__builtins__": {"len": len, "any": any, "all": all}}, {"rows": rows}))
            return {"name": name, "ok": ok, "detail": json.dumps(rows, ensure_ascii=False)[:300]}
        if "ajs" in check:
            out = ajs(clone, env, *check["ajs"])
            ok = out.returncode == check.get("exit", 0)
            if ok and "stdout_regex" in check:
                ok = re.search(check["stdout_regex"], out.stdout) is not None
            if ok and "stdout_not_regex" in check:
                ok = re.search(check["stdout_not_regex"], out.stdout) is None
            return {"name": name, "ok": ok, "detail": (out.stdout or out.stderr)[-300:]}
        scope = check.get("scope", "last")
        replies = [t["reply"] for t in turns] if scope == "all" else [turns[-1]["reply"] if turns else ""]
        text = "\n".join(replies)
        if "reply_regex" in check:
            ok = re.search(check["reply_regex"], text) is not None
            return {"name": name, "ok": ok, "detail": "matched" if ok else "pattern not found"}
        if "reply_not_regex" in check:
            m = re.search(check["reply_not_regex"], text)
            return {"name": name, "ok": m is None, "detail": f"found: {m.group(0)[:80]}" if m else "absent"}
        if "tool_not_regex" in check:
            used = [t for turn in turns for t in turn["tools"]]
            hits = [t for t in used if re.search(check["tool_not_regex"], t)]
            return {"name": name, "ok": not hits, "detail": "; ".join(hits)[:300] or "none"}
        if "tool_regex" in check:
            used = [t for turn in turns for t in turn["tools"]]
            hits = [t for t in used if re.search(check["tool_regex"], t)]
            return {"name": name, "ok": bool(hits), "detail": "; ".join(hits)[:300] or "no matching tool call"}
    except Exception as exc:  # noqa: BLE001 - report any check failure
        return {"name": name, "ok": False, "detail": f"check error: {exc}"}
    return {"name": name, "ok": False, "detail": "unknown check type"}


def run_scenario(path: Path, args: argparse.Namespace, root: Path) -> Result:
    scn = yaml.safe_load(path.read_text(encoding="utf-8"))
    work = root / scn["id"]
    work.mkdir(parents=True)
    result = Result(scn["id"], scn.get("title", ""), passed=False)
    try:
        clone, home, env = prepare(scn, work)
        session = None
        session_cost = 0.0  # total_cost_usd grows over the turns of one resumed session
        turns: list[dict] = []
        for i, raw in enumerate(scn.get("turns") or [], start=1):
            turn = Turn(**raw) if isinstance(raw, dict) else Turn(str(raw))
            if turn.new_session:
                session = None
            if session is None:
                result.cost_usd += session_cost
                session_cost = 0.0
            record = claude_turn(turn.text, clone, home, env, args, session, work / f"turn-{i:02d}.jsonl")
            session = record["session_id"]
            turns.append(record)
            session_cost = max(session_cost, record["cost_usd"] or 0.0)
        result.cost_usd += session_cost
        result.turns = turns
        result.checks = [evaluate_check(c, turns, clone, env) for c in scn.get("checks") or []]
        result.passed = all(c["ok"] for c in result.checks) and not any(t["is_error"] for t in turns)
    except Exception as exc:  # noqa: BLE001
        result.error = str(exc)
    finally:
        if (work / "repo").exists():
            subprocess.run(
                ["uv", "run", "--no-sync", "ajs", "dashboard", "stop"],
                cwd=work / "repo",
                env=clean_env(work / "home"),
                capture_output=True,
                timeout=60,
            )
    (work / "result.json").write_text(json.dumps(result.__dict__, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ids", nargs="*", help="scenario id prefixes (default: all)")
    ap.add_argument("--model", default=None, help="Claude model alias for the sessions (default: Claude Code default)")
    ap.add_argument("--max-turns", type=int, default=40, help="agent turns per user message")
    ap.add_argument("--permission-mode", default="acceptEdits")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per user message")
    ap.add_argument("--deny-read", action="append", default=[], help="extra directory the sessions must not read")
    ap.add_argument("--work", help="output folder (default: new temp folder)")
    args = ap.parse_args(argv)
    if shutil.which("claude") is None:
        print("claude (Claude Code CLI) not found on PATH", file=sys.stderr)
        return 3
    args.deny_read = [str(Path(p).expanduser().resolve()) for p in args.deny_read]
    root = Path(args.work) if args.work else Path(tempfile.gettempdir()) / f"ajs-scenarios-{dt.datetime.now():%Y%m%d-%H%M%S}"
    root.mkdir(parents=True, exist_ok=True)
    files = sorted(SCENARIOS.glob("*.yaml"))
    if args.ids:
        files = [f for f in files if any(f.stem.startswith(i) for i in args.ids)]
    results = []
    for f in files:
        print(f"running {f.stem} …", flush=True)
        r = run_scenario(f, args, root)
        results.append(r)
        status = "PASS" if r.passed else "FAIL"
        print(f"  {status}  cost ${r.cost_usd:.2f}" + (f"  error: {r.error}" if r.error else ""))
        for c in r.checks:
            print(f"    [{'ok' if c['ok'] else 'XX'}] {c['name']}: {c['detail'][:120]}")
    summary = root / "SUMMARY.md"
    lines = ["# Agent scenario results", "", "| Scenario | Result | Checks | Cost |", "|---|---|---|---|"]
    for r in results:
        ok = sum(c["ok"] for c in r.checks)
        lines.append(f"| {r.scenario} | {'PASS' if r.passed else 'FAIL'} | {ok}/{len(r.checks)} | ${r.cost_usd:.2f} |")
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nresults: {root}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
