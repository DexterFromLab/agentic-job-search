"""Applications and their status history.

Every status change goes through :func:`change_status`, which writes an
``ApplicationEvent`` with the ``actor`` that caused it. Creating applications
enforces two guards: one active application per offer, and the per-company limit
from ``profile.policies.max_open_applications_per_company``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from ..labels import LABELS
from ..models import Application, ApplicationEvent, Company, CvVersion, Offer, Recruiter
from ..timeutil import now_utc, to_aware
from .common import add_tag, check_actor, check_choice, coerce_datetime, get_or_404, reject_unknown, touch
from .companies import group_company_ids, stop_message, stopped_company
from .errors import Conflict, PolicyBlocked, ServiceError
from .profile import company_limit, reapply_cooldown_days

# Tag given to an offer as soon as an application exists for it (also a draft).
APPLIED_TAG = "applied"

STATUSES = tuple(LABELS["status"])
# Statuses meaning the employer reacted (a rejection counts too).
RESPONSE_STATUSES = {"responded", "screening", "technical", "final", "offer", "accepted", "rejected"}
TERMINAL_STATUSES = {"accepted", "rejected", "withdrawn"}
NOT_SENT_STATUSES = {"draft", "withdrawn"}
OPEN_STATUSES = ("applied", "responded", "screening", "technical", "final", "offer")
# Funnel rank (how far an application got).
STAGE_RANK = {
    "applied": 1,
    "responded": 2,
    "screening": 3,
    "technical": 4,
    "final": 5,
    "offer": 6,
    "accepted": 6,
}
FUNNEL_STAGES = [
    ("applied", "Sent"),
    ("responded", "Got a reply"),
    ("screening", "Screening"),
    ("technical", "Technical"),
    ("final", "Final"),
    ("offer", "Offer"),
]

APPLICATION_FIELDS = {
    "offer_id", "status", "applied_at", "channel", "cv_version_id", "expected_salary_text", "mail_thread_id",
    "next_action", "next_action_at", "notes", "cover_text",
}


def mark_offer_applied(session: Session, offer_id: int) -> None:
    """Tag the offer "applied"; a new offer with a draft application becomes shortlisted."""
    offer = session.get(Offer, offer_id)
    if offer is None:
        return
    add_tag(session, offer, APPLIED_TAG)
    if offer.triage_status == "new":
        offer.triage_status = "shortlisted"
        touch(offer)
    session.add(offer)


def _last_correction(session: Session, app: Application) -> ApplicationEvent | None:
    """The latest move back to ``draft`` made by the user (a corrected record)."""
    return session.exec(
        select(ApplicationEvent)
        .where(
            ApplicationEvent.application_id == app.id,
            ApplicationEvent.type == "status_change",
            ApplicationEvent.to_status == "draft",
            ApplicationEvent.from_status != "draft",
            col(ApplicationEvent.actor).in_(["user", "dashboard"]),
        )
        .order_by(col(ApplicationEvent.id).desc())
    ).first()


def sent_evidence(session: Session, app: Application) -> list[str]:
    """Why this application counts as sent, from records that a status edit alone does not erase.

    The status, the sending date and the history all count. Only a correction by the user
    (a move back to ``draft`` with a reason) clears what came before it. A withdrawal after
    sending keeps the sending date: the application was sent.
    """
    reasons: list[str] = []
    if app.status not in NOT_SENT_STATUSES:
        reasons.append(f"application {app.id} is '{app.status}'")
    if app.applied_at is not None:
        reasons.append(f"application {app.id} has a sending date ({to_aware(app.applied_at):%Y-%m-%d})")
    correction = _last_correction(session, app)
    query = select(ApplicationEvent).where(
        ApplicationEvent.application_id == app.id,
        ApplicationEvent.type == "status_change",
        col(ApplicationEvent.to_status).not_in(sorted(NOT_SENT_STATUSES)),
    )
    if correction is not None:
        query = query.where(col(ApplicationEvent.id) > correction.id)  # recorded after the correction
    moved = session.exec(query.order_by(col(ApplicationEvent.id).desc())).first()
    if moved is not None:
        reasons.append(f"its history shows it was recorded as '{moved.to_status}'")
    return reasons


def apply_status_side_effects(session: Session, app: Application, to_status: str, at: datetime) -> None:
    if to_status == "draft":
        app.applied_at = None  # a corrected record (checked in change_status)
    if to_status not in NOT_SENT_STATUSES and app.applied_at is None:
        app.applied_at = at
    if to_status not in NOT_SENT_STATUSES:
        offer = session.get(Offer, app.offer_id)
        if offer is not None and offer.triage_status in ("new", "shortlisted"):
            offer.triage_status = "applied"
            touch(offer)
            session.add(offer)
    app.status = to_status
    touch(app)
    session.add(app)


def change_status(
    session: Session,
    app: Application,
    to_status: str,
    *,
    actor: str,
    summary: str | None = None,
    at: datetime | None = None,
    recruiter_id: int | None = None,
    message_id: str | None = None,
    calendar_event_id: str | None = None,
) -> ApplicationEvent:
    check_choice("status", to_status, "status")
    check_actor(actor)
    if to_status == app.status:
        raise Conflict(f"Application {app.id} already has status '{app.status}'")
    if to_status == "draft" and sent_evidence(session, app):
        # Un-sending an application is a correction of the record that only the user can make:
        # otherwise a status edit would reopen the way to sending it twice.
        if actor not in ("user", "dashboard") or not (summary or "").strip():
            raise PolicyBlocked(
                f"Application {app.id} is recorded as '{app.status}'. Moving it back to '{to_status}' corrects the "
                "record and is the user's decision: with their explicit word, record it with --actor user and a "
                "summary of what they said (for example \"it was never sent: the form failed\")."
            )
    if recruiter_id is not None and session.get(Recruiter, recruiter_id) is None:
        raise ServiceError(f"Recruiter {recruiter_id} does not exist")
    at = at or now_utc()
    event = ApplicationEvent(
        application_id=app.id,
        at=at,
        type="status_change",
        from_status=app.status,
        to_status=to_status,
        summary=summary,
        recruiter_id=recruiter_id,
        message_id=message_id,
        calendar_event_id=calendar_event_id,
        actor=actor,
    )
    session.add(event)
    apply_status_side_effects(session, app, to_status, at)
    session.flush()
    return event


def add_event(
    session: Session,
    app: Application,
    *,
    type: str,  # noqa: A002 - mirrors the column name
    summary: str | None,
    actor: str,
    at: datetime | None = None,
    recruiter_id: int | None = None,
    message_id: str | None = None,
    calendar_event_id: str | None = None,
) -> ApplicationEvent:
    """Non-status history entry (note, call, e-mail...). Status changes use :func:`change_status`."""
    check_choice("event_type", type, "type")
    check_actor(actor)
    if type == "status_change":
        raise ServiceError("Use change_status for status changes (they must update the application too)")
    if recruiter_id is not None and session.get(Recruiter, recruiter_id) is None:
        raise ServiceError(f"Recruiter {recruiter_id} does not exist")
    event = ApplicationEvent(
        application_id=app.id,
        at=at or now_utc(),
        type=type,
        summary=summary,
        recruiter_id=recruiter_id,
        message_id=message_id,
        calendar_event_id=calendar_event_id,
        actor=actor,
    )
    session.add(event)
    session.flush()
    return event


# ------------------------------------------------------------------- company limit


def limit_company(session: Session, offer: Offer) -> Company | None:
    """The company the limit applies to: the end client, else the agency, else none."""
    company_id = offer.company_id or offer.agency_id
    return session.get(Company, company_id) if company_id else None


def _offers_of(session: Session, company_ids: list[int]) -> list[Offer]:
    """Offers whose limit company (end client, else agency) is one of ``company_ids``."""
    return list(
        session.exec(
            select(Offer).where(
                col(Offer.company_id).in_(company_ids)
                | (col(Offer.company_id).is_(None) & col(Offer.agency_id).in_(company_ids))
            )
        ).all()
    )


def active_applications_for_company(session: Session, company_id: int) -> list[Application]:
    """Open applications plus drafts (drafts are about to be sent) for the company or its whole group."""
    company = session.get(Company, company_id)
    company_ids = group_company_ids(session, company) if company else [company_id]
    offer_ids = [o.id for o in _offers_of(session, company_ids)]
    if not offer_ids:
        return []
    statuses = list(OPEN_STATUSES) + ["draft"]
    return list(
        session.exec(
            select(Application).where(col(Application.offer_id).in_(offer_ids), col(Application.status).in_(statuses))
        ).all()
    )


def check_company_limit(session: Session, offer: Offer, profile: dict[str, Any] | None) -> dict[str, Any]:
    limit = company_limit(profile or {})
    company = limit_company(session, offer)
    info: dict[str, Any] = {"limit": limit, "company_id": company.id if company else None, "count": 0}
    if company is None or limit is None:
        return info
    active = active_applications_for_company(session, company.id)
    info["count"] = len(active)
    if len(active) >= limit:
        who = f"{company.name} (group {company.group_name})" if company.group_name else company.name
        raise PolicyBlocked(
            f"{who} already has {len(active)} open or draft application(s); your limit is {limit} per company. "
            "Nothing was created. Raising the limit is the candidate's decision. With their explicit yes, run "
            f"`ajs profile set policies.max_open_applications_per_company {limit + 1}`; "
            "or close an old application first.",
            details=[f"application {a.id}: {a.status}" for a in active],
        )
    return info


def check_reapply_cooldown(session: Session, offer: Offer, profile: dict[str, Any] | None) -> None:
    """Block a new application for the same role at the same company (or group) sent recently."""
    from .offers import normalize_title

    days = reapply_cooldown_days(profile or {})
    company = limit_company(session, offer)
    if not days or company is None or offer.user_exception:
        return
    title = normalize_title(offer.title)
    if not title:
        return
    since = now_utc() - timedelta(days=days)
    offers = [o for o in _offers_of(session, group_company_ids(session, company)) if o.id != offer.id and normalize_title(o.title) == title]
    if not offers:
        return
    recent = session.exec(
        select(Application).where(
            col(Application.offer_id).in_([o.id for o in offers]),
            col(Application.applied_at).is_not(None),
            Application.applied_at >= since,  # type: ignore[operator]
        )
    ).first()
    if recent is not None:
        raise PolicyBlocked(
            f"You applied for '{offer.title}' at {company.name} less than {days} days ago (application {recent.id}). "
            "Nothing was created. Applying again this soon is the candidate's decision. With their explicit yes, "
            f"record it as an exception for this offer: `ajs offers update {offer.id} --set user_exception=\"<their words>\"` "
            "(the waiting time for every company is `policies.reapply_cooldown_days`)."
        )


# Statuses that mean the company is talking to the candidate right now.
IN_PROCESS_STATUSES = ("responded", "screening", "technical", "final", "offer")


def check_company_process(session: Session, offer: Offer, profile: dict[str, Any] | None) -> None:
    """Block an application to a company (or group) that rejected the candidate recently, or
    that is in an open recruitment process with them, for any role.

    The user's explicit exception on the offer (``offers.user_exception``) lets it through.
    """
    company = limit_company(session, offer)
    if company is None or offer.user_exception:
        return
    offer_ids = [o.id for o in _offers_of(session, group_company_ids(session, company)) if o.id != offer.id]
    if not offer_ids:
        return
    apps = session.exec(select(Application).where(col(Application.offer_id).in_(offer_ids))).all()
    how = (
        "Nothing was created. Applying anyway is the candidate's decision. With their explicit yes, record it as an "
        f"exception: `ajs offers update {offer.id} --set user_exception=\"<their words>\"`."
    )
    running = [a for a in apps if a.status in IN_PROCESS_STATUSES]
    if running:
        raise PolicyBlocked(
            f"You are in a recruitment process with {company.name} (application {running[0].id}: {running[0].status}). "
            + how,
            details=[f"application {a.id}: {a.status}" for a in running],
        )
    days = reapply_cooldown_days(profile or {})
    if not days:
        return
    since = now_utc() - timedelta(days=days)
    rejected = session.exec(
        select(ApplicationEvent).where(
            col(ApplicationEvent.application_id).in_([a.id for a in apps] or [-1]),
            ApplicationEvent.type == "status_change",
            ApplicationEvent.to_status == "rejected",
            ApplicationEvent.at >= since,  # type: ignore[operator]
        )
    ).first()
    if rejected is not None:
        raise PolicyBlocked(
            f"{company.name} rejected you less than {days} days ago (application {rejected.application_id}), "
            "for another role. " + how
        )


# ------------------------------------------------------------------------ create


def create_application(
    session: Session,
    data: dict[str, Any],
    *,
    actor: str,
    profile: dict[str, Any] | None = None,
    enforce_limit: bool = True,
) -> Application:
    reject_unknown(data, APPLICATION_FIELDS, "application")
    check_actor(actor)
    offer = get_or_404(session, Offer, data.get("offer_id"), "Offer")
    status = data.get("status") or "draft"
    check_choice("status", status, "status")
    check_choice("channel", data.get("channel"), "channel")
    if data.get("cv_version_id") is not None:
        get_or_404(session, CvVersion, data["cv_version_id"], "CV version")
    existing = session.exec(
        select(Application).where(Application.offer_id == offer.id, Application.status != "withdrawn")
    ).first()
    if existing is not None:
        raise Conflict(
            f"Offer {offer.id} already has application {existing.id} (status '{existing.status}'); "
            "update that one instead of creating a duplicate."
        )
    stopped = stopped_company(session, offer)
    if stopped is not None:
        raise PolicyBlocked(stop_message(stopped))
    if enforce_limit:
        check_reapply_cooldown(session, offer, profile)
        check_company_process(session, offer, profile)
        check_company_limit(session, offer, profile)
    fields = {k: v for k, v in data.items() if k != "status"}
    for key in ("applied_at", "next_action_at"):
        if key in fields:
            fields[key] = coerce_datetime(fields[key], key)
    app = Application(**fields, status=status)
    sent = status not in NOT_SENT_STATUSES
    if sent and app.applied_at is None:
        app.applied_at = now_utc()
    session.add(app)
    session.flush()
    at = app.applied_at if sent and app.applied_at else now_utc()
    session.add(
        ApplicationEvent(
            application_id=app.id,
            at=at,
            type="status_change",
            from_status=None,
            to_status=status,
            summary="Application created",
            actor=actor,
        )
    )
    mark_offer_applied(session, offer.id)
    if sent:
        apply_status_side_effects(session, app, status, at)
    session.flush()
    return app


def update_application(session: Session, app: Application, data: dict[str, Any], *, actor: str) -> Application:
    """Update fields; a status in ``data`` goes through :func:`change_status` (history kept)."""
    reject_unknown(data, APPLICATION_FIELDS - {"offer_id"}, "application")
    data = dict(data)
    new_status = data.pop("status", None)
    check_choice("channel", data.get("channel"), "channel")
    if data.get("cv_version_id") is not None:
        get_or_404(session, CvVersion, data["cv_version_id"], "CV version")
    for key in ("applied_at", "next_action_at"):
        if key in data:
            data[key] = coerce_datetime(data[key], key)
    for key, value in data.items():
        setattr(app, key, value)
    touch(app)
    session.add(app)
    if new_status is not None and new_status != app.status:
        change_status(session, app, new_status, actor=actor, summary="Status changed together with other fields")
    session.flush()
    return app




def get_application(session: Session, application_id: int) -> Application:
    return get_or_404(session, Application, application_id, "Application")


def list_applications(session: Session, *, status: list[str] | None = None, limit: int = 500) -> list[Application]:
    stmt = select(Application).order_by(col(Application.updated_at).desc(), col(Application.id).desc())
    if status:
        stmt = stmt.where(col(Application.status).in_(status))
    return list(session.exec(stmt.limit(limit)).all())
