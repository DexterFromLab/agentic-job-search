"""`ajs apply prepare|status|inspect|answers-template|fill|submit|mark-sent`.

The approval gate (docs/approval-gate.md): a package is approved only by the user
in the dashboard. No command here creates, requests or simulates an approval.
Browser commands need the optional module; without it they exit with code 1 and
point the user to the form link, while prepare, status and mark-sent still work.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ._common import EXIT_BLOCKED, EXIT_OK, EXIT_USER_ERROR, add_parser, emit, fail, get_paths, group, require_initialized, session_scope

ANSWERS_HELP = """\
Answers file (JSON list, one item per form question):
  {"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": true}
  {"question": "Why this role?", "answer": "…", "source": "agent_draft", "confirmed": true, "required": false}
  {"question": "I agree to the processing of my data for this recruitment", "kind": "consent",
   "consent": "required", "answer": true, "source": "policy", "required": true}
source: standard_answers | master_cv | user | policy | agent_draft (confirmed=true once the user agreed).
kind: text (default) | choice | checkbox | consent | file. Optional: field (exact label), options, max_length, note.
Refused with exit code 2: a required question drafted by the assistant and not confirmed, a required
question without an answer, an optional consent ticked against policies.optional_consents.
"""


def register(subparsers: Any) -> None:
    actions = group(subparsers, "apply", "application packages, the dashboard approval, filling and sending forms")

    prepare = add_parser(
        actions, "prepare", help="seal the package (CV, letter, answers, form link) and ask the user to approve it",
        description="Copy and seal what would be sent; the user approves it in the dashboard.\n\n" + ANSWERS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    prepare.add_argument("app", type=int, help="application id")
    prepare.add_argument("--cv-version", type=int, required=True, help="CV version id (its PDF is copied into the package)")
    prepare.add_argument("--letter", help="cover letter file (.pdf, .txt or .md)")
    prepare.add_argument("--answers", help="answers file (JSON, see above)")
    prepare.add_argument("--target-url", help="address of the employer's application form (default: the offer link)")
    prepare.set_defaults(func=run_prepare)

    status = add_parser(actions, "status", help="package, seal, approval and what has to happen next")
    status.add_argument("app", type=int)
    status.set_defaults(func=run_status)

    inspect = add_parser(actions, "inspect", help="(browser) list the form's fields, captcha, login wall; never clicks or submits")
    inspect.add_argument("url", nargs="?", help="form address (or use --app)")
    inspect.add_argument("--app", type=int, help="application id: uses the package's form link and saves the result in drafts/forms/")
    inspect.set_defaults(func=run_inspect)

    template = add_parser(actions, "answers-template", help="draft an answers file from the last `inspect --app` result")
    template.add_argument("--app", type=int, required=True)
    template.add_argument("--from", dest="source", help="inspect output file (default: drafts/forms/<app>.json)")
    template.add_argument("--out", help="where to write (default: drafts/answers/<app>.json)")
    template.add_argument("--force", action="store_true", help="overwrite an existing answers file")
    template.set_defaults(func=run_answers_template)

    fill = add_parser(actions, "fill", help="(browser) fill the approved package's form for the user to check and send; never sends")
    fill.add_argument("app", type=int)
    fill.add_argument("--close", action="store_true", help="close the window after filling (default: leave it open for the user)")
    fill.set_defaults(func=run_fill)

    submit = add_parser(actions, "submit", help="(browser) send an approved package once (needs submit_with_approval and an approval for the assistant)")
    submit.add_argument("app", type=int)
    submit.set_defaults(func=run_submit)

    sent = add_parser(actions, "mark-sent", help="record that the user sent it (their approval or their own words); never clicks")
    sent.add_argument("app", type=int)
    sent.add_argument("--user-reported", help="what the user said, e.g. \"sent it on the employer's site on 2027-01-12\"")
    sent.add_argument("--message-id", help="confirmation e-mail for an automated sending that was not confirmed")
    sent.set_defaults(func=run_mark_sent)


# --------------------------------------------------------------------------- helpers


def _ensure_browser(url: str | None) -> None:
    from ..automation import INSTALL_HINT, playwright_available

    if not playwright_available():
        fail(INSTALL_HINT.format(url=url or "(the form link from `ajs apply status`)"), EXIT_USER_ERROR)


def _browser_errors(fn: Any, url: str | None) -> Any:
    from ..automation import INSTALL_HINT, BrowserUnavailable
    from ..automation.browser import BrowserBusy, NavigationRefused

    try:
        return fn()
    except BrowserUnavailable:
        fail(INSTALL_HINT.format(url=url or "(the form link)"), EXIT_USER_ERROR)
    except BrowserBusy as exc:
        fail(str(exc), EXIT_USER_ERROR)
    except NavigationRefused as exc:
        fail(str(exc), EXIT_BLOCKED)


def _target_url(app_id: int) -> str | None:
    from ..models import Application, Offer
    from ..services.packages import current_package

    with session_scope(commit=False) as session:
        app = session.get(Application, app_id)
        if app is None:
            fail(f"Application {app_id} does not exist")
        package = current_package(session, app_id)
        if package is not None and package.target_url:
            return package.target_url
        offer = session.get(Offer, app.offer_id)
        return offer.url if offer else None


def _lines(items: list[str], prefix: str = "  - ") -> str:
    return "\n".join(prefix + i for i in items)


# --------------------------------------------------------------------------- prepare / status


_DASHBOARD_DOWN = (
    "The dashboard is not running, so the approval link does not open yet: "
    "start it with `uv run ajs dashboard start` before you give the user the link."
)


def _dashboard(paths: Any) -> dict[str, Any]:
    from ..brief import _dashboard_state

    return _dashboard_state(paths)


def run_prepare(args: argparse.Namespace) -> int:
    from ..services.packages import prepare_package
    from ..services.profile import load_profile

    paths = get_paths()
    require_initialized(paths)
    profile = load_profile(paths)
    with session_scope() as session:
        result = prepare_package(
            session, paths, args.app, cv_version_id=args.cv_version, letter_path=args.letter,
            answers_path=args.answers, target_url=args.target_url, profile=profile,
        ).to_dict()
    result["dashboard"] = _dashboard(paths)

    def text() -> str:
        head = (f"Package #{result['number']} for application {args.app} is unchanged ({result['short_hash']})."
                if result["unchanged"] else
                f"Package #{result['number']} for application {args.app} sealed ({result['short_hash']}).")
        out = [head, f"Form: {result['target_url']}",
               f"The user approves it in the dashboard (only they can): {result['approval_url']}"]
        if not result["dashboard"]["running"]:
            out.append(_DASHBOARD_DOWN)
        if result["warnings"]:
            out += ["Show the user these points before they approve:", _lines(result["warnings"])]
        return "\n".join(out)

    emit(args, result, text)
    return EXIT_OK


def run_status(args: argparse.Namespace) -> int:
    from ..services.approvals import application_state

    paths = get_paths()
    require_initialized(paths)
    with session_scope(commit=False) as session:
        state = application_state(session, paths, args.app)
    state["dashboard"] = _dashboard(paths)

    def text() -> str:
        offer = state["offer"] or {}
        out = [f"Application {state['application_id']}: {offer.get('title', '?')}"
               + (f" at {state['company']}" if state["company"] else "") + f" (status {state['status']})",
               f"Autonomy: {state['autonomy']}"]
        pkg = state["package"]
        if pkg:
            out.append(f"Package #{pkg['number']} ({pkg['short_hash']}): {'seal valid' if pkg['valid'] else 'CHANGED: ' + '; '.join(pkg['problems'])}")
            out.append(f"Form: {pkg['target_url']}")
            for a in state["approvals"]:
                out.append(f"Approval {a['id']} ({a['scope']}): {'usable' if a['usable'] else a['problem']}")
            if pkg["warnings"]:
                out += ["Warnings:", _lines(pkg["warnings"])]
            if not state["dashboard"]["running"] and not any(a["usable"] for a in state["approvals"]):
                out.append(_DASHBOARD_DOWN)
        else:
            out.append("No package yet.")
        for s in state["submissions"]:
            out.append(f"Submission {s['id']} ({s['method']}): {s['result'] or 'interrupted'}")
        out.append(f"Next ({state['next_step']['who']}): {state['next_step']['text']}")
        return "\n".join(out)

    emit(args, state, text)
    return EXIT_OK


# --------------------------------------------------------------------------- browser commands


def run_inspect(args: argparse.Namespace) -> int:
    paths = get_paths()
    if args.app is None and not args.url:
        fail("Give the form address or --app APP")
    if args.app is not None:
        require_initialized(paths)
    url = args.url or _target_url(args.app)
    if not url:
        fail(f"Application {args.app} has neither a package link nor an offer link; pass the form address.")
    _ensure_browser(url)
    from ..automation.runner import run_inspect as inspect_form

    view = _browser_errors(lambda: inspect_form(paths, url, application_id=args.app), url)
    print(json.dumps(view, ensure_ascii=False, indent=2))
    return EXIT_OK


def run_answers_template(args: argparse.Namespace) -> int:
    from ..automation.runner import answers_template, forms_dir
    from ..services.profile import load_profile

    paths = get_paths()
    require_initialized(paths)
    source = Path(args.source).expanduser() if args.source else forms_dir(paths) / f"{args.app}.json"
    if not source.is_file():
        fail(f"No form description at {source}. Run `ajs apply inspect --app {args.app}` first "
             "(or write the questions yourself from what the user shows you).")
    try:
        inspected = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"{source} is not valid JSON: {exc}")
    items = answers_template(inspected, load_profile(paths))
    out = Path(args.out).expanduser() if args.out else paths.drafts_dir / "answers" / f"{args.app}.json"
    if out.exists() and not args.force:
        fail(f"{out} already exists; use --force to overwrite or --out for another file")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    todo = [i["question"] for i in items if i.get("source") == "agent_draft"]
    data = {"path": str(out), "items": len(items), "to_answer": todo}
    emit(args, data, lambda: "\n".join(
        [f"Draft answers written to {out} ({len(items)} item(s))."]
        + ([f"{len(todo)} need an answer from confirmed facts or the user (then set source/confirmed):", _lines(todo)] if todo else [])
    ))
    return EXIT_OK


def run_fill(args: argparse.Namespace) -> int:
    paths = get_paths()
    require_initialized(paths)
    url = _target_url(args.app)
    _ensure_browser(url)
    from ..automation.runner import load_plan

    load_plan(paths, args.app, "fill")  # policy checks before any window opens (exit 2 when blocked)
    if args.close or os.environ.get("AJS_BROWSER_HEADLESS", "").strip() in ("1", "true", "yes"):
        from ..automation.runner import run_fill as fill_form

        result = _browser_errors(lambda: fill_form(paths, args.app, keep_open=False), url)
    else:
        result = _fill_detached(paths, args.app, url)
    _emit_fill(args, result)
    return EXIT_BLOCKED if result.get("stop") else EXIT_OK


def _fill_detached(paths: Any, app_id: int, url: str | None) -> dict[str, Any]:
    from ..automation.browser import busy

    other = busy(paths)
    if other is not None:
        fail(f"A browser window from `ajs apply {other.get('purpose')}` (application {other.get('application_id')}) "
             "is still open for the user. Ask them to finish and close it first.")
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    paths.logs_dir.mkdir(parents=True, exist_ok=True)
    result_file = paths.run_dir / f"fill-{app_id}-{int(time.time())}.json"
    log = paths.logs_dir / "browser.log"
    with open(log, "ab") as handle:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            [sys.executable, "-m", "ajs.automation.worker", "fill", str(app_id), "--result", str(result_file)],
            stdout=handle, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env={**os.environ, "AJS_HOME": str(paths.home)}, start_new_session=True, close_fds=True,
        )
    deadline = time.time() + 300
    while time.time() < deadline:
        if result_file.is_file():
            data = json.loads(result_file.read_text(encoding="utf-8"))
            result_file.unlink(missing_ok=True)
            if "error" in data:
                fail(data["error"], int(data.get("exit_code") or EXIT_USER_ERROR), data.get("details"))
            data["window_open"] = process.poll() is None
            return data
        if process.poll() is not None:
            fail(f"The browser helper stopped before filling the form. See {log}")
        time.sleep(0.5)
    fail(f"Filling the form took too long; the window may still be open. See {log}")
    return {}


def _emit_fill(args: argparse.Namespace, result: dict[str, Any]) -> None:
    def text() -> str:
        out = []
        if result.get("stop"):
            out.append(f"STOPPED ({result['stop']}): {result['stop_detail']}")
        out.append(f"Nothing was sent. Form: {result.get('url')}")
        if result.get("actions"):
            out += ["Filled:", _lines(result["actions"])]
        for key, title in (("unresolved", "Left for the user (required, no answer in the package)"),
                           ("contact_mismatches", "Contact data to check"), ("warnings", "Notes")):
            if result.get(key):
                out += [f"{title}:", _lines(result[key])]
        if result.get("consents"):
            out += ["Consents:", _lines([f"[{'x' if c.get('ticked') else ' '}] {c['label'][:100]} ({c['why']})" for c in result["consents"]])]
        if result.get("window_open"):
            out.append("The window stays open: the user checks every field and clicks send themselves, "
                       "then tell me and I record it with `ajs apply mark-sent APP`.")
        out.append(f"Evidence: {result.get('evidence_dir')}")
        return "\n".join(out)

    emit(args, result, text)


def run_submit(args: argparse.Namespace) -> int:
    from ..services.approvals import check_submit_gate
    from ..services.profile import load_profile

    paths = get_paths()
    require_initialized(paths)
    url = _target_url(args.app)
    _ensure_browser(url)
    with session_scope(commit=False) as session:
        check_submit_gate(session, paths, args.app, load_profile(paths))  # exit 2 before any window opens
    from ..automation.submit import guarded_submit

    result = _browser_errors(lambda: guarded_submit(paths, args.app), url)

    def text() -> str:
        res = result["result"]
        if res == "stopped":
            head = f"NOT SENT, stopped before the final click ({result['stop']}): {result['stop_detail']}. The approval was not used."
        elif res == "confirmed":
            head = f"Sent and confirmed: {result['detail']}"
        elif res == "unconfirmed":
            head = (f"Sent, but NOT CONFIRMED: {result['detail']}. Do not send again. "
                    "Check e-mail for a confirmation and ask the user to look at the page.")
        else:
            head = f"Not sent (failed): {result['detail']}. A new approval is needed for another attempt."
        out = [head]
        if result.get("unresolved"):
            out += ["Needs the user:", _lines(result["unresolved"])]
        out.append(f"Evidence: {result.get('evidence_dir')}")
        return "\n".join(out)

    emit(args, result, text)
    return {"stopped": EXIT_BLOCKED, "failed": EXIT_USER_ERROR}.get(result["result"], EXIT_OK)


def run_mark_sent(args: argparse.Namespace) -> int:
    from ..services.approvals import mark_sent

    paths = get_paths()
    require_initialized(paths)
    with session_scope() as session:
        result = mark_sent(session, paths, args.app, user_reported=args.user_reported, message_id=args.message_id)
    messages = {
        "sent_by_user": f"Recorded: application {args.app} was sent by the user (status {result['status']}).",
        "confirmed_earlier_submission": f"Recorded: the earlier automated sending of application {args.app} is confirmed.",
        "nothing": f"Nothing changed: application {args.app} is already {result.get('status')}.",
    }
    emit(args, result, messages.get(result["recorded"], str(result)))
    return EXIT_OK
