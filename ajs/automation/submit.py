"""Guarded submit: the only path that clicks a button which sends a form or moves it forward.

Order of a guarded submit (``ajs apply submit APP``):

1. ``check_submit_gate``: autonomy ``submit_with_approval``, a valid unconsumed
   ``automation_submits`` approval whose hash equals the hash recomputed from the
   package files, no earlier (un)confirmed submission, company limit.
2. Open the form, fill it from the package, stop on captcha, login wall, title
   mismatch, text addressed to an AI, unanswered or hidden questions, consents not
   in the package, contact data that reads back differently, an upload that does
   not match the package file. Nothing has been consumed yet.
3. Re-check the gate (files may have changed meanwhile), then ``begin_submission``
   consumes the approval atomically and writes the submission row (committed).
4. ``_guarded_click`` verifies in the database that this ticket's approval is
   consumed and its submission still open, then clicks. Forms with steps: the
   next-step clicks go through the same function after the approval was consumed;
   a stop on a later step is recorded as ``failed`` (nothing sent with the final button).
5. Classify the result (``classify_result``): confirmed only with a confirmation
   page or text that was not there before AND the form gone; a captcha, an e-mail
   verification request, a "success" text over a still-filled form or silence ->
   ``unconfirmed`` (never resubmitted); visible validation errors -> ``failed``.
6. Evidence in ``artifacts/applications/<app>/<submission>/``: screenshots,
   fields.json per step, result.json, page-after.txt.
"""

from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from ..config import DataPaths
from ..db import open_session
from ..services.approvals import (
    SubmitTicket,
    begin_submission,
    check_submit_gate,
    finish_submission,
    record_stop,
    ticket_is_live,
)
from ..services.errors import PolicyBlocked
from ..services.profile import load_profile
from . import forms
from .browser import open_browser
from .runner import _stamp, _write_json, load_plan, prechecks

if TYPE_CHECKING:
    from playwright.sync_api import Page

MAX_STEPS = 6
DEFAULT_WAIT_SECONDS = 25


def wait_seconds() -> float:
    try:
        return max(1.0, float(os.environ.get("AJS_SUBMIT_WAIT_SECONDS", DEFAULT_WAIT_SECONDS)))
    except ValueError:
        return DEFAULT_WAIT_SECONDS


# --------------------------------------------------------------------------- result classification (pure)


def classify_result(
    *,
    before_url: str,
    before_text: str,
    before_errors: list[str],
    after: dict[str, Any],
    email: str,
    network: list[dict[str, Any]],
    final: bool,
) -> tuple[str | None, str]:
    """``(confirmed|unconfirmed|failed, why)``; ``(None, "")`` while it is still too early to say."""
    after_url = after.get("url") or ""
    after_text = after.get("body_text") or ""
    parts = urlsplit(after_url)
    url_changed = after_url.split("#")[0] != before_url.split("#")[0]
    success_url = url_changed and bool(forms.SUCCESS_URL_RE.search(f"{parts.path}?{parts.query}"))
    seen = {m.group(0).lower() for m in forms.SUCCESS_TEXT_RE.finditer(before_text or "")}
    new_success = next((m.group(0) for m in forms.SUCCESS_TEXT_RE.finditer(after_text) if m.group(0).lower() not in seen), None)
    still_filled = bool(email) and any(
        (f.get("value") or "").strip().casefold() == email.casefold() for f in after.get("fields", [])
    )
    errors = [e for e in after.get("visible_errors", []) if forms.ERROR_TEXT_RE.search(e) and e not in before_errors]
    accepted_posts = [n for n in network if 200 <= int(n.get("status") or 0) < 400]
    rejected_posts = [n for n in network if int(n.get("status") or 0) >= 400]
    if forms.VERIFY_EMAIL_RE.search(after_text) or "email_verification" in after_url:
        return "unconfirmed", ("the employer's system asks to confirm the e-mail address; the application is complete only "
                               "after the link in that e-mail is opened (check the domain first)")
    if after.get("captcha"):
        return "unconfirmed", "a captcha appeared after the click; it may have stopped the sending"
    if (success_url or new_success) and not still_filled and not errors:
        evidence = f"confirmation page {parts.path}" if success_url else f"confirmation text '{new_success}'"
        return "confirmed", evidence
    if (success_url or new_success) and still_filled:
        if final:
            return "unconfirmed", "the page says it worked, but the form is still filled in (false success, often a hidden captcha)"
        return None, ""
    if errors and still_filled and not accepted_posts:
        return "failed", "the form shows errors and was not accepted: " + "; ".join(e[:80] for e in errors[:3])
    if final:
        detail = "no clear confirmation on the page"
        if accepted_posts:
            detail += f"; the employer's system answered {accepted_posts[-1].get('status')}"
        if rejected_posts:
            detail += f"; a request was rejected ({rejected_posts[-1].get('status')})"
        return "unconfirmed", detail
    return None, ""


# --------------------------------------------------------------------------- the click


def _guarded_click(page: "Page", ticket: SubmitTicket, button: dict[str, Any], paths: DataPaths) -> None:
    """Click a forward button. Refuses unless the DB shows this ticket's approval consumed and its submission open."""
    if not isinstance(ticket, SubmitTicket):
        raise RuntimeError("refusing to click: no submission ticket")
    with open_session(paths) as session:
        if not ticket_is_live(session, ticket):
            raise RuntimeError("refusing to click: the approval for this submission is not consumed or the submission is closed")
    target = page.locator(f'[{forms.BUTTON_ATTR}="{button["k"]}"]')
    if target.count() != 1:
        raise RuntimeError("refusing to click: the button changed")
    text = " ".join((target.inner_text() or target.get_attribute("value") or "").split())
    if text[:80] != button["text"]:
        raise RuntimeError("refusing to click: the button text changed")
    target.click()


def _wait_for_outcome(page: "Page", plan: forms.FillPlan, before: dict[str, Any], network: list[dict[str, Any]]) -> tuple[str, str, dict[str, Any]]:
    from playwright.sync_api import Error as PlaywrightError

    deadline = time.monotonic() + wait_seconds()
    after: dict[str, Any] = {}
    while True:
        page.wait_for_timeout(500)
        final = time.monotonic() >= deadline
        try:
            after = forms.inspect(page)
        except PlaywrightError:
            if final:
                return "unconfirmed", "the page did not settle after the click", after
            continue
        result, why = classify_result(
            before_url=before["url"], before_text=before["body_text"], before_errors=before.get("visible_errors", []),
            after=after, email=plan.applicant.email, network=network, final=final,
        )
        if result is not None:
            return result, why, after


# --------------------------------------------------------------------------- guarded submit


def guarded_submit(paths: DataPaths, application_id: int, *, headless: bool | None = None) -> dict[str, Any]:
    profile = load_profile(paths)
    with open_session(paths) as session:
        check_submit_gate(session, paths, application_id, profile)  # PolicyBlocked: nothing opened, nothing consumed
    plan, ctx = load_plan(paths, application_id, "submit")
    if not plan.applicant.email:
        raise PolicyBlocked("The master CV has no e-mail address, so the form cannot be checked against it. Nothing was sent.")
    report = forms.FillReport()
    ticket: SubmitTicket | None = None
    network: list[dict[str, Any]] = []
    outcome: tuple[str, str] | None = None
    clicked_final = False
    after: dict[str, Any] = {}
    stop_dir = paths.artifacts_dir / "applications" / str(application_id) / f"stopped-{_stamp()}"
    with open_browser(paths, purpose="submit", application_id=application_id, headless=headless) as browser:
        page = browser.page

        def on_response(response: Any) -> None:
            with contextlib.suppress(Exception):
                if response.request.method in ("POST", "PUT", "PATCH"):
                    network.append({"method": response.request.method, "url": response.url[:200], "status": response.status})

        page.on("response", on_response)
        try:
            browser.goto(ctx.target_url)
            cookie = forms.reject_cookies(page)
            if cookie:
                report.actions.append(f"cookie banner: chose '{cookie}'")
            for step in range(1, MAX_STEPS + 1):
                report.steps = step
                data = forms.inspect(page)
                prechecks(data, plan, report, step=step)
                if report.stop:
                    break
                data = forms.fill_step(page, plan, report)
                forms.verify_step(page, data, plan, report)
                if report.stop:
                    break
                if report.unresolved:
                    report.halt("unanswered", "; ".join(report.unresolved[:8]))
                    break
                if report.mismatches:
                    report.halt("contact_mismatch", "; ".join(report.mismatches[:5]))
                    break
                if data["captcha"]:
                    report.halt("captcha", "a captcha appeared while filling; only the user solves captchas")
                    break
                final, candidates = forms.pick_button(data["buttons"], "final")
                nxt, _ = forms.pick_button(data["buttons"], "next")
                if final is None and nxt is None:
                    report.halt("submit_button_unclear", f"which button sends the form is unclear ({', '.join(candidates) or 'none'})")
                    break
                button = final or nxt
                if ticket is None:
                    with open_session(paths) as session:  # files and approval may have changed while filling
                        gate = check_submit_gate(session, paths, application_id, profile)
                        ticket = begin_submission(session, paths, gate)
                folder = ticket.evidence_dir
                _write_json(folder / f"fields-step{step}.json", {"url": page.url, "fields": forms.snapshot(data),
                                                                 "consents": report.consents, "uploads": report.uploads})
                browser.screenshot(folder / f"before-step{step}.png")
                before = {"url": page.url, "body_text": data.get("body_text", ""), "visible_errors": data.get("visible_errors", [])}
                if final is None:
                    _guarded_click(page, ticket, button, paths)  # type: ignore[arg-type]
                    page.wait_for_timeout(1500)
                    continue
                clicked_final = True
                _guarded_click(page, ticket, button, paths)  # type: ignore[arg-type]
                result, why, after = _wait_for_outcome(page, plan, before, network)
                outcome = (result, why)
                break
            else:
                report.halt("too_many_steps", f"the form has more than {MAX_STEPS} steps")
        except PolicyBlocked:
            raise
        except Exception as exc:  # noqa: BLE001 - recorded below; a click may or may not have happened
            if ticket is None:
                report.halt("error", f"{type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}")
            else:
                outcome = ("unconfirmed" if clicked_final else "failed",
                           f"error {'after' if clicked_final else 'before'} the final click: {str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__}")

        if ticket is None:
            browser.screenshot(stop_dir / "page.png")
            _write_json(stop_dir / "report.json", report.to_dict())
            with open_session(paths) as session:
                record_stop(session, application_id, f"{report.stop}: {report.stop_detail}")
                session.commit()
            return {"application_id": application_id, "result": "stopped", "sent": False, "approval_used": False,
                    "evidence_dir": str(stop_dir), **report.to_dict()}

        if outcome is None:  # stopped on a later step, after the approval was consumed
            outcome = ("failed", f"stopped at step {report.steps} before the final click: {report.stop}: {report.stop_detail}")
        browser.screenshot(ticket.evidence_dir / "after.png")
        with contextlib.suppress(Exception):
            (ticket.evidence_dir / "page-after.txt").write_text(page.locator("body").inner_text()[:8000], encoding="utf-8")
        summary = {
            "application_id": application_id, "submission_id": ticket.submission_id, "result": outcome[0],
            "detail": outcome[1], "url_after": page.url, "network": network[-10:], "approval_used": True,
            "sent": {"confirmed": True, "failed": False}.get(outcome[0]), "evidence_dir": str(ticket.evidence_dir), **report.to_dict(),
        }
        _write_json(ticket.evidence_dir / "result.json", summary)
    with open_session(paths) as session:
        finish_submission(session, paths, ticket, result=outcome[0], detail=outcome[1])
        session.commit()
    return summary


def evidence_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
