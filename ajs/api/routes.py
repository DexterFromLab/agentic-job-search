"""Special endpoints: status changes, combined views, metrics, dates, search, mail, state."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict

from ..labels import LABELS
from ..services import inbox as inbox_service
from ..services import offers as offer_service
from ..services.aggregates import application_full, company_full, offer_full, recruiter_full, search
from ..services.applications import change_status, get_application
from ..services.followups import followups_due
from ..services.metrics import compute_metrics
from ..services.profile import load_profile
from ..services.summary import state_summary
from ..services.upcoming import upcoming
from ..serialize import to_dict
from ..schemas import MailRecord, StatusChange
from ..timeutil import parse_datetime
from .crud import api_context, payload_data
from .deps import PathsDep, SessionDep

router = APIRouter(prefix="/api")


def _found(data: dict[str, Any] | None, what: str, item_id: int) -> dict[str, Any]:
    if data is None:
        raise HTTPException(404, f"{what} {item_id} does not exist")
    return data


@router.get("/meta", tags=["System"], summary="Allowed values of vocabulary fields")
def meta() -> dict[str, Any]:
    from ..timeutil import local_tz_name

    return {"values": LABELS, "timezone": local_tz_name()}


@router.get("/status", tags=["System"], summary="Compact state summary")
def get_status(session: SessionDep, paths: PathsDep) -> dict[str, Any]:
    return state_summary(session, load_profile(paths))


@router.post(
    "/applications/{application_id}/status",
    tags=["Applications"],
    summary="Change the status of an application (always recorded in its history)",
)
def set_status(application_id: int, body: StatusChange, request: Request, session: SessionDep) -> dict[str, Any]:
    ctx = api_context(request)
    app = get_application(session, application_id)
    event = change_status(
        session,
        app,
        body.to_status,
        actor=ctx.actor,
        summary=body.summary,
        at=parse_datetime(body.at) if body.at else None,
        recruiter_id=body.recruiter_id,
        message_id=body.message_id,
        calendar_event_id=body.calendar_event_id,
    )
    session.commit()
    session.refresh(app)
    session.refresh(event)
    return {"application": to_dict(app), "event": to_dict(event)}


class ArchiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Optional[str] = None


@router.post(
    "/offers/{offer_id}/archive",
    tags=["Offers"],
    summary="Archive an offer (offers are never deleted: their history stays)",
)
def archive_offer(offer_id: int, body: ArchiveRequest, session: SessionDep) -> dict[str, Any]:
    offer = offer_service.archive_offer(session, offer_service.get_offer(session, offer_id), reason=body.reason)
    session.commit()
    session.refresh(offer)
    return to_dict(offer)  # type: ignore[return-value]


@router.post(
    "/mail-messages",
    tags=["Recruitment e-mails"],
    summary="Record an e-mail (idempotent by message_id: 201 when new, 200 when already known)",
    status_code=201,
)
def record_mail(body: MailRecord, request: Request, response: Response, session: SessionDep) -> dict[str, Any]:
    ctx = api_context(request)
    data = payload_data(body)
    result = inbox_service.record_message(session, actor=ctx.actor, **{**{"provider": body.provider}, **data})
    session.commit()
    if not result.created:
        response.status_code = 200
    return result.as_dict()


@router.get("/applications/{application_id}/full", tags=["Applications"], summary="Application with everything related")
def get_application_full(application_id: int, session: SessionDep) -> dict[str, Any]:
    return _found(application_full(session, application_id), "Application", application_id)


@router.get("/offers/{offer_id}/full", tags=["Offers"], summary="Offer with everything related")
def get_offer_full(offer_id: int, session: SessionDep) -> dict[str, Any]:
    return _found(offer_full(session, offer_id), "Offer", offer_id)


@router.get("/companies/{company_id}/full", tags=["Companies"], summary="Company with everything related")
def get_company_full(company_id: int, session: SessionDep) -> dict[str, Any]:
    return _found(company_full(session, company_id), "Company", company_id)


@router.get("/recruiters/{recruiter_id}/full", tags=["Recruiters"], summary="Recruiter with contact history")
def get_recruiter_full(recruiter_id: int, session: SessionDep) -> dict[str, Any]:
    return _found(recruiter_full(session, recruiter_id), "Recruiter", recruiter_id)


@router.get("/metrics", tags=["Metrics"], summary="Funnel, replies, ghosting, breakdowns")
def get_metrics(session: SessionDep, paths: PathsDep) -> dict[str, Any]:
    return compute_metrics(session, profile=load_profile(paths))


@router.get("/upcoming", tags=["Metrics"], summary="Interviews, deadlines, planned actions and follow-ups")
def get_upcoming(session: SessionDep, paths: PathsDep, days: int = Query(14, ge=1, le=365)) -> dict[str, Any]:
    return upcoming(session, days=days, profile=load_profile(paths))


@router.get("/followups", tags=["Metrics"], summary="Follow-ups that are due (computed from history and policies)")
def get_followups(session: SessionDep, paths: PathsDep) -> list[dict[str, Any]]:
    return followups_due(session, load_profile(paths))


@router.get("/search", tags=["System"], summary="Search companies, offers, recruiters, notes and tags")
def get_search(session: SessionDep, q: str = Query(..., min_length=1), limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    return search(session, q, limit=limit)


@router.get("/profile", tags=["Profile"], summary="Candidate profile (read-only; change it with `ajs profile set`)")
def read_profile(paths: PathsDep) -> dict[str, Any]:
    return load_profile(paths)
