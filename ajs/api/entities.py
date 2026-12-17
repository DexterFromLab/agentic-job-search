"""CRUD entity specs. Every write goes through a service function.

Not exposed here on purpose: application packages, approvals and submissions
(approvals are created only by the dashboard approval route), and the profile
(changed with `ajs profile set`, which validates the whole file).

DELETE exists only for tags, flags, research notes and recruiters: removing them
leaves every history row in place (a deleted recruiter is unlinked from events and
interviews). Companies, offers, applications and interviews are never deleted through
the API: their rows carry history, packages, approvals and submissions (offers are
archived with ``POST /api/offers/{id}/archive``, applications are withdrawn).
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlmodel import Session

from ..models import (
    RunLog,
    Application,
    ApplicationEvent,
    Company,
    CvVersion,
    Decision,
    Evaluation,
    Flag,
    Interview,
    LocalRule,
    MailMessage,
    Offer,
    Recruiter,
    ResearchNote,
    SessionNote,
    Tag,
)
from ..schemas import lit
from ..services import applications as app_service
from ..services import companies as company_service
from ..services import evaluations as evaluation_service
from ..services import interviews as interview_service
from ..services import offers as offer_service
from ..services import records
from ..timeutil import parse_datetime
from .crud import ApiContext, EntitySpec

TAGS_INPUT = {"tags": (Optional[list[str]], None)}
TAGS_OUTPUT = {"tags": (list[str], []), "duplicate": (bool, False)}


def _company_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    result = company_service.add_company(session, data)
    return result.company, {"duplicate": result.duplicate}


def _company_update(session: Session, obj: Company, data: dict[str, Any], ctx: ApiContext) -> None:
    company_service.update_company(session, obj, data)


def _offer_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    result = offer_service.add_offer(session, data, profile=ctx.profile)
    return result.offer, {"duplicate": result.duplicate, "duplicate_reason": result.reason}


def _offer_update(session: Session, obj: Offer, data: dict[str, Any], ctx: ApiContext) -> None:
    offer_service.update_offer(session, obj, data, profile=ctx.profile)


def _application_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    return app_service.create_application(session, data, actor=ctx.actor, profile=ctx.profile), {}


def _application_update(session: Session, obj: Application, data: dict[str, Any], ctx: ApiContext) -> None:
    app_service.update_application(session, obj, data, actor=ctx.actor)


def _event_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    app = app_service.get_application(session, data.get("application_id"))  # type: ignore[arg-type]
    event_type = data.get("type") or "note"
    common = {
        "summary": data.get("summary"),
        "at": parse_datetime(data.get("at")),
        "recruiter_id": data.get("recruiter_id"),
        "message_id": data.get("message_id"),
        "calendar_event_id": data.get("calendar_event_id"),
    }
    if event_type == "status_change":
        if not data.get("to_status"):
            raise HTTPException(422, "A status_change event needs to_status")
        return app_service.change_status(session, app, data["to_status"], actor=ctx.actor, **common), {}
    if data.get("to_status"):
        raise HTTPException(422, "to_status is only allowed for status_change events")
    return app_service.add_event(session, app, type=event_type, actor=ctx.actor, **common), {}


def _interview_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    return interview_service.add_interview(session, data, actor=ctx.actor), {}


def _interview_update(session: Session, obj: Interview, data: dict[str, Any], ctx: ApiContext) -> None:
    interview_service.update_interview(session, obj, data)


def _evaluation_create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
    return evaluation_service.add_evaluation(session, data, exclusions=ctx.profile.get("exclusions") or []), {}


def _record(save: Any) -> tuple[Any, Any]:
    def create(session: Session, data: dict[str, Any], ctx: ApiContext) -> tuple[Any, dict[str, Any]]:
        return save(session, data), {}

    def update(session: Session, obj: Any, data: dict[str, Any], ctx: ApiContext) -> None:
        save(session, data, obj)

    return create, update


_note_create, _note_update = _record(records.save_note)
_flag_create, _flag_update = _record(records.save_flag)
_recruiter_create, _recruiter_update = _record(records.save_recruiter)
_tag_create, _tag_update = _record(records.save_tag)

OFFER_EXTRA_INPUT = {
    **TAGS_INPUT,
    "company": (Optional[str], None),
    "agency": (Optional[str], None),
}

ENTITY_SPECS: list[EntitySpec] = [
    EntitySpec(
        model=Company,
        path="companies",
        name="Company",
        title="Companies",
        overrides={"company_type": lit("company_type"), "size_bucket": lit("size_bucket")},
        tagged=True,
        search_fields=("name", "industry", "tech_stack", "notes", "hq_city", "hq_country"),
        default_order=("name",),
        create=_company_create,
        update=_company_update,
        extra_create=TAGS_INPUT,
        extra_read=TAGS_OUTPUT,
    ),
    EntitySpec(
        model=Offer,
        path="offers",
        name="Offer",
        title="Offers",
        overrides={
            "source": lit("source"),
            "seniority": lit("seniority"),
            "remote_mode": lit("remote_mode"),
            "contract_type": lit("contract_type"),
            "salary_period": lit("salary_period"),
            "salary_basis": lit("salary_basis"),
            "triage_status": lit("triage_status"),
            "live_status": lit("live_status"),
        },
        read_only=("salary_monthly_min", "salary_monthly_max", "salary_monthly_currency", "fingerprint", "content_hash"),
        tagged=True,
        search_fields=("title", "description", "requirements", "tech_stack", "notes", "location"),
        default_order=("-found_at", "-id"),
        create=_offer_create,
        update=_offer_update,
        extra_create=OFFER_EXTRA_INPUT,
        extra_read={**TAGS_OUTPUT, "duplicate_reason": (Optional[str], None)},
    ),
    EntitySpec(
        model=ResearchNote,
        path="research-notes",
        name="ResearchNote",
        title="Research notes",
        overrides={"kind": lit("note_kind"), "reliability": lit("reliability")},
        search_fields=("title", "content", "source_name"),
        default_order=("-collected_at", "-id"),
        create=_note_create,
        update=_note_update,
        allow_delete=True,
    ),
    EntitySpec(
        model=Flag,
        path="flags",
        name="Flag",
        title="Flags",
        overrides={"kind": lit("flag_kind")},
        search_fields=("text",),
        default_order=("id",),
        create=_flag_create,
        update=_flag_update,
        allow_delete=True,
    ),
    EntitySpec(
        model=Recruiter,
        path="recruiters",
        name="Recruiter",
        title="Recruiters",
        search_fields=("name", "role", "notes", "email"),
        default_order=("name",),
        create=_recruiter_create,
        update=_recruiter_update,
        allow_delete=True,
    ),
    EntitySpec(
        model=CvVersion,
        path="cv-versions",
        name="CvVersion",
        title="CV versions (read-only; created with `ajs cv variant`)",
        search_fields=("label",),
        default_order=("-created_at", "-id"),
        allow_delete=False,
    ),
    EntitySpec(
        model=Application,
        path="applications",
        name="Application",
        title="Applications",
        overrides={"status": lit("status"), "channel": lit("channel")},
        search_fields=("notes", "next_action", "expected_salary_text", "cover_text"),
        default_order=("-created_at", "-id"),
        create=_application_create,
        update=_application_update,
    ),
    EntitySpec(
        model=ApplicationEvent,
        path="events",
        name="ApplicationEvent",
        title="Application history (append-only)",
        overrides={"type": lit("event_type"), "to_status": lit("status")},
        read_only=("from_status", "actor"),
        search_fields=("summary",),
        default_order=("-at", "-id"),
        create=_event_create,
        allow_delete=False,
    ),
    EntitySpec(
        model=Interview,
        path="interviews",
        name="Interview",
        title="Interviews",
        overrides={"kind": lit("interview_kind"), "format": lit("interview_format")},
        search_fields=("interviewers", "impressions", "outcome"),
        default_order=("scheduled_at",),
        create=_interview_create,
        update=_interview_update,
    ),
    EntitySpec(
        model=Evaluation,
        path="evaluations",
        name="Evaluation",
        title="Offer evaluations (history kept)",
        overrides={"grade": lit("grade")},
        search_fields=("reasons", "strengths", "gaps"),
        default_order=("-created_at", "-id"),
        create=_evaluation_create,
        allow_delete=False,
    ),
    EntitySpec(
        model=Tag,
        path="tags",
        name="Tag",
        title="Tags",
        overrides={"kind": lit("tag_kind")},
        search_fields=("name",),
        default_order=("name",),
        create=_tag_create,
        update=_tag_update,
        allow_delete=True,
    ),
    # Read-only lists (written with `ajs decisions|rules|session|inbox` or the dashboard).
    EntitySpec(model=Decision, path="decisions", name="Decision", title="Decisions", search_fields=("question", "context"), default_order=("-created_at", "-id"), allow_delete=False),
    EntitySpec(model=LocalRule, path="local-rules", name="LocalRule", title="Local rules", search_fields=("text", "reason"), default_order=("id",), allow_delete=False),
    EntitySpec(model=SessionNote, path="session-notes", name="SessionNote", title="Session notes", search_fields=("summary", "next_steps"), default_order=("-created_at", "-id"), allow_delete=False),
    EntitySpec(model=MailMessage, path="mail-messages", name="MailMessage", title="Recruitment e-mails", search_fields=("subject", "summary", "sender"), default_order=("-recorded_at", "-id"), allow_delete=False),
    EntitySpec(model=RunLog, path="run-log", name="RunLog", title="Run log", search_fields=("source", "note"), default_order=("-finished_at", "-id"), allow_delete=False),
]
