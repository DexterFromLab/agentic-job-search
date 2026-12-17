"""Dashboard approval pages and the autonomy settings form.

This is the ONLY code that creates approvals (``_create_approval``), and it runs
only inside the ``POST /approvals/{package_id}/approve`` handler, after:

1. the request comes from the dashboard itself (Origin, or Referer when there is no
   Origin, equals the dashboard origin; ``Sec-Fetch-Site`` is same-origin when sent),
2. a one-time nonce issued when the page was rendered (kept in server memory,
   bound to the package hash, valid for 15 minutes) is presented and spent,
3. the user ticked "I reviewed the CV, the letter and the answers" and typed the
   4-character confirmation code shown on the page,
4. the package files on disk still hash to the value the page showed.

The CLI, the REST API, the services and the browser module never import this
module (``tests/automation/test_no_approval_paths.py``). Agent tools are kept away
from ``/approvals/`` by the PreToolUse guard. Threat model: docs/approval-gate.md.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from sqlmodel import Session, col, select

from ..api.deps import SessionDep
from ..labels import label
from ..models import Application, ApplicationPackage, Approval, Company, CvVersion, Decision, Offer, Submission
from ..services import approvals as approval_service
from ..services import packages as package_service
from ..services.applications import add_event
from ..services.decisions import resolve_decision
from ..services.errors import ServiceError
from ..services.profile import AUTONOMY_LEVELS, load_profile, policies, set_autonomy
from ..timeutil import now_utc
from .routes import render

router = APIRouter(include_in_schema=False)

NONCE_TTL_SECONDS = 15 * 60
CODE_ALPHABET = "ACDEFHJKMNPRTUVWXY34679"  # no look-alike characters (0/O, 1/I/L, 5/S, 8/B, 2/Z)
MAX_NONCES = 500

SOURCE_LABELS = {
    "standard_answers": "Your saved answers",
    "master_cv": "Facts from your CV",
    "user": "You told the assistant",
    "policy": "Your settings",
    "agent_draft": "Drafted by the assistant, confirmed by you",
}

AUTONOMY_TEXT = {
    "prepare_only": (
        "I send every application myself",
        "The assistant prepares the CV, the letter and the answers. You open the form, attach the files and send it.",
    ),
    "fill_forms": (
        "The assistant may fill in forms, I send them",
        "The assistant may also open the application form in a browser window on this computer and fill it in. "
        "It never clicks the final send button: you check every field and send it yourself.",
    ),
    "submit_with_approval": (
        "The assistant may send applications I approved",
        "The assistant may also send an application for you, but only one you approved on the Approvals page, "
        "exactly as approved, once. Any change to the CV, letter, answers or link needs a new approval. "
        "It stops and asks you at a captcha, a login, a question it cannot answer or a new consent.",
    ),
}


# --------------------------------------------------------------------------- one-time nonces


@dataclass
class Nonce:
    purpose: str  # approve | revoke | autonomy
    subject: str  # package id, or "autonomy"
    bound: str  # package hash, or the autonomy level shown on the page
    code: str
    expires: float


class NonceStore:
    """One-time tokens issued at page render, kept in server memory only."""

    def __init__(self, ttl: float = NONCE_TTL_SECONDS, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self.clock = clock
        self._items: dict[str, Nonce] = {}
        self._lock = threading.Lock()

    def issue(self, purpose: str, subject: str, bound: str) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
        with self._lock:
            now = self.clock()
            for key in [k for k, v in self._items.items() if v.expires <= now]:
                del self._items[key]
            while len(self._items) >= MAX_NONCES:
                del self._items[next(iter(self._items))]
            self._items[token] = Nonce(purpose, subject, bound, code, now + self.ttl)
        return token, code

    def take(self, token: str | None) -> Nonce | None:
        """Spend a token (it is gone afterwards, also when it turns out to be expired)."""
        if not token:
            return None
        with self._lock:
            nonce = self._items.pop(token, None)
        if nonce is None or nonce.expires <= self.clock():
            return None
        return nonce

    def __len__(self) -> int:
        return len(self._items)


def nonce_store(app: Any) -> NonceStore:
    store = getattr(app.state, "approval_nonces", None)
    if store is None:
        store = NonceStore()
        app.state.approval_nonces = store
    return store


# --------------------------------------------------------------------------- request checks


def same_origin(request: Request) -> bool:
    """The form was posted by a dashboard page (not by another site or a script without a page)."""
    host = request.headers.get("host", "")
    if not host:
        return False
    expected = f"{request.url.scheme}://{host}".lower()
    origin = request.headers.get("origin")
    if origin is not None:
        if origin.lower() != expected:
            return False
    else:
        referer = request.headers.get("referer")
        if not referer:
            return False
        parts = urlsplit(referer)
        if f"{parts.scheme}://{parts.netloc}".lower() != expected:
            return False
    fetch_site = request.headers.get("sec-fetch-site")
    return fetch_site is None or fetch_site == "same-origin"


def _secure(response: Response) -> Response:
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"
    )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


def _paths(request: Request) -> Any:
    paths = getattr(request.app.state, "paths", None)
    if paths is None:
        raise HTTPException(503, "No data home configured")
    return paths


def _code_matches(expected: str, typed: str) -> bool:
    return secrets.compare_digest(expected.upper(), "".join((typed or "").split()).upper())


# --------------------------------------------------------------------------- page data


def _markdown_to_plain(text: str) -> str:
    """Show a Markdown letter the way the employer reads it: no backslash line breaks or ** markers."""
    text = re.sub(r"\\\n", "\n", text)  # hard line break "\<newline>"
    text = re.sub(r" {2,}\n", "\n", text)  # hard line break "two spaces<newline>"
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    return text


def _letter_text(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    try:
        if path.suffix.lower() == ".pdf":
            from ..cv.importer import extract_text

            text = extract_text(path).text
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix.lower() == ".md":
                text = _markdown_to_plain(text)
    except Exception:  # noqa: BLE001 - shown as "could not read" on the page
        return "(the letter could not be read as text; open the file)"
    return text[:20000]


def _package_view(session: Session, paths: Any, package: ApplicationPackage, profile: dict[str, Any]) -> dict[str, Any]:
    app = session.get(Application, package.application_id)
    offer = session.get(Offer, app.offer_id) if app else None
    company = session.get(Company, offer.company_id) if offer and offer.company_id else None
    cv = session.get(CvVersion, package.cv_version_id) if package.cv_version_id else None
    verification = package_service.verify_package(session, paths, package)
    meta = package_service.package_meta(package)
    answers = package_service.read_answers_file(paths, package) if verification.ok else package_service.answer_items(package)
    questions = [a for a in answers if a["kind"] != "consent"]
    consents = [a for a in answers if a["kind"] == "consent"]
    try:
        letter = _letter_text(package_service.package_file(paths, package, "letter")) if package.letter_sha256 else None
    except ServiceError:
        letter = None
    approvals = approval_service.approvals_of(session, package.id)  # type: ignore[arg-type]
    subs = list(session.exec(select(Submission).where(Submission.application_id == package.application_id)).all())
    problems_send = package_service.duplicate_problems(session, app) if app else ["the application no longer exists"]
    warnings = list(meta.get("warnings") or [])
    if any(s.result == "unconfirmed" for s in subs):
        warnings.insert(0, "An earlier automated attempt was not confirmed: check your e-mail before anything is sent again")
    if cv is not None and cv.audit_status == "flagged" and not any("claim audit" in w for w in warnings):
        warnings.append("the CV claim audit found problems that you have not accepted yet")
    autonomy = policies(profile).get("autonomy")
    return {
        "package": package,
        "number": meta.get("number"),
        "app": app,
        "offer": offer,
        "company": company,
        "cv": cv,
        "cv_file": meta.get("cv_file"),
        "letter_file": meta.get("letter_file"),
        "letter": letter,
        "questions": questions,
        "consents": consents,
        "required_consents": [c for c in consents if c.get("consent") == "required"],
        "optional_consents": [c for c in consents if c.get("consent") != "required"],
        "verification": verification,
        "short_hash": package_service.short_hash(package.package_hash),
        "warnings": warnings,
        "approvals": [
            {"a": a, "problem": approval_service.approval_problem(a, package, verification.recomputed_hash)} for a in approvals
        ],
        "usable": [a for a in approvals if approval_service.approval_problem(a, package, verification.recomputed_hash) is None],
        "submissions": subs,
        "blocked": problems_send,
        "autonomy": autonomy,
        "automation_allowed": autonomy == "submit_with_approval",
        "source_labels": SOURCE_LABELS,
        "answer_text": package_service.answer_text,
    }


def _detail(
    request: Request, session: Session, package: ApplicationPackage, *, error: str | None = None,
    message: str | None = None, status: int = 200,
) -> Response:
    paths = _paths(request)
    profile = load_profile(paths)
    view = _package_view(session, paths, package, profile)
    store = nonce_store(request.app)
    can_approve = package.superseded_at is None and view["verification"].ok and not view["blocked"]
    approve_nonce = approve_code = revoke_nonce = None
    if can_approve:
        approve_nonce, approve_code = store.issue("approve", str(package.id), package.package_hash)
    if view["usable"]:
        revoke_nonce, _ = store.issue("revoke", str(package.id), package.package_hash)
    response = render(
        request, session, "approvals/detail.html", "approvals", status_code=status, profile=profile,
        v=view, can_approve=can_approve, approve_nonce=approve_nonce, approve_code=approve_code,
        revoke_nonce=revoke_nonce, error=error, message=message, ttl_minutes=NONCE_TTL_SECONDS // 60,
    )
    return _secure(response)


def _get_package(session: Session, package_id: int) -> ApplicationPackage:
    package = session.get(ApplicationPackage, package_id)
    if package is None:
        raise HTTPException(404, "No such package")
    return package


# --------------------------------------------------------------------------- approval creation (private)


def _create_approval(session: Session, package: ApplicationPackage, scope: str, note: str | None) -> Approval:
    """The one place an approval row is written. Called only by :func:`approve` below."""
    approval = Approval(
        package_id=package.id,  # type: ignore[arg-type]
        package_hash=package.package_hash,
        scope=scope,
        approved_at=now_utc(),
        approved_via="dashboard",
        note=note,
    )
    session.add(approval)
    session.flush()
    return approval


# --------------------------------------------------------------------------- pages


@router.get("/approvals", response_class=HTMLResponse)
def approvals_page(request: Request, session: SessionDep) -> Response:
    paths = _paths(request)
    profile = load_profile(paths)
    waiting, approved = [], []
    for package in package_service.pending_packages(session):
        view = _package_view(session, paths, package, profile)
        (approved if view["usable"] else waiting).append(view)
    recent = list(
        session.exec(select(Approval).order_by(col(Approval.approved_at).desc(), col(Approval.id).desc()).limit(10)).all()
    )
    recent_rows = []
    for a in recent:
        package = session.get(ApplicationPackage, a.package_id)
        app = session.get(Application, package.application_id) if package else None
        offer = session.get(Offer, app.offer_id) if app else None
        recent_rows.append({"a": a, "package": package, "offer": offer, "number": package_service.package_number(package) if package else None})
    response = render(
        request, session, "approvals/list.html", "approvals", profile=profile,
        waiting=waiting, approved=approved, recent=recent_rows, autonomy=policies(profile).get("autonomy"),
        autonomy_text=AUTONOMY_TEXT,
    )
    return _secure(response)


@router.get("/approvals/{package_id}", response_class=HTMLResponse)
def approval_page(request: Request, package_id: int, session: SessionDep, done: str | None = None) -> Response:
    package = _get_package(session, package_id)
    message = {
        "approved": "Approved. This exact package may now be sent as you chose.",
        "revoked": "Your approval was withdrawn. Nothing will be sent.",
    }.get(done or "")
    return _detail(request, session, package, message=message)


def _package_file_response(request: Request, session: Session, package_id: int, role: str) -> FileResponse:
    package = _get_package(session, package_id)
    try:
        path = package_service.package_file(_paths(request), package, role)
    except ServiceError as exc:
        raise HTTPException(404, exc.message) from exc
    if path is None or not path.is_file():
        raise HTTPException(404, f"The package has no {role} file")
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain; charset=utf-8"
    response = FileResponse(path, media_type=media, filename=path.name, content_disposition_type="inline")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/approvals/{package_id}/cv")
def approval_cv(request: Request, package_id: int, session: SessionDep) -> FileResponse:
    return _package_file_response(request, session, package_id, "cv")


@router.get("/approvals/{package_id}/letter")
def approval_letter(request: Request, package_id: int, session: SessionDep) -> FileResponse:
    return _package_file_response(request, session, package_id, "letter")


@router.post("/approvals/{package_id}/approve")
def approve(
    request: Request,
    package_id: int,
    session: SessionDep,
    nonce: str = Form(""),
    code: str = Form(""),
    reviewed: str = Form(""),
    scope: str = Form("user_submits"),
) -> Response:
    package = _get_package(session, package_id)
    if not same_origin(request):
        raise HTTPException(403, "Approvals are accepted only from the dashboard page itself.")
    spent = nonce_store(request.app).take(nonce)
    if spent is None or spent.purpose != "approve" or spent.subject != str(package.id):
        return _detail(request, session, package, status=403,
                       error="This page was open too long or was already used. It has been reloaded: please check it again.")
    if spent.bound != package.package_hash:
        return _detail(request, session, package, status=409,
                       error="The package changed after this page was shown. Please review the new version.")
    if reviewed != "yes":
        return _detail(request, session, package, status=422,
                       error="Please tick the box to confirm you reviewed the CV, the letter and the answers.")
    if not _code_matches(spent.code, code):
        return _detail(request, session, package, status=422,
                       error="The confirmation code did not match. Type the code shown next to the button.")
    paths = _paths(request)
    profile = load_profile(paths)
    if scope not in approval_service.SCOPES:
        return _detail(request, session, package, status=422, error="Choose who sends the application.")
    if scope == "automation_submits" and policies(profile).get("autonomy") != "submit_with_approval":
        return _detail(request, session, package, status=422,
                       error="The assistant may not send applications with your current settings. Choose “I send it myself”, "
                             "or change the setting first.")
    if package.superseded_at is not None:
        return _detail(request, session, package, status=409, error="A newer package replaced this one. Approve the newer one.")
    app = session.get(Application, package.application_id)
    blocked = package_service.duplicate_problems(session, app) if app else ["the application no longer exists"]
    if blocked:
        return _detail(request, session, package, status=409, error="This application cannot be sent: " + "; ".join(blocked))
    verification = package_service.verify_package(session, paths, package)
    if not verification.ok or verification.recomputed_hash != spent.bound:
        return _detail(request, session, package, status=409,
                       error="The files changed after this page was shown (" + "; ".join(verification.problems or ["seal differs"])
                             + "). Nothing was approved; the assistant must prepare the package again.")
    note = None
    if any(s.result == "unconfirmed" for s in session.exec(select(Submission).where(Submission.application_id == app.id)).all()):  # type: ignore[union-attr]
        note = "approved although an earlier attempt is unconfirmed"
    _create_approval(session, package, scope, note)
    number = package_service.package_number(package)
    add_event(session, app, type="note", actor="dashboard",  # type: ignore[arg-type]
              summary=f"Package #{number} approved in the dashboard: {label('approval_scope', scope)}")
    for decision in session.exec(
        select(Decision).where(Decision.entity_type == "package", Decision.entity_id == package.id, Decision.status == "pending")
    ).all():
        resolve_decision(session, decision.id, answer=f"Approved in the dashboard ({label('approval_scope', scope)})", via="dashboard")  # type: ignore[arg-type]
    session.commit()
    return _secure(RedirectResponse(f"/approvals/{package.id}?done=approved", status_code=303))


@router.post("/approvals/{package_id}/revoke")
def revoke(request: Request, package_id: int, session: SessionDep, nonce: str = Form("")) -> Response:
    package = _get_package(session, package_id)
    if not same_origin(request):
        raise HTTPException(403, "Requests are accepted only from the dashboard page itself.")
    spent = nonce_store(request.app).take(nonce)
    if spent is None or spent.purpose != "revoke" or spent.subject != str(package.id):
        return _detail(request, session, package, status=403, error="This page was open too long. It has been reloaded: try again.")
    approval_service.revoke_approvals(session, package.id, actor="dashboard", reason="withdrawn in the dashboard")  # type: ignore[arg-type]
    session.commit()
    return _secure(RedirectResponse(f"/approvals/{package.id}?done=revoked", status_code=303))


# --------------------------------------------------------------------------- autonomy settings


def _autonomy_page(request: Request, session: Session, *, error: str | None = None, message: str | None = None,
                   status: int = 200) -> Response:
    paths = _paths(request)
    profile = load_profile(paths)
    current = policies(profile).get("autonomy") or "prepare_only"
    token, code = nonce_store(request.app).issue("autonomy", "autonomy", current)
    response = render(
        request, session, "settings/autonomy.html", "approvals", status_code=status, profile=profile,
        current=current, levels=AUTONOMY_LEVELS, texts=AUTONOMY_TEXT, nonce=token, code=code, error=error,
        message=message, ttl_minutes=NONCE_TTL_SECONDS // 60,
    )
    return _secure(response)


@router.get("/settings/autonomy", response_class=HTMLResponse)
def autonomy_page(request: Request, session: SessionDep, done: str | None = None) -> Response:
    return _autonomy_page(request, session, message="Saved." if done == "saved" else None)


@router.post("/settings/autonomy")
def autonomy_save(
    request: Request,
    session: SessionDep,
    nonce: str = Form(""),
    level: str = Form(""),
    code: str = Form(""),
    understood: str = Form(""),
) -> Response:
    if not same_origin(request):
        raise HTTPException(403, "Settings are accepted only from the dashboard page itself.")
    spent = nonce_store(request.app).take(nonce)
    if spent is None or spent.purpose != "autonomy":
        return _autonomy_page(request, session, status=403, error="This page was open too long. It has been reloaded: try again.")
    paths = _paths(request)
    current = policies(load_profile(paths)).get("autonomy") or "prepare_only"
    if spent.bound != current:
        return _autonomy_page(request, session, status=409, error="The setting changed meanwhile. Please choose again.")
    if level not in AUTONOMY_LEVELS:
        return _autonomy_page(request, session, status=422, error="Choose one of the options.")
    raising = AUTONOMY_LEVELS.index(level) > AUTONOMY_LEVELS.index(current) if current in AUTONOMY_LEVELS else True
    if raising and (understood != "yes" or not _code_matches(spent.code, code)):
        return _autonomy_page(request, session, status=422,
                              error="To let the assistant do more, tick the box and type the confirmation code.")
    try:
        set_autonomy(paths, level, via="dashboard")
    except ServiceError as exc:
        return _autonomy_page(request, session, status=422, error=exc.message)
    return _secure(RedirectResponse("/settings/autonomy?done=saved", status_code=303))
