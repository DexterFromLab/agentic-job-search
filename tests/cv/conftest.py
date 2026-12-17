"""Fixtures for the CV module. All data is fictional (see fixtures/master.yaml)."""

from __future__ import annotations

import copy
import datetime as dt
import shutil
from pathlib import Path

import pytest

from ajs.cv import load_master, render_cv, resolve_variant

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 1)
HAS_LATEX = shutil.which("pdflatex") is not None

BASE_SPEC = {
    "schema_version": 1,
    "label": "acme-backend",
    "offer_id": 7,
    "language": "en",
    "headline": "Backend Engineer",
    "summary": {"id": "sum-backend"},
    "experience": [
        {
            "id": "exp-acme",
            "bullets": [
                "acme-api",
                {"id": "acme-tests", "text": "Cut the test suite run time from 40 to 12 minutes with parallel pytest runs."},
                "acme-ros",
            ],
        },
        {"id": "exp-globex"},
    ],
    "skills": ["sk-python", "sk-fastapi", "sk-postgres", "sk-docker", "sk-pytest"],
    "footer_note": "note-consent",
    "page_budget": 2,
}


@pytest.fixture
def today() -> dt.date:
    return TODAY


@pytest.fixture(scope="session")
def master_path() -> Path:
    return FIXTURES / "master.yaml"


@pytest.fixture(scope="session")
def master(master_path):
    return load_master(master_path)


@pytest.fixture
def spec() -> dict:
    return copy.deepcopy(BASE_SPEC)


@pytest.fixture(scope="session")
def resolved(master):
    return resolve_variant(copy.deepcopy(BASE_SPEC), master, today=TODAY)


@pytest.fixture(scope="session")
def rendered(resolved, tmp_path_factory):
    """One render shared by the ATS, importer and audit tests (PDF only when pdflatex exists)."""
    return render_cv(resolved, tmp_path_factory.mktemp("cv"), engine="auto")


@pytest.fixture
def rendered_pdf(rendered) -> Path:
    if "pdf" not in rendered.files:
        pytest.skip("pdflatex not installed: no PDF to check")
    return rendered.files["pdf"]
