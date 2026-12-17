"""Documents service: CV versions and cover letters in the data home (fictional data only)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
import yaml
from sqlmodel import select

from ajs.cv.schema import candidate_summary, file_sha256
from ajs.models import ApplicationEvent, CvVersion, Decision
from ajs.services import documents
from ajs.services.applications import change_status, create_application
from ajs.services.errors import Conflict, ServiceError
from ajs.services.offers import add_offer

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 1)  # same as conftest.TODAY
HAS_LATEX = shutil.which("pdflatex") is not None

LETTER = """Dear Hiring Team,

I am applying for the Backend Engineer role at Acme Robotics. I built a REST API in Python and FastAPI for a fleet dashboard.

I also reduced the test suite run time from 40 to 12 minutes with pytest.

Kind regards,
Alex Example
"""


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
def make_spec(spec):
    """BASE_SPEC from conftest, pointed at a real offer."""

    def build(offer_id: int, **changes) -> dict:
        return _spec(spec, offer_id, **changes)

    return build


def _spec(base: dict, offer_id: int, **changes) -> dict:
    spec = copy.deepcopy(base)
    spec["offer_id"] = offer_id
    spec.update(changes)
    return spec


def _set_master(paths, mutate) -> None:
    data = yaml.safe_load(paths.master_cv_file.read_text(encoding="utf-8"))
    mutate(data)
    paths.master_cv_file.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


# ------------------------------------------------------------------ variants


def test_create_variant_stores_spec_and_master_hash(cv_home, session, offer, make_spec):
    result = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)
    version = result["version"]
    assert version.id and version.kind == "variant" and version.offer_id == offer.id
    assert version.label == "acme-backend" and version.language == "en"
    assert version.spec_json["experience"][0]["id"] == "exp-acme"
    assert version.master_sha256 == documents.load_master_cv(cv_home).sha256
    assert version.audit_status == "not_run" and version.locked_at is None
    assert result["decision"] is None


def test_create_variant_errors_store_nothing(cv_home, session, offer, make_spec):
    bad = make_spec(offer.id, headline="Kubernetes expert with 15 years of Go")
    with pytest.raises(ServiceError) as exc:
        documents.create_variant(session, cv_home, bad, today=TODAY)
    assert "nothing was saved" in exc.value.message
    assert any("Go" in d or "15 years" in d or "Kubernetes" in d for d in exc.value.details)
    assert session.exec(select(CvVersion)).all() == []


def test_create_variant_offer_conflict_and_missing_offer(cv_home, session, offer, make_spec):
    with pytest.raises(ServiceError):
        documents.create_variant(session, cv_home, make_spec(offer.id), offer_id=offer.id + 1, today=TODAY)
    with pytest.raises(ServiceError):
        documents.create_variant(session, cv_home, make_spec(999), today=TODAY)


def test_unconfirmed_facts_create_a_pending_decision(cv_home, session, offer, make_spec):
    spec = make_spec(offer.id, allow_unconfirmed=True)
    spec["experience"][0]["bullets"].append("acme-k8s")
    result = documents.create_variant(session, cv_home, spec, today=TODAY)
    decision = result["decision"]
    assert decision is not None and decision.status == "pending"
    assert decision.entity_type == "cv_version" and decision.entity_id == result["version"].id
    assert "Kubernetes" in decision.context and "acme-k8s" not in decision.context  # the user sees the fact, not its id
    assert any(i.severity == "needs_confirmation" for i in result["issues"])


def test_missing_or_invalid_master(home, session):
    with pytest.raises(ServiceError, match="No master CV"):
        documents.load_master_cv(home)
    home.master_cv_file.write_text("schema_version: 1\nperson: {name: ''}\nexperience: nope\n", encoding="utf-8")
    with pytest.raises(ServiceError) as exc:
        documents.load_master_cv(home)
    assert exc.value.details


# ------------------------------------------------------------------- render


def test_render_html_writes_artifacts_and_audit(cv_home, session, offer, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    result = documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    out = cv_home.artifacts_dir / "cv" / str(version.id)
    assert {p.name for p in out.iterdir()} >= {"cv.html", "cv.txt", "spec.json", "audit.json"}
    assert version.pdf_path is None and version.ats_ok is None
    assert Path(version.html_path) == out / "cv.html"
    assert version.sha256 == file_sha256(out / "cv.html")
    assert version.audit_status == "clean", version.audit_json
    assert json.loads((out / "audit.json").read_text())["status"] == "clean"
    assert result["master_changed"] is False


@pytest.mark.latex
@pytest.mark.skipif(not HAS_LATEX, reason="pdflatex not installed")
def test_render_pdf_runs_ats_check(cv_home, session, offer, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    result = documents.render_version(session, cv_home, version.id, engine="latex", today=TODAY)
    assert version.pdf_path and Path(version.pdf_path).is_file()
    assert version.sha256 == file_sha256(version.pdf_path)
    assert version.page_count == 1 and version.ats_ok is True
    assert result["ats"]["status"] in ("pass", "warn")
    assert (Path(version.pdf_path).parent / "ats.json").is_file()
    assert documents.ats_check_version(session, cv_home, version.id, today=TODAY)["ats"]["status"] in ("pass", "warn")


def test_rerender_replaces_old_files(cv_home, session, offer, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    out = cv_home.artifacts_dir / "cv" / str(version.id)
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    (out / "stale.txt").write_text("old", encoding="utf-8")
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    assert not (out / "stale.txt").exists()


def test_locked_or_sent_versions_are_not_rerendered(cv_home, session, offer, profile, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    with pytest.raises(ServiceError, match="never rendered"):
        documents.lock_version(session, version.id)
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    app = create_application(session, {"offer_id": offer.id, "cv_version_id": version.id}, actor="agent", profile=profile)
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)  # draft: still editable
    change_status(session, app, "applied", actor="user")
    with pytest.raises(Conflict, match="already sent"):
        documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    locked = documents.lock_version(session, version.id)
    assert locked.locked_at is not None
    assert documents.lock_version(session, version.id).locked_at == locked.locked_at  # idempotent
    with pytest.raises(Conflict, match="locked"):
        documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)


def test_render_fails_when_master_no_longer_supports_the_spec(cv_home, session, offer, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    _set_master(cv_home, lambda d: d["experience"][0]["bullets"].pop(0))  # removes acme-api
    with pytest.raises(ServiceError, match="no longer matches"):
        documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)


# -------------------------------------------------------------------- audit


def test_audit_version_stored_unless_locked(cv_home, session, offer, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    before = documents.audit_version(session, cv_home, version.id, today=TODAY)  # not rendered: resolved variant
    assert before["stored"] and version.audit_status == "clean"
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    documents.lock_version(session, version.id)
    _set_master(cv_home, lambda d: d.setdefault("do_not_mention", []).append("Globex"))
    after = documents.audit_version(session, cv_home, version.id, today=TODAY)
    assert after["stored"] is False and after["audit"]["status"] == "flagged"
    assert any(f["code"] == "do_not_mention" for f in after["audit"]["findings"])
    assert version.audit_status == "clean"  # the audit kept from sending stays


def test_audit_any_file(cv_home, tmp_path):
    doc = tmp_path / "answer.md"
    doc.write_text("I have 10 years of Kubernetes experience and a CKA certificate.", encoding="utf-8")
    result = documents.audit_any_file(cv_home, doc, today=TODAY)
    assert result["audit"]["status"] == "flagged"
    with pytest.raises(ServiceError):
        documents.audit_any_file(cv_home, tmp_path / "missing.pdf")


# ------------------------------------------------------------------- letters


@pytest.fixture
def app(cv_home, session, offer, profile):
    return create_application(session, {"offer_id": offer.id}, actor="agent", profile=profile)


def test_split_letter_body():
    greeting, paragraphs, closing = documents.split_letter_body(LETTER, "Alex Example")
    assert greeting == "Dear Hiring Team," and closing == "Kind regards," and len(paragraphs) == 2
    greeting, paragraphs, closing = documents.split_letter_body("Only one paragraph.")
    assert greeting is None and closing is None and paragraphs == ["Only one paragraph."]


def test_render_letter_numbers_hashes_and_audits(cv_home, session, app):
    first = documents.render_letter(session, cv_home, app.id, LETTER, today=TODAY)
    letter = first["letter"]
    out = cv_home.artifacts_dir / "letters" / str(app.id) / "1"
    assert Path(letter["dir"]) == out and letter["number"] == 1
    assert {p.name for p in out.iterdir()} == {"letter.md", "letter.html", "letter.txt", "body.md", "audit.json", "meta.json"}
    assert letter["sha256"]["md"] == file_sha256(out / "letter.md")
    assert letter["audit_status"] == "clean", first["audit"]
    md = (out / "letter.md").read_text(encoding="utf-8")
    assert "alex@example.com" in md and "Acme Robotics" in md and "Application: Backend Engineer" in md
    assert md.count("Kind regards,") == 1
    second = documents.render_letter(session, cv_home, app.id, "Hallo,\n\nIch bewerbe mich.", language="de", today=TODAY)
    assert second["letter"]["number"] == 2
    assert "Mit freundlichen Grüßen" in (out.parent / "2" / "letter.md").read_text(encoding="utf-8")
    assert [x["number"] for x in documents.list_letters(cv_home, app.id)] == [1, 2]
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == app.id)).all()
    assert sum("Cover letter" in (e.summary or "") for e in events) == 2


def test_letter_claims_are_flagged_and_unconfirmed_facts_create_a_decision(cv_home, session, app):
    body = "Dear Hiring Team,\n\nI have 9 years of Go experience. I wrote Helm charts and deployed services to Kubernetes clusters."
    result = documents.render_letter(session, cv_home, app.id, body, today=TODAY)
    assert result["letter"]["audit_status"] == "flagged"
    codes = {f["code"] for f in result["audit"]["findings"]}
    assert "unsupported_technology" in codes
    decision = result["decision"]
    assert decision is not None and decision.entity_type == "application" and "Kubernetes" in decision.context and "acme-k8s" not in decision.context


def test_letter_errors(cv_home, session, app):
    with pytest.raises(ServiceError, match="empty"):
        documents.render_letter(session, cv_home, app.id, "\n\n", today=TODAY)
    with pytest.raises(ServiceError, match="language"):
        documents.render_letter(session, cv_home, app.id, "Text.", language="xx", today=TODAY)
    with pytest.raises(ServiceError, match="footer note"):
        documents.render_letter(session, cv_home, app.id, "Text.", footer_note="sum-backend", today=TODAY)


def test_lock_application_documents_and_recheck_sent(cv_home, session, offer, app, make_spec):
    version = documents.create_variant(session, cv_home, make_spec(offer.id), today=TODAY)["version"]
    documents.render_version(session, cv_home, version.id, engine="html", today=TODAY)
    app.cv_version_id = version.id
    session.add(app)
    documents.render_letter(session, cv_home, app.id, LETTER, today=TODAY)
    assert documents.recheck_sent(session, cv_home, today=TODAY)["checked"] == 0  # draft: nothing sent yet
    change_status(session, app, "applied", actor="user")
    locked = documents.lock_application_documents(session, cv_home, app.id)
    assert locked["cv_version_id"] == version.id and locked["letter"]["locked_at"]
    clean = documents.recheck_sent(session, cv_home, today=TODAY)
    assert clean["checked"] == 2 and clean["flagged"] == 0

    # The user corrects the master CV after sending: Globex must never be mentioned, and the
    # test-suite numbers turn out to be unconfirmed.
    def correct(data):
        data["do_not_mention"] = [{"phrase": "Globex", "reason": "left on bad terms"}]
        data["experience"][0]["bullets"][1]["confirmed"] = False

    _set_master(cv_home, correct)
    report = documents.recheck_sent(session, cv_home, today=TODAY)
    assert report["flagged"] == 2
    cv_doc = next(d for d in report["documents"] if d["kind"] == "cv")
    assert cv_doc["status_when_sent"] == "clean" and cv_doc["status_now"] == "flagged"
    assert {"do_not_mention", "unconfirmed_fact"} <= {f["code"] for f in cv_doc["findings"]}
    letter_doc = next(d for d in report["documents"] if d["kind"] == "letter")
    assert letter_doc["status_now"] == "flagged"
    assert documents.audit_letter(session, cv_home, app.id)["stored"] is False


# --------------------------------------------------------- evaluator summary


def test_candidate_summary_has_no_contacts_or_unconfirmed_facts(master_path):
    data = yaml.safe_load(master_path.read_text(encoding="utf-8"))
    text = candidate_summary(data, today=TODAY)
    for private in ("Alex Example", "@example.com", "+00", "github.com", "email", "phone"):
        assert private not in text
    for unconfirmed in ("Initrode", "Kubernetes", "CKA", "German"):
        assert unconfirmed not in text
    assert "Acme Robotics" in text and "Python" in text and "English B2" in text
    assert len(text) < 2500
    data["do_not_mention"] = ["Globex"]
    assert "Globex" not in candidate_summary(data, today=TODAY)
    assert isinstance(candidate_summary({"person": "broken", "experience": "nope"}), str)  # never raises
    assert candidate_summary(None) == ""  # type: ignore[arg-type]


def test_eval_export_uses_candidate_summary(cv_home, session, offer, tmp_path):
    from ajs.services.evaluations import export_batches

    master = yaml.safe_load(cv_home.master_cv_file.read_text(encoding="utf-8"))
    result = export_batches(session, out_dir=tmp_path / "batches", profile={}, master_cv=master)
    batch = json.loads(Path(result["batches"][0]["file"]).read_text(encoding="utf-8"))
    experience = batch["candidate"]["experience"]
    assert isinstance(experience, str) and "Acme Robotics" in experience
    assert "alex@example.com" not in json.dumps(batch) and "Initrode" not in json.dumps(batch)


def test_decisions_are_not_duplicated_by_repeated_audits(cv_home, session, offer, make_spec):
    spec = make_spec(offer.id, allow_unconfirmed=True)
    spec["experience"][0]["bullets"].append("acme-k8s")
    version = documents.create_variant(session, cv_home, spec, today=TODAY)["version"]
    documents.audit_version(session, cv_home, version.id, today=TODAY)
    documents.audit_version(session, cv_home, version.id, today=TODAY)
    pending = session.exec(select(Decision).where(Decision.entity_type == "cv_version")).all()
    assert len(pending) == 1
