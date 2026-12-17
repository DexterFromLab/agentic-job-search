"""Combined views (everything about an offer / company / recruiter / application) and search."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from ..models import (
    Application,
    ApplicationEvent,
    Company,
    CvVersion,
    Evaluation,
    Flag,
    Interview,
    MailMessage,
    Offer,
    Recruiter,
    ResearchNote,
    Tag,
)
from ..serialize import to_dict, to_dicts
from ..timeutil import tz_diff_hours
from .evaluations import latest_evaluation


def latest_application(session: Session, offer_id: int) -> Application | None:
    return session.exec(
        select(Application)
        .where(Application.offer_id == offer_id)
        .order_by(col(Application.created_at).desc(), col(Application.id).desc())
    ).first()


def company_name(session: Session, company_id: int | None) -> str | None:
    if company_id is None:
        return None
    company = session.get(Company, company_id)
    return company.name if company else None


def offer_brief(session: Session, offer: Offer) -> dict[str, Any]:
    evaluation = latest_evaluation(session, offer.id)  # type: ignore[arg-type]
    application = latest_application(session, offer.id)  # type: ignore[arg-type]
    return {
        "id": offer.id,
        "title": offer.title,
        "url": offer.url,
        "company_id": offer.company_id,
        "company_name": company_name(session, offer.company_id),
        "agency_id": offer.agency_id,
        "agency_name": company_name(session, offer.agency_id),
        "category": offer.category,
        "location": offer.location,
        "remote_mode": offer.remote_mode,
        "triage_status": offer.triage_status,
        "live_status": offer.live_status,
        "found_at": offer.found_at,
        "posted_at": offer.posted_at,
        "deadline_at": offer.deadline_at,
        "salary_monthly_min": offer.salary_monthly_min,
        "salary_monthly_max": offer.salary_monthly_max,
        "salary_monthly_currency": offer.salary_monthly_currency,
        "latest_grade": evaluation.grade if evaluation else None,
        "latest_score": evaluation.score if evaluation else None,
        "hard_blockers": list(evaluation.hard_blockers) if evaluation else [],
        "application_id": application.id if application else None,
        "application_status": application.status if application else None,
        "tags": sorted(t.name for t in offer.tags),
    }


def _events(session: Session, application_id: int) -> list[ApplicationEvent]:
    return list(
        session.exec(
            select(ApplicationEvent)
            .where(ApplicationEvent.application_id == application_id)
            .order_by(col(ApplicationEvent.at), col(ApplicationEvent.id))
        ).all()
    )


def _interviews(session: Session, application_id: int) -> list[Interview]:
    return list(
        session.exec(
            select(Interview).where(Interview.application_id == application_id).order_by(col(Interview.scheduled_at))
        ).all()
    )


def application_bundle(session: Session, app: Application) -> dict[str, Any]:
    events = _events(session, app.id)  # type: ignore[arg-type]
    interviews = _interviews(session, app.id)  # type: ignore[arg-type]
    cv = session.get(CvVersion, app.cv_version_id) if app.cv_version_id else None
    mail = session.exec(
        select(MailMessage).where(MailMessage.application_id == app.id).order_by(col(MailMessage.recorded_at))
    ).all()
    return {
        "application": to_dict(app),
        "events": to_dicts(events),
        "interviews": to_dicts(interviews),
        "cv_version": to_dict(cv),
        "mail": to_dicts(list(mail)),
    }


def _recruiters_for(session: Session, company_ids: set[int], apps: list[Application]) -> list[Recruiter]:
    ids: set[int] = set()
    for app in apps:
        ids |= {e.recruiter_id for e in _events(session, app.id) if e.recruiter_id}  # type: ignore[arg-type]
        ids |= {i.recruiter_id for i in _interviews(session, app.id) if i.recruiter_id}  # type: ignore[arg-type]
    conditions = []
    if company_ids:
        conditions.append(col(Recruiter.company_id).in_(company_ids))
    if ids:
        conditions.append(col(Recruiter.id).in_(ids))
    if not conditions:
        return []
    return list(session.exec(select(Recruiter).where(or_(*conditions)).order_by(col(Recruiter.name))).all())


def offer_full(session: Session, offer_id: int) -> dict[str, Any] | None:
    offer = session.get(Offer, offer_id)
    if offer is None:
        return None
    company = session.get(Company, offer.company_id) if offer.company_id else None
    agency = session.get(Company, offer.agency_id) if offer.agency_id else None
    apps = list(
        session.exec(select(Application).where(Application.offer_id == offer.id).order_by(col(Application.created_at))).all()
    )
    evaluations = session.exec(
        select(Evaluation)
        .where(Evaluation.offer_id == offer.id)
        .order_by(col(Evaluation.created_at).desc(), col(Evaluation.id).desc())
    ).all()
    flags = session.exec(select(Flag).where(Flag.offer_id == offer.id).order_by(col(Flag.created_at))).all()
    company_flags = (
        session.exec(select(Flag).where(Flag.company_id == offer.company_id).order_by(col(Flag.created_at))).all()
        if offer.company_id
        else []
    )
    note_conditions = [ResearchNote.offer_id == offer.id]
    if offer.company_id:
        note_conditions.append(ResearchNote.company_id == offer.company_id)
    notes = session.exec(
        select(ResearchNote).where(or_(*note_conditions)).order_by(col(ResearchNote.collected_at).desc())
    ).all()
    company_ids = {cid for cid in (offer.company_id, offer.agency_id) if cid}
    duplicates = session.exec(select(Offer).where(Offer.duplicate_of_id == offer.id)).all()
    sibling_offers = (
        session.exec(
            select(Offer)
            .where(Offer.company_id == offer.company_id, Offer.id != offer.id)
            .order_by(col(Offer.found_at).desc())
        ).all()
        if offer.company_id
        else []
    )
    duplicate_of = session.get(Offer, offer.duplicate_of_id) if offer.duplicate_of_id else None
    return {
        "offer": to_dict(offer),
        "company": to_dict(company),
        "agency": to_dict(agency),
        "timezone_diff_hours": tz_diff_hours(offer.timezone or (company.timezone if company else None)),
        "flags": to_dicts(list(flags)),
        "company_flags": to_dicts(list(company_flags)),
        "evaluations": to_dicts(list(evaluations)),
        "latest_evaluation": to_dict(evaluations[0]) if evaluations else None,
        "applications": [application_bundle(session, app) for app in apps],
        "recruiters": to_dicts(_recruiters_for(session, company_ids, apps)),
        "research_notes": to_dicts(list(notes)),
        "duplicate_of": offer_brief(session, duplicate_of) if duplicate_of else None,
        "duplicates": [offer_brief(session, o) for o in duplicates],
        "other_company_offers": [offer_brief(session, o) for o in sibling_offers],
    }


def company_full(session: Session, company_id: int) -> dict[str, Any] | None:
    company = session.get(Company, company_id)
    if company is None:
        return None
    offers = session.exec(
        select(Offer).where(Offer.company_id == company.id).order_by(col(Offer.found_at).desc())
    ).all()
    agency_offers = session.exec(
        select(Offer).where(Offer.agency_id == company.id).order_by(col(Offer.found_at).desc())
    ).all()
    offer_ids = [o.id for o in offers] + [o.id for o in agency_offers]
    apps = (
        list(session.exec(select(Application).where(col(Application.offer_id).in_(offer_ids))).all())
        if offer_ids
        else []
    )
    notes = session.exec(
        select(ResearchNote).where(ResearchNote.company_id == company.id).order_by(col(ResearchNote.collected_at).desc())
    ).all()
    flags = session.exec(select(Flag).where(Flag.company_id == company.id).order_by(col(Flag.created_at))).all()
    titles = {o.id: o.title for o in list(offers) + list(agency_offers)}
    return {
        "company": to_dict(company),
        "timezone_diff_hours": tz_diff_hours(company.timezone),
        "research_notes": to_dicts(list(notes)),
        "flags": to_dicts(list(flags)),
        "offers": [offer_brief(session, o) for o in offers],
        "agency_offers": [offer_brief(session, o) for o in agency_offers],
        "recruiters": to_dicts(_recruiters_for(session, {company.id}, apps)),  # type: ignore[arg-type]
        "applications": [{**(to_dict(app) or {}), "offer_title": titles.get(app.offer_id)} for app in apps],
    }


def recruiter_full(session: Session, recruiter_id: int) -> dict[str, Any] | None:
    recruiter = session.get(Recruiter, recruiter_id)
    if recruiter is None:
        return None
    events = session.exec(
        select(ApplicationEvent)
        .where(ApplicationEvent.recruiter_id == recruiter.id)
        .order_by(col(ApplicationEvent.at).desc())
    ).all()
    interviews = session.exec(
        select(Interview).where(Interview.recruiter_id == recruiter.id).order_by(col(Interview.scheduled_at).desc())
    ).all()
    app_ids = {e.application_id for e in events} | {i.application_id for i in interviews}
    apps = list(session.exec(select(Application).where(col(Application.id).in_(app_ids))).all()) if app_ids else []

    def app_context(application_id: int) -> dict[str, Any]:
        app = session.get(Application, application_id)
        offer = session.get(Offer, app.offer_id) if app else None
        return {
            "application_id": application_id,
            "offer_id": offer.id if offer else None,
            "offer_title": offer.title if offer else None,
            "company_name": company_name(session, offer.company_id) if offer else None,
        }

    return {
        "recruiter": to_dict(recruiter),
        "company": to_dict(session.get(Company, recruiter.company_id)) if recruiter.company_id else None,
        "events": [{**(to_dict(e) or {}), **app_context(e.application_id)} for e in events],
        "interviews": [{**(to_dict(i) or {}), **app_context(i.application_id)} for i in interviews],
        "applications": [{**(to_dict(a) or {}), **app_context(a.id)} for a in apps],  # type: ignore[arg-type]
    }


def application_full(session: Session, application_id: int) -> dict[str, Any] | None:
    app = session.get(Application, application_id)
    if app is None:
        return None
    offer = session.get(Offer, app.offer_id)
    company = session.get(Company, offer.company_id) if offer and offer.company_id else None
    agency = session.get(Company, offer.agency_id) if offer and offer.agency_id else None
    bundle = application_bundle(session, app)
    recruiter_ids = {e["recruiter_id"] for e in bundle["events"] if e["recruiter_id"]} | {
        i["recruiter_id"] for i in bundle["interviews"] if i["recruiter_id"]
    }
    recruiters = (
        session.exec(select(Recruiter).where(col(Recruiter.id).in_(recruiter_ids))).all() if recruiter_ids else []
    )
    return {
        **bundle,
        "offer": to_dict(offer),
        "company": to_dict(company),
        "agency": to_dict(agency),
        "recruiters": to_dicts(list(recruiters)),
        "latest_evaluation": to_dict(latest_evaluation(session, offer.id)) if offer else None,  # type: ignore[arg-type]
    }


def _matches(columns: list[Any], needle: str) -> Any:
    return or_(*[func.pylower(column).contains(needle) for column in columns])


def search(session: Session, q: str, limit: int = 20) -> dict[str, Any]:
    needle = q.strip().lower()
    if not needle:
        return {"q": q, "companies": [], "offers": [], "recruiters": [], "research_notes": [], "tags": []}
    companies = session.exec(
        select(Company)
        .where(
            _matches(
                [Company.name, Company.industry, Company.tech_stack, Company.notes, Company.development_direction,
                 Company.reputation_summary, Company.hq_city, Company.hq_country],
                needle,
            )
        )
        .limit(limit)
    ).all()
    offers = session.exec(
        select(Offer)
        .where(
            _matches(
                [Offer.title, Offer.description, Offer.requirements, Offer.responsibilities, Offer.tech_stack,
                 Offer.notes, Offer.location],
                needle,
            )
        )
        .limit(limit)
    ).all()
    recruiters = session.exec(
        select(Recruiter).where(_matches([Recruiter.name, Recruiter.role, Recruiter.notes, Recruiter.email], needle)).limit(limit)
    ).all()
    notes = session.exec(
        select(ResearchNote)
        .where(_matches([ResearchNote.title, ResearchNote.content, ResearchNote.source_name], needle))
        .limit(limit)
    ).all()
    tags = session.exec(select(Tag).where(_matches([Tag.name], needle)).limit(limit)).all()
    return {
        "q": q,
        "companies": to_dicts(list(companies)),
        "offers": [offer_brief(session, o) for o in offers],
        "recruiters": to_dicts(list(recruiters)),
        "research_notes": to_dicts(list(notes)),
        "tags": to_dicts(list(tags)),
    }
