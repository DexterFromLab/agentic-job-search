"""A small, fully known job search built through the core services (fictional data).

``NOW`` is Wednesday 2026-12-16 12:00 in the test time zone (Europe/Berlin). Cohorts
(ISO weeks) and the expected numbers:

========  =========  ==========================================================
cohort    sent       applications (days after sending -> what happened)
========  =========  ==========================================================
2026-W47  5 (DE)     a1 rejected +3 | a2 screening +5, rejected +12 | a3 silent
                     a4 e-mail question +2 | a5 withdrawn +6 (no reply)
2026-W48  4 (PL)     b1 screening +10 | b2 ghosted +19 | b3 silent | b4 interview +4
2026-W49  1 (PL)     d1 silent (10 days old: cohort not mature at 14 days)
2026-W50  3 (US)     c1 rejected +1 | c2 silent | c3 silent
drafts    2          never sent, never counted
========  =========  ==========================================================
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=ZoneInfo("Europe/Berlin"))

PLAN = [
    # key, country, source, days ago, events [(what, days after sending)], grade
    ("a1", "DE", "greenhouse", 30, [("rejected", 3)], "A"),
    ("a2", "DE", "greenhouse", 30, [("screening", 5), ("rejected", 12)], "A"),
    ("a3", "DE", "greenhouse", 30, [], "B"),
    ("a4", "DE", "greenhouse", 30, [("email_in", 2)], "B"),
    ("a5", "DE", "greenhouse", 30, [("withdrawn", 6)], "C"),
    ("b1", "PL", "job_board", 20, [("screening", 10)], "A"),
    ("b2", "PL", "job_board", 20, [("ghosted", 19)], "B"),
    ("b3", "PL", "job_board", 20, [], None),
    ("b4", "PL", "job_board", 20, [("interview", 4)], "B"),
    ("d1", "PL", "job_board", 10, [], None),
    ("c1", "US", "lever", 3, [("rejected", 1)], None),
    ("c2", "US", "lever", 3, [], None),
    ("c3", "US", "lever", 3, [], None),
]


def build_search(session, profile, now: datetime = NOW) -> dict[str, int]:
    from ajs.models import CvVersion
    from ajs.services.applications import add_event, change_status, create_application
    from ajs.services.companies import add_company
    from ajs.services.evaluations import add_evaluation
    from ajs.services.interviews import add_interview
    from ajs.services.offers import add_offer

    companies = {
        "DE": add_company(session, {"name": "Acme Robotics", "hq_country": "DE", "size_bucket": "51-200", "company_type": "startup"}).company,
        "PL": add_company(session, {"name": "Harbor Foods Example", "hq_country": "PL", "size_bucket": "1001-5000", "company_type": "corporation"}).company,
        "US": add_company(session, {"name": "Northwind Logistics", "size_bucket": "201-500", "company_type": "product"}).company,
    }
    cv = CvVersion(label="robotics-v1", kind="variant", language="en")
    session.add(cv)
    session.flush()
    ids: dict[str, int] = {}
    for key, country, source, days_ago, events, grade in PLAN:
        offer = add_offer(
            session,
            {
                "title": f"Engineer {key}",
                "company": companies[country].name,
                "source": source,
                "country": country if country != "US" else None,
                "url": f"https://jobs.example.com/{key}",
                "remote_mode": "remote" if country == "DE" else "hybrid",
                "language": "en",
            },
            profile=profile,
        ).offer
        if grade:
            add_evaluation(session, {"offer_id": offer.id, "grade": grade, "reasons": "fictional", "cv_track": "robotics"})
        sent_at = now - timedelta(days=days_ago)
        app = create_application(
            session,
            {"offer_id": offer.id, "status": "applied", "applied_at": sent_at, "channel": "form",
             "cv_version_id": cv.id if key.startswith("a") else None},
            actor="agent",
            profile=profile,
            enforce_limit=False,
        )
        for what, after in events:
            at = sent_at + timedelta(days=after)
            if what == "email_in":
                add_event(session, app, type="email_in", summary="Question from the employer", actor="user", at=at)
            elif what == "interview":
                interview = add_interview(session, {"application_id": app.id, "scheduled_at": at + timedelta(days=2), "kind": "screening"}, actor="agent")
                interview.created_at = at  # recorded when the invitation arrived
                session.add(interview)
            else:
                change_status(session, app, what, actor="user", at=at)
        ids[key] = app.id
    for key in ("x1", "x2"):
        offer = add_offer(session, {"title": f"Draft role {key}", "company": "Acme Robotics", "url": f"https://jobs.example.com/{key}"}, profile=profile).offer
        ids[key] = create_application(session, {"offer_id": offer.id}, actor="agent", profile=profile, enforce_limit=False).id
    session.commit()
    return ids


@pytest.fixture
def search(session, profile) -> dict[str, int]:
    return build_search(session, profile)


@pytest.fixture
def now() -> datetime:
    """The fixed 'now' of the synthetic search."""
    return NOW


@pytest.fixture
def builder():
    """``builder(session, profile, now=...)``: build the synthetic search at another 'now'."""
    return build_search
