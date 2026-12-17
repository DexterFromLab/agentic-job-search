"""Shared fixtures: a private data home in a temporary folder, API client, CLI runner, seed data.

All data here is fictional ("Alex Example", "Acme Robotics", example.com).
"""

from __future__ import annotations

import io
import json
import shutil
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlmodel import Session

TEST_TZ = "Europe/Berlin"

PROFILE_YAML = f"""\
schema_version: 1
candidate:
  display_name: "Alex Example"
  conversation_language: "en"
  document_languages: [en]
  timezone: "{TEST_TZ}"
market:
  country: "DE"
  cities: ["Exampletown"]
  work_modes: [remote, hybrid]
  relocation: false
  sources: []
target:
  roles: ["Robotics Engineer", "Backend Engineer"]
  seniority: [senior]
  industries: [robotics]
  avoid_industries: []
compensation:
  currency: "EUR"
  minimum_monthly: null
  contract_types: [employment, b2b]
  fx_rates: {{USD: 0.9, GBP: 1.15}}
exclusions: ["on-call duty"]
policies:
  autonomy: prepare_only
  max_open_applications_per_company: 3
  followup_after_days: 10
  ghosted_after_days: 30
  cv_max_pages: null
integrations: {{email: none, browser: disabled, web_search: enabled}}
onboarding: {{completed: true, completed_at: null, steps_done: []}}
"""


@pytest.fixture(scope="session")
def _template_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One migrated database per test session; every test gets a copy (migrations are slow)."""
    from ajs.db import run_migrations

    path = tmp_path_factory.mktemp("template") / "ajs.db"
    run_migrations(f"sqlite:///{path}")
    return path


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Never touch the real data home or the repository pointer file."""
    import ajs.paths
    from ajs import timeutil

    monkeypatch.setattr(ajs.paths, "POINTER_FILE", tmp_path / "pointer" / ".ajs-home")
    monkeypatch.setenv("AJS_HOME", str(tmp_path / "unset-home"))
    monkeypatch.setenv("AJS_TZ", TEST_TZ)
    monkeypatch.delenv("AJS_ALLOW_HOME_INSIDE_REPO", raising=False)
    monkeypatch.setattr(timeutil, "_configured", None)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _template_db: Path):
    """An initialized data home (profile + migrated database) outside any git repository."""
    from ajs.paths import DataPaths

    paths = DataPaths(tmp_path / "data-home")
    for directory in (paths.profile_dir, paths.state_dir, paths.artifacts_dir, paths.logs_dir, paths.run_dir):
        directory.mkdir(parents=True, exist_ok=True)
    shutil.copy(_template_db, paths.db_file)
    paths.profile_file.write_text(PROFILE_YAML, encoding="utf-8")
    monkeypatch.setenv("AJS_HOME", str(paths.home))
    return paths


@pytest.fixture
def session(home):
    from ajs.config import db_url
    from ajs.db import make_engine

    engine = make_engine(db_url(home))
    with Session(engine) as db:
        yield db
    engine.dispose()


@pytest.fixture
def profile(home) -> dict[str, Any]:
    from ajs.services.profile import load_profile

    return load_profile(home)


@pytest.fixture
def client(home):
    from starlette.testclient import TestClient

    from ajs.main import create_app

    with TestClient(create_app(home)) as test_client:
        yield test_client


class Api:
    def __init__(self, client: Any) -> None:
        self.client = client

    def post(self, path: str, payload: dict[str, Any], status: int = 201, **kwargs: Any) -> dict[str, Any]:
        response = self.client.post(path, json=payload, **kwargs)
        assert response.status_code == status, response.text
        return response.json()

    def patch(self, path: str, payload: dict[str, Any], status: int = 200) -> dict[str, Any]:
        response = self.client.patch(path, json=payload)
        assert response.status_code == status, response.text
        return response.json()

    def get(self, path: str, status: int = 200, **kwargs: Any) -> Any:
        response = self.client.get(path, **kwargs)
        assert response.status_code == status, response.text
        return response.json()


@pytest.fixture
def api(client) -> Api:
    return Api(client)


def _iso(delta: timedelta = timedelta()) -> str:
    from ajs.timeutil import now_local

    return (now_local() + delta).isoformat()


@pytest.fixture
def iso():
    """``iso(timedelta(days=1))`` -> local ISO datetime string relative to now."""
    return _iso


@dataclass
class CliResult:
    code: int
    out: str
    err: str

    def json(self) -> Any:
        return json.loads(self.out)


@pytest.fixture
def cli():
    """Run ``ajs`` in-process: ``cli("offers", "list", "--json")`` -> CliResult."""
    from ajs.cli import main

    def run(*argv: str, stdin: str | None = None) -> CliResult:
        out, err = io.StringIO(), io.StringIO()
        if stdin is not None:
            import sys

            old = sys.stdin
            sys.stdin = io.StringIO(stdin)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = main(list(argv))
        finally:
            if stdin is not None:
                sys.stdin = old
        return CliResult(code, out.getvalue(), err.getvalue())

    return run


@pytest.fixture
def seeded(api: Api, session: Session, iso) -> dict[str, int]:
    """A complete set of linked records: company, agency, offer, recruiter, CV, application,
    interview, evaluation, flags, research note, decision, rule, session note."""
    from ajs.models import CvVersion
    from ajs.services import decisions, rules, session_notes

    company = api.post(
        "/api/companies",
        {
            "name": "Acme Robotics",
            "company_type": "startup",
            "industry": "warehouse robotics",
            "timezone": TEST_TZ,
            "tags": ["robotics", "ROS 2"],
        },
    )
    agency = api.post("/api/companies", {"name": "Example Talent Partners", "company_type": "agency"})
    offer = api.post(
        "/api/offers",
        {
            "title": "Robotics Integration Engineer",
            "company_id": company["id"],
            "agency_id": agency["id"],
            "url": "https://jobs.example.com/acme/robotics-integration",
            "source": "linkedin",
            "category": "robotics",
            "remote_mode": "remote",
            "contract_type": "b2b",
            "salary_min": 60,
            "salary_max": 80,
            "salary_currency": "EUR",
            "salary_period": "hour",
            "salary_basis": "net",
            "tech_stack": "ROS 2, C++, Python, Gazebo",
            "deadline_at": iso(timedelta(days=5)),
            "tags": ["ROS 2", "simulation"],
        },
    )
    duplicate = api.post(
        "/api/offers",
        {"title": "Robotics Integration Engineer (repost)", "agency_id": agency["id"], "duplicate_of_id": offer["id"]},
    )
    recruiter = api.post(
        "/api/recruiters",
        {"name": "Sam Example", "role": "Talent Partner", "company_id": agency["id"], "style": "direct and quick"},
    )
    cv = CvVersion(label="robotics-v1", kind="variant", language="en", offer_id=offer["id"])
    session.add(cv)
    session.commit()
    session.refresh(cv)
    app = api.post(
        "/api/applications",
        {
            "offer_id": offer["id"],
            "status": "applied",
            "channel": "email",
            "cv_version_id": cv.id,
            "applied_at": iso(-timedelta(days=6)),
            "next_action": "Follow up with the recruiter",
            "next_action_at": iso(timedelta(days=2)),
        },
    )
    api.post(
        f"/api/applications/{app['id']}/status",
        {"to_status": "screening", "summary": "Phone call from the recruiter", "recruiter_id": recruiter["id"]},
        status=200,
    )
    interview = api.post(
        "/api/interviews",
        {
            "application_id": app["id"],
            "scheduled_at": iso(timedelta(days=1)),
            "kind": "technical",
            "recruiter_id": recruiter["id"],
            "interviewers": "CTO and robotics lead",
        },
    )
    flag = api.post("/api/flags", {"offer_id": offer["id"], "kind": "green", "text": "Salary range published"})
    api.post("/api/flags", {"company_id": company["id"], "kind": "red", "text": "High team turnover"})
    api.post(
        "/api/research-notes",
        {
            "company_id": company["id"],
            "kind": "financials",
            "title": "Series A",
            "content": "**Series A** of 12M EUR in 2026",
            "source_url": "https://example.com/news",
            "reliability": "high",
        },
    )
    evaluation = api.post(
        "/api/evaluations",
        {
            "offer_id": offer["id"],
            "grade": "A",
            "score": 85,
            "reasons": "Robotics integration, remote, published salary.",
            "strengths": "ROS 2 and simulation experience",
            "gaps": "No Gazebo plugin work yet",
            "cv_track": "robotics",
        },
    )
    decision = decisions.add_decision(
        session,
        question="Apply to Acme Robotics now or after the interview?",
        options=["Now", "After the interview"],
        recommendation="After the interview",
        entity_type="offer",
        entity_id=offer["id"],
    )
    rule = rules.add_rule(session, kind="preference", text="Prefer remote roles in robotics", reason="Said during onboarding", origin="onboarding")
    note = session_notes.add_note(session, summary="Reviewed new offers", next_steps="Prepare the interview brief")
    session.commit()
    return {
        "company": company["id"],
        "agency": agency["id"],
        "offer": offer["id"],
        "duplicate": duplicate["id"],
        "recruiter": recruiter["id"],
        "cv": cv.id,  # type: ignore[dict-item]
        "application": app["id"],
        "interview": interview["id"],
        "flag": flag["id"],
        "evaluation": evaluation["id"],
        "decision": decision.id,  # type: ignore[dict-item]
        "rule": rule.id,  # type: ignore[dict-item]
        "session_note": note.id,  # type: ignore[dict-item]
    }
