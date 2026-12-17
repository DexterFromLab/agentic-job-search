"""`ajs cv ...`: master CV, per-offer CV versions, rendering, ATS check, claim audit, letters.

Typical flow::

    ajs cv import old-cv.pdf              # copy into profile/sources, print the text
    ajs cv validate                       # after Claude filled profile/master-cv.yaml
    ajs cv show --unconfirmed             # facts the user still has to confirm
    ajs cv variant --offer 12 --spec drafts/cv-12.yaml
    ajs cv render 3                       # artifacts/cv/3/: cv.pdf, cv.html, cv.txt, ...
    ajs cv attach-pdf 3 ~/Downloads/cv.pdf  # no LaTeX / browser module: the user printed cv.html to PDF
    ajs cv ats-check 3
    ajs cv audit 3 | --file sent.pdf | --letter APP | --sent
    ajs cv letter --app 7 --text drafts/letter-7.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, require_initialized, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "cv", "master CV, CV versions per offer, rendering, ATS check, claim audit, cover letters")

    imp = add_parser(actions, "import", help="copy an old CV (pdf, docx, odt, txt, md, html) into profile/sources and print its text")
    imp.add_argument("file")
    imp.set_defaults(func=run_import)

    val = add_parser(actions, "validate", help="check profile/master-cv.yaml")
    val.set_defaults(func=run_validate)

    show = add_parser(actions, "show", help="list the facts of the master CV")
    show.add_argument("--unconfirmed", action="store_true", help="only facts the user has not confirmed yet")
    show.set_defaults(func=run_show)

    con = add_parser(
        actions,
        "confirm",
        help="mark master CV facts as confirmed by the user (only the confirmed flag and evidence change)",
        description="Run only after the user said these facts are true and they can talk about them in an interview.",
    )
    con.add_argument("ids", nargs="*", metavar="ID", help="fact ids from `ajs cv show --unconfirmed`")
    con.add_argument("--all", action="store_true", dest="all_facts",
                     help="every unconfirmed fact: only when the user said their whole CV is true (needs --evidence)")
    con.add_argument("--except", nargs="+", default=[], dest="exclude", metavar="ID",
                     help="with --all: facts the user excluded (a role or project excludes its bullets too)")
    con.add_argument("--children", action="store_true", help="also confirm the bullets of the given roles and projects")
    con.add_argument("--evidence", help='how it was confirmed, e.g. "confirmed by the user in chat on 2026-01-15"')
    con.set_defaults(func=run_confirm)

    var = add_parser(actions, "variant", help="validate a variant spec against the master CV and store it as a CV version")
    var.add_argument("--offer", type=int, help="offer the CV is for (without it: a base version)")
    var.add_argument("--spec", required=True, help="variant spec, YAML or JSON (- = standard input)")
    var.add_argument("--label", help="short name, e.g. acme-backend-en")
    var.set_defaults(func=run_variant)

    lst = add_parser(actions, "list", help="CV versions")
    lst.add_argument("--offer", type=int)
    lst.set_defaults(func=run_list)

    ren = add_parser(actions, "render", help="render a CV version into artifacts/cv/<id>/ (ATS check and audit included)")
    ren.add_argument("version", type=int)
    ren.add_argument("--engine", choices=("auto", "latex", "browser", "html"), default="auto",
                     help="auto: PDF with LaTeX when pdflatex is installed, else with the browser module (headless "
                          "Chromium) when installed, else HTML only; latex, browser: PDF with that engine, required; "
                          "html: HTML only")
    ren.set_defaults(func=run_render)

    att = add_parser(
        actions,
        "attach-pdf",
        help="register a PDF the user saved from the HTML CV (browser: Print → Save as PDF); ATS check and audit included",
        description="For users without LaTeX or the browser module: the user opens artifacts/cv/<id>/cv.html in their "
                    "browser, prints it with 'Save as PDF' and gives the file. It is copied to artifacts/cv/<id>/cv.pdf "
                    "when it is a PDF whose text matches the CV (page headers and footers are tolerated). "
                    "Exit 1: not a PDF or the wrong file; exit 2: the version was sent, is locked or is in a sealed "
                    "package (create a new version).",
    )
    att.add_argument("version", type=int)
    att.add_argument("file", help="the PDF file the user saved")
    att.set_defaults(func=run_attach_pdf)

    ats = add_parser(actions, "ats-check", help="check that the PDF reads well in applicant tracking systems")
    ats.add_argument("version", type=int)
    ats.set_defaults(func=run_ats)

    aud = add_parser(actions, "audit", help="claim audit against the master CV")
    aud.add_argument("version", type=int, nargs="?", help="CV version to audit")
    aud.add_argument("--file", help="any document: pdf, docx, odt, txt, md, html (nothing is stored)")
    aud.add_argument("--letter", type=int, metavar="APP", help="the newest cover letter of an application")
    aud.add_argument("--number", type=int, help="with --letter: letter number (default: newest)")
    aud.add_argument("--sent", action="store_true",
                     help="re-check every sent CV version and letter against the current master CV (nothing is stored)")
    aud.add_argument("--accept", action="store_true",
                     help="with VERSION or --letter: record that the user read the claim errors and accepts them "
                          "(only after the user's yes; unconfirmed facts cannot be accepted, confirm them instead)")
    aud.add_argument("--reason", help="with --accept: why the user accepts the flags, in their words")
    aud.set_defaults(func=run_audit)

    let = add_parser(actions, "letter", help="render a cover letter for an application from a Markdown body, then audit it")
    let.add_argument("--app", type=int, required=True)
    let.add_argument("--text", required=True, help="Markdown body: paragraphs separated by blank lines (- = standard input)")
    let.add_argument("--language", help="en, pl or de (default: the offer's language)")
    let.add_argument("--subject", help="subject line (default: 'Application: <offer title>' in the letter's language)")
    let.add_argument("--footer-note", help="id of a footer note from the master CV, e.g. a consent clause")
    let.set_defaults(func=run_letter)


# ------------------------------------------------------------------------ helpers


def _paths() -> Any:
    paths = get_paths()
    require_initialized(paths)
    return paths


def _read_text(source: str, what: str) -> str:
    if source == "-":
        return sys.stdin.read()
    path = Path(source).expanduser()
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Cannot read {what} {path}: {exc.strerror or exc}")


def _findings_text(findings: list[dict[str, Any]], *, limit: int = 40) -> list[str]:
    lines = []
    for f in findings[:limit]:
        where = f" [{f['path']}]" if f.get("path") else ""
        lines.append(f"  - {f['severity']}: {f['code']}{where}: {f['message']}")
        if f.get("sentence"):
            lines.append(f"      \"{f['sentence'][:160]}\"")
    if len(findings) > limit:
        lines.append(f"  ... {len(findings) - limit} more (use --json)")
    return lines


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{v} {k}" for k, v in counts.items() if v) or "no findings"


def to_dict(obj: Any) -> Any:
    from ..serialize import to_dict as _to_dict

    return _to_dict(obj)


def _issue_dicts(issues: list[Any]) -> list[dict[str, Any]]:
    return [i.to_dict() if hasattr(i, "to_dict") else i for i in issues]


# ------------------------------------------------------------------------ handlers


def run_import(args: argparse.Namespace) -> int:
    from ..services.documents import import_source

    paths = _paths()
    data = import_source(paths, args.file)

    def text() -> str:
        head = [
            f"Stored as {data['stored_path']} (sha256 {data['sha256'][:12]}...)",
            f"Extracted {data['word_count']} words with {data['extractor']}"
            + (f" from {data['pages']} page(s)" if data.get("pages") else ""),
        ]
        head += [f"warning: {w}" for w in data.get("warnings") or []]
        return "\n".join(head) + "\n\n" + data["text"]

    emit(args, data, text)
    return 0


def run_validate(args: argparse.Namespace) -> int:
    from ..services.documents import validate_master_file

    data = validate_master_file(_paths())

    def text() -> str:
        lines = [f"{data['path']}: {'valid' if data['ok'] else 'NOT valid'} ({data['facts']} facts; {_counts(data['counts'])})"]
        lines += _findings_text(data["issues"], limit=100)
        if data["unconfirmed"]:
            lines.append(f"{len(data['unconfirmed'])} fact(s) not confirmed yet: `ajs cv show --unconfirmed`")
        return "\n".join(lines)

    emit(args, data, text)
    return 0 if data["ok"] else 1


def run_show(args: argparse.Namespace) -> int:
    from ..services.documents import master_facts

    data = master_facts(_paths(), unconfirmed_only=args.unconfirmed)

    def text() -> str:
        if not data["facts"]:
            return "No unconfirmed facts." if args.unconfirmed else "The master CV has no facts yet."
        rows = [(f["id"], f["kind"], "yes" if f["confirmed"] else "NO", f["label"][:70]) for f in data["facts"]]
        out = table(rows, ["id", "kind", "confirmed", "fact"])
        if data["do_not_mention"]:
            out += "\nNever mention: " + ", ".join(data["do_not_mention"])
        if data["errors"]:
            out += f"\nThe master CV has {data['errors']} error(s): run `ajs cv validate`."
        return out

    emit(args, data, text)
    return 0


def run_confirm(args: argparse.Namespace) -> int:
    from ..cv.confirm import confirm_facts
    from ..cv.schema import MasterCVError

    paths = _paths()
    try:
        result = confirm_facts(
            paths.master_cv_file, args.ids, evidence=args.evidence, children=args.children, backups_dir=paths.backups_dir,
            all_unconfirmed=args.all_facts, exclude=args.exclude,
        )
    except MasterCVError as exc:
        fail(str(exc))
    data = result.as_dict()

    def text() -> str:
        lines = []
        if result.confirmed:
            lines.append("Confirmed: " + ", ".join(result.confirmed))
        if result.already:
            lines.append("Already confirmed: " + ", ".join(result.already))
        remaining = master_facts(paths, unconfirmed_only=True)["facts"]
        lines.append(f"Still unconfirmed: {len(remaining)} (see `ajs cv show --unconfirmed`)." if remaining else "Every fact is confirmed.")
        return "\n".join(lines)

    from ..services.documents import master_facts

    emit(args, data, text)
    return 0


def run_variant(args: argparse.Namespace) -> int:
    from ..services.documents import create_variant

    spec_text = _read_text(args.spec, "variant spec")
    paths = _paths()
    with session_scope() as session:
        result = create_variant(session, paths, spec_text, offer_id=args.offer, label=args.label)
        version = to_dict(result["version"])
        decision_id = result["decision"].id if result["decision"] else None
        data = {
            "ok": True,
            "version": version,
            "issues": _issue_dicts(result["issues"]),
            "decision_id": decision_id,
            "next": f"ajs cv render {version['id']}",
        }

    def text() -> str:
        lines = [f"CV version {version['id']} created: {version['label']} ({version['language']})"]
        shown = [i for i in data["issues"] if i["severity"] != "info"]
        lines += _findings_text(shown)
        if decision_id:
            lines.append(f"Decision {decision_id} asks the user to confirm the unconfirmed facts before sending.")
        lines.append(f"Next: {data['next']}")
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..services.documents import list_versions

    with session_scope(commit=False) as session:
        versions = list_versions(session, offer_id=args.offer)
        rows = [
            (v.id, v.label, v.language, v.offer_id, v.page_count, {True: "ok", False: "FAIL"}.get(v.ats_ok, "-"),
             v.audit_status, "yes" if v.locked_at else "")
            for v in versions
        ]
        data = {"versions": [to_dict(v) for v in versions]}
        out = table(rows, ["id", "label", "lang", "offer", "pages", "ats", "audit", "locked"]) or "No CV versions yet."
    emit(args, data, out)
    return 0


def run_render(args: argparse.Namespace) -> int:
    from ..services.documents import no_pdf_message, render_version

    paths = _paths()
    with session_scope() as session:
        result = render_version(session, paths, args.version, engine=args.engine)
        version = to_dict(result["version"])
        no_pdf = None if "pdf" in result["render"]["files"] else no_pdf_message(result["version"])
        data = {"ok": True, **result, "version": version, "no_pdf": no_pdf}

    def text() -> str:
        render = data["render"]
        lines = [f"CV version {version['id']} rendered with {render['engine']} into {render['out_dir']}"]
        for kind, path in render["files"].items():
            lines.append(f"  {kind:<5} {path}")
        if render.get("page_count"):
            lines.append(f"  pages: {render['page_count']}")
        lines += [f"  warning: {w}" for w in render.get("warnings") or []]
        if data["ats"] is not None:
            lines.append(f"ATS check: {data['ats']['status']}")
            lines += [f"  - {c['status']}: {c['name']}: {c['detail']}" for c in data["ats"]["checks"] if c["status"] != "pass"]
        audit = data["audit"]
        lines.append(f"Claim audit: {audit['status']} ({_counts(audit['counts'])})")
        lines += _findings_text(audit["findings"])
        if data["master_changed"]:
            lines.append("Note: the master CV changed since this version was created; it was checked again.")
        if no_pdf:
            lines.append(no_pdf)
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def run_attach_pdf(args: argparse.Namespace) -> int:
    from ..services.documents import attach_pdf

    paths = _paths()
    with session_scope() as session:
        result = attach_pdf(session, paths, args.version, args.file)
        version = to_dict(result["version"])
        data = {"ok": True, **result, "version": version}

    def text() -> str:
        pdf, match = data["pdf"], data["match"]
        lines = [
            f"CV version {version['id']}: PDF attached as {pdf['path']} ({pdf['page_count']} page(s), sha256 {pdf['sha256'][:12]}...)",
            f"  text matches the HTML CV: {match['matched']} of {match['reference_words']} words",
        ]
        lines += [f"  warning: {w}" for w in data["warnings"]]
        ats = data["ats"]
        lines.append(f"ATS check: {ats['status']}")
        lines += [f"  - {c['status']}: {c['name']}: {c['detail']}" for c in ats["checks"] if c["status"] != "pass"]
        audit = data["audit"]
        lines.append(f"Claim audit: {audit['status']} ({_counts(audit['counts'])})")
        lines += _findings_text(audit["findings"])
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def run_ats(args: argparse.Namespace) -> int:
    from ..services.documents import ats_check_version

    paths = _paths()
    with session_scope() as session:
        result = ats_check_version(session, paths, args.version)
        data = {"version_id": args.version, **result["ats"]}

    def text() -> str:
        lines = [f"ATS check of CV version {args.version}: {data['status']}"]
        lines += [f"  {c['status']:<5} {c['name']}: {c['detail']}" for c in data["checks"]]
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def run_audit(args: argparse.Namespace) -> int:
    from ..services import documents

    chosen = [x for x in (args.version is not None, bool(args.file), args.letter is not None, args.sent) if x]
    if len(chosen) != 1:
        fail("Give exactly one of: VERSION, --file PATH, --letter APP, --sent")
    paths = _paths()
    if args.accept or args.reason:
        if not args.accept or args.file or args.sent:
            fail("--accept goes with VERSION or --letter APP, and needs --reason")
        with session_scope() as session:
            data = documents.accept_audit_flags(
                session, paths, reason=args.reason or "", version_id=args.version,
                application_id=args.letter, number=args.number,
            )
        if data["accepted"]:
            text = f"Accepted {data['audit']['accepted']['count']} flag(s) on the user's behalf; reason recorded (decision #{data['decision_id']})."
        else:
            text = f"Nothing to accept: the audit is {data['status']}."
        emit(args, {k: v for k, v in data.items() if k != "audit"} | {"audit_status": data["status"]}, lambda: text)
        return 0
    if args.file:
        data = documents.audit_any_file(paths, args.file)
        emit(args, data, lambda: _audit_text(f"Audit of {data['file']}", data["audit"]))
        return 0
    if args.sent:
        with session_scope(commit=False) as session:
            data = documents.recheck_sent(session, paths)
        emit(args, data, lambda: _recheck_text(data))
        return 0
    with session_scope() as session:
        if args.letter is not None:
            result = documents.audit_letter(session, paths, args.letter, args.number)
            title = f"Audit of cover letter #{result['letter'].get('number')} for application {args.letter}"
            data = {"letter": result["letter"], "audit": result["audit"], "stored": result["stored"]}
        else:
            result = documents.audit_version(session, paths, args.version)
            title = f"Audit of CV version {args.version}"
            decision = result["decision"]
            data = {"version_id": args.version, "audit": result["audit"], "stored": result["stored"],
                    "decision_id": decision.id if decision else None}
    note = "" if data["stored"] else "\n(locked: this result was not stored; the audit from sending stays)"
    emit(args, data, lambda: _audit_text(title, data["audit"]) + note)
    return 0


def _audit_text(title: str, audit: dict[str, Any]) -> str:
    lines = [f"{title}: {audit['status']} ({_counts(audit['counts'])})"]
    lines += _findings_text(audit["findings"])
    return "\n".join(lines)


def _recheck_text(data: dict[str, Any]) -> str:
    if not data["checked"]:
        return "No sent CV versions or letters to re-check."
    lines = [f"Re-checked {data['checked']} sent document(s) against the current master CV: {data['flagged']} flagged"]
    for d in data["documents"]:
        name = f"CV version {d['id']} ({d.get('label')})" if d["kind"] == "cv" else f"letter #{d.get('number')} of application {d.get('application_id')}"
        lines.append(f"- {name}: {d.get('status_when_sent') or '-'} when sent, {d['status_now']} now")
        if d["status_now"] == "flagged":
            lines += _findings_text([f for f in d.get("findings", []) if f["severity"] in ("error", "needs_confirmation")], limit=10)
    return "\n".join(lines)


def run_letter(args: argparse.Namespace) -> int:
    from ..services.documents import render_letter

    body = _read_text(args.text, "letter text")
    paths = _paths()
    with session_scope() as session:
        result = render_letter(
            session, paths, args.app, body, language=args.language, subject=args.subject, footer_note=args.footer_note
        )
        decision_id = result["decision"].id if result["decision"] else None
        data = {"ok": True, "letter": result["letter"], "audit": result["audit"], "decision_id": decision_id}

    def text() -> str:
        letter = data["letter"]
        lines = [f"Cover letter #{letter['number']} for application {args.app} ({letter['language']}) in {letter['dir']}"]
        for kind, path in letter["files"].items():
            lines.append(f"  {kind:<5} {path}")
        audit = data["audit"]
        lines.append(f"Claim audit: {audit['status']} ({_counts(audit['counts'])})")
        lines += _findings_text(audit["findings"])
        if decision_id:
            lines.append(f"Decision {decision_id} asks the user to confirm the unconfirmed facts.")
        return "\n".join(lines)

    emit(args, data, text)
    return 0
