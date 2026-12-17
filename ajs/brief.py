"""Compact session brief (stdlib only).

Used by the Claude Code SessionStart hook (``.claude/hooks/session_start.py``),
which runs with the system ``python3`` before the virtual environment exists,
and by ``ajs status --brief``.

* The state database is opened through a read-only SQLite URI (``mode=ro``).
* The profile is read with a few regular expressions (no YAML parser needed).
* Every section tolerates an older or partial schema: a failing query marks the
  section as unavailable instead of failing the whole brief.
* The rendered text states facts (it is injected into the agent's context);
  it stays under ``MAX_BYTES``.

Kept compatible with Python 3.8+ because hooks use whatever ``python3`` the
user has on PATH.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ajs.paths import REPO_ROOT, DataPaths, data_paths, enclosing_git_worktree

MAX_BYTES = 2000
OPEN_STATUSES = ("applied", "responded", "screening", "technical", "final", "offer")
CLOSED_STATUSES = ("accepted", "rejected", "withdrawn", "ghosted")
STATUS_ORDER = ("draft",) + OPEN_STATUSES + CLOSED_STATUSES
UPCOMING_DAYS = 7

# The database stores datetimes in UTC; values without an offset are UTC too.
_NAIVE_IS_UTC = True


# --------------------------------------------------------------------------- helpers


def _clip(value: object, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: max(limit - 1, 1)].rstrip() + "…"


def _display_path(path: Path) -> str:
    home = str(Path.home())
    text = str(path)
    if text == home:
        return "~"
    if text.startswith(home + os.sep):
        return "~" + text[len(home):]
    return text


def _local_zone(profile_text: str = ""):
    """AJS_TZ, then profile candidate.timezone, then the system zone (None)."""
    name = os.environ.get("AJS_TZ", "").strip()
    if not name and profile_text:
        m = re.search(r"\btimezone:\s*[\"']?([A-Za-z_]+(?:/[A-Za-z0-9_+\-]+)*)", profile_text)
        name = m.group(1) if m else ""
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo  # Python 3.9+

        return ZoneInfo(name)
    except Exception:
        return None


def _parse_dt(value: object):
    """Parse a stored datetime into an aware UTC datetime (None when unparseable)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        if not text:
            return None
        # Python < 3.11 accepts at most 6 fractional digits.
        text = re.sub(r"(\.\d{6})\d+", r"\1", text)
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            try:
                dt = datetime.fromisoformat(text[:10])
            except ValueError:
                return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc) if _NAIVE_IS_UTC else dt.astimezone()
    return dt.astimezone(timezone.utc)


def _fmt_local(dt, zone, with_time: bool = True) -> str:
    local = dt.astimezone(zone) if zone is not None else dt.astimezone()
    return local.strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")


def _read_profile(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {"readable": False}

    def scalar(pattern: str):
        m = re.search(pattern, text, re.MULTILINE)
        return m.group(1).strip() if m else None

    language = scalar(r"\bconversation_language:\s*[\"']?([A-Za-z][A-Za-z_\-]*)") or scalar(
        r"^\s*language:\s*[\"']?([A-Za-z][A-Za-z_\-]*)"
    )
    autonomy = scalar(r"\bautonomy:\s*[\"']?(prepare_only|fill_forms|submit_with_approval)\b")
    onboarding = None
    m = re.search(r"^onboarding:", text, re.MULTILINE)
    if m:
        c = re.search(r"\bcompleted:\s*(true|false|yes|no)\b", text[m.end(): m.end() + 400], re.IGNORECASE)
        if c:
            onboarding = c.group(1).lower() in ("true", "yes")
    return {"readable": True, "language": language, "autonomy": autonomy, "onboarding_completed": onboarding, "_text": text}


def _connect_ro(db_file: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_file.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _first_ok(conn: sqlite3.Connection, queries, params=()):
    """Run the first query that works on this schema (newest first)."""
    error = None
    for sql in queries:
        try:
            return conn.execute(sql, params).fetchall()
        except sqlite3.Error as exc:  # missing table/column in an older schema
            error = exc
    raise error  # type: ignore[misc]


# --------------------------------------------------------------------------- sections

_COMPANY_JOIN = (
    "LEFT JOIN offers o ON o.id = a.offer_id LEFT JOIN companies c ON c.id = o.company_id"
)


def _applications(conn, now):
    rows = conn.execute("SELECT status, COUNT(*) FROM applications GROUP BY status").fetchall()
    by_status = {str(r[0]): int(r[1]) for r in rows}
    return {
        "by_status": by_status,
        "total": sum(by_status.values()),
        "open": sum(n for s, n in by_status.items() if s in OPEN_STATUSES),
    }


def _decisions(conn, now):
    count = conn.execute("SELECT COUNT(*) FROM decisions WHERE status = 'pending'").fetchone()[0]
    rows = _first_ok(
        conn,
        [
            "SELECT id, question FROM decisions WHERE status = 'pending' ORDER BY created_at, id LIMIT 5",
            "SELECT id, question FROM decisions WHERE status = 'pending' ORDER BY id LIMIT 5",
        ],
    )
    return {"pending": int(count), "top": [{"id": r[0], "question": r[1]} for r in rows]}


def _approvals(conn, now):
    waiting = _first_ok(
        conn,
        [
            # Current package of a draft application with no valid approval yet.
            "SELECT p.id, p.application_id FROM application_packages p "
            "JOIN applications a ON a.id = p.application_id "
            "WHERE p.superseded_at IS NULL AND a.status = 'draft' "
            "AND NOT EXISTS (SELECT 1 FROM approvals ap WHERE ap.package_id = p.id "
            "AND ap.package_hash = p.package_hash AND ap.revoked_at IS NULL) "
            "ORDER BY p.created_at, p.id",
            "SELECT p.id, p.application_id FROM application_packages p "
            "WHERE p.superseded_at IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM approvals ap WHERE ap.package_id = p.id AND ap.revoked_at IS NULL) "
            "ORDER BY p.id",
        ],
    )
    ready = _first_ok(
        conn,
        [
            "SELECT COUNT(*) FROM approvals ap JOIN application_packages p ON p.id = ap.package_id "
            "WHERE ap.consumed_at IS NULL AND ap.revoked_at IS NULL "
            "AND p.superseded_at IS NULL AND p.package_hash = ap.package_hash",
            "SELECT COUNT(*) FROM approvals WHERE consumed_at IS NULL AND revoked_at IS NULL",
        ],
    )[0][0]
    return {
        "waiting": len(waiting),
        "top": [{"package_id": r[0], "application_id": r[1]} for r in waiting[:3]],
        "approved_not_submitted": int(ready or 0),
    }


def _overdue(conn, now):
    closed = ", ".join("'%s'" % s for s in CLOSED_STATUSES)
    where = "WHERE a.next_action_at IS NOT NULL AND a.status NOT IN (%s)" % closed
    rows = _first_ok(
        conn,
        [
            "SELECT a.id, a.next_action, a.next_action_at, c.name AS company FROM applications a %s %s"
            % (_COMPANY_JOIN, where),
            "SELECT a.id, a.next_action, a.next_action_at, NULL AS company FROM applications a %s" % where,
        ],
    )
    items = []
    for r in rows:
        due = _parse_dt(r[2])
        if due is not None and due < now:
            items.append({"application_id": r[0], "action": r[1], "due": due, "company": r[3]})
    items.sort(key=lambda x: x["due"])
    return {"count": len(items), "top": items[:3]}


def _interviews(conn, now):
    since = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    rows = _first_ok(
        conn,
        [
            "SELECT i.id, i.application_id, i.scheduled_at, i.kind, c.name AS company FROM interviews i "
            "LEFT JOIN applications a ON a.id = i.application_id %s "
            "WHERE i.scheduled_at >= ? ORDER BY i.scheduled_at LIMIT 50" % _COMPANY_JOIN,
            "SELECT i.id, i.application_id, i.scheduled_at, NULL AS kind, NULL AS company FROM interviews i "
            "WHERE i.scheduled_at >= ? ORDER BY i.scheduled_at LIMIT 50",
        ],
        (since,),
    )
    horizon = now + timedelta(days=UPCOMING_DAYS)
    items = []
    for r in rows:
        at = _parse_dt(r[2])
        if at is not None and now <= at <= horizon:
            items.append({"id": r[0], "application_id": r[1], "at": at, "kind": r[3], "company": r[4]})
    items.sort(key=lambda x: x["at"])
    return items


def _rules(conn, now):
    count = conn.execute("SELECT COUNT(*) FROM local_rules WHERE status = 'active'").fetchone()[0]
    rows = conn.execute(
        "SELECT id, kind, text FROM local_rules WHERE status = 'active' ORDER BY id LIMIT 10"
    ).fetchall()
    try:  # review_at was added in schema v1.1 (rules valid "until …")
        review = conn.execute(
            "SELECT id, review_at FROM local_rules WHERE status = 'active' AND review_at IS NOT NULL"
        ).fetchall()
    except sqlite3.Error:
        review = []
    due = sorted(r[0] for r in review if (_parse_dt(r[1]) or now) <= now)
    return {
        "active": int(count),
        "top": [{"id": r[0], "kind": r[1], "text": r[2]} for r in rows],
        "review_due": due,
    }


def _last_note(conn, now):
    rows = _first_ok(
        conn,
        [
            "SELECT created_at, summary, next_steps FROM session_notes ORDER BY created_at DESC, id DESC LIMIT 1",
            "SELECT NULL, summary, NULL FROM session_notes ORDER BY id DESC LIMIT 1",
        ],
    )
    if not rows:
        return None
    return {"created_at": _parse_dt(rows[0][0]), "summary": rows[0][1], "next_steps": rows[0][2]}


RUN_KINDS = (("mail_check", "mail check"), ("search_scan", "search scan"))


def _runs(conn, now):
    """Latest mail check and search scan from ``run_log`` (schema 0002). Missing table: None, silently."""
    try:
        rows = conn.execute(
            "SELECT kind, source, finished_at, items_new FROM run_log r WHERE kind IN ('mail_check', 'search_scan') "
            "AND id = (SELECT id FROM run_log r2 WHERE r2.kind = r.kind ORDER BY r2.finished_at DESC, r2.id DESC LIMIT 1)"
        ).fetchall()
    except sqlite3.Error:
        return None
    latest = {}
    for r in rows:
        latest[r[0]] = {"source": r[1], "at": _parse_dt(r[2]), "items_new": r[3]}
    return latest


def _age(at, now) -> str:
    seconds = max((now - at).total_seconds(), 0)
    if seconds < 3600:
        return "%d min ago" % max(int(seconds // 60), 1)
    if seconds < 2 * 86400:
        return "%d h ago" % int(seconds // 3600)
    return "%d days ago" % int(seconds // 86400)


SECTIONS = (
    ("applications", _applications),
    ("decisions", _decisions),
    ("approvals", _approvals),
    ("overdue", _overdue),
    ("interviews", _interviews),
    ("rules", _rules),
    ("last_note", _last_note),
    ("runs", _runs),
)


# --------------------------------------------------------------------------- build


def build_brief(paths: DataPaths | None = None, *, repo_root: Path | None = None, now: datetime | None = None) -> dict:
    """Collect the brief as a dict. Never raises for missing files or tables."""
    paths = paths if paths is not None else data_paths()
    repo = Path(repo_root) if repo_root is not None else REPO_ROOT
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    brief: dict = {
        "state": "no_data_home",
        "generated_at": now,
        "home": str(paths.home),
        "home_display": _display_path(paths.home),
        "venv": (repo / ".venv").is_dir(),
        "uv_found": shutil.which("uv") is not None,
        "warnings": [],
        "missing": [],
        "unavailable": [],
    }
    try:
        if enclosing_git_worktree(paths.home) is not None:
            brief["warnings"].append(
                "The configured data home is inside a git working tree; `ajs` refuses such a location."
            )
    except OSError:
        pass
    if not paths.home.is_dir():
        return brief

    for rel, target in (("profile/profile.yaml", paths.profile_file), ("state/ajs.db", paths.db_file)):
        if not target.is_file():
            brief["missing"].append(rel)
    if brief["missing"]:
        brief["state"] = "not_initialized"
        return brief

    brief["state"] = "ready"
    brief["dashboard"] = _dashboard_state(paths)
    profile = _read_profile(paths.profile_file)
    brief["zone"] = _local_zone(profile.pop("_text", ""))
    brief["profile"] = profile
    try:
        conn = _connect_ro(paths.db_file)
    except sqlite3.Error as exc:
        brief["unavailable"] = [name for name, _ in SECTIONS]
        brief["warnings"].append("The state database could not be opened read-only (%s)." % type(exc).__name__)
        return brief
    try:
        for name, fn in SECTIONS:
            try:
                brief[name] = fn(conn, now)
            except sqlite3.Error:
                brief[name] = None
                brief["unavailable"].append(name)
    finally:
        conn.close()
    return brief


def _dashboard_state(paths: DataPaths) -> dict:
    """Is the dashboard started by `ajs dashboard start` alive? Reads its pid file; no network, no subprocess."""
    try:
        info = json.loads((paths.run_dir / "dashboard.json").read_text(encoding="utf-8"))
        pid = int(info["pid"])
        os.kill(pid, 0)
    except (OSError, ValueError, KeyError, TypeError):
        return {"running": False}
    url = info.get("url") if isinstance(info.get("url"), str) else None
    return {"running": True, "url": url}


# --------------------------------------------------------------------------- render


def _env_line(d: dict) -> str:
    if d.get("venv"):
        return "Python environment: installed (.venv exists)."
    text = "Python environment: not installed yet (.venv missing); any `uv run` or `uv sync` downloads and installs dependencies over the network."
    if not d.get("uv_found"):
        text += " `uv` is not on PATH."
    return text


def _render_ready(d: dict, q_len: int, rule_len: int, max_rules: int) -> list:
    zone = d.get("zone")
    lines = ["Data home: %s (initialized). %s" % (d["home_display"], _env_line(d))]

    p = d.get("profile") or {}
    if p.get("readable"):
        onboarding = {True: "completed", False: "not completed", None: "unknown"}[p.get("onboarding_completed")]
        lines.append(
            "Profile: conversation language %s; autonomy %s; onboarding %s."
            % (p.get("language") or "not set", p.get("autonomy") or "not set", onboarding)
        )
    else:
        lines.append("Profile: profile.yaml could not be read.")

    apps = d.get("applications")
    if apps:
        parts = ["%s %d" % (s, apps["by_status"][s]) for s in STATUS_ORDER if apps["by_status"].get(s)]
        parts += ["%s %d" % (s, n) for s, n in sorted(apps["by_status"].items()) if s not in STATUS_ORDER]
        lines.append(
            "Applications: %d (%s); open %d." % (apps["total"], ", ".join(parts) or "none", apps["open"])
            if apps["total"]
            else "Applications: none yet."
        )

    dec = d.get("decisions")
    if dec is not None:
        if dec["pending"]:
            items = "; ".join("#%s %s" % (x["id"], _clip(x["question"], q_len)) for x in dec["top"])
            lines.append("Pending decisions for the user: %d — %s" % (dec["pending"], items))
        else:
            lines.append("Pending decisions for the user: none.")

    ap = d.get("approvals")
    if ap is not None and (ap["waiting"] or ap["approved_not_submitted"]):
        apps_txt = ", ".join("#%s" % x["application_id"] for x in ap["top"])
        lines.append(
            "Packages waiting for the user's approval in the dashboard: %d%s; approved, not yet submitted: %d."
            % (ap["waiting"], " (applications %s)" % apps_txt if apps_txt else "", ap["approved_not_submitted"])
        )
        dash = d.get("dashboard") or {}
        if dash.get("running"):
            lines.append("Dashboard: running%s." % (" at %s" % dash["url"] if dash.get("url") else ""))
        else:
            lines.append("Dashboard: not running; offer `uv run ajs dashboard start` so the user can approve.")

    od = d.get("overdue")
    if od is not None and od["count"]:
        items = "; ".join(
            "application #%s%s: %s (due %s)"
            % (
                x["application_id"],
                " (%s)" % _clip(x["company"], 30) if x["company"] else "",
                _clip(x["action"] or "next action", 50),
                _fmt_local(x["due"], zone, with_time=False),
            )
            for x in od["top"]
        )
        lines.append("Overdue next actions: %d — %s" % (od["count"], items))

    iv = d.get("interviews")
    if iv is not None:
        if iv:
            items = "; ".join(
                "%s application #%s%s"
                % (
                    _fmt_local(x["at"], zone),
                    x["application_id"],
                    " (%s)" % ", ".join(_clip(v, 30) for v in (x["company"], x["kind"]) if v) if (x["company"] or x["kind"]) else "",
                )
                for x in iv[:5]
            )
            lines.append("Interviews in the next %d days: %d — %s" % (UPCOMING_DAYS, len(iv), items))
        else:
            lines.append("Interviews in the next %d days: none." % UPCOMING_DAYS)

    rules = d.get("rules")
    if rules is not None and rules["active"]:
        items = "; ".join(
            "#%s [%s] %s" % (x["id"], x["kind"], _clip(x["text"], rule_len)) for x in rules["top"][:max_rules]
        )
        more = " (+%d more: `uv run ajs rules list`)" % (rules["active"] - min(max_rules, len(rules["top"]))) if rules["active"] > max_rules else ""
        lines.append("Active local rules: %d — %s%s" % (rules["active"], items, more))
    if rules is not None and rules.get("review_due"):
        lines.append(
            "Local rules due for review (review date passed): %s."
            % ", ".join("#%s" % i for i in rules["review_due"][:10])
        )

    runs = d.get("runs")
    if runs is not None:
        parts = []
        for kind, label in RUN_KINDS:
            run = runs.get(kind)
            if run and run.get("at"):
                text = "last %s %s" % (label, _age(run["at"], d["generated_at"]))
                if run.get("source"):
                    text += " (%s)" % _clip(run["source"], 30)
                parts.append(text)
            else:
                parts.append("no %s recorded yet" % label)
        lines.append("Routine checks: %s." % "; ".join(parts))

    note = d.get("last_note")
    if note:
        when = _fmt_local(note["created_at"], zone, with_time=False) if note.get("created_at") else "date unknown"
        text = "Last session note (%s): %s" % (when, _clip(note["summary"], 220))
        if note.get("next_steps"):
            text += "%s Next steps: %s" % ("" if text.endswith((".", "!", "?", "…")) else ".", _clip(note["next_steps"], 220))
        lines.append(text)

    if d.get("unavailable"):
        lines.append(
            "Not available in this database (older schema or missing tables): %s. `uv run ajs db migrate` updates the schema."
            % ", ".join(d["unavailable"])
        )
    lines.append(
        "State changes go through `uv run ajs …` commands; read-only SQL through `uv run ajs db query \"SELECT …\"`."
    )
    return lines


def render_brief(d: dict, *, max_bytes: int = MAX_BYTES) -> str:
    """Render the brief as plain facts (≤ ``max_bytes`` UTF-8 bytes)."""
    when = d["generated_at"]
    zone = d.get("zone")
    header = "Agentic Job Search session brief (%s local time)." % _fmt_local(when, zone)

    def compose(q_len: int, rule_len: int, max_rules: int) -> str:
        lines = [header]
        state = d.get("state")
        if state == "no_data_home":
            lines.append(
                "No candidate profile exists yet (first run): there is no data home at %s. "
                "The onboarding skill covers first-run setup, including where private data is stored "
                "(outside this repository)." % d["home_display"]
            )
            lines.append(_env_line(d))
        elif state == "not_initialized":
            lines.append(
                "No candidate profile exists yet (first run). The onboarding skill covers first-run setup."
            )
            lines.append("Data home: %s exists; missing: %s." % (d["home_display"], ", ".join(d["missing"])))
            lines.append(_env_line(d))
        else:
            lines.extend(_render_ready(d, q_len, rule_len, max_rules))
        lines.extend("Warning: %s" % w for w in d.get("warnings", []))
        return "\n".join(lines)

    text = ""
    for q_len, rule_len, max_rules in ((90, 80, 10), (60, 50, 6), (40, 30, 3)):
        text = compose(q_len, rule_len, max_rules)
        if len(text.encode("utf-8")) <= max_bytes:
            return text
    data = text.encode("utf-8")[: max_bytes - 4]
    return data.decode("utf-8", errors="ignore").rstrip() + " …"


def brief_text(paths: DataPaths | None = None, *, repo_root: Path | None = None) -> str:
    """Convenience for `ajs status --brief`."""
    return render_brief(build_brief(paths, repo_root=repo_root))


def brief_json(d: dict) -> dict:
    """JSON-safe copy of a built brief (datetimes as ISO strings, no tzinfo objects)."""

    def conv(value):
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, dict):
            return {k: conv(v) for k, v in value.items() if k != "zone"}
        if isinstance(value, (list, tuple)):
            return [conv(v) for v in value]
        return value

    return conv(d)
