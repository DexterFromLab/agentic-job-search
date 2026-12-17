"""A stopped company and a company in process or after a rejection (methodology R20, R50)."""

from datetime import timedelta

import pytest

from ajs.models import Company
from ajs.services.applications import change_status, create_application
from ajs.services.companies import resume_company, stop_company
from ajs.services.errors import PolicyBlocked
from ajs.services.offers import add_offer
from ajs.timeutil import now_utc

PROFILE = {"policies": {"reapply_cooldown_days": 90, "max_open_applications_per_company": 5}}


def _offer(session, title, n):
    return add_offer(session, {"title": title, "company": "Bluefin Mobility", "url": f"https://jobs.example.com/b/{n}"}).offer


def test_a_stopped_company_gets_no_new_application(session):
    first = _offer(session, "QA Engineer", 1)
    draft = create_application(session, {"offer_id": first.id}, actor="agent", profile=PROFILE)
    company = session.get(Company, first.company_id)
    result = stop_company(session, company, reason="I do not want to work there", actor="user")
    assert result["drafts"] == [draft.id]
    second = _offer(session, "Test Lead", 2)
    with pytest.raises(PolicyBlocked, match="stopped applying"):
        create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE)
    with pytest.raises(PolicyBlocked):
        resume_company(session, company, reason="changed my mind", actor="agent")
    assert resume_company(session, company, reason="I changed my mind", actor="user")["resumed"]
    assert create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE).id


def test_an_open_process_or_a_recent_rejection_blocks_other_roles(session):
    first = _offer(session, "QA Engineer", 1)
    app = create_application(session, {"offer_id": first.id}, actor="agent", profile=PROFILE)
    change_status(session, app, "applied", actor="user", summary="sent")
    change_status(session, app, "screening", actor="user", summary="call booked")
    second = _offer(session, "Test Lead", 2)
    with pytest.raises(PolicyBlocked, match="recruitment process"):
        create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE)
    change_status(session, app, "rejected", actor="user", summary="no after the call")
    with pytest.raises(PolicyBlocked, match="rejected you"):
        create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE)
    second.user_exception = "the hiring manager invited me to apply"
    assert create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE).id


def test_an_old_rejection_does_not_block(session):
    first = _offer(session, "QA Engineer", 1)
    app = create_application(session, {"offer_id": first.id}, actor="agent", profile=PROFILE)
    change_status(session, app, "applied", actor="user", summary="sent", at=now_utc() - timedelta(days=200))
    change_status(session, app, "rejected", actor="user", summary="no", at=now_utc() - timedelta(days=190))
    second = _offer(session, "Test Lead", 2)
    assert create_application(session, {"offer_id": second.id}, actor="agent", profile=PROFILE).id
