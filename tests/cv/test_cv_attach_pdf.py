"""`ajs cv attach-pdf`: a PDF the user printed from the HTML CV (fictional data only).

The PDFs here are built with a minimal text-PDF writer (see conftest.write_text_pdf), so the
tests need neither LaTeX nor Chromium.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
import yaml

from ajs.cv.pdf import compare_words, looks_like_pdf
from ajs.cv.schema import file_sha256
from ajs.services import documents
from ajs.services.applications import change_status, create_application
from ajs.services.errors import NotFound, PolicyBlocked, ServiceError
from ajs.services.offers import add_offer
from ajs.services.packages import prepare_package

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 1)  # same as conftest.TODAY


def date_title(n: int, total: int) -> str:
    return "01/12/2026, 09:47 Alex Example - CV"


def page_of(n: int, total: int) -> str:
    return f"Page {n} of {total}"


def file_url(n: int, total: int) -> str:
    return f"file:///home/alex/agentic-job-search-data/artifacts/cv/1/cv.html {n}/{total}"


@pytest.fixture
def cv_home(home):
    shutil.copy(FIXTURES / "master.yaml", home.master_cv_file)
    return home


@pytest.fixture
def offer(cv_home, session):
    result = add_offer(session, {"title": "Backend Engineer", "company": "Acme Robotics", "language": "en",
                                 "url": "https://jobs.example.com/acme/backend"})
    session.flush()
    return result.offer


@pytest.fixture
def make_version(cv_home, session, offer, spec):
    """A CV version rendered to HTML only (no LaTeX, no browser module): what a typical user has."""

    def make(**changes):
        data = copy.deepcopy(spec)
        data["offer_id"] = offer.id
        data.update(changes)
        version = documents.create_variant(session, cv_home, data, today=TODAY)["version"]
        documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
        assert version.pdf_path is None
        return version

    return make


def test_attach_copies_hashes_and_checks(cv_home, session, make_version, save_as_pdf, tmp_path):
    version = make_version()
    (tmp_path / "Downloads").mkdir()
    saved = save_as_pdf(Path(version.html_path), tmp_path / "Downloads" / "Alex Example - CV.pdf")
    result = documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)

    out = cv_home.artifacts_dir / "cv" / str(version.id)
    target = out / "cv.pdf"
    assert Path(version.pdf_path) == target and target.read_bytes() == saved.read_bytes()
    assert version.sha256 == file_sha256(target) == result["pdf"]["sha256"]
    assert version.page_count == 1 and result["match"]["ok"] and result["match"]["missing_count"] == 0
    assert version.ats_ok is True and result["ats"]["status"] in ("pass", "warn")
    assert json.loads((out / "ats.json").read_text())["path"] == str(target)
    audit = json.loads((out / "audit.json").read_text())
    assert audit["audited_file"] == str(target) and version.audit_status == "clean", audit
    assert json.loads((out / "attach.json").read_text())["source_name"] == "Alex Example - CV.pdf"
    assert documents.ats_check_version(session, cv_home, version.id, today=TODAY)["ats"]["status"] in ("pass", "warn")


def test_attached_pdf_goes_into_a_sealed_package(cv_home, session, offer, profile, make_version, save_as_pdf, tmp_path):
    version = make_version()
    app = create_application(session, {"offer_id": offer.id, "cv_version_id": version.id}, actor="agent", profile=profile)
    with pytest.raises(ServiceError, match="attach-pdf") as exc:
        prepare_package(session, cv_home, app.id, cv_version_id=version.id, profile=profile)
    assert "uv sync --extra browser" in exc.value.message and version.html_path in exc.value.message
    documents.attach_pdf(session, cv_home, version.id, save_as_pdf(Path(version.html_path), tmp_path / "cv.pdf"), today=TODAY)
    result = prepare_package(session, cv_home, app.id, cv_version_id=version.id, profile=profile)
    assert result.package.cv_sha256 == version.sha256 and not result.unchanged


def test_headers_footers_and_page_breaks_are_tolerated(cv_home, session, make_version, save_as_pdf, tmp_path):
    version = make_version()
    saved = save_as_pdf(Path(version.html_path), tmp_path / "cv.pdf", per_page=12, header=date_title, footer=page_of)
    result = documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)
    assert result["match"]["ok"] and result["match"]["extra_count"] > 0
    assert version.page_count >= 2


def test_browser_file_path_in_footer_is_refused(cv_home, session, make_version, save_as_pdf, tmp_path):
    version = make_version()
    saved = save_as_pdf(Path(version.html_path), tmp_path / "cv.pdf", header=date_title, footer=file_url)
    with pytest.raises(ServiceError, match="headers and footers") as exc:
        documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)
    assert exc.value.exit_code == 1 and "untick" in " ".join(exc.value.details)
    assert version.pdf_path is None and not (cv_home.artifacts_dir / "cv" / str(version.id) / "cv.pdf").exists()


def test_wrong_file_is_refused(cv_home, session, make_version, save_as_pdf, make_text_pdf, tmp_path):
    version = make_version()
    letter = make_text_pdf(tmp_path / "letter.pdf", [[
        "Dear Hiring Team,",
        "I am applying for the Data Analyst role at Initech. I enjoy working with spreadsheets and dashboards,",
        "and I would like to bring my reporting experience to your finance team in Example City.",
        "Kind regards, Jordan Sample",
    ] * 6])
    other = make_version(label="globex-only", headline="Software Engineer", footer_note=None,
                         experience=[{"id": "exp-globex"}], skills=["sk-git", "sk-ros"], projects=["prj-planner"])
    other_pdf = save_as_pdf(Path(other.html_path), tmp_path / "other.pdf")
    for wrong in (letter, other_pdf):
        with pytest.raises(ServiceError, match="wrong file") as exc:
            documents.attach_pdf(session, cv_home, version.id, wrong, today=TODAY)
        assert exc.value.exit_code == 1 and exc.value.details
    assert version.pdf_path is None and version.sha256 == file_sha256(version.html_path)
    assert {p.name for p in (cv_home.artifacts_dir / "cv" / str(version.id)).iterdir()} == {
        "cv.html", "cv.txt", "spec.json", "audit.json"}


def test_not_a_pdf_or_missing_file(cv_home, session, make_version, make_text_pdf, tmp_path):
    version = make_version()
    fake = tmp_path / "cv.pdf"
    fake.write_text("Alex Example\nSoftware Engineer\n", encoding="utf-8")
    with pytest.raises(ServiceError, match="is not a PDF"):
        documents.attach_pdf(session, cv_home, version.id, fake, today=TODAY)
    with pytest.raises(NotFound):
        documents.attach_pdf(session, cv_home, version.id, tmp_path / "nowhere.pdf", today=TODAY)
    scan = make_text_pdf(tmp_path / "scan.pdf", [[]])  # a PDF without a text layer
    with pytest.raises(ServiceError, match="image or a scan"):
        documents.attach_pdf(session, cv_home, version.id, scan, today=TODAY)


def test_needs_a_rendered_and_current_html(cv_home, session, offer, spec, make_version, save_as_pdf, make_text_pdf, tmp_path):
    data = copy.deepcopy(spec)
    data["offer_id"] = offer.id
    unrendered = documents.create_variant(session, cv_home, data, today=TODAY)["version"]
    with pytest.raises(ServiceError, match="render it first"):
        documents.attach_pdf(session, cv_home, unrendered.id, make_text_pdf(tmp_path / "x.pdf", [["Alex Example"]]), today=TODAY)

    version = make_version()
    saved = save_as_pdf(Path(version.html_path), tmp_path / "cv.pdf")
    master = yaml.safe_load(cv_home.master_cv_file.read_text(encoding="utf-8"))
    master["experience"][0]["bullets"][0]["text"] = "Built a REST API in Python and FastAPI for the fleet dashboard."
    cv_home.master_cv_file.write_text(yaml.safe_dump(master, sort_keys=False, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ServiceError, match="out of date"):
        documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)


def test_sealed_sent_or_locked_versions_are_refused(cv_home, session, offer, profile, make_version, save_as_pdf, tmp_path):
    version = make_version()
    saved = save_as_pdf(Path(version.html_path), tmp_path / "cv.pdf")
    documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)
    app = create_application(session, {"offer_id": offer.id, "cv_version_id": version.id}, actor="agent", profile=profile)
    package = prepare_package(session, cv_home, app.id, cv_version_id=version.id, profile=profile).package
    before = version.sha256
    with pytest.raises(PolicyBlocked, match="sealed application package") as exc:
        documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)
    assert exc.value.exit_code == 2 and f"package {package.id}" in exc.value.message
    assert version.sha256 == before

    change_status(session, app, "applied", actor="user")
    with pytest.raises(PolicyBlocked, match="already sent"):
        documents.attach_pdf(session, cv_home, version.id, saved, today=TODAY)

    unsent = make_version(label="second")
    documents.lock_version(session, unsent.id)
    with pytest.raises(PolicyBlocked, match="locked"):
        documents.attach_pdf(session, cv_home, unsent.id, save_as_pdf(Path(unsent.html_path), tmp_path / "2.pdf"), today=TODAY)


def test_superseded_package_does_not_block(cv_home, session, offer, profile, make_version, save_as_pdf, tmp_path):
    first, second = make_version(label="first"), make_version(label="second")
    for v in (first, second):
        documents.attach_pdf(session, cv_home, v.id, save_as_pdf(Path(v.html_path), tmp_path / f"{v.id}.pdf"), today=TODAY)
    app = create_application(session, {"offer_id": offer.id, "cv_version_id": first.id}, actor="agent", profile=profile)
    prepare_package(session, cv_home, app.id, cv_version_id=first.id, profile=profile)
    prepare_package(session, cv_home, app.id, cv_version_id=second.id, profile=profile)  # supersedes the first package
    documents.attach_pdf(session, cv_home, first.id, save_as_pdf(Path(first.html_path), tmp_path / "again.pdf"), today=TODAY)


# ------------------------------------------------------------------ text comparison


def test_compare_words_tolerates_extraction_quirks():
    cv = "Alex Example\nBackend Engineer\nBuilt a REST API in Python and FastAPI for the fleet dashboard.\n" * 8
    quirky = cv.replace("FastAPI", "Fast API").replace("fleet dashboard", "ﬂeetdashboard")  # split, ligature, merged
    match = compare_words(cv, quirky, pages=1)
    assert match.ok and not match.missing and not match.extra
    assert not compare_words(cv, "Jordan Sample, Data Analyst, spreadsheets " * 20, pages=1).ok
    assert compare_words("", "anything", pages=1).reason


def test_looks_like_pdf(tmp_path, make_text_pdf):
    assert looks_like_pdf(make_text_pdf(tmp_path / "a.pdf", [["x"]]))
    (tmp_path / "b.pdf").write_bytes(b"PK\x03\x04 not a pdf")
    assert not looks_like_pdf(tmp_path / "b.pdf") and not looks_like_pdf(tmp_path / "missing.pdf")


# ------------------------------------------------------------------ CLI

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


def test_cli_attach_pdf(cv_home, cli, offer, session, save_as_pdf, make_text_pdf, tmp_path):
    session.commit()
    version = cli("cv", "variant", "--offer", str(offer.id), "--spec", "-", "--json", stdin=SPEC).json()["version"]
    vid = str(version["id"])
    rendered = cli("cv", "render", vid, "--engine", "html", "--json").json()
    assert "attach-pdf" in rendered["no_pdf"]
    html = Path(rendered["version"]["html_path"])

    no_pdf = cli("cv", "ats-check", vid)
    assert no_pdf.code == 1 and f"ajs cv attach-pdf {vid} FILE" in no_pdf.err and str(html) in no_pdf.err

    wrong = cli("cv", "attach-pdf", vid, str(make_text_pdf(tmp_path / "w.pdf", [["Jordan Sample", "Data Analyst"] * 30])), "--json")
    assert wrong.code == 1 and wrong.json()["ok"] is False and "wrong file" in wrong.json()["error"]

    attached = cli("cv", "attach-pdf", vid, str(save_as_pdf(html, tmp_path / "cv.pdf")), "--json")
    assert attached.code == 0, attached.out
    data = attached.json()
    assert data["ok"] and data["version"]["pdf_path"].endswith("cv.pdf") and data["ats"]["ok"] is True
    assert data["audit"]["status"] == "clean" and data["match"]["ok"]
    assert "PDF attached" in cli("cv", "attach-pdf", vid, str(tmp_path / "cv.pdf")).out
    assert cli("cv", "ats-check", vid).code == 0

    app_id = str(cli("apps", "create", "--offer", str(offer.id), "--json").json()["id"])
    assert cli("apply", "prepare", app_id, "--cv-version", vid).code == 0
    blocked = cli("cv", "attach-pdf", vid, str(tmp_path / "cv.pdf"), "--json")
    assert blocked.code == 2 and blocked.json()["exit_code"] == 2
