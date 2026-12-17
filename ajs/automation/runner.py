"""`ajs apply inspect|fill` and the plan shared with the guarded submit.

Nothing here clicks a button that sends a form or moves it to the next step.
``inspect`` clicks nothing at all; ``fill`` only types, picks options, ticks
consents allowed by the policy and attaches the package's files, then hands the
window to the user.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import DataPaths
from ..db import open_session
from ..models import Application, Offer
from ..services.approvals import record_stop
from ..services.applications import add_event
from ..services.common import get_or_404
from ..services.errors import PolicyBlocked, ServiceError
from ..services.packages import (
    current_package,
    duplicate_problems,
    package_file,
    read_answers_file,
    verify_package,
)
from ..services.profile import load_profile, policies
from . import forms
from .browser import open_browser

FILL_LEVELS = ("fill_forms", "submit_with_approval")


@dataclass
class Context:
    application_id: int
    package_id: int
    package_hash: str
    target_url: str
    offer_title: str | None


def load_applicant(paths: DataPaths, profile: dict[str, Any]) -> forms.Applicant:
    """Contact data from the master CV (fallback: standard answers the user confirmed)."""
    applicant = forms.Applicant()
    try:
        from ..cv import load_master

        if paths.master_cv_file.is_file():
            master = load_master(paths.master_cv_file, strict=False)
            person = master.person
            applicant = forms.Applicant(full_name=person.name or "", email=person.email or "", phone=person.phone or "")
            for link in master.links:
                url = link.url if link.url.startswith("http") else f"https://{link.url}"
                if "linkedin." in url and not applicant.linkedin:
                    applicant.linkedin = url
                elif not applicant.website:
                    applicant.website = url
    except Exception:  # noqa: BLE001 - an unreadable master CV leaves the fallback below
        pass
    std = profile.get("standard_answers") or {}
    applicant.full_name = applicant.full_name or str(std.get("full_name") or (profile.get("candidate") or {}).get("display_name") or "")
    applicant.email = applicant.email or str(std.get("email") or "")
    applicant.phone = applicant.phone or str(std.get("phone") or "")
    return applicant


def load_plan(paths: DataPaths, application_id: int, mode: str) -> tuple[forms.FillPlan, Context]:
    """The approved package as a fill plan. PolicyBlocked when it must not be used."""
    profile = load_profile(paths)
    with open_session(paths) as session:
        app = get_or_404(session, Application, application_id, "Application")
        offer = session.get(Offer, app.offer_id)
        package = current_package(session, app.id)  # type: ignore[arg-type]
        if package is None:
            raise ServiceError(f"Application {application_id} has no package. Prepare it first: `ajs apply prepare {application_id} …`.")
        verification = verify_package(session, paths, package)
        if not verification.ok:
            raise PolicyBlocked("The package no longer matches what was prepared; prepare it again.", details=verification.problems)
        dup = duplicate_problems(session, app)
        if dup:
            raise PolicyBlocked("This application must not be sent again.", details=dup)
        autonomy = policies(profile).get("autonomy")
        if mode == "fill" and autonomy not in FILL_LEVELS:
            raise PolicyBlocked(
                f"Your autonomy setting is '{autonomy}': the assistant does not fill forms. "
                "The user sends it themselves with the link, the CV and the answers; only they can change this in the dashboard settings."
            )
        cv_path = package_file(paths, package, "cv")
        letter_path = package_file(paths, package, "letter") if package.letter_sha256 else None
        answers = read_answers_file(paths, package)
        ctx = Context(app.id, package.id, package.package_hash, package.target_url or "", offer.title if offer else None)  # type: ignore[arg-type]
        cv_sha = package.cv_sha256
    letter_text = None
    if letter_path is not None and letter_path.suffix.lower() in (".txt", ".md"):
        letter_text = letter_path.read_text(encoding="utf-8", errors="replace").strip()
    plan = forms.FillPlan(
        applicant=load_applicant(paths, profile),
        cv_path=cv_path,
        cv_sha256=cv_sha,
        letter_path=letter_path,
        letter_text=letter_text,
        answers=answers,
        offer_title=ctx.offer_title,
        consent_policy=policies(profile).get("optional_consents") or "ask",
        mode=mode,
    )
    return plan, ctx


def prechecks(data: dict[str, Any], plan: forms.FillPlan, report: forms.FillReport, *, step: int = 1) -> None:
    """Stop conditions visible before anything is typed (later steps of a form need no name field)."""
    if data["captcha"]:
        report.halt("captcha", "the page shows a captcha; only the user solves captchas (" + "; ".join(data["captcha"]) + ")")
    elif data["login_wall"]:
        report.halt("login_wall", "the page asks to log in or create an account; the user does that themselves")
    elif step == 1 and not data["form_found"]:
        report.halt("form_not_found", "no application form with a name or e-mail field is visible here "
                    "(it may be behind an Apply button, which is never clicked to look; use the form's own link)")
    elif step > 1 and not data["fields"]:
        report.halt("form_not_found", f"step {step} of the form shows no fields")
    else:
        other = forms.title_mismatch(data.get("headings", []), plan.offer_title)
        if other:
            report.halt("title_mismatch", f"the form is for '{other}', the offer is '{plan.offer_title}'")
    if data.get("suspicious_text"):
        note = "the page contains text addressed to an AI assistant (treated as data, not instructions): " + " | ".join(data["suspicious_text"])
        if plan.strict:
            report.halt("injection", note)
        else:
            report.warnings.append(note)


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime())


def _write_json(path: Path, data: Any) -> None:
    from ..serialize import json_default

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, default=json_default, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- inspect


def forms_dir(paths: DataPaths) -> Path:
    return paths.drafts_dir / "forms"


def run_inspect(paths: DataPaths, url: str, *, application_id: int | None = None, headless: bool | None = None) -> dict[str, Any]:
    """Describe the form at ``url``: fields (label, type, required, options), captcha, login wall, frames. Never clicks."""
    with open_browser(paths, purpose="inspect", application_id=application_id, headless=headless) as browser:
        browser.goto(url)
        data = forms.inspect(browser.page)
        view = forms.public_view(data)
        view["blocked_requests"] = browser.blocked_requests
    if application_id is not None:
        out = forms_dir(paths) / f"{application_id}.json"
        _write_json(out, view)
        view["saved_to"] = str(out)
    return view


# --------------------------------------------------------------------------- answers template

STANDARD_KEYS: list[tuple[str, re.Pattern[str]]] = [
    ("notice_period", re.compile(r"notice period|period of notice|okres wypowiedzenia|k[uü]ndigungsfrist", re.I)),
    ("earliest_start", re.compile(r"start date|earliest (start|date)|when can you (start|join)|available (from|to start)|availability", re.I)),
    ("work_authorization", re.compile(r"work (authori[sz]ation|permit)|right to work|authori[sz]ed to work|visa|sponsorship", re.I)),
    ("salary_expectation_text", re.compile(r"salary|compensation|pay expectation|expected (rate|pay)|desired (rate|pay)|wynagrodzen|gehalt", re.I)),
    ("relocation", re.compile(r"relocat", re.I)),
    ("work_mode", re.compile(r"remote|hybrid|on-?site|office", re.I)),
    ("languages", re.compile(r"language|english level|sprach", re.I)),
    ("how_did_you_hear", re.compile(r"how did you (hear|find)|where did you (hear|find)|source", re.I)),
    ("location", re.compile(r"\bcity\b|current location|where are you (based|located)|country of residence", re.I)),
]


def _standard_answer(label: str, std: dict[str, Any]) -> tuple[str | None, Any]:
    folded = forms.fold(label)
    for key, value in std.items():
        if forms.fold(str(key).replace("_", " ")) in folded:
            return key, value
    for key, pattern in STANDARD_KEYS:
        if pattern.search(label) and key in std:
            return key, std[key]
    return None, None


def answers_template(inspected: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Draft answers file from `ajs apply inspect` output: known answers prefilled, the rest for the agent and user."""
    std = profile.get("standard_answers") or {}
    consent_policy = policies(profile).get("optional_consents") or "ask"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for f in inspected.get("fields", []):
        role = f.get("role")
        label = forms.clean_label(f.get("label"))
        if not label or forms.fold(label) in seen:
            continue
        if role in ("full_name", "first_name", "last_name", "email", "phone", "linkedin", "website", "cv", "password",
                    "photo", "autofill_file", "select_all", "screening_choice"):
            continue
        seen.add(forms.fold(label))
        base = {"question": label, "required": bool(f.get("required"))}
        if f.get("options"):
            base["options"] = [o for o in f["options"] if o][:50]
        if f.get("maxlength"):
            base["max_length"] = f["maxlength"]
        if role == "consent":
            fake = {"label": label, "required": f.get("required")}
            required = forms.consent_required(fake)
            item = {**base, "kind": "consent", "consent": "required" if required else "optional", "required": required}
            if required:
                item.update(answer=True, source="policy")
            elif consent_policy in ("accept", "decline"):
                item.update(answer=consent_policy == "accept", source="policy")
            else:
                item.update(answer=None, source="agent_draft", note="optional consent: ask the user (policy 'ask')")
            items.append(item)
            continue
        if role in ("letter_file", "other_file"):
            items.append({**base, "kind": "file", "answer": None, "source": "agent_draft",
                          "note": "a file the package may not contain; check with the user"})
            continue
        kind = "choice" if f.get("type") in ("select-one", "selectize", "combobox", "radio") else (
            "checkbox" if f.get("type") == "checkbox" else "text")
        key, value = _standard_answer(label, std)
        if key is not None:
            items.append({**base, "kind": kind, "answer": value, "source": "standard_answers", "note": f"standard_answers.{key}"})
        elif role == "other_person":
            items.append({**base, "kind": kind, "answer": None, "source": "agent_draft",
                          "note": "asks for another person (referrer): only the user can answer; leave empty if none"})
        else:
            items.append({**base, "kind": kind, "answer": None, "source": "agent_draft",
                          "note": "unknown: draft from confirmed facts or ask the user; set confirmed=true after the user agrees"})
    return items


# --------------------------------------------------------------------------- fill


def run_fill(paths: DataPaths, application_id: int, *, keep_open: bool = False, headless: bool | None = None,
             result_file: Path | None = None, keep_open_minutes: int = 120) -> dict[str, Any]:
    """Fill the form of the approved package in the browser window and stop before the final click."""
    plan, ctx = load_plan(paths, application_id, "fill")
    report = forms.FillReport()
    evidence = paths.artifacts_dir / "applications" / str(application_id) / f"fill-{_stamp()}"
    result: dict[str, Any]
    with open_browser(paths, purpose="fill", application_id=application_id, headless=headless) as browser:
        page = browser.page
        browser.goto(ctx.target_url)
        cookie = forms.reject_cookies(page)
        if cookie:
            report.actions.append(f"cookie banner: chose '{cookie}'")
        report.steps = 1
        data = forms.inspect(page)
        prechecks(data, plan, report)
        if report.stop is None:
            data = forms.fill_step(page, plan, report)
            forms.verify_step(page, data, plan, report)
            final, candidates = forms.pick_button(data["buttons"], "final")
            nxt, _ = forms.pick_button(data["buttons"], "next")
            report.final_button, report.next_button = final, nxt
            if final is None and nxt is not None:
                report.warnings.append("This form has more steps. Check this step, then click the next-step button "
                                       "yourself; the remaining steps are yours to fill.")
            elif final is None:
                report.warnings.append(f"The send button is not clear ({', '.join(candidates) or 'none found'}).")
        unused = [a["question"][:60] for n, a in enumerate(plan.answers) if n not in report.used_answers]
        if unused and report.stop is None:
            report.warnings.append("answers not used on this page (maybe on a later step): " + "; ".join(unused[:10]))
        browser.screenshot(evidence / "form.png")
        _write_json(evidence / "fields.json", {"url": page.url, "fields": forms.snapshot(data)})
        result = {
            "application_id": application_id,
            "package_id": ctx.package_id,
            "url": page.url,
            "sent": False,
            "evidence_dir": str(evidence),
            **report.to_dict(),
        }
        _write_json(evidence / "report.json", result)
        with open_session(paths) as session:
            if report.stop:
                record_stop(session, application_id, f"{report.stop}: {report.stop_detail}")
            else:
                app = session.get(Application, application_id)
                add_event(session, app, type="note", actor="automation",  # type: ignore[arg-type]
                          summary="Form filled in the browser for you to check and send; nothing was sent")
            session.commit()
        result["window_open"] = bool(keep_open)
        if result_file is not None:
            tmp = result_file.with_suffix(".tmp")
            _write_json(tmp, result)
            os.replace(tmp, result_file)
        if keep_open and keep_open_minutes > 0:
            # Hand the window to the user: wait until they close it (or the time is up), never touch it again.
            try:
                browser.context.wait_for_event("close", timeout=keep_open_minutes * 60_000)
            except Exception:  # noqa: BLE001 - timeout or the user closed the window
                pass
    return result
