"""HTML dashboard (Jinja2 + HTMX).

Mostly read-only views of the recruitment state. The few writes (flags, history
notes, status changes, "I have sent it", answers to decisions) go through the
services with ``actor="dashboard"`` and require the ``HX-Request`` header, so a
foreign web page cannot submit these forms. There is deliberately no approval route
here: approvals live in ``ajs/web/approvals.py`` (optional module).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup
from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from ..api.deps import SessionDep
from ..config import APP_DIR, DataPaths
from ..labels import LABELS, label
from ..models import (
    Application,
    ApplicationEvent,
    Company,
    CompanyTag,
    CvVersion,
    Decision,
    Flag,
    Interview,
    LocalRule,
    Offer,
    OfferTag,
    Recruiter,
    ResearchNote,
    Tag,
)
from ..services import applications as app_service
from ..services import decisions as decision_service
from ..services import records
from ..services.aggregates import (
    application_full,
    company_full,
    company_name,
    offer_brief,
    offer_full,
    recruiter_full,
)
from ..services.errors import ServiceError
from ..services.evaluations import GRADES, list_current
from ..services.followups import followups_due
from ..services.metrics import compute_metrics, load_facts
from ..services.profile import load_profile, validate_file
from ..services.rules import rules_due_for_review
from ..services.session_notes import latest_note
from ..services.upcoming import upcoming
from ..timeutil import local_tz_name, now_local, to_local
from .offer_sort import DEFAULT_SORT, SORT_OPTIONS, header_links, normalize_sort, sort_briefs

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
_markdown = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")

NAV: list[tuple[str, str, str]] = [
    ("dashboard", "Home", "/"),
    ("offers", "Offers", "/offers"),
    ("evaluations", "Matches", "/evaluations"),
    ("applications", "Applications", "/applications"),
    ("decisions", "Your decisions", "/decisions"),
    ("followups", "Follow-ups", "/followups"),
    ("companies", "Companies", "/companies"),
    ("recruiters", "Recruiters", "/recruiters"),
    ("categories", "Categories", "/categories"),
    ("metrics", "Progress", "/metrics"),
    ("rules", "Rules", "/rules"),
    ("profile", "Profile", "/profile"),
]
APPROVALS_NAV = ("approvals", "Approvals", "/approvals")
APPROVALS_MODULE = "ajs.web.approvals"
CORE_PIPELINE = ["draft", "applied", "responded", "screening", "technical", "final", "offer"]
OFFER_FILTERS = ("category", "remote_mode", "triage_status", "source", "tag", "q")


# --------------------------------------------------------------------- formatting


def _get(obj: Any, key: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _as_datetime(value: Any) -> datetime | date | None:
    """A date for display, always in the user's local time."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return to_local(value)
    if isinstance(value, date):
        return value
    try:
        return to_local(datetime.fromisoformat(str(value)))
    except ValueError:
        return None


def fmt_dt(value: Any) -> str:
    parsed = _as_datetime(value)
    if parsed is None:
        return "—"
    if isinstance(parsed, datetime):
        return parsed.strftime("%Y-%m-%d %H:%M")
    return parsed.strftime("%Y-%m-%d")


def fmt_d(value: Any) -> str:
    parsed = _as_datetime(value)
    return parsed.strftime("%Y-%m-%d") if parsed else "—"


def fmt_num(value: Any) -> str:
    if value is None:
        return "—"
    number = float(value)
    text = f"{number:,.0f}" if number >= 100 or number.is_integer() else f"{number:,.2f}"
    return text.replace(",", " ")


def fmt_money(value: Any, currency: str | None = None) -> str:
    if value is None:
        return "—"
    return f"{fmt_num(value)} {currency}" if currency else fmt_num(value)


def fmt_pct(value: Any) -> str:
    return "—" if value is None else f"{float(value) * 100:.0f}%"


def fmt_tzdiff(hours: Any) -> str:
    if hours is None:
        return "—"
    if hours == 0:
        return "same as your time"
    return f"{hours:+g} h vs your time"


def days_since(value: Any) -> int | None:
    parsed = _as_datetime(value)
    if not isinstance(parsed, datetime):
        return None
    return (now_local() - parsed).days


def render_md(text: Any) -> Markup:
    return Markup(_markdown.render(str(text))) if text else Markup("")


def salary_text(offer: Any) -> str:
    """The salary as published (amount, currency, period, net/gross)."""
    low, high = _get(offer, "salary_min"), _get(offer, "salary_max")
    if low is None and high is None:
        return "not given"
    if low is not None and high is not None and low != high:
        amount = f"{fmt_num(low)}–{fmt_num(high)}"
    elif low is not None and high is not None:
        amount = fmt_num(low)
    elif low is not None:
        amount = f"from {fmt_num(low)}"
    else:
        amount = f"up to {fmt_num(high)}"
    currency = _get(offer, "salary_currency")
    period = label("salary_period", _get(offer, "salary_period") or "month")
    text = f"{amount} {currency}/{period}" if currency else f"{amount} per {period}"
    basis = _get(offer, "salary_basis")
    if basis:
        text += f" {label('salary_basis', basis)}"
    return text


def money_range(low: Any, high: Any, currency: str | None = None) -> str:
    if low is None and high is None:
        return "—"
    if low is not None and high is not None and low != high:
        return f"{fmt_num(low)}–{fmt_money(high, currency)}"
    if low is not None and high is not None:
        return fmt_money(low, currency)
    if low is not None:
        return f"from {fmt_money(low, currency)}"
    return f"up to {fmt_money(high, currency)}"


def safe_url(value: Any) -> str:
    """Only http(s)/mailto links: data may come from scraped pages."""
    text = str(value or "").strip()
    return text if text.lower().startswith(("http://", "https://", "mailto:")) else ""


def grade_class(grade: Any) -> str:
    return {"A": "grade-a", "B": "grade-b", "C": "grade-c", "X": "grade-x"}.get(str(grade or ""), "")


templates.env.globals.update(
    label=label,
    LABELS=LABELS,
    GRADES=GRADES,
    salary_text=salary_text,
    money_range=money_range,
    grade_class=grade_class,
    days_since=days_since,
)
templates.env.filters.update(
    dt=fmt_dt,
    d=fmt_d,
    num=fmt_num,
    money=fmt_money,
    pct=fmt_pct,
    tzdiff=fmt_tzdiff,
    md=render_md,
    safe_url=safe_url,
)


# ------------------------------------------------------------------------ helpers


def _paths(request: Request) -> DataPaths | None:
    return getattr(request.app.state, "paths", None)


def _profile(request: Request) -> dict[str, Any]:
    return load_profile(_paths(request))


def _currency(profile: dict[str, Any]) -> str | None:
    return ((profile.get("compensation") or {}).get("currency") or "").strip().upper() or None


def nav_items(request: Request) -> list[tuple[str, str, str]]:
    items = list(NAV)
    if APPROVALS_MODULE in getattr(request.app.state, "optional_routers", []):
        position = next(i for i, item in enumerate(items) if item[0] == "decisions") + 1
        items.insert(position, APPROVALS_NAV)
    return items


def _pending_count(session: Session) -> int:
    return int(session.exec(select(func.count()).select_from(Decision).where(Decision.status == "pending")).one())


def render(
    request: Request, session: Session, template: str, active: str, status_code: int = 200, **context: Any
) -> HTMLResponse:
    profile = context.pop("profile", None) or _profile(request)
    base = {
        "active": active,
        "profile": profile,
        "nav": nav_items(request),
        "pending_decisions": _pending_count(session),
        "profile_currency": _currency(profile),
        "local_tz": local_tz_name(),
    }
    return templates.TemplateResponse(request, template, {**base, **context}, status_code=status_code)


def not_found(request: Request, session: Session, what: str, active: str) -> HTMLResponse:
    return render(request, session, "not_found.html", active, status_code=404, what=what)


def require_htmx(request: Request) -> None:
    # A custom header forces a CORS preflight: a foreign page cannot send these forms.
    if request.headers.get("HX-Request") != "true":
        raise HTTPException(403, "This endpoint only accepts dashboard forms (HTMX).")


def _service_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except ServiceError as exc:
        raise HTTPException(exc.http_status, exc.message) from exc


def recent_events(session: Session, limit: int) -> list[dict[str, Any]]:
    events = session.exec(
        select(ApplicationEvent).order_by(col(ApplicationEvent.at).desc(), col(ApplicationEvent.id).desc()).limit(limit)
    ).all()
    rows = []
    for event in events:
        app = session.get(Application, event.application_id)
        offer = session.get(Offer, app.offer_id) if app else None
        rows.append(
            {
                "event": event,
                "offer": offer,
                "company_name": company_name(session, offer.company_id) if offer else None,
                "recruiter": session.get(Recruiter, event.recruiter_id) if event.recruiter_id else None,
            }
        )
    return rows


def _count(session: Session, stmt: Any) -> int:
    return int(session.exec(stmt).one())


def split_sections(text: str | None) -> list[dict[str, str | None]]:
    """Split text on "## " headings: every section is a separate form field."""
    if not text or not text.strip():
        return []
    sections: list[dict[str, str | None]] = []
    title: str | None = None
    lines: list[str] = []
    for line in text.strip().splitlines():
        if line.startswith("## "):
            sections.append({"title": title, "body": "\n".join(lines).strip()})
            title, lines = line[3:].strip(), []
        else:
            lines.append(line)
    sections.append({"title": title, "body": "\n".join(lines).strip()})
    return [s for s in sections if s["body"]]


def cv_pdf_path(session: Session, app: Application | None, paths: DataPaths | None) -> Path | None:
    """The PDF of the CV attached to an application: an existing .pdf inside the data home only."""
    if app is None or paths is None or not app.cv_version_id:
        return None
    cv = session.get(CvVersion, app.cv_version_id)
    if cv is None or not cv.pdf_path:
        return None
    try:
        path = Path(cv.pdf_path).expanduser().resolve()
        path.relative_to(paths.home.resolve())
    except (OSError, ValueError):
        return None
    return path if path.suffix.lower() == ".pdf" and path.is_file() else None


def send_queue(session: Session, paths: DataPaths | None) -> list[dict[str, Any]]:
    """Drafts with link, CV and text to paste, oldest first."""
    drafts = session.exec(
        select(Application).where(Application.status == "draft").order_by(col(Application.created_at), col(Application.id))
    ).all()
    items: list[dict[str, Any]] = []
    for position, app in enumerate(drafts, start=1):
        offer = session.get(Offer, app.offer_id)
        items.append(
            {
                "position": position,
                "app": app,
                "offer": offer,
                "company_name": company_name(session, offer.company_id) if offer else None,
                "agency_name": company_name(session, offer.agency_id) if offer else None,
                "cv": session.get(CvVersion, app.cv_version_id) if app.cv_version_id else None,
                "cv_exists": cv_pdf_path(session, app, paths) is not None,
                "sections": split_sections(app.cover_text),
            }
        )
    return items


# -------------------------------------------------------------------------- pages


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, session: SessionDep) -> HTMLResponse:
    paths = _paths(request)
    profile = _profile(request)
    metrics = compute_metrics(session, profile=profile)
    offers = session.exec(select(Offer).where(col(Offer.triage_status).not_in(["skipped", "archived"]))).all()
    briefs = [offer_brief(session, o) for o in offers]
    best = sort_briefs(
        [b for b in briefs if b["latest_grade"] in ("A", "B") and not b["hard_blockers"] and not b["application_id"]],
        "grade",
    )[:6]
    newest = sorted(briefs, key=lambda b: to_local(b["found_at"]), reverse=True)[:6]
    pending = decision_service.list_decisions(session, status="pending", limit=5)
    due = [f for f in followups_due(session, profile) if f["overdue"]]
    return render(
        request,
        session,
        "dashboard.html",
        "dashboard",
        profile=profile,
        profile_missing=paths is None or not paths.profile_file.is_file(),
        metrics=metrics,
        upcoming=upcoming(session, days=14, profile=profile),
        events=recent_events(session, 12),
        best_offers=best,
        new_offers=newest,
        pending=pending,
        followups=due[:6],
        followups_total=len(due),
        note=latest_note(session),
    )


@router.get("/companies", response_class=HTMLResponse)
def companies_page(
    request: Request,
    session: SessionDep,
    company_type: str | None = None,
    tag: str | None = None,
    q: str | None = None,
) -> HTMLResponse:
    stmt = select(Company).order_by(func.pylower(Company.name))
    if company_type:
        stmt = stmt.where(Company.company_type == company_type)
    if q:
        needle = q.strip().lower()
        stmt = stmt.where(
            or_(*[func.pylower(c).contains(needle) for c in (Company.name, Company.industry, Company.tech_stack, Company.hq_city)])
        )
    if tag:
        stmt = (
            stmt.join(CompanyTag, CompanyTag.company_id == Company.id)
            .join(Tag, Tag.id == CompanyTag.tag_id)
            .where(func.pylower(Tag.name) == tag.lower())
        )
    rows = []
    for company in session.exec(stmt).all():
        rows.append(
            {
                "company": company,
                "offers": _count(session, select(func.count()).select_from(Offer).where(Offer.company_id == company.id)),
                "agency_offers": _count(session, select(func.count()).select_from(Offer).where(Offer.agency_id == company.id)),
                "green": _count(session, select(func.count()).select_from(Flag).where(Flag.company_id == company.id, Flag.kind == "green")),
                "red": _count(session, select(func.count()).select_from(Flag).where(Flag.company_id == company.id, Flag.kind == "red")),
                "notes": _count(session, select(func.count()).select_from(ResearchNote).where(ResearchNote.company_id == company.id)),
            }
        )
    tags = session.exec(select(Tag).join(CompanyTag, CompanyTag.tag_id == Tag.id).distinct().order_by(func.pylower(Tag.name))).all()
    return render(
        request,
        session,
        "companies.html",
        "companies",
        rows=rows,
        tags=tags,
        filters={"company_type": company_type, "tag": tag, "q": q},
    )


@router.get("/companies/{company_id}", response_class=HTMLResponse)
def company_page(request: Request, company_id: int, session: SessionDep) -> HTMLResponse:
    data = company_full(session, company_id)
    if data is None:
        return not_found(request, session, f"Company {company_id}", "companies")
    return render(request, session, "company_detail.html", "companies", data=data, c=data["company"])


@router.get("/offers", response_class=HTMLResponse)
def offers_page(
    request: Request,
    session: SessionDep,
    category: str | None = None,
    remote_mode: str | None = None,
    triage_status: str | None = None,
    source: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    sort: str = DEFAULT_SORT,
) -> HTMLResponse:
    stmt = select(Offer)
    for column, value in (
        (Offer.category, category),
        (Offer.remote_mode, remote_mode),
        (Offer.triage_status, triage_status),
        (Offer.source, source),
    ):
        if value:
            stmt = stmt.where(column == value)
    if q:
        needle = q.strip().lower()
        stmt = stmt.where(
            or_(*[func.pylower(c).contains(needle) for c in (Offer.title, Offer.tech_stack, Offer.description, Offer.requirements)])
        )
    if tag:
        stmt = (
            stmt.join(OfferTag, OfferTag.offer_id == Offer.id)
            .join(Tag, Tag.id == OfferTag.tag_id)
            .where(func.pylower(Tag.name) == tag.lower())
        )
    sort = normalize_sort(sort)
    briefs = sort_briefs([offer_brief(session, o) for o in session.exec(stmt).all()], sort)
    tags = session.exec(select(Tag).join(OfferTag, OfferTag.tag_id == Tag.id).distinct().order_by(func.pylower(Tag.name))).all()
    categories = sorted(
        {c for c in session.exec(select(Offer.category).where(col(Offer.category).is_not(None)).distinct()).all() if c},
        key=str.lower,
    )
    total = _count(session, select(func.count()).select_from(Offer))
    filters = {
        "category": category,
        "remote_mode": remote_mode,
        "triage_status": triage_status,
        "source": source,
        "tag": tag,
        "q": q,
        "sort": sort,
    }
    return render(
        request,
        session,
        "offers.html",
        "offers",
        offers=briefs,
        total=total,
        tags=tags,
        categories=categories,
        filters=filters,
        filtered=any(filters[k] for k in OFFER_FILTERS),
        sort_options=SORT_OPTIONS,
        sort_headers=header_links(filters, sort),
    )


@router.get("/offers/{offer_id}", response_class=HTMLResponse)
def offer_page(request: Request, offer_id: int, session: SessionDep) -> HTMLResponse:
    data = offer_full(session, offer_id)
    if data is None:
        return not_found(request, session, f"Offer {offer_id}", "offers")
    recruiter_names = {r["id"]: r["name"] for r in data["recruiters"]}
    return render(
        request,
        session,
        "offer_detail.html",
        "offers",
        data=data,
        o=data["offer"],
        recruiter_names=recruiter_names,
    )


@router.get("/evaluations", response_class=HTMLResponse)
def evaluations_page(request: Request, session: SessionDep, grade: str | None = None) -> HTMLResponse:
    current = list_current(session)
    counts = {g: 0 for g in GRADES}
    for evaluation, _offer in current:
        counts[evaluation.grade] = counts.get(evaluation.grade, 0) + 1
    selected = grade if grade in GRADES else None
    rows = [
        {
            "evaluation": evaluation,
            "offer": offer,
            "company_name": company_name(session, offer.company_id) or company_name(session, offer.agency_id),
        }
        for evaluation, offer in current
        if selected is None or evaluation.grade == selected
    ]
    return render(
        request,
        session,
        "evaluations.html",
        "evaluations",
        rows=rows,
        counts=counts,
        total=len(current),
        grade=selected,
    )


@router.get("/categories", response_class=HTMLResponse)
def categories_page(request: Request, session: SessionDep) -> HTMLResponse:
    offers = session.exec(select(Offer)).all()
    briefs = {o.id: offer_brief(session, o) for o in offers}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for brief in briefs.values():
        if brief["category"]:
            grouped[brief["category"]].append(brief)
    by_category = [
        {"key": key, "label": key, "offers": sorted(items, key=lambda b: to_local(b["found_at"]), reverse=True)}
        for key, items in sorted(grouped.items(), key=lambda kv: kv[0].lower())
    ]
    by_tag = []
    for tag in session.exec(select(Tag).order_by(func.pylower(Tag.name))).all():
        if tag.offers or tag.companies:
            by_tag.append(
                {
                    "tag": tag,
                    "offers": [briefs[o.id] for o in tag.offers if o.id in briefs],
                    "companies": sorted(tag.companies, key=lambda c: c.name.lower()),
                }
            )
    companies = session.exec(select(Company).order_by(func.pylower(Company.name))).all()
    by_type: dict[str, list[Company]] = defaultdict(list)
    by_industry: dict[str, list[Company]] = defaultdict(list)
    for company in companies:
        by_type[label("company_type", company.company_type) if company.company_type else "not given"].append(company)
        by_industry[company.industry or "not given"].append(company)
    return render(
        request,
        session,
        "categories.html",
        "categories",
        by_category=by_category,
        by_tag=by_tag,
        by_type=sorted(by_type.items()),
        by_industry=sorted(by_industry.items(), key=lambda kv: kv[0].lower()),
    )


@router.get("/recruiters", response_class=HTMLResponse)
def recruiters_page(request: Request, session: SessionDep) -> HTMLResponse:
    rows = []
    for recruiter in session.exec(select(Recruiter).order_by(func.pylower(Recruiter.name))).all():
        last_event = session.exec(
            select(ApplicationEvent.at)
            .where(ApplicationEvent.recruiter_id == recruiter.id)
            .order_by(col(ApplicationEvent.at).desc())
        ).first()
        rows.append(
            {
                "recruiter": recruiter,
                "company_name": company_name(session, recruiter.company_id),
                "events": _count(session, select(func.count()).select_from(ApplicationEvent).where(ApplicationEvent.recruiter_id == recruiter.id)),
                "interviews": _count(session, select(func.count()).select_from(Interview).where(Interview.recruiter_id == recruiter.id)),
                "last_contact": last_event or recruiter.first_contact_at,
            }
        )
    return render(request, session, "recruiters.html", "recruiters", rows=rows)


@router.get("/recruiters/{recruiter_id}", response_class=HTMLResponse)
def recruiter_page(request: Request, recruiter_id: int, session: SessionDep) -> HTMLResponse:
    data = recruiter_full(session, recruiter_id)
    if data is None:
        return not_found(request, session, f"Recruiter {recruiter_id}", "recruiters")
    return render(request, session, "recruiter_detail.html", "recruiters", data=data, r=data["recruiter"])


@router.get("/applications", response_class=HTMLResponse)
def applications_page(request: Request, session: SessionDep) -> HTMLResponse:
    profile = _profile(request)
    apps, facts = load_facts(session, profile=profile)
    cards: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for app in sorted(apps, key=lambda a: to_local(a.updated_at), reverse=True):
        offer = session.get(Offer, app.offer_id)
        cards[app.status].append(
            {
                "app": app,
                "offer": offer,
                "company_name": company_name(session, offer.company_id) if offer else None,
                "facts": facts[app.id],  # type: ignore[index]
            }
        )
    columns = [
        {"status": status, "label": name, "cards": cards.get(status, [])}
        for status, name in LABELS["status"].items()
        if status in CORE_PIPELINE or cards.get(status)
    ]
    return render(
        request,
        session,
        "applications.html",
        "applications",
        profile=profile,
        columns=columns,
        total=len(apps),
        events=recent_events(session, 30),
        queue=send_queue(session, _paths(request)),
    )


@router.get("/applications/{application_id}", response_class=HTMLResponse)
def application_page(request: Request, application_id: int, session: SessionDep) -> HTMLResponse:
    data = application_full(session, application_id)
    if data is None:
        return not_found(request, session, f"Application {application_id}", "applications")
    recruiter_names = {r["id"]: r["name"] for r in data["recruiters"]}
    return render(
        request,
        session,
        "application_detail.html",
        "applications",
        data=data,
        a=data["application"],
        recruiter_names=recruiter_names,
        sections=split_sections(_get(data["application"], "cover_text")),
    )


@router.get("/applications/{application_id}/cv")
def application_cv(request: Request, application_id: int, session: SessionDep) -> FileResponse:
    """Preview of the CV attached to an application (an existing PDF inside the data home only)."""
    app = session.get(Application, application_id)
    path = cv_pdf_path(session, app, _paths(request))
    if path is None:
        raise HTTPException(404, "There is no CV PDF for this application")
    return FileResponse(path, media_type="application/pdf", filename=path.name, content_disposition_type="inline")


@router.get("/decisions", response_class=HTMLResponse)
def decisions_page(request: Request, session: SessionDep) -> HTMLResponse:
    pending = decision_service.list_decisions(session, status="pending")
    answered = decision_service.list_decisions(session, status="answered", limit=20)
    cancelled = decision_service.list_decisions(session, status="cancelled", limit=10)
    return render(
        request, session, "decisions.html", "decisions", pending=pending, answered=answered, cancelled=cancelled
    )


@router.get("/rules", response_class=HTMLResponse)
def rules_page(request: Request, session: SessionDep) -> HTMLResponse:
    all_rules = session.exec(select(LocalRule).order_by(col(LocalRule.id))).all()
    replaced_by = {r.supersedes_id: r for r in all_rules if r.supersedes_id}
    active_rules = [r for r in all_rules if r.status == "active"]
    history = [r for r in reversed(all_rules) if r.status != "active"]
    due_ids = {r.id for r in rules_due_for_review(session)}
    return render(
        request,
        session,
        "rules.html",
        "rules",
        active_rules=active_rules,
        history=history,
        replaced_by=replaced_by,
        due_ids=due_ids,
    )


@router.get("/followups", response_class=HTMLResponse)
def followups_page(request: Request, session: SessionDep) -> HTMLResponse:
    profile = _profile(request)
    items = followups_due(session, profile, include_upcoming_days=7)
    overdue = [i for i in items if i["overdue"]]
    soon = [i for i in items if not i["overdue"]]
    policies = profile.get("policies") or {}
    return render(
        request,
        session,
        "followups.html",
        "followups",
        profile=profile,
        overdue=overdue,
        soon=soon,
        followup_after_days=policies.get("followup_after_days"),
        ghosted_after_days=policies.get("ghosted_after_days"),
    )


@router.get("/metrics", response_class=HTMLResponse)
def metrics_page(request: Request, session: SessionDep) -> HTMLResponse:
    profile = _profile(request)
    metrics = compute_metrics(session, profile=profile)
    charts = {
        "funnel": {
            "type": "bar",
            "horizontal": True,
            "integer": True,
            "labels": [row["label"] for row in metrics["funnel"]],
            "datasets": [{"label": "Applications", "data": [row["count"] for row in metrics["funnel"]]}],
        },
        "weekly": {
            "type": "bar",
            "integer": True,
            "labels": [row["week"] for row in metrics["applications_per_week"]],
            "datasets": [{"label": "Applications sent", "data": [row["count"] for row in metrics["applications_per_week"]]}],
        },
        "sources": {
            "type": "bar",
            "percent": True,
            "labels": [row["label"] for row in metrics["breakdowns"]["source"]],
            "datasets": [
                {
                    "label": "Reply rate",
                    "data": [round((row["response_rate"] or 0) * 100, 1) for row in metrics["breakdowns"]["source"]],
                }
            ],
        },
    }
    return render(request, session, "metrics.html", "metrics", profile=profile, metrics=metrics, charts=charts)


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, session: SessionDep) -> HTMLResponse:
    paths = _paths(request)
    profile = _profile(request)
    exists = paths is not None and paths.profile_file.is_file()
    errors, warnings = validate_file(paths) if exists and paths is not None else ([], [])
    rates = (profile.get("compensation") or {}).get("fx_rates") or {}
    return render(
        request,
        session,
        "profile.html",
        "profile",
        profile=profile,
        p=profile,
        exists=exists,
        errors=errors,
        warnings=warnings,
        rates=sorted(rates.items()) if isinstance(rates, dict) else [],
    )


# ----------------------------------------------------------- HTMX (dashboard forms)


def _flags_partial(request: Request, session: Session, owner: str, owner_id: int) -> HTMLResponse:
    column = Flag.offer_id if owner == "offer" else Flag.company_id
    flags = session.exec(select(Flag).where(column == owner_id).order_by(col(Flag.created_at), col(Flag.id))).all()
    return templates.TemplateResponse(
        request, "partials/flags.html", {"flags": flags, "owner": owner, "owner_id": owner_id}
    )


def _add_flag(request: Request, session: Session, owner: str, owner_id: int, kind: str, text: str) -> HTMLResponse:
    require_htmx(request)
    model = Offer if owner == "offer" else Company
    if session.get(model, owner_id) is None:
        raise HTTPException(404, "No such record")
    if kind not in LABELS["flag_kind"] or not text.strip():
        raise HTTPException(422, "Choose a kind (good sign or warning sign) and type the text")
    data: dict[str, Any] = {"kind": kind, "text": text, "source": "dashboard"}
    data["offer_id" if owner == "offer" else "company_id"] = owner_id
    _service_call(records.save_flag, session, data)
    session.commit()
    return _flags_partial(request, session, owner, owner_id)


@router.post("/ui/offers/{offer_id}/flags", response_class=HTMLResponse)
def ui_add_offer_flag(
    request: Request, offer_id: int, session: SessionDep, kind: str = Form(...), text: str = Form(...)
) -> HTMLResponse:
    return _add_flag(request, session, "offer", offer_id, kind, text)


@router.post("/ui/companies/{company_id}/flags", response_class=HTMLResponse)
def ui_add_company_flag(
    request: Request, company_id: int, session: SessionDep, kind: str = Form(...), text: str = Form(...)
) -> HTMLResponse:
    return _add_flag(request, session, "company", company_id, kind, text)


@router.delete("/ui/flags/{flag_id}", response_class=HTMLResponse)
def ui_delete_flag(request: Request, flag_id: int, session: SessionDep, owner: str = "offer") -> HTMLResponse:
    require_htmx(request)
    flag = session.get(Flag, flag_id)
    if flag is None:
        raise HTTPException(404, "No such flag")
    owner_id = flag.offer_id if owner == "offer" else flag.company_id
    if owner_id is None:
        raise HTTPException(422, "This flag does not belong to that record")
    session.delete(flag)
    session.commit()
    return _flags_partial(request, session, owner, owner_id)


def _timeline_partial(request: Request, session: Session, application_id: int) -> HTMLResponse:
    events = session.exec(
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == application_id)
        .order_by(col(ApplicationEvent.at).desc(), col(ApplicationEvent.id).desc())
    ).all()
    recruiter_ids = {e.recruiter_id for e in events if e.recruiter_id}
    recruiters = session.exec(select(Recruiter).where(col(Recruiter.id).in_(recruiter_ids))).all() if recruiter_ids else []
    return templates.TemplateResponse(
        request,
        "partials/timeline.html",
        {"app_id": application_id, "events": events, "recruiter_names": {r.id: r.name for r in recruiters}},
    )


@router.post("/ui/applications/{application_id}/events", response_class=HTMLResponse)
def ui_add_event(
    request: Request,
    application_id: int,
    session: SessionDep,
    type: str = Form("note"),  # noqa: A002
    summary: str = Form(...),
) -> HTMLResponse:
    require_htmx(request)
    app = session.get(Application, application_id)
    if app is None:
        raise HTTPException(404, "No such application")
    if type not in LABELS["event_type"] or type in ("status_change", "submission_unconfirmed") or not summary.strip():
        raise HTTPException(422, "Choose what happened and type a short note (the status has its own form)")
    _service_call(app_service.add_event, session, app, type=type, summary=summary.strip(), actor="dashboard")
    session.commit()
    return _timeline_partial(request, session, application_id)


@router.post("/ui/applications/{application_id}/status")
def ui_change_status(
    request: Request,
    application_id: int,
    session: SessionDep,
    to_status: str = Form(...),
    summary: str = Form(""),
) -> Response:
    require_htmx(request)
    app = session.get(Application, application_id)
    if app is None:
        raise HTTPException(404, "No such application")
    if to_status not in LABELS["status"]:
        raise HTTPException(422, "Unknown status")
    if to_status != app.status:
        _service_call(app_service.change_status, session, app, to_status, actor="dashboard", summary=summary.strip() or None)
        session.commit()
    return Response(status_code=200, headers={"HX-Refresh": "true"})


@router.post("/ui/applications/{application_id}/sent")
def ui_mark_sent(request: Request, application_id: int, session: SessionDep) -> Response:
    """The "I have sent it" button: draft -> sent, with the date. Follow-ups are computed, not stored."""
    require_htmx(request)
    app = session.get(Application, application_id)
    if app is None:
        raise HTTPException(404, "No such application")
    event = _service_call(app_service.mark_sent, session, app, actor="dashboard", summary="Marked as sent in the dashboard")
    if event is not None:
        session.commit()
    return Response(status_code=200, headers={"HX-Refresh": "true"})


@router.post("/ui/decisions/{decision_id}/answer")
def ui_answer_decision(
    request: Request,
    decision_id: int,
    session: SessionDep,
    answer: str = Form(""),
    option: str = Form(""),
) -> Response:
    require_htmx(request)
    text = (answer or "").strip()
    choice = (option or "").strip()
    if choice and text:
        text = f"{choice}: {text}"
    elif choice:
        text = choice
    if not text:
        raise HTTPException(422, "Pick an option or type your answer")
    _service_call(decision_service.resolve_decision, session, decision_id, answer=text, via="dashboard")
    session.commit()
    return Response(status_code=200, headers={"HX-Refresh": "true"})
