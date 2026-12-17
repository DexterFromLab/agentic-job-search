"""`ajs demo load NAME --home PATH`: a separate data home filled with fictional example data.

Names: the four example candidates in ``examples/candidates/`` (profile, master CV, the
old CV as an imported source, and their synthetic offers) and ``showcase``: the developer
a few weeks into the search, with evaluations, applications in every stage, interviews,
pending decisions, a local rule, a session note and a rendered CV version
(``examples/showcase/``). Everything is loaded through the services, with the same
validation as real data.

Safety: the home must be outside any git repository; a non-empty folder is refused unless
``--force``, and ``--force`` only replaces a home that an earlier ``demo load`` created
(it never touches a real data home). The pointer file is not changed: use the demo with
``AJS_HOME=PATH uv run ajs dashboard start`` (or any other command).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ._common import EXIT_BLOCKED, add_parser, emit, fail, group

NAMES = ("developer", "accountant", "automation-technician", "career-starter", "showcase")
MARKER = ".ajs-demo.json"


def register(subparsers: Any) -> None:
    actions = group(subparsers, "demo", "load fictional example data into a separate data home")
    load = add_parser(actions, "load", help="create a data home with a fictional candidate (never your own data home)")
    load.add_argument("name", choices=NAMES, help="example candidate, or showcase (dashboard with a full history)")
    load.add_argument("--home", help="new empty folder outside any git repository, e.g. /tmp/ajs-demo")
    load.add_argument("--force", action="store_true", help="replace a demo home created earlier by `ajs demo load`")
    load.add_argument("--engine", choices=("auto", "latex", "browser", "html"), default="auto",
                      help="CV rendering for showcase (auto: LaTeX, else the browser module, else HTML only)")
    load.set_defaults(func=run_load)


def run_load(args: argparse.Namespace) -> int:
    from ..config import UnsafeDataHome, validate_home

    if not args.home:
        fail("--home is required: a new folder outside any git repository, e.g. /tmp/ajs-demo-" + args.name)
    try:
        home = validate_home(Path(args.home))
    except UnsafeDataHome as exc:
        fail(str(exc))
    data = load_demo(args.name, home, force=args.force, engine=args.engine)

    def text() -> str:
        lines = [f"Demo '{args.name}' loaded into {data['home']}"]
        lines += [f"  {key}: {value}" for key, value in data["counts"].items() if value]
        lines.append(f"Dashboard: {data['next']}")
        lines.append(f"Status:    AJS_HOME={data['home']} uv run ajs status")
        return "\n".join(lines)

    emit(args, data, text)
    return 0


# ------------------------------------------------------------------------ loading


def _examples_dir() -> Path:
    from ..config import REPO_ROOT

    return REPO_ROOT / "examples"


def _prepare_home(home: Path, *, force: bool) -> None:
    from ..paths import data_paths

    paths = data_paths(home)
    if home.exists() and not home.is_dir():
        fail(f"{home} exists and is not a folder")
    if home.is_dir() and any(home.iterdir()):
        if not force:
            fail(f"{home} is not empty. Choose a new folder, or add --force to replace a demo loaded there earlier.")
        if not (home / MARKER).is_file():
            if paths.db_file.exists() or paths.profile_file.exists() or paths.master_cv_file.exists():
                fail(f"{home} looks like a real data home (no demo marker); `ajs demo load` never replaces one.", EXIT_BLOCKED)
            fail(f"{home} is not empty and was not created by `ajs demo load`; choose a new folder.")
        for directory in (paths.profile_dir, paths.state_dir, paths.artifacts_dir, paths.backups_dir, paths.logs_dir,
                          paths.run_dir, paths.drafts_dir, paths.browser_profile_dir):
            if directory.is_symlink():
                directory.unlink()
            elif directory.is_dir():
                shutil.rmtree(directory)
        (home / MARKER).unlink()
    home.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, 0o700)  # same as `ajs init`: owner only
    except OSError:
        pass


def _write_marker(home: Path, name: str, status: str) -> None:
    from ..timeutil import now_utc

    marker = {"demo": name, "status": status, "at": now_utc().isoformat(), "note": "fictional example data"}
    (home / MARKER).write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")


def load_demo(name: str, home: Path, *, force: bool = False, engine: str = "auto") -> dict[str, Any]:
    """Create ``home`` and fill it with example ``name``. Returns what was created."""
    from ..config import MASTER_CV_SKELETON, db_url
    from ..cv.importer import copy_source
    from ..db import open_session, run_migrations
    from ..paths import data_paths
    from ..services.profile import load_profile

    if name not in NAMES:
        fail(f"Unknown demo '{name}' (choose from {', '.join(NAMES)})")
    persona = "developer" if name == "showcase" else name
    source = _examples_dir() / "candidates" / persona
    if not source.is_dir():
        fail(f"Example data missing: {source}")

    _prepare_home(home, force=force)
    _write_marker(home, name, "loading")  # a failed load can be replaced with --force
    paths = data_paths(home)
    for directory in (paths.profile_dir, paths.cv_sources_dir, paths.state_dir, paths.artifacts_dir, paths.backups_dir,
                      paths.logs_dir, paths.run_dir, paths.drafts_dir):
        directory.mkdir(parents=True, exist_ok=True)
    run_migrations(db_url(paths))

    shutil.copyfile(source / "profile.yaml", paths.profile_file)
    master = source / "master-cv.yaml"
    shutil.copyfile(master if master.is_file() else MASTER_CV_SKELETON, paths.master_cv_file)
    sources = []
    if (source / "cv.txt").is_file():
        stored, _sha = copy_source(source / "cv.txt", paths.cv_sources_dir)
        sources.append(str(stored))
    profile = load_profile(paths)

    counts: dict[str, Any] = {"offers": 0, "duplicates_skipped": 0}
    with open_session(paths) as session:
        if name == "showcase":
            counts.update(_load_showcase(session, paths, profile, engine=engine))
        else:
            added, duplicates = _add_offers(session, profile, _synthetic_offers(persona), {})
            counts["offers"], counts["duplicates_skipped"] = len(added), duplicates
        session.commit()
    _write_marker(home, name, "loaded")
    return {
        "ok": True,
        "demo": name,
        "home": str(home),
        "profile": str(paths.profile_file),
        "master_cv": str(paths.master_cv_file),
        "sources": sources,
        "counts": counts,
        "next": f"AJS_HOME={home} uv run ajs dashboard start",
    }


def _synthetic_offers(persona: str) -> list[dict[str, Any]]:
    path = _examples_dir() / "offers" / "synthetic-offers.json"
    offers = json.loads(path.read_text(encoding="utf-8"))
    return [o for o in offers if (o.get("_test") or {}).get("persona") == persona]


_RELATIVE = {"posted_days_ago": "posted_at", "found_days_ago": "found_at"}


def _offer_payload(item: dict[str, Any], overrides: dict[str, Any], now: datetime) -> dict[str, Any]:
    data = {**item, **overrides}
    for key, field in _RELATIVE.items():
        if key in data:
            data[field] = now - timedelta(days=int(data.pop(key)))
    return data


def _add_offers(
    session: Any, profile: dict[str, Any], items: list[dict[str, Any]], overrides: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any], int]:
    from ..services.offers import add_offer
    from ..timeutil import now_utc

    now = now_utc()
    added: dict[str, Any] = {}
    duplicates = 0
    for item in items:
        key = item.get("external_id") or item["title"]
        result = add_offer(session, _offer_payload(item, overrides.get(key, {}), now), profile=profile)
        if result.duplicate:
            duplicates += 1
            continue
        added[key] = result.offer
    return added, duplicates


def _load_showcase(session: Any, paths: Any, profile: dict[str, Any], *, engine: str) -> dict[str, Any]:
    import yaml
    from sqlmodel import select

    from ..models import Decision
    from ..services import decisions, documents, rules, session_notes
    from ..services.applications import add_event, change_status, create_application
    from ..services.evaluations import add_evaluation
    from ..services.interviews import add_interview
    from ..timeutil import now_utc

    folder = _examples_dir() / "showcase"
    data = yaml.safe_load((folder / "showcase.yaml").read_text(encoding="utf-8"))
    now = now_utc()

    def ago(days: Any) -> datetime:
        return now - timedelta(days=int(days))

    items = _synthetic_offers(data.get("persona", "developer")) + list(data.get("offers") or [])
    offers, duplicates = _add_offers(session, profile, items, data.get("synthetic_offers") or {})

    def offer_id(key: str) -> int:
        if key not in offers:
            fail(f"showcase.yaml refers to unknown offer '{key}'")
        return offers[key].id

    evaluations = 0
    for row in data.get("evaluations") or []:
        fields = {k: v for k, v in row.items() if k != "offer"}
        add_evaluation(
            session,
            {**fields, "offer_id": offer_id(row["offer"]), "evaluator": "job-evaluator"},
            exclusions=profile.get("exclusions") or [],
        )
        evaluations += 1

    version_id = None
    variant = data.get("cv_variant")
    if variant:
        created = documents.create_variant(session, paths, folder / variant["spec"], offer_id=offer_id(variant["offer"]))
        version_id = created["version"].id
        documents.render_version(session, paths, version_id, engine=engine)

    apps: dict[str, Any] = {}
    letters = 0
    for row in data.get("applications") or []:
        payload: dict[str, Any] = {
            "offer_id": offer_id(row["offer"]),
            "status": row.get("status", "applied"),
            "channel": row.get("channel"),
        }
        if row.get("applied_days_ago") is not None:
            payload["applied_at"] = ago(row["applied_days_ago"])
        if row.get("cv_version") and version_id:
            payload["cv_version_id"] = version_id
        if row.get("next_action"):
            payload["next_action"] = row["next_action"]
            payload["next_action_at"] = now + timedelta(days=int(row.get("next_action_in_days", 1)))
        app = create_application(session, payload, actor="agent", profile=profile)
        for step in row.get("history") or []:
            change_status(
                session, app, step["status"], actor=step.get("actor", "agent"), summary=step.get("summary"), at=ago(step["days_ago"])
            )
        for event in row.get("events") or []:
            add_event(
                session, app, type=event["type"], summary=event.get("summary"), actor=event.get("actor", "agent"), at=ago(event["days_ago"])
            )
        if row.get("letter"):
            body = (folder / row["letter"]).read_text(encoding="utf-8")
            documents.render_letter(session, paths, app.id, body, actor="agent")
            app.cover_text = "## Cover letter\n" + body.strip()
            session.add(app)
            letters += 1
        apps[row["offer"]] = app

    interviews = 0
    zone = _zone(profile)
    for row in data.get("interviews") or []:
        day = (datetime.now(zone) + timedelta(days=int(row.get("in_days", 0)) - int(row.get("days_ago", 0)))).date()
        hour, minute = (int(x) for x in str(row.get("time", "10:00")).split(":"))
        payload = {k: v for k, v in row.items() if k not in ("offer", "in_days", "days_ago", "time")}
        payload["application_id"] = apps[row["offer"]].id
        payload["scheduled_at"] = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
        add_interview(session, payload, actor="agent")
        interviews += 1

    for row in data.get("decisions") or []:
        entity_type = entity_id = None
        for kind, key in (row.get("entity") or {}).items():
            entity_type = kind
            entity_id = apps[key].id if kind == "application" else offer_id(key)
        decisions.add_decision(
            session,
            question=row["question"],
            context=row.get("context"),
            options=row.get("options"),
            recommendation=row.get("recommendation"),
            rationale=row.get("rationale"),
            entity_type=entity_type,
            entity_id=entity_id,
        )

    for row in data.get("rules") or []:
        rules.add_rule(session, kind=row["kind"], text=row["text"], reason=row.get("reason"), origin=row.get("origin", "other"))
    for row in data.get("session_notes") or []:
        session_notes.add_note(session, summary=row["summary"], next_steps=row.get("next_steps"), open_items=row.get("open_items"))

    return {
        "offers": len(offers),
        "duplicates_skipped": duplicates,
        "evaluations": evaluations,
        "applications": len(apps),
        "interviews": interviews,
        "decisions_pending": len(session.exec(select(Decision).where(Decision.status == "pending")).all()),
        "rules": len(data.get("rules") or []),
        "session_notes": len(data.get("session_notes") or []),
        "cv_versions": 1 if version_id else 0,
        "letters": letters,
    }


def _zone(profile: dict[str, Any]) -> Any:
    from zoneinfo import ZoneInfo

    from ..timeutil import is_valid_timezone, local_tz

    name = (profile.get("candidate") or {}).get("timezone")
    return ZoneInfo(name) if is_valid_timezone(name) else local_tz()
