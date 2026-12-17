"""`ajs cv audit VERSION --accept --reason`: the user accepts claim errors they have read (fictional data)."""

from __future__ import annotations

import copy
import datetime as dt
import shutil
from pathlib import Path

import pytest

from ajs.cv.audit import AuditReport
from ajs.cv.issues import Issue
from ajs.models import Decision
from ajs.services import documents
from ajs.services.errors import PolicyBlocked, ServiceError
from ajs.services.offers import add_offer

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 1)
SENTENCE = "Cut the nightly build time from 40 to 12 minutes."


@pytest.fixture
def version(home, session, spec):
    shutil.copy(FIXTURES / "master.yaml", home.master_cv_file)
    offer = add_offer(session, {"title": "Backend Engineer", "company": "Acme Robotics", "language": "en",
                                "url": "https://jobs.example.com/acme/backend"}).offer
    session.flush()
    data = copy.deepcopy(spec)
    data["offer_id"] = offer.id
    created = documents.create_variant(session, home, data, today=TODAY)["version"]
    documents.render_version(session, home, created.id, engine="html", today=TODAY)
    return created


def _fake_audit(monkeypatch, findings):
    def fake(version, master, today):
        return AuditReport(findings=list(findings), sentences_checked=3, source="text"), "cv.txt"

    monkeypatch.setattr(documents, "_audit_cv", fake)


ERRORS = [Issue("error", "unsupported_number", "'40' is not supported by the master CV", sentence=SENTENCE, term="40"),
          Issue("error", "unsupported_number", "'12' is not supported by the master CV", sentence=SENTENCE, term="12")]


def test_accept_records_reason_and_decision(home, session, version, monkeypatch):
    _fake_audit(monkeypatch, ERRORS)
    assert documents.audit_version(session, home, version.id)["audit"]["status"] == "flagged"
    result = documents.accept_audit_flags(session, home, version_id=version.id, reason="true: build logs from 2025")
    assert result["accepted"] and version.audit_status == "accepted_by_user"
    assert version.audit_json["accepted"]["reason"] == "true: build logs from 2025"
    decision = session.get(Decision, result["decision_id"])
    assert decision.status == "answered" and decision.entity_type == "cv_version" and decision.entity_id == version.id
    # A later audit that finds the same flags keeps the acceptance...
    assert documents.audit_version(session, home, version.id)["audit"]["status"] == "accepted_by_user"
    # ...and a new flag makes the version flagged again.
    _fake_audit(monkeypatch, [*ERRORS, Issue("error", "unsupported_technology", "'Rust' is not in the master CV",
                                             sentence="Wrote services in Rust.", term="Rust")])
    assert documents.audit_version(session, home, version.id)["audit"]["status"] == "flagged"
    assert version.audit_status == "flagged"


def test_unconfirmed_facts_cannot_be_accepted(home, session, version, monkeypatch):
    _fake_audit(monkeypatch, [*ERRORS, Issue("needs_confirmation", "unconfirmed_fact", "uses unconfirmed fact 'x'", fact_id="x")])
    with pytest.raises(PolicyBlocked):
        documents.accept_audit_flags(session, home, version_id=version.id, reason="looks fine")
    assert version.audit_status == "flagged"


def test_reason_is_required_and_clean_needs_nothing(home, session, version, monkeypatch):
    with pytest.raises(ServiceError):
        documents.accept_audit_flags(session, home, version_id=version.id, reason="  ")
    _fake_audit(monkeypatch, [])
    result = documents.accept_audit_flags(session, home, version_id=version.id, reason="fine")
    assert result == {**result, "accepted": False, "status": "clean"}


def test_cli_accept(home, session, version, monkeypatch, cli):
    session.commit()
    result = cli("cv", "audit", str(version.id), "--accept")
    assert result.code == 1  # --reason is required
