"""Per-application records for analytics (read-only).

Builds on :func:`ajs.services.metrics.application_facts` (core), so "sent", "responded",
"first response" and the funnel stage mean exactly the same here as in the dashboard.
Drafts and applications without ``applied_at`` are not records: they were never sent.

Outcome of a sent application (mutually exclusive, sums to the number sent):

- ``positive``: reached screening or a later stage, or has an interview (also when it
  was rejected later);
- ``rejected``: rejected without reaching screening;
- ``other_response``: the employer replied (e.g. a question) but neither of the above;
- ``silent``: no recorded reply at all (includes "ghosted" and withdrawn-without-reply).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from ..models import Application, ApplicationEvent, Company, CvVersion, Interview, Offer
from ..services.applications import STAGE_RANK
from ..services.evaluations import latest_by_offer
from ..services.metrics import application_facts
from ..services.profile import policies
from ..timeutil import now_local, to_aware, to_local

OUTCOMES = ("positive", "rejected", "other_response", "silent")

# Level words in job titles (en/pl/de). Word boundaries matter: "qa|test" without them
# matched "latest"; the first matching group wins.
TITLE_LEVELS: list[tuple[str, re.Pattern[str]]] = [
    ("principal/staff", re.compile(r"\b(?:principal|staff|distinguished)\b")),
    ("lead/head/architect", re.compile(r"\b(?:lead|head|architect|chief|leiter|leiterin|lider)\b")),
    ("manager/director", re.compile(r"\b(?:manager|director|vp|vice president|kierownik|dyrektor)\b")),
    ("senior", re.compile(r"\b(?:senior|sr|starszy|starsza)\b")),
    ("junior/entry", re.compile(r"\b(?:junior|jr|entry|graduate|trainee|intern|internship|apprentice|młodszy|młodsza|stażysta|praktykant|werkstudent|praktikant|azubi)\b")),
    ("mid", re.compile(r"\b(?:mid|regular|intermediate)\b")),
]


def title_level(title: str | None) -> str:
    low = (title or "").lower()
    for name, pattern in TITLE_LEVELS:
        if pattern.search(low):
            return name
    return "no level in title"


def _country(offer: Offer | None, company: Company | None) -> str | None:
    for value in (offer.country if offer else None, company.hq_country if company else None):
        text = (value or "").strip()
        if text:
            return text.upper() if len(text) == 2 else text
    return None


@dataclass
class AppRecord:
    id: int
    status: str
    applied_at: datetime  # local, timezone-aware
    age_days: float
    responded: bool
    positive: bool
    rejected: bool  # rejected at any stage
    outcome: str
    stage: int
    days_to_first_response: float | None
    attrs: dict[str, str | None] = field(default_factory=dict)


@dataclass
class Dataset:
    records: list[AppRecord]
    applications_total: int
    drafts: int
    now: datetime


def load_dataset(session: Session, *, now: datetime | None = None, profile: dict[str, Any] | None = None) -> Dataset:
    now = to_aware(now) if now else now_local()
    ghost_after = int(policies(profile or {}).get("ghosted_after_days") or 30)
    apps = list(session.exec(select(Application)).all())
    events: dict[int, list[ApplicationEvent]] = defaultdict(list)
    for event in session.exec(select(ApplicationEvent)).all():
        events[event.application_id].append(event)
    interviews: dict[int, list[Interview]] = defaultdict(list)
    for interview in session.exec(select(Interview)).all():
        interviews[interview.application_id].append(interview)
    offers = {o.id: o for o in session.exec(select(Offer)).all()}
    companies = {c.id: c for c in session.exec(select(Company)).all()}
    cvs = {c.id: c for c in session.exec(select(CvVersion)).all()}
    grades = latest_by_offer(session)

    records: list[AppRecord] = []
    drafts = 0
    for app in apps:
        if app.status == "draft" or app.applied_at is None:
            drafts += 1
            continue
        facts = application_facts(app, events[app.id], interviews[app.id], now, ghost_after)  # type: ignore[index]
        reached = {app.status} | {e.to_status for e in events[app.id] if e.to_status}  # type: ignore[index]
        positive = facts["stage"] >= STAGE_RANK["screening"] or bool(interviews[app.id])  # type: ignore[index]
        rejected = "rejected" in reached
        responded = bool(facts["responded"]) or positive
        if positive:
            outcome = "positive"
        elif rejected:
            outcome = "rejected"
        elif responded:
            outcome = "other_response"
        else:
            outcome = "silent"
        applied = to_local(app.applied_at)
        offer = offers.get(app.offer_id)
        company = companies.get(offer.company_id or offer.agency_id) if offer else None  # type: ignore[arg-type]
        evaluation = grades.get(app.offer_id)
        cv = cvs.get(app.cv_version_id) if app.cv_version_id else None
        records.append(
            AppRecord(
                id=app.id,  # type: ignore[arg-type]
                status=app.status,
                applied_at=applied,
                age_days=(now - applied).total_seconds() / 86400,
                responded=responded,
                positive=positive,
                rejected=rejected,
                outcome=outcome,
                stage=max(int(facts["stage"]), STAGE_RANK["screening"]) if positive else int(facts["stage"]),
                days_to_first_response=facts["days_to_first_response"],
                attrs={
                    "country": _country(offer, company),
                    "remote_mode": offer.remote_mode if offer else None,
                    "seniority": offer.seniority if offer else None,
                    "title_level": title_level(offer.title if offer else None),
                    "source": offer.source if offer else None,
                    "company_size": company.size_bucket if company else None,
                    "company_type": company.company_type if company else None,
                    "grade": evaluation.grade if evaluation else None,
                    "cv_variant": cv.label if cv else None,
                    "cv_track": evaluation.cv_track if evaluation else None,
                    "language": ((offer.language or "").lower() or None) if offer else None,
                    "channel": app.channel,
                },
            )
        )
    records.sort(key=lambda r: (r.applied_at, r.id))
    return Dataset(records=records, applications_total=len(apps), drafts=drafts, now=now)
