"""Fixtures for the approval gate and the browser module. All data is fictional."""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest

from gate_helpers import MASTER_FIXTURE, MOCK_DIR, PHONE, sha256, tiny_pdf


# --------------------------------------------------------------------------- data home


@pytest.fixture
def ahome(home):
    """The shared data home plus a fictional master CV (contact data for the forms)."""
    text = MASTER_FIXTURE.read_text(encoding="utf-8").replace('phone: "+00 000 000 000"', f'phone: "{PHONE}"')
    home.master_cv_file.write_text(text, encoding="utf-8")
    return home


@pytest.fixture
def make_app(ahome, session):
    """``make_app(title=…, company=…, url=…)`` -> ids of a draft application with a rendered CV version."""
    from ajs.models import Application, Company, CvVersion, Offer

    counter = {"n": 0}

    def build(*, title: str = "Robotics Integration Engineer", company: str = "Acme Robotics",
              url: str = "https://jobs.example.com/acme/robotics-integration-engineer", company_id: int | None = None) -> dict[str, Any]:
        counter["n"] += 1
        if company_id is None:
            row = Company(name=company)
            session.add(row)
            session.flush()
            company_id = row.id
        offer = Offer(title=title, url=url, company_id=company_id)
        session.add(offer)
        session.flush()
        cv = CvVersion(label=f"Acme variant {counter['n']}", offer_id=offer.id, audit_status="clean", ats_ok=True, page_count=1)
        session.add(cv)
        session.flush()
        folder = ahome.artifacts_dir / "cv" / str(cv.id)
        folder.mkdir(parents=True, exist_ok=True)
        pdf = folder / "cv.pdf"
        pdf.write_bytes(tiny_pdf(f"Alex Example CV {cv.id}"))
        cv.pdf_path = str(pdf)
        cv.sha256 = sha256(pdf)
        session.add(cv)
        app = Application(offer_id=offer.id, status="draft")
        session.add(app)
        session.commit()
        return {"app": app.id, "offer": offer.id, "cv": cv.id, "company": company_id, "pdf": pdf}

    return build


# --------------------------------------------------------------------------- dashboard approval (the user's side)


@pytest.fixture
def dashboard(ahome):
    from starlette.testclient import TestClient

    from ajs.main import create_app

    with TestClient(create_app(ahome)) as test_client:
        yield test_client


# --------------------------------------------------------------------------- ATS mock


def _server_module() -> Any:
    spec = importlib.util.spec_from_file_location("ajs_test_ats_mock_server", MOCK_DIR / "server.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


@pytest.fixture(scope="session")
def _ats_session():
    server = _server_module().MockServer().start()
    yield server
    server.stop()


@pytest.fixture
def ats(_ats_session):
    _ats_session.submissions.clear()
    return _ats_session


@pytest.fixture(scope="session")
def _chromium_problem() -> str | None:
    """None when Playwright and its Chromium build work, else why not (checked once)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "the optional browser module (Playwright) is not installed"
    try:
        with sync_playwright() as pw:
            pw.chromium.launch(headless=True).close()
    except Exception as exc:  # noqa: BLE001
        return f"Chromium for Playwright is not available: {str(exc).splitlines()[0][:100]}"
    return None


@pytest.fixture
def browser_ready(_chromium_problem, monkeypatch):
    """Skip cleanly without Playwright or its Chromium build; run headless and fast."""
    if _chromium_problem:
        pytest.skip(_chromium_problem)
    monkeypatch.setenv("AJS_BROWSER_HEADLESS", "1")
    monkeypatch.setenv("AJS_SUBMIT_WAIT_SECONDS", "4")
