"""Approval checks, guarded submissions and "I sent it" records.

What this module does NOT do: create approvals. An approval is a row in
``approvals`` written only by the dashboard route ``POST /approvals/{id}/approve``
(``ajs/web/approvals.py``) after the user reviewed the package, ticked the review
box and typed the confirmation code. Nothing here, in the CLI, the REST API or the
browser module can produce one (``tests/automation/test_no_approval_paths.py``).

This module answers "may this package be sent, and how?":

* :func:`valid_approval` - an unconsumed, unrevoked approval of the right scope
  whose ``package_hash`` equals the hash recomputed from the files on disk, for the
  current (not superseded) package.
* :func:`check_submit_gate` - everything ``ajs apply submit`` needs before it may
  even open the browser: autonomy ``submit_with_approval``, a valid
  ``automation_submits`` approval, the duplicate guard and the company limit.
* :func:`begin_submission` - consumes the approval atomically (one UPDATE that
  succeeds once) and writes the ``submissions`` row BEFORE the final click.
* :func:`finish_submission` - stores the classified result; only ``confirmed`` sets
  the status to applied, ``unconfirmed`` adds an event and a decision for the user;
  both lock the CV version and letter that went out.
* :func:`mark_sent` - the user sent it themselves (approval ``user_submits`` or
  their own report, recorded with ``actor="user"``); never clicks anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import update
from sqlmodel import Session, col, select

from ..config import DataPaths
from ..models import Application, ApplicationPackage, Approval, Company, Decision, Offer, Submission
from ..timeutil import now_utc
from .applications import OPEN_STATUSES, active_applications_for_company, add_event, change_status, limit_company
from .common import get_or_404
from .decisions import add_decision, cancel_decision
from .errors import PolicyBlocked, ServiceError
from .packages import (
    approval_url,
    current_package,
    duplicate_problems,
    package_meta,
    short_hash,
    verify_package,
)
from .profile import company_limit, load_profile, policies

SCOPES = ("user_submits", "automation_submits")
RESULTS = ("confirmed", "unconfirmed", "failed")


# --------------------------------------------------------------------------- approvals (read, revoke)


def approvals_of(session: Session, package_id: int) -> list[Approval]:
    return list(session.exec(select(Approval).where(Approval.package_id == package_id).order_by(col(Approval.id))).all())


def approval_problem(approval: Approval, package: ApplicationPackage, recomputed_hash: str | None) -> str | None:
    """Why ``approval`` cannot be used for ``package`` right now (None = usable)."""
    if approval.package_id != package.id:
        return "it belongs to another package"
    if package.superseded_at is not None:
        return "a newer package replaced the approved one"
    if approval.revoked_at is not None:
        return "you withdrew it"
    if approval.consumed_at is not None:
        return "it was already used"
    if approval.package_hash != package.package_hash or recomputed_hash != approval.package_hash:
        return "the package changed after it was approved"
    if approval.approved_via != "dashboard":
        return "it was not given in the dashboard"
    return None


def valid_approval(
    session: Session, package: ApplicationPackage, recomputed_hash: str | None, scope: str
) -> Approval | None:
    if scope not in SCOPES:
        raise ServiceError(f"scope must be one of: {', '.join(SCOPES)}")
    for approval in reversed(approvals_of(session, package.id)):  # type: ignore[arg-type]
        if approval.scope == scope and approval_problem(approval, package, recomputed_hash) is None:
            return approval
    return None


def revoke_approvals(session: Session, package_id: int, *, actor: str, reason: str | None = None) -> int:
    """Withdraw every unused approval of a package (lowering what may happen is always allowed)."""
    now = now_utc()
    count = 0
    for approval in approvals_of(session, package_id):
        if approval.revoked_at is None and approval.consumed_at is None:
            approval.revoked_at = now
            if reason:
                approval.note = ((approval.note or "") + f" | revoked: {reason}").strip(" |")
            session.add(approval)
            count += 1
    package = session.get(ApplicationPackage, package_id)
    if count and package is not None:
        app = session.get(Application, package.application_id)
        if app is not None:
            add_event(session, app, type="note", summary=f"Approval of package #{package_meta(package).get('number')} withdrawn", actor=actor)
    session.flush()
    return count


# --------------------------------------------------------------------------- gate for automation


@dataclass
class SubmitGate:
    application: Application
    offer: Offer
    package: ApplicationPackage
    approval: Approval
    package_hash: str
    company_name: str | None
    files: dict[str, str | None] = field(default_factory=dict)


def company_limit_problem(session: Session, app: Application, offer: Offer, profile: dict[str, Any]) -> str | None:
    """The per-company limit counts open applications of the company (or its group), other than this one."""
    limit = company_limit(profile)
    company = limit_company(session, offer)
    if limit is None or company is None:
        return None
    others = [a for a in active_applications_for_company(session, company.id) if a.id != app.id and a.status in OPEN_STATUSES]  # type: ignore[arg-type]
    if len(others) >= limit:
        who = f"{company.name} (group {company.group_name})" if company.group_name else company.name
        return f"{who} already has {len(others)} open application(s); your limit is {limit} per company"
    return None


def check_submit_gate(session: Session, paths: DataPaths, application_id: int, profile: dict[str, Any] | None = None) -> SubmitGate:
    """Everything that must hold before the browser may even open for a guarded submit (PolicyBlocked otherwise)."""
    profile = profile if profile is not None else load_profile(paths)
    app = get_or_404(session, Application, application_id, "Application")
    offer = get_or_404(session, Offer, app.offer_id, "Offer")
    problems: list[str] = []
    autonomy = policies(profile).get("autonomy")
    if autonomy != "submit_with_approval":
        problems.append(
            f"your autonomy setting is '{autonomy}': sending by the assistant needs 'submit_with_approval', "
            "which only you can choose in the dashboard settings"
        )
    package = current_package(session, app.id)  # type: ignore[arg-type]
    approval = None
    recomputed = None
    files: dict[str, str | None] = {}
    if package is None:
        problems.append("there is no prepared package (`ajs apply prepare`)")
    else:
        verification = verify_package(session, paths, package)
        recomputed = verification.recomputed_hash
        files = verification.files
        problems += verification.problems
        approval = valid_approval(session, package, recomputed, "automation_submits")
        if approval is None:
            reasons = [
                f"approval {a.id}: {approval_problem(a, package, recomputed) or 'scope is ' + a.scope}"
                for a in approvals_of(session, package.id)  # type: ignore[arg-type]
            ]
            problems.append(
                "no valid approval for sending by the assistant: the user approves this exact package in the dashboard "
                f"({approval_url(paths, package.id)})"  # type: ignore[arg-type]
                + (f" [{'; '.join(reasons)}]" if reasons else "")
            )
    problems += duplicate_problems(session, app)
    limit = company_limit_problem(session, app, offer, profile)
    if limit:
        problems.append(limit)
    if problems:
        raise PolicyBlocked("Not sent: the approval gate is closed.", details=problems)
    company = limit_company(session, offer)
    return SubmitGate(app, offer, package, approval, recomputed, company.name if company else None, files)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- submission records


@dataclass(frozen=True)
class SubmitTicket:
    """Proof that the approval was consumed and a submission row exists. Only begin_submission creates one."""

    submission_id: int
    approval_id: int
    application_id: int
    package_id: int
    package_hash: str
    evidence_dir: Path


def evidence_dir(paths: DataPaths, application_id: int, submission_id: int) -> Path:
    return paths.artifacts_dir / "applications" / str(application_id) / str(submission_id)


def begin_submission(session: Session, paths: DataPaths, gate: SubmitGate) -> SubmitTicket:
    """Consume the approval atomically and record the submission. Commits. Call right before the final click."""
    stmt = (
        update(Approval)
        .where(
            col(Approval.id) == gate.approval.id,
            col(Approval.consumed_at).is_(None),
            col(Approval.revoked_at).is_(None),
            col(Approval.scope) == "automation_submits",
            col(Approval.package_hash) == gate.package_hash,
        )
        .values(consumed_at=now_utc())
    )
    result = session.exec(stmt)  # type: ignore[call-overload]
    if result.rowcount != 1:
        session.rollback()
        raise PolicyBlocked("Not sent: the approval was already used or withdrawn a moment ago.")
    submission = Submission(
        application_id=gate.application.id,  # type: ignore[arg-type]
        package_id=gate.package.id,
        approval_id=gate.approval.id,
        method="automation",
        started_at=now_utc(),
    )
    session.add(submission)
    session.flush()
    folder = evidence_dir(paths, gate.application.id, submission.id)  # type: ignore[arg-type]
    submission.evidence_dir = str(folder)
    session.add(submission)
    session.commit()
    folder.mkdir(parents=True, exist_ok=True)
    return SubmitTicket(submission.id, gate.approval.id, gate.application.id, gate.package.id, gate.package_hash, folder)  # type: ignore[arg-type]


def ticket_is_live(session: Session, ticket: SubmitTicket) -> bool:
    """The DB still shows this ticket's approval consumed and its submission open (used by the final click)."""
    sub = session.get(Submission, ticket.submission_id)
    approval = session.get(Approval, ticket.approval_id)
    return bool(
        sub is not None
        and approval is not None
        and sub.result is None
        and sub.finished_at is None
        and sub.approval_id == approval.id
        and approval.consumed_at is not None
        and approval.revoked_at is None
        and approval.package_hash == ticket.package_hash
        and sub.application_id == ticket.application_id
    )


def _unconfirmed_decision(session: Session, app: Application, offer: Offer | None, detail: str) -> Decision:
    title = offer.title if offer else f"application {app.id}"
    return add_decision(
        session,
        question=f"Did the application for '{title}' arrive? The page showed no clear confirmation.",
        context=f"{detail} Please check your e-mail for a confirmation from the employer and look at the form page. "
        "It will not be sent again automatically.",
        options=["I found a confirmation (e-mail or page)", "It did not arrive", "I do not know yet"],
        recommendation="I found a confirmation (e-mail or page)",
        rationale="An e-mail or page confirmation is the evidence needed to record it as sent.",
        entity_type="application",
        entity_id=app.id,
    )


def lock_sent_documents(session: Session, paths: DataPaths, app: Application, *, actor: str) -> dict[str, Any]:
    """Lock the CV version and the cover letter that went out (``ajs.services.documents``).

    A document that cannot be locked never undoes the record of the sending: it is
    noted in the application's history instead.
    """
    from .documents import lock_application_documents

    try:
        locked = lock_application_documents(session, paths, app.id)  # type: ignore[arg-type]
    except (ServiceError, OSError) as exc:
        problem = getattr(exc, "message", None) or str(exc)
        add_event(session, app, type="note", actor=actor, summary=f"The sent documents could not be locked: {problem[:300]}")
        return {"cv_version_id": None, "letter_number": None, "problem": problem}
    letter = locked.get("letter") or {}
    return {"cv_version_id": locked.get("cv_version_id"), "letter_number": letter.get("number")}


def finish_submission(
    session: Session,
    paths: DataPaths,
    ticket: SubmitTicket,
    *,
    result: str,
    detail: str,
) -> Submission:
    if result not in RESULTS:
        raise ServiceError(f"result must be one of: {', '.join(RESULTS)}")
    sub = get_or_404(session, Submission, ticket.submission_id, "Submission")
    app = get_or_404(session, Application, ticket.application_id, "Application")
    offer = session.get(Offer, app.offer_id)
    sub.result = result
    sub.detail = detail[:4000]
    sub.finished_at = now_utc()
    session.add(sub)
    if result in ("confirmed", "unconfirmed"):  # an unconfirmed sending may well have reached the employer
        lock_sent_documents(session, paths, app, actor="automation")
    if result == "confirmed":
        if app.status == "draft":
            change_status(session, app, "applied", actor="automation", summary=f"Sent by browser automation and confirmed: {detail[:300]}")
        if app.channel is None:
            app.channel = "form"
            session.add(app)
    elif result == "unconfirmed":
        add_event(session, app, type="submission_unconfirmed", summary=f"Sent, but not confirmed: {detail[:300]}", actor="automation")
        _unconfirmed_decision(session, app, offer, detail[:300])
    else:
        add_event(session, app, type="note", summary=f"Automated sending failed (not sent): {detail[:300]}", actor="automation")
    session.flush()
    return sub


def record_stop(session: Session, application_id: int, reason: str, *, actor: str = "automation") -> None:
    """History note for a stop before the final click (nothing was consumed or sent)."""
    app = session.get(Application, application_id)
    if app is not None:
        add_event(session, app, type="note", summary=f"Form not sent, stopped before the final click: {reason[:300]}", actor=actor)
        session.flush()


# --------------------------------------------------------------------------- "I sent it"


def mark_sent(
    session: Session,
    paths: DataPaths,
    application_id: int,
    *,
    user_reported: str | None = None,
    message_id: str | None = None,
) -> dict[str, Any]:
    """Record that the application was sent by the user (or confirm an unconfirmed automated one). Never clicks."""
    app = get_or_404(session, Application, application_id, "Application")
    offer = session.get(Offer, app.offer_id)
    reported = (user_reported or "").strip()
    package = current_package(session, app.id)  # type: ignore[arg-type]
    pending_sub = session.exec(
        select(Submission)
        .where(Submission.application_id == app.id, col(Submission.result).in_(["unconfirmed"]))
        .order_by(col(Submission.id).desc())
    ).first()

    # Confirming an automated submission that was left unconfirmed (e-mail or the user's word).
    if pending_sub is not None and (reported or message_id):
        evidence = f"user reported: {reported}" if reported else f"confirmation e-mail {message_id}"
        pending_sub.result = "confirmed"
        pending_sub.detail = ((pending_sub.detail or "") + f" | confirmed later, {evidence}")[:4000]
        session.add(pending_sub)
        if app.status == "draft":
            change_status(session, app, "applied", actor="user" if reported else "agent", summary=f"Confirmed: {evidence}"[:500], message_id=message_id)
        _close_decisions(session, app.id, "confirmed")  # type: ignore[arg-type]
        locked = lock_sent_documents(session, paths, app, actor="user" if reported else "agent")
        session.flush()
        return {"application_id": app.id, "recorded": "confirmed_earlier_submission", "submission_id": pending_sub.id,
                "status": app.status, "locked": locked}

    if app.status != "draft":
        return {"application_id": app.id, "recorded": "nothing", "status": app.status, "message": f"already recorded as '{app.status}'"}

    if message_id and not reported:
        raise PolicyBlocked(
            "--message-id alone only confirms an automated submission that is waiting for confirmation. "
            "When the user sent it, record their words with --user-reported."
        )

    approval = None
    if not reported:
        if package is None:
            raise PolicyBlocked(
                "No package and no report from the user. Record what the user told you: "
                "`ajs apply mark-sent APP --user-reported \"<their words, with the date>\"`."
            )
        verification = verify_package(session, paths, package)
        approval = valid_approval(session, package, verification.recomputed_hash, "user_submits")
        if approval is None:
            raise PolicyBlocked(
                "There is no approval for the user to send this package themselves, and no report from the user. "
                "Ask the user whether they sent it and record their words with --user-reported.",
                details=verification.problems,
            )
        approval.consumed_at = now_utc()
        session.add(approval)

    detail = f"user reported: {reported}" if reported else f"user sent the approved package #{package_meta(package).get('number')}"  # type: ignore[arg-type]
    sub = Submission(
        application_id=app.id,  # type: ignore[arg-type]
        package_id=package.id if package is not None else None,
        approval_id=approval.id if approval is not None else None,
        method="user",
        started_at=now_utc(),
        finished_at=now_utc(),
        result="confirmed",
        detail=detail[:4000],
    )
    session.add(sub)
    session.flush()
    change_status(session, app, "applied", actor="user", summary=detail[:500], message_id=message_id)
    _close_decisions(session, app.id, "sent")  # type: ignore[arg-type]
    locked = lock_sent_documents(session, paths, app, actor="user")
    session.flush()
    return {
        "application_id": app.id,
        "recorded": "sent_by_user",
        "submission_id": sub.id,
        "status": app.status,
        "locked": locked,
        "offer": offer.title if offer else None,
    }


def _close_decisions(session: Session, application_id: int, why: str) -> None:
    package_ids = [p.id for p in session.exec(select(ApplicationPackage).where(ApplicationPackage.application_id == application_id)).all()]
    pending = session.exec(select(Decision).where(Decision.status == "pending")).all()
    for decision in pending:
        if (decision.entity_type == "package" and decision.entity_id in package_ids) or (
            decision.entity_type == "application" and decision.entity_id == application_id and decision.question.startswith("Did the application")
        ):
            cancel_decision(session, decision.id, reason=f"application {why}")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- state for `ajs apply status`


def application_state(session: Session, paths: DataPaths, application_id: int, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """Package, seal, approvals, submissions and the next step, in plain words."""
    profile = profile if profile is not None else load_profile(paths)
    app = get_or_404(session, Application, application_id, "Application")
    offer = session.get(Offer, app.offer_id)
    company = session.get(Company, offer.company_id) if offer and offer.company_id else None
    autonomy = policies(profile).get("autonomy")
    package = current_package(session, app.id)  # type: ignore[arg-type]
    subs = list(session.exec(select(Submission).where(Submission.application_id == app.id).order_by(col(Submission.id))).all())
    state: dict[str, Any] = {
        "application_id": app.id,
        "status": app.status,
        "offer": {"id": offer.id, "title": offer.title, "url": offer.url} if offer else None,
        "company": company.name if company else None,
        "autonomy": autonomy,
        "package": None,
        "approvals": [],
        "submissions": [
            {"id": s.id, "method": s.method, "result": s.result, "started_at": s.started_at, "finished_at": s.finished_at,
             "evidence_dir": s.evidence_dir, "detail": s.detail}
            for s in subs
        ],
    }
    verification = None
    if package is not None:
        verification = verify_package(session, paths, package)
        meta = package_meta(package)
        state["package"] = {
            "id": package.id,
            "number": meta.get("number"),
            "short_hash": short_hash(package.package_hash),
            "package_hash": package.package_hash,
            "valid": verification.ok,
            "problems": verification.problems,
            "target_url": package.target_url,
            "files": verification.files,
            "warnings": meta.get("warnings") or [],
            "created_at": package.created_at,
            "approval_url": approval_url(paths, package.id),  # type: ignore[arg-type]
        }
        state["approvals"] = [
            {"id": a.id, "scope": a.scope, "approved_at": a.approved_at, "consumed_at": a.consumed_at,
             "revoked_at": a.revoked_at, "usable": approval_problem(a, package, verification.recomputed_hash) is None,
             "problem": approval_problem(a, package, verification.recomputed_hash)}
            for a in approvals_of(session, package.id)  # type: ignore[arg-type]
        ]
    state["next_step"] = _next_step(app, package, verification, state, subs, autonomy)
    return state


def _next_step(app: Application, package: Any, verification: Any, state: dict[str, Any], subs: list[Submission], autonomy: Any) -> dict[str, str]:
    last = subs[-1] if subs else None
    if last is not None and last.result == "unconfirmed":
        return {"who": "user", "text": "Sending was not confirmed. Check your e-mail for a confirmation and look at the form page; "
                "it will not be sent again automatically. When confirmed: `ajs apply mark-sent APP --user-reported \"…\"` "
                "or `--message-id ID`."}
    if app.status != "draft":
        return {"who": "nobody", "text": f"Recorded as '{app.status}'. Nothing to send."}
    if last is not None and last.result is None and last.method == "automation":
        return {"who": "user", "text": "An automated sending was interrupted. Treat it as possibly sent: check e-mail and the form page."}
    if package is None:
        return {"who": "agent", "text": "Prepare the package: `ajs apply prepare APP --cv-version V [--letter FILE] [--answers FILE] [--target-url URL]`."}
    if not verification.ok:
        return {"who": "agent", "text": "The package no longer matches what was prepared (" + "; ".join(verification.problems)
                + "). Prepare it again; the user then approves the new package."}
    usable = [a for a in state["approvals"] if a["usable"]]
    scopes = {a["scope"] for a in usable}
    url = state["package"]["approval_url"]
    if not usable:
        return {"who": "user", "text": f"Waiting for your approval in the dashboard: {url}"}
    if "automation_submits" in scopes and autonomy == "submit_with_approval":
        return {"who": "agent", "text": "Approved for sending by the assistant: `ajs apply submit APP` (one attempt, evidence stored)."}
    if "automation_submits" in scopes:
        return {"who": "user", "text": f"Approved for the assistant, but your autonomy is '{autonomy}'. Send it yourself "
                "(link, CV and answers are in the package), or raise autonomy in the dashboard settings."}
    return {"who": "user", "text": "Approved for you to send yourself: open the form, attach the CV from the package, paste the answers, "
            "send, then tell the assistant (`ajs apply mark-sent APP`)."}
