"""SessionStart hook (.claude/hooks/session_start.py) and the brief it prints (ajs.brief).

The hook runs as a subprocess with a bare interpreter (``-I -S``: no site-packages),
like a system ``python3`` before ``uv sync``. The database is built with raw SQL that
uses the contract's table and column names, so these tests do not depend on the ORM.
All data is fictional.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ajs.brief import MAX_BYTES, brief_json, build_brief, render_brief
from ajs.paths import DataPaths

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".claude" / "hooks" / "session_start.py"

PROFILE = """\
schema_version: 1
candidate: {display_name: "Alex Example", conversation_language: "pl", document_languages: [en], timezone: "Europe/Berlin"}
policies:
  autonomy: prepare_only  # prepare_only | fill_forms | submit_with_approval
onboarding: {completed: true, completed_at: null, steps_done: []}
"""

SCHEMA = """
CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE offers (id INTEGER PRIMARY KEY, company_id INTEGER, title TEXT NOT NULL);
CREATE TABLE applications (id INTEGER PRIMARY KEY, offer_id INTEGER, status TEXT NOT NULL,
    next_action TEXT, next_action_at DATETIME, created_at DATETIME);
CREATE TABLE interviews (id INTEGER PRIMARY KEY, application_id INTEGER, scheduled_at DATETIME NOT NULL,
    kind TEXT, format TEXT, duration_min INTEGER);
CREATE TABLE decisions (id INTEGER PRIMARY KEY, question TEXT NOT NULL, status TEXT NOT NULL, created_at DATETIME);
CREATE TABLE application_packages (id INTEGER PRIMARY KEY, application_id INTEGER, package_hash TEXT,
    created_at DATETIME, superseded_at DATETIME);
CREATE TABLE approvals (id INTEGER PRIMARY KEY, package_id INTEGER, package_hash TEXT, scope TEXT,
    approved_at DATETIME, approved_via TEXT, consumed_at DATETIME, revoked_at DATETIME);
CREATE TABLE local_rules (id INTEGER PRIMARY KEY, kind TEXT, text TEXT, reason TEXT, status TEXT,
    review_at DATETIME, created_at DATETIME);
CREATE TABLE session_notes (id INTEGER PRIMARY KEY, created_at DATETIME, summary TEXT, next_steps TEXT,
    open_items TEXT);
"""


def _ts(delta: timedelta) -> str:
    """UTC wall time in the format SQLAlchemy stores in SQLite."""
    return (datetime.now(timezone.utc) + delta).strftime("%Y-%m-%d %H:%M:%S.%f")


def _make_home(root: Path, *, schema: str = SCHEMA, seed: bool = True) -> DataPaths:
    paths = DataPaths(root / "data-home")
    paths.profile_dir.mkdir(parents=True)
    paths.state_dir.mkdir(parents=True)
    paths.profile_file.write_text(PROFILE, encoding="utf-8")
    con = sqlite3.connect(paths.db_file)
    con.executescript(schema)
    if seed:
        day = timedelta(days=1)
        con.executescript(
            """
            INSERT INTO companies VALUES (1, 'Acme Robotics');
            INSERT INTO offers VALUES (1, 1, 'Robotics Engineer'), (2, 1, 'Backend Engineer');
            """
        )
        con.executemany(
            "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, 1, "applied", "Follow up with the recruiter", _ts(-3 * day), _ts(-10 * day)),
                (2, 2, "screening", None, None, _ts(-8 * day)),
                (3, 1, "draft", None, None, _ts(-1 * day)),
                (4, 2, "rejected", "Ask for feedback", _ts(-5 * day), _ts(-20 * day)),
                (5, 2, "draft", None, None, _ts(-1 * day)),
            ],
        )
        con.executemany(
            "INSERT INTO interviews VALUES (?, ?, ?, ?, ?, ?)",
            [(1, 2, _ts(2 * day), "technical", None, None), (2, 2, _ts(10 * day), "final", None, None),
             (3, 1, _ts(-1 * day), "screening", None, None)],
        )
        con.executemany(
            "INSERT INTO decisions VALUES (?, ?, ?, ?)",
            [(1, "Czy aplikować do Acme Robotics teraz?", "pending", _ts(-2 * day)),
             (2, "Which CV track for the backend role?", "pending", _ts(-1 * day)),
             (3, "Old question", "answered", _ts(-9 * day))],
        )
        con.executemany(
            "INSERT INTO application_packages VALUES (?, ?, ?, ?, ?)",
            [(1, 3, "h1", _ts(-day), None), (2, 5, "h2", _ts(-day), None), (3, 3, "h0", _ts(-2 * day), _ts(-day))],
        )
        con.execute("INSERT INTO approvals VALUES (1, 2, 'h2', 'user_submits', ?, 'dashboard', NULL, NULL)", (_ts(-day),))
        con.executemany(
            "INSERT INTO local_rules VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(1, "preference", "No on-call roles", "Said in onboarding", "active", None, _ts(-9 * day)),
             (2, "policy", "Skip agencies until January", "User correction", "active", _ts(-day), _ts(-9 * day)),
             (3, "lesson", "Retired rule text", "x", "retired", None, _ts(-9 * day))],
        )
        con.executemany(
            "INSERT INTO session_notes VALUES (?, ?, ?, ?, ?)",
            [(1, _ts(-3 * day), "Older note", None, None),
             (2, _ts(-day), "Reviewed 12 new offers", "Prepare the interview brief", "[]")],
        )
    con.commit()
    con.close()
    return paths


def _run_hook(home: Path, project: Path = REPO_ROOT):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AJS_", "PYTHON"))}
    env.update({"CLAUDE_PROJECT_DIR": str(project), "AJS_HOME": str(home), "AJS_TZ": "Europe/Berlin"})
    started = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-I", "-S", str(HOOK)],
        input=json.dumps({"session_id": "test", "hook_event_name": "SessionStart", "source": "startup"}),
        capture_output=True, text=True, env=env, timeout=20,
    )
    return proc, time.monotonic() - started


def _check_protocol(proc) -> str:
    assert proc.returncode == 0, proc.stderr
    assert len(proc.stdout.encode("utf-8")) <= MAX_BYTES + 1  # + trailing newline from print()
    return proc.stdout


def test_no_data_home(tmp_path: Path) -> None:
    proc, elapsed = _run_hook(tmp_path / "missing-home")
    out = _check_protocol(proc)
    assert "No candidate profile exists yet (first run)" in out
    assert "The onboarding skill covers first-run setup" in out
    assert elapsed < 3


def test_not_initialized(tmp_path: Path) -> None:
    (tmp_path / "home").mkdir()
    out = _check_protocol(_run_hook(tmp_path / "home")[0])
    assert "No candidate profile exists yet (first run). The onboarding skill covers first-run setup." in out
    assert "missing: profile/profile.yaml, state/ajs.db" in out
    assert "Python environment:" in out


def test_ready_brief(tmp_path: Path) -> None:
    paths = _make_home(tmp_path)
    digest = hashlib.sha256(paths.db_file.read_bytes()).hexdigest()
    proc, elapsed = _run_hook(paths.home)
    out = _check_protocol(proc)
    assert elapsed < 3
    assert "(initialized)" in out
    assert "conversation language pl; autonomy prepare_only; onboarding completed" in out
    assert "Applications: 5 (draft 2, applied 1, screening 1, rejected 1); open 2." in out
    assert "Pending decisions for the user: 2 — #1 Czy aplikować do Acme Robotics teraz?; #2 Which CV track" in out
    assert "Packages waiting for the user's approval in the dashboard: 1 (applications #3); approved, not yet submitted: 1." in out
    assert "Dashboard: not running; offer `uv run ajs dashboard start`" in out
    assert "Overdue next actions: 1 — application #1 (Acme Robotics): Follow up with the recruiter" in out
    assert "Interviews in the next 7 days: 1 — " in out and "application #2 (Acme Robotics, technical)" in out
    assert "Active local rules: 2 — #1 [preference] No on-call roles; #2 [policy] Skip agencies until January" in out
    assert "Local rules due for review (review date passed): #2." in out
    assert "Last session note (" in out and "Reviewed 12 new offers. Next steps: Prepare the interview brief" in out
    assert "Retired rule text" not in out and "Ask for feedback" not in out
    assert hashlib.sha256(paths.db_file.read_bytes()).hexdigest() == digest  # read-only
    assert not list(paths.state_dir.glob("ajs.db-*"))


def test_older_schema_is_tolerated(tmp_path: Path) -> None:
    schema = "CREATE TABLE applications (id INTEGER PRIMARY KEY, offer_id INTEGER, status TEXT);"
    paths = _make_home(tmp_path, schema=schema, seed=False)
    out = _check_protocol(_run_hook(paths.home)[0])
    assert "Applications: none yet." in out
    assert "Not available in this database (older schema or missing tables): decisions, approvals" in out


def test_corrupt_database_does_not_break_the_session(tmp_path: Path) -> None:
    paths = _make_home(tmp_path, seed=False)
    paths.db_file.write_bytes(b"this is not a database" * 50)
    out = _check_protocol(_run_hook(paths.home)[0])
    assert "Not available in this database" in out


def test_large_state_stays_under_limit(tmp_path: Path) -> None:
    paths = _make_home(tmp_path, seed=False)
    con = sqlite3.connect(paths.db_file)
    long = "ąę " + "very long question about the Acme Robotics offer " * 8
    con.executemany(
        "INSERT INTO decisions (question, status, created_at) VALUES (?, 'pending', ?)",
        [(long, _ts(timedelta(minutes=-i))) for i in range(40)],
    )
    con.executemany(
        "INSERT INTO local_rules (kind, text, reason, status) VALUES ('lesson', ?, 'x', 'active')",
        [(long,) for _ in range(30)],
    )
    con.execute("INSERT INTO session_notes (created_at, summary, next_steps) VALUES (?, ?, ?)", (_ts(timedelta()), long, long))
    con.commit()
    con.close()
    out = _check_protocol(_run_hook(paths.home)[0])
    assert "Pending decisions for the user: 40" in out
    assert "Active local rules: 30" in out


def test_fallback_when_package_missing(tmp_path: Path) -> None:
    proc, _ = _run_hook(tmp_path / "home", project=tmp_path)
    assert proc.returncode == 0
    assert proc.stdout.startswith("Agentic Job Search: the session brief is unavailable")
    assert proc.stdout.count("\n") == 1


def test_build_brief_reports_missing_venv_and_is_json_safe(tmp_path: Path) -> None:
    paths = _make_home(tmp_path)
    brief = build_brief(paths, repo_root=tmp_path)  # tmp_path has no .venv
    assert brief["state"] == "ready" and brief["venv"] is False
    assert "not installed yet (.venv missing)" in render_brief(brief)
    json.dumps(brief_json(brief))


def test_render_is_capped_in_bytes(tmp_path: Path) -> None:
    paths = _make_home(tmp_path)
    brief = build_brief(paths, repo_root=REPO_ROOT)
    brief["warnings"] = ["ż" * 3000]
    assert len(render_brief(brief).encode("utf-8")) <= MAX_BYTES


@pytest.mark.parametrize("state", ["no_data_home", "not_initialized", "ready"])
def test_states(tmp_path: Path, state: str) -> None:
    if state == "ready":
        paths = _make_home(tmp_path)
    else:
        paths = DataPaths(tmp_path / "home")
        if state == "not_initialized":
            paths.home.mkdir()
    assert build_brief(paths, repo_root=REPO_ROOT)["state"] == state


def test_brief_shows_a_running_dashboard(tmp_path: Path) -> None:
    import json as _json
    import os as _os

    from ajs.brief import build_brief, render_brief

    paths = _make_home(tmp_path)
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    (paths.run_dir / "dashboard.json").write_text(
        _json.dumps({"pid": _os.getpid(), "url": "http://127.0.0.1:8765"}), encoding="utf-8"
    )
    out = render_brief(build_brief(paths, repo_root=REPO_ROOT))
    assert "Dashboard: running at http://127.0.0.1:8765." in out
