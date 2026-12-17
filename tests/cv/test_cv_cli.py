"""`ajs cv ...` commands on a temporary data home (fictional data only)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

FIXTURES = Path(__file__).parent / "fixtures"
HAS_LATEX = shutil.which("pdflatex") is not None

SPEC = """\
label: acme-backend
language: en
headline: Backend Engineer
summary: {id: sum-backend}
experience:
  - id: exp-acme
    bullets: [acme-api, acme-tests]
  - id: exp-globex
skills: [sk-python, sk-fastapi, sk-postgres, sk-docker, sk-pytest]
"""


@pytest.fixture
def cv_home(home):
    shutil.copy(FIXTURES / "master.yaml", home.master_cv_file)
    return home


@pytest.fixture
def offer_id(cv_home, session) -> int:
    from ajs.services.offers import add_offer

    offer = add_offer(session, {"title": "Backend Engineer", "company": "Acme Robotics", "language": "en",
                                "url": "https://jobs.example.com/acme/backend"}).offer
    session.commit()
    return offer.id


def test_import_validate_show(cv_home, cli, tmp_path):
    old = tmp_path / "old-cv.txt"
    old.write_text("Alex Example\nBackend developer\nPython, FastAPI", encoding="utf-8")
    imported = cli("cv", "import", str(old), "--json")
    assert imported.code == 0, imported.err
    data = imported.json()
    assert Path(data["stored_path"]).parent == cv_home.cv_sources_dir and "FastAPI" in data["text"]
    assert "Python, FastAPI" in cli("cv", "import", str(old)).out
    assert cli("cv", "import", str(tmp_path / "missing.pdf")).code == 1

    valid = cli("cv", "validate", "--json")
    assert valid.code == 0 and valid.json()["ok"] is True
    unconfirmed = cli("cv", "show", "--unconfirmed", "--json").json()["facts"]
    ids = {f["id"] for f in unconfirmed}
    assert {"exp-initrode", "sk-kubernetes", "cert-cka"} <= ids and "exp-acme" not in ids
    assert "exp-initrode" in cli("cv", "show", "--unconfirmed").out

    cv_home.master_cv_file.write_text("schema_version: 1\nperson: {name: ''}\n", encoding="utf-8")
    invalid = cli("cv", "validate")
    assert invalid.code == 1 and "NOT valid" in invalid.out


def test_variant_render_audit_flow(cv_home, cli, offer_id):
    created = cli("cv", "variant", "--offer", str(offer_id), "--spec", "-", "--json", stdin=SPEC)
    assert created.code == 0, created.err
    version = created.json()["version"]
    assert version["offer_id"] == offer_id and version["audit_status"] == "not_run"

    listed = cli("cv", "list", "--json").json()["versions"]
    assert [v["id"] for v in listed] == [version["id"]]

    rendered = cli("cv", "render", str(version["id"]), "--engine", "html", "--json")
    assert rendered.code == 0, rendered.err
    data = rendered.json()
    assert data["audit"]["status"] == "clean", data["audit"]
    assert Path(data["version"]["html_path"]).is_file()
    assert "Claim audit: clean" in cli("cv", "render", str(version["id"]), "--engine", "html").out

    audited = cli("cv", "audit", str(version["id"]), "--json")
    assert audited.code == 0 and audited.json()["stored"] is True
    assert cli("cv", "ats-check", str(version["id"])).code == 1  # HTML only: no PDF to check


def test_variant_with_new_facts_is_rejected(cv_home, cli, offer_id):
    bad = SPEC.replace("headline: Backend Engineer", "headline: Kubernetes expert, 15 years of Go")
    result = cli("cv", "variant", "--offer", str(offer_id), "--spec", "-", stdin=bad)
    assert result.code == 1
    assert "nothing was saved" in result.err
    assert cli("cv", "list", "--json").json()["versions"] == []


@pytest.mark.latex
@pytest.mark.skipif(not HAS_LATEX, reason="pdflatex not installed")
def test_render_pdf_and_ats_check(cv_home, cli, offer_id, tmp_path):
    spec = tmp_path / "spec.yaml"
    spec.write_text(SPEC, encoding="utf-8")
    version = cli("cv", "variant", "--offer", str(offer_id), "--spec", str(spec), "--json").json()["version"]
    rendered = cli("cv", "render", str(version["id"]), "--json")
    assert rendered.code == 0, rendered.err
    assert rendered.json()["version"]["pdf_path"].endswith("cv.pdf")
    ats = cli("cv", "ats-check", str(version["id"]), "--json")
    assert ats.code == 0 and ats.json()["status"] in ("pass", "warn")
    pdf = rendered.json()["version"]["pdf_path"]
    assert cli("cv", "audit", "--file", pdf, "--json").json()["audit"]["status"] == "clean"


def test_letter_audit_and_sent_recheck(cv_home, cli, offer_id, tmp_path):
    app = cli("apps", "create", "--offer", str(offer_id), "--json")
    assert app.code == 0, app.err
    app_id = app.json()["id"]
    body = "Dear Hiring Team,\n\nI built a REST API in Python and FastAPI for a fleet dashboard.\n\nKind regards,"
    letter = cli("cv", "letter", "--app", str(app_id), "--text", "-", "--json", stdin=body)
    assert letter.code == 0, letter.err
    data = letter.json()
    assert data["letter"]["number"] == 1 and data["audit"]["status"] == "clean"
    assert cli("cv", "audit", "--letter", str(app_id), "--json").json()["audit"]["status"] == "clean"
    assert "No sent" in cli("cv", "audit", "--sent").out

    assert cli("apps", "status", str(app_id), "applied").code == 0
    data = yaml.safe_load(cv_home.master_cv_file.read_text(encoding="utf-8"))
    data["do_not_mention"] = ["fleet dashboard"]
    cv_home.master_cv_file.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    recheck = cli("cv", "audit", "--sent", "--json")
    assert recheck.code == 0
    assert recheck.json()["flagged"] == 1
    assert "flagged now" in cli("cv", "audit", "--sent").out


def test_audit_arguments(cv_home, cli, tmp_path):
    assert cli("cv", "audit").code == 1
    assert cli("cv", "audit", "1", "--sent").code == 1
    note = tmp_path / "answer.txt"
    note.write_text("I am a Kubernetes expert with a CKA certificate.", encoding="utf-8")
    result = cli("cv", "audit", "--file", str(note))
    assert result.code == 0 and "flagged" in result.out
    assert cli("cv", "render", "99").code == 1


def test_commands_need_a_master_cv(home, cli):
    result = cli("cv", "validate")
    assert result.code == 1 and "No master CV" in result.err
