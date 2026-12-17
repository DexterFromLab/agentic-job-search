"""CV versions and cover letters: create, render, audit, lock, re-check.

Files live in the data home and are written only here:

- ``artifacts/cv/<cv_version_id>/``: cv.pdf (LaTeX, the browser module, or a PDF the
  user printed and attached), cv.html, cv.txt, spec.json, ats.json (when there is a
  PDF), attach.json (an attached PDF: where it came from) and audit.json;
- ``artifacts/letters/<application_id>/<n>/``: letter.md, letter.html, letter.txt,
  body.md (the text as written), audit.json and meta.json.

``cv_versions`` rows keep the spec, the master CV hash, file paths, the sha256 of
the primary file (PDF, else HTML), page count, ATS result and the audit. Letters
have no table: ``meta.json`` is their record (sha256 of every file, audit status,
lock). Each letter render gets a new number, so a letter is never overwritten.

Sending locks a document (``locked_at``): a locked CV version, or one attached to
an application that was already sent, is never re-rendered; a change needs a new
version. A PDF is attached (:func:`attach_pdf`) only to a version that is not locked,
not sent and not in a current sealed package. The audit of a sent document is evidence
of what was checked at the time, so re-checks against a newer master CV
(:func:`recheck_sent`) are reported, not stored.

Facts that are not confirmed yet never pass silently: a variant that uses them (with
``allow_unconfirmed: true``) or a letter whose audit finds them creates a pending
decision listing what the user must confirm.

Services never commit; the caller owns the transaction.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from ..cv import i18n
from ..cv.ats import check_pdf
from ..cv.audit import AuditReport, audit_file, audit_resolved, audit_text
from ..cv.importer import ImportError_, extract_pdf_text, html_to_text, import_cv
from ..cv.issues import ERROR, NEEDS_CONFIRMATION, Issue, count_by_severity, has_errors
from ..cv.pdf import BrowserPdfError, compare_words, looks_like_pdf
from ..cv.render import ENGINES as RENDER_ENGINES
from ..cv.render import PDF_FILE, LatexError, RenderError, render_cover_letter, render_cv, render_html
from ..cv.schema import (
    MasterCV,
    MasterCVError,
    build_master,
    fact_label,
    file_sha256,
    load_master,
    read_master_yaml,
    unconfirmed_facts,
)
from ..cv.variant import VariantError, load_variant, spec_json, validate_variant
from ..models import Application, ApplicationPackage, CvVersion, Decision, Offer
from ..paths import DataPaths
from ..timeutil import now_utc, to_local
from .applications import NOT_SENT_STATUSES, add_event
from .common import check_actor, get_or_404
from .decisions import add_decision
from .errors import Conflict, NotFound, PolicyBlocked, ServiceError

CV_DIR = "cv"
LETTERS_DIR = "letters"
ENGINES = RENDER_ENGINES


# ------------------------------------------------------------------------ helpers


def _issue_line(issue: Issue) -> str:
    where = f" [{issue.path}]" if issue.path else ""
    return f"{issue.severity}: {issue.code}{where}: {issue.message}"


def _json_safe(data: Any) -> Any:
    """YAML may produce dates; the database and spec.json get plain JSON values."""
    return json.loads(spec_json(data))


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _slug(text: str, size: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:size].strip("-")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def cv_dir(paths: DataPaths, version_id: int) -> Path:
    return paths.artifacts_dir / CV_DIR / str(int(version_id))


def letters_dir(paths: DataPaths, application_id: int) -> Path:
    return paths.artifacts_dir / LETTERS_DIR / str(int(application_id))


# --------------------------------------------------------------------- master CV


def read_master_data(paths: DataPaths) -> dict:
    path = paths.master_cv_file
    if not path.is_file():
        raise NotFound(f"No master CV at {path}. Run `ajs init` and fill it in with Claude.")
    try:
        return read_master_yaml(path)
    except MasterCVError as exc:
        raise ServiceError(str(exc)) from exc


def load_master_cv(paths: DataPaths) -> MasterCV:
    """The master CV; blocking validation errors raise ServiceError with every error listed."""
    read_master_data(paths)  # clear message for a missing or unreadable file
    try:
        return load_master(paths.master_cv_file, strict=True)
    except MasterCVError as exc:
        details = [_issue_line(i) for i in exc.issues if i.severity == ERROR]
        raise ServiceError(f"{exc}. Fix the master CV first (`ajs cv validate`).", details=details) from exc


def validate_master_file(paths: DataPaths) -> dict[str, Any]:
    data = read_master_data(paths)
    master, issues = build_master(data)
    return {
        "ok": not has_errors(issues),
        "path": str(paths.master_cv_file),
        "sha256": master.sha256,
        "facts": len(master.facts),
        "counts": count_by_severity(issues),
        "issues": [i.to_dict() for i in issues],
        "unconfirmed": [f.to_dict() for f in unconfirmed_facts(master)],
    }


def master_facts(paths: DataPaths, *, unconfirmed_only: bool = False) -> dict[str, Any]:
    data = read_master_data(paths)
    master, issues = build_master(data)
    facts = []
    for fact in master.facts.values():
        confirmed = fact.kind in ("link", "footer_note") or master.is_confirmed(fact.id)
        if unconfirmed_only and confirmed:
            continue
        evidence = getattr(fact.obj, "evidence", None)
        facts.append(
            {
                "id": fact.id,
                "kind": fact.kind,
                "label": fact_label(fact),
                "confirmed": confirmed,
                "parent_id": fact.parent_id,
                "evidence": evidence,
                "path": fact.path,
            }
        )
    return {
        "path": str(paths.master_cv_file),
        "name": master.person.name,
        "headline": master.person.headline,
        "sha256": master.sha256,
        "errors": len([i for i in issues if i.severity == ERROR]),
        "do_not_mention": [a.phrase for a in master.do_not_mention],
        "facts": facts,
    }


def import_source(paths: DataPaths, src: str | Path) -> dict[str, Any]:
    """Copy an old CV into ``profile/sources/`` and return its extracted text."""
    source = Path(src).expanduser()
    if not source.is_file():
        raise NotFound(f"File not found: {source}")
    try:
        result = import_cv(source, paths.cv_sources_dir)
    except ImportError_ as exc:
        raise ServiceError(str(exc)) from exc
    data = result.to_dict()
    data["text"] = result.extracted.text
    data["word_count"] = result.extracted.word_count
    return data


# ---------------------------------------------------------------------- decisions


def _confirmation_decision(
    session: Session,
    master: MasterCV,
    fact_ids: list[str],
    *,
    what: str,
    entity_type: str,
    entity_id: int,
) -> Decision | None:
    fact_ids = [f for f in dict.fromkeys(fact_ids) if f]
    if not fact_ids:
        return None
    lines = []
    for fid in fact_ids:
        fact = master.fact(fid)
        lines.append(f"- {fact_label(fact)}" if fact else f"- {fid}")  # the user sees facts, not ids
    if len(fact_ids) == 1:
        question = f"Is this fact in {what} true, and can you talk about it in an interview?"
    else:
        question = f"Are these {len(fact_ids)} facts in {what} true, and can you talk about them in an interview?"
    return add_decision(
        session,
        question=question,
        context="Not confirmed in your master CV yet:\n" + "\n".join(lines),
        options=[
            "All true: mark them confirmed in the master CV",
            "Leave them out: prepare a new version without them",
            "Some are wrong: I will correct them",
        ],
        recommendation="Confirm only what you can back up; nothing unconfirmed is sent.",
        entity_type=entity_type,
        entity_id=entity_id,
    )


# -------------------------------------------------------------------- CV versions


def get_version(session: Session, version_id: int) -> CvVersion:
    return get_or_404(session, CvVersion, version_id, "CV version")


def list_versions(session: Session, *, offer_id: int | None = None, limit: int = 200) -> list[CvVersion]:
    stmt = select(CvVersion).order_by(col(CvVersion.id).desc())
    if offer_id is not None:
        stmt = stmt.where(CvVersion.offer_id == offer_id)
    return list(session.exec(stmt.limit(limit)).all())


def sent_applications(session: Session, version_id: int) -> list[Application]:
    """Applications already sent with this CV version."""
    apps = session.exec(select(Application).where(Application.cv_version_id == version_id)).all()
    return [a for a in apps if a.status not in NOT_SENT_STATUSES]


def _default_label(offer: Offer | None, session: Session, language: str) -> str:
    if offer is None:
        return f"base-{language}"
    from ..models import Company

    company = session.get(Company, offer.company_id) if offer.company_id else None
    parts = [_slug(company.name, 24) if company else f"offer-{offer.id}", _slug(offer.title, 32), language]
    return "-".join(p for p in parts if p)


def create_variant(
    session: Session,
    paths: DataPaths,
    spec: dict[str, Any] | str | Path,
    *,
    offer_id: int | None = None,
    label: str | None = None,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Validate a variant spec against the master CV and store it as a new cv_versions row.

    Errors (new facts, wrong dates, unknown ids...) raise ServiceError and nothing is
    stored. Unconfirmed facts allowed by ``allow_unconfirmed: true`` create a pending
    decision for the user.
    """
    try:
        spec = dict(load_variant(spec))
    except VariantError as exc:
        raise ServiceError(str(exc)) from exc
    master = load_master_cv(paths)
    spec_offer = spec.get("offer_id")
    if isinstance(spec_offer, str) and spec_offer.strip().isdigit():
        spec_offer = int(spec_offer)
    if offer_id is not None:
        if spec_offer not in (None, offer_id):
            raise ServiceError(f"The spec targets offer {spec_offer}, the command offer {offer_id}; use one.")
        spec_offer = offer_id
    offer = None
    if spec_offer is not None:
        if isinstance(spec_offer, bool) or not isinstance(spec_offer, int):
            raise ServiceError("offer_id must be the number of an offer")
        offer = get_or_404(session, Offer, spec_offer, "Offer")
        spec["offer_id"] = offer.id
    if label:
        spec["label"] = label
    issues = validate_variant(spec, master, today=today)
    errors = [i for i in issues if i.severity == ERROR]
    if errors:
        raise ServiceError(
            f"The variant has {len(errors)} error(s); nothing was saved.", details=[_issue_line(i) for i in errors]
        )
    language = str(spec["language"]).strip()
    version = CvVersion(
        label=str(spec.get("label") or _default_label(offer, session, language))[:120],
        kind="variant" if offer is not None else "base",
        language=language,
        offer_id=offer.id if offer else None,
        spec_json=_json_safe(spec),
        master_sha256=master.sha256,
        audit_status="not_run",
    )
    session.add(version)
    session.flush()
    pending = [i.fact_id for i in issues if i.severity == NEEDS_CONFIRMATION and i.fact_id]
    decision = _confirmation_decision(
        session, master, pending, what=f"CV version #{version.id}", entity_type="cv_version", entity_id=version.id  # type: ignore[arg-type]
    )
    return {"version": version, "issues": issues, "decision": decision}


def _check_editable(session: Session, version: CvVersion) -> None:
    if version.locked_at is not None:
        raise Conflict(
            f"CV version {version.id} is locked (sent {to_local(version.locked_at):%Y-%m-%d}); "
            "create a new version instead of changing it."
        )
    sent = sent_applications(session, version.id)  # type: ignore[arg-type]
    if sent:
        ids = ", ".join(str(a.id) for a in sent)
        raise Conflict(f"CV version {version.id} was already sent (application {ids}); create a new version instead.")


def _resolve(version: CvVersion, master: MasterCV, today: _dt.date | None):
    from ..cv.variant import resolve_variant

    try:
        return resolve_variant(version.spec_json or {}, master, today=today)
    except VariantError as exc:
        raise ServiceError(
            f"CV version {version.id} no longer matches the master CV; create a new version.",
            details=[_issue_line(i) for i in exc.issues if i.severity == ERROR] or [str(exc)],
        ) from exc


def _audit_cv(version: CvVersion, master: MasterCV, today: _dt.date | None) -> tuple[AuditReport, str | None]:
    """Audit the rendered file (PDF, else text) or, before rendering, the resolved variant."""
    from ..cv.variant import resolve_variant

    spec = version.spec_json or {}
    extra: list[Issue] = []
    resolved = None
    try:
        resolved = resolve_variant(spec, master, today=today)
    except VariantError as exc:
        extra = [Issue(ERROR, "variant_invalid", f"the variant no longer matches the master CV: {exc}")]
    kwargs: dict[str, Any] = {"allow_unconfirmed": bool(spec.get("allow_unconfirmed", False)), "today": today}
    if resolved is not None:
        kwargs["used_fact_ids"] = resolved.fact_ids
    source = next((p for p in (version.pdf_path, version.text_path) if p and Path(p).is_file()), None)
    if source:
        report = audit_file(source, master, **kwargs)
    elif resolved is not None:
        kwargs.pop("used_fact_ids", None)
        kwargs.pop("allow_unconfirmed", None)
        report = audit_resolved(resolved, master, **kwargs)
    else:
        report = AuditReport([], 0, "none")
    report.findings = extra + report.findings
    return report, source


def _audit_record(report: AuditReport, master: MasterCV, source: str | None) -> dict[str, Any]:
    return {**report.to_dict(), "audited_file": source, "master_sha256": master.sha256, "audited_at": now_utc().isoformat()}


def _flag_key(finding: dict[str, Any]) -> str:
    return "|".join(str(finding.get(k) or "") for k in ("code", "message", "sentence"))


def _carry_acceptance(record: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Keep the user's earlier acceptance when a new audit finds only the flags they accepted.

    Only claim errors can be accepted; an unconfirmed fact is settled with `ajs cv confirm`.
    """
    accepted = (previous or {}).get("accepted")
    if record.get("status") != "flagged" or not accepted:
        return record
    flags = [f for f in record.get("findings") or [] if f.get("severity") in (ERROR, NEEDS_CONFIRMATION)]
    if any(f.get("severity") != ERROR for f in flags):
        return record
    if {_flag_key(f) for f in flags} <= set(accepted.get("keys") or []):
        return {**record, "status": "accepted_by_user", "accepted": accepted}
    return record


def accept_audit_flags(
    session: Session,
    paths: DataPaths,
    *,
    reason: str,
    version_id: int | None = None,
    application_id: int | None = None,
    number: int | None = None,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Record that the user read the claim-audit errors of a CV version or letter and accepts them.

    Use only after the user said yes in this conversation (or the dashboard). The reason and the
    accepted findings are stored with the audit, and an answered decision keeps the history. Any
    new or changed claim makes the document "flagged" again.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ServiceError("Give the reason the user gave for accepting the flags (--reason).")
    if (version_id is None) == (application_id is None):
        raise ServiceError("Give exactly one of: a CV version, or --letter APP")
    if version_id is not None:
        result = audit_version(session, paths, version_id, today=today)
        what, entity_type, entity_id = f"CV version #{version_id}", "cv_version", version_id
    else:
        result = audit_letter(session, paths, application_id, number, today=today)  # type: ignore[arg-type]
        what = f"cover letter #{result['letter'].get('number')} of application {application_id}"
        entity_type, entity_id = "application", application_id
    if not result["stored"]:
        raise PolicyBlocked(f"{what} is locked (it was sent); its audit cannot change. Make a new version instead.")
    record = result["audit"]
    if record["status"] != "flagged":
        return {"accepted": False, "status": record["status"], "audit": record, "decision_id": None}
    flags = [f for f in record.get("findings") or [] if f.get("severity") in (ERROR, NEEDS_CONFIRMATION)]
    unconfirmed = [f for f in flags if f.get("severity") != ERROR]
    if unconfirmed:
        raise PolicyBlocked(
            f"{what} uses facts that are not confirmed yet. Confirm them with the user (`ajs cv confirm ID…`) or "
            "remove them; only claim errors the user has read can be accepted.",
            details=[f.get("message", "") for f in unconfirmed][:10],
        )
    accepted = {"keys": sorted({_flag_key(f) for f in flags}), "reason": reason, "at": now_utc().isoformat(),
                "count": len(flags)}
    record = {**record, "status": "accepted_by_user", "accepted": accepted}
    if version_id is not None:
        version = result["version"]
        version.audit_json = record
        version.audit_status = "accepted_by_user"
        session.add(version)
        directory = cv_dir(paths, version.id)  # type: ignore[arg-type]
        if directory.is_dir():
            _write_json(directory / "audit.json", record)
    else:
        letter = result["letter"]
        directory = Path(letter["dir"])
        _write_json(directory / "audit.json", record)
        meta = {k: v for k, v in letter.items() if k != "dir"}
        meta["audit_status"] = "accepted_by_user"
        _write_json(directory / "meta.json", meta)
    from .decisions import resolve_decision

    decision = add_decision(
        session,
        question=f"Accept the claim-audit flags of {what}?",
        context="; ".join(f.get("message", "") for f in flags)[:1000],
        options=["Accept them", "Change the wording"],
        entity_type=entity_type,
        entity_id=entity_id,
    )
    resolve_decision(session, decision.id, answer=f"Accept them: {reason}", via="chat")  # type: ignore[arg-type]
    session.flush()
    return {"accepted": True, "status": "accepted_by_user", "audit": record, "decision_id": decision.id}


def render_version(
    session: Session,
    paths: DataPaths,
    version_id: int,
    *,
    engine: str = "auto",
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Render to ``artifacts/cv/<id>/``, run the ATS check (PDF) and the claim audit."""
    if engine not in ENGINES:
        raise ServiceError(f"engine must be one of {', '.join(ENGINES)}")
    version = get_version(session, version_id)
    _check_editable(session, version)
    master = load_master_cv(paths)
    resolved = _resolve(version, master, today)
    out_dir = cv_dir(paths, version.id)  # type: ignore[arg-type]
    if out_dir.exists():
        if not _inside(out_dir, paths.artifacts_dir):
            raise ServiceError(f"{out_dir} is outside the artifacts folder")
        shutil.rmtree(out_dir)
    try:
        result = render_cv(resolved, out_dir, engine=engine)
    except LatexError as exc:
        raise ServiceError(f"PDF rendering failed: {exc}", details=(exc.log_tail or "").splitlines()[-15:]) from exc
    except BrowserPdfError as exc:
        raise ServiceError(
            f"PDF printing with the browser module failed: {exc}. "
            f"The HTML CV is in {out_dir / 'cv.html'}; `ajs cv render {version.id} --engine html` keeps it without a PDF."
        ) from exc
    except RenderError as exc:
        raise ServiceError(f"Rendering failed: {exc}") from exc
    master_changed = bool(version.master_sha256) and version.master_sha256 != master.sha256
    pdf = result.files.get("pdf")
    version.pdf_path = str(pdf) if pdf else None
    version.html_path = str(result.files["html"])
    version.text_path = str(result.files["txt"])
    version.sha256 = result.primary_sha256
    version.page_count = result.page_count
    version.master_sha256 = master.sha256
    ats = None
    if pdf:
        report = check_pdf(pdf, resolved)
        ats = report.to_dict()
        ats.pop("text", None)
        _write_json(out_dir / "ats.json", ats)
        version.ats_ok = report.ok
    else:
        version.ats_ok = None
    audit, source = _audit_cv(version, master, today)
    record = _carry_acceptance(_audit_record(audit, master, source), version.audit_json)
    _write_json(out_dir / "audit.json", record)
    version.audit_json = record
    version.audit_status = record["status"]
    session.add(version)
    session.flush()
    return {
        "version": version,
        "render": result.to_dict(),
        "ats": ats,
        "audit": record,
        "master_changed": master_changed,
        "issues": [i.to_dict() for i in resolved.issues],
    }


def audit_version(session: Session, paths: DataPaths, version_id: int, *, today: _dt.date | None = None) -> dict[str, Any]:
    """Claim audit against the current master CV. Stored unless the version is locked."""
    version = get_version(session, version_id)
    master = load_master_cv(paths)
    report, source = _audit_cv(version, master, today)
    record = _carry_acceptance(_audit_record(report, master, source), version.audit_json)
    stored = version.locked_at is None
    if stored:
        version.audit_json = record
        version.audit_status = record["status"]
        session.add(version)
        directory = cv_dir(paths, version.id)  # type: ignore[arg-type]
        if directory.is_dir():
            _write_json(directory / "audit.json", record)
        session.flush()
    decision = None
    unconfirmed = [i.fact_id for i in report.findings if i.code == "unconfirmed_fact" and i.fact_id]
    if stored and unconfirmed and not _pending_decision_exists(session, "cv_version", version.id):  # type: ignore[arg-type]
        decision = _confirmation_decision(
            session, master, unconfirmed, what=f"CV version #{version.id}", entity_type="cv_version", entity_id=version.id  # type: ignore[arg-type]
        )
    return {"version": version, "audit": record, "stored": stored, "decision": decision}


def ats_check_version(session: Session, paths: DataPaths, version_id: int, *, today: _dt.date | None = None) -> dict[str, Any]:
    """ATS check of the rendered PDF: text layer, headings, name and contacts, key facts, pages, size."""
    from ..cv.variant import resolve_variant

    version = get_version(session, version_id)
    if not version.pdf_path or not Path(version.pdf_path).is_file():
        raise ServiceError(no_pdf_message(version))
    resolved = None
    try:  # headings and key facts come from the variant; without it the generic checks still run
        resolved = resolve_variant(version.spec_json or {}, load_master_cv(paths), today=today)
    except (ServiceError, VariantError):
        resolved = None
    report = check_pdf(version.pdf_path, resolved, page_budget=(version.spec_json or {}).get("page_budget"))
    data = report.to_dict()
    data.pop("text", None)
    if version.locked_at is None:
        version.ats_ok = report.ok
        session.add(version)
        session.flush()
    return {"version": version, "ats": data}


def no_pdf_message(version: CvVersion) -> str:
    """What to do when a CV version has no PDF: the three real ways to get one."""
    vid = version.id
    html = version.html_path if version.html_path and Path(version.html_path).is_file() else None
    where = f"the HTML CV ({html})" if html else f"the HTML CV (render it first: `ajs cv render {vid} --engine html`)"
    return (
        f"CV version {vid} has no PDF, and application forms need one. Ways to get it: "
        f"install LaTeX and run `ajs cv render {vid}`; or install the browser module "
        f"(`uv sync --extra browser` and `uv run playwright install chromium`) and run `ajs cv render {vid}`; "
        f"or open {where} in your browser, choose Print → Save as PDF, and run `ajs cv attach-pdf {vid} FILE`."
    )


def _check_attachable(session: Session, version: CvVersion) -> None:
    """A PDF replaces what a version shows; refuse once it was sent, locked or sealed in a package."""
    from .packages import short_hash

    if version.locked_at is not None:
        raise PolicyBlocked(
            f"CV version {version.id} is locked (sent {to_local(version.locked_at):%Y-%m-%d}); its PDF stays as it was "
            "sent. Create a new version (`ajs cv variant`), render it and attach the PDF to that one."
        )
    sent = sent_applications(session, version.id)  # type: ignore[arg-type]
    if sent:
        ids = ", ".join(str(a.id) for a in sent)
        raise PolicyBlocked(
            f"CV version {version.id} was already sent (application {ids}); its PDF stays as it was sent. "
            "Create a new version and attach the PDF to that one."
        )
    sealed = session.exec(
        select(ApplicationPackage).where(
            ApplicationPackage.cv_version_id == version.id, col(ApplicationPackage.superseded_at).is_(None)
        )
    ).all()
    if sealed:
        names = ", ".join(f"package {p.id} of application {p.application_id} ({short_hash(p.package_hash)})" for p in sealed)
        raise PolicyBlocked(
            f"CV version {version.id} is in a sealed application package ({names}); changing its PDF would no longer "
            "match what the user reviews and approves. Create a new version (`ajs cv variant`), render it, attach "
            "the PDF to that one and prepare a new package."
        )


def attach_pdf(
    session: Session,
    paths: DataPaths,
    version_id: int,
    file: str | Path,
    *,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Register a PDF the user printed from the version's HTML CV (browser: Print → Save as PDF).

    The file must be a PDF whose text matches the CV (page headers and footers added by
    the browser do not make it "the wrong file", but one that shows the local file path is
    refused with instructions to print again without them); it is copied to
    ``artifacts/cv/<id>/cv.pdf`` and becomes
    the version's primary file (sha256, page count). The ATS check and the claim audit
    run on it exactly as after rendering. Wrong file or not a PDF: ServiceError (exit 1);
    locked, sent or in a current sealed package: PolicyBlocked (exit 2).
    """
    version = get_version(session, version_id)
    _check_attachable(session, version)
    source = Path(file).expanduser()
    if not source.is_file():
        raise NotFound(f"File not found: {source}")
    if not looks_like_pdf(source):
        raise ServiceError(
            f"{source.name} is not a PDF. In the browser choose Print, then 'Save as PDF' as the printer, "
            "and give the saved .pdf file."
        )
    out_dir = cv_dir(paths, version.id)  # type: ignore[arg-type]
    html_path = Path(version.html_path) if version.html_path else out_dir / "cv.html"
    if not html_path.is_file():
        raise ServiceError(
            f"CV version {version.id} has no HTML CV to compare the PDF with; render it first "
            f"(`ajs cv render {version.id} --engine html`), print that file to PDF, then attach it."
        )
    master = load_master_cv(paths)
    resolved = _resolve(version, master, today)
    expected_text = html_to_text(render_html(resolved))
    shown_text = html_to_text(html_path.read_text(encoding="utf-8", errors="replace"))
    stale = compare_words(expected_text, shown_text, pages=1)
    if stale.missing or stale.extra:
        raise ServiceError(
            f"The HTML CV of version {version.id} is out of date (the master CV changed after it was rendered). "
            f"Render it again (`ajs cv render {version.id} --engine html`), print the new file to PDF and attach that.",
            details=[f"differs in: {', '.join((stale.missing + stale.extra)[:15])}"],
        )

    data = source.read_bytes()  # read once: what is checked is what is stored
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".{PDF_FILE}.attach"
    tmp.write_bytes(data)
    text, _extractor, pages, read_warnings = extract_pdf_text(tmp)
    if pages is None:
        tmp.unlink(missing_ok=True)
        raise ServiceError(f"{source.name} cannot be read as a PDF: {'; '.join(read_warnings) or 'damaged file'}")
    match = compare_words(expected_text, text, pages=pages)
    if not match.ok and match.problem == "no_text":
        tmp.unlink(missing_ok=True)
        raise ServiceError(f"{source.name} has no readable text: {match.reason}.")
    if not match.ok:
        tmp.unlink(missing_ok=True)
        details = [match.reason]
        if match.missing:
            details.append("CV words missing from the PDF: " + " ".join(match.missing[:15]))
        if match.extra:
            details.append("PDF words not in the CV: " + " ".join(match.extra[:15]))
        raise ServiceError(
            f"{source.name} does not look like CV version {version.id} ({version.label}): probably the wrong file. "
            f"Open {html_path} in the browser, Print → Save as PDF, and attach that file.",
            details=details,
        )
    if match.browser_header_footer:
        tmp.unlink(missing_ok=True)
        raise ServiceError(
            f"{source.name} is CV version {version.id}, but the browser printed its header and footer on the pages "
            "(date, title and the local file path file:///…/cv.html). Employers would see that path, and the extra "
            "text fails the ATS check. Print again with headers and footers switched off, then attach the new file.",
            details=[
                "in the print dialog open 'More settings' (Chrome, Edge, Firefox) or 'Show Details' (Safari) "
                "and untick 'Headers and footers'",
            ],
        )
    pdf_path = out_dir / PDF_FILE
    os.replace(tmp, pdf_path)
    sha = hashlib.sha256(data).hexdigest()
    for stale_file in ("ats.json", "latex.log", "cv.tex"):
        (out_dir / stale_file).unlink(missing_ok=True)

    warnings: list[str] = []
    if match.missing:
        warnings.append(f"{len(match.missing)} word(s) of the CV were not found in the PDF text: " + " ".join(match.missing[:10]))
    master_changed = bool(version.master_sha256) and version.master_sha256 != master.sha256
    version.pdf_path = str(pdf_path)
    version.html_path = str(html_path)
    version.sha256 = sha
    version.page_count = pages
    version.master_sha256 = master.sha256
    report = check_pdf(pdf_path, resolved)
    ats = report.to_dict()
    ats.pop("text", None)
    _write_json(out_dir / "ats.json", ats)
    version.ats_ok = report.ok
    if resolved.page_budget and pages > resolved.page_budget:
        warnings.append(f"{pages} pages, budget {resolved.page_budget} (advisory: shorten the selection, never the font)")
    audit, audited = _audit_cv(version, master, today)
    record = _carry_acceptance(_audit_record(audit, master, audited), version.audit_json)
    _write_json(out_dir / "audit.json", record)
    version.audit_json = record
    version.audit_status = record["status"]
    attach_record = {
        "source_name": source.name,
        "sha256": sha,
        "pages": pages,
        "attached_at": now_utc().isoformat(),
        "text_match": match.to_dict(),
    }
    _write_json(out_dir / "attach.json", attach_record)
    session.add(version)
    session.flush()
    return {
        "version": version,
        "pdf": {"path": str(pdf_path), "sha256": sha, "page_count": pages, "source": str(source)},
        "match": match.to_dict(),
        "warnings": warnings,
        "ats": ats,
        "audit": record,
        "master_changed": master_changed,
    }


def lock_version(session: Session, version_id: int, *, at: _dt.datetime | None = None) -> CvVersion:
    """Mark a version as sent. Idempotent; the version must have been rendered."""
    version = get_version(session, version_id)
    if version.locked_at is not None:
        return version
    if not version.sha256:
        raise ServiceError(f"CV version {version_id} was never rendered; render it before it is sent.")
    version.locked_at = at or now_utc()
    session.add(version)
    session.flush()
    return version


def _pending_decision_exists(session: Session, entity_type: str, entity_id: int) -> bool:
    return (
        session.exec(
            select(Decision).where(
                Decision.entity_type == entity_type, Decision.entity_id == entity_id, Decision.status == "pending"
            )
        ).first()
        is not None
    )


# ------------------------------------------------------------------------ letters


_GREETING_RE = re.compile(
    r"^(dear|hello|hi|good (morning|afternoon)|to whom|szanown|dzień dobry|witam|sehr geehrte|hallo|guten tag|liebe)\b",
    re.IGNORECASE,
)
_CLOSING_RE = re.compile(
    r"^(kind regards|best regards|regards|best wishes|sincerely|yours (sincerely|faithfully|truly)|thank you|"
    r"z poważaniem|z wyrazami szacunku|pozdrawiam|łączę pozdrowienia|mit freundlichen grüßen|viele grüße|"
    r"beste grüße|freundliche grüße)\b",
    re.IGNORECASE,
)


def split_letter_body(body: str, sender_name: str = "") -> tuple[str | None, list[str], str | None]:
    """(greeting, paragraphs, closing) from Markdown text; greeting and closing are optional."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body.strip()) if b.strip()]
    greeting = closing = None
    if blocks and "\n" not in blocks[0] and len(blocks[0]) <= 80 and _GREETING_RE.match(blocks[0]):
        greeting = blocks.pop(0)
    if blocks:
        lines = [ln.strip().rstrip("\\").strip() for ln in blocks[-1].splitlines() if ln.strip()]
        if lines and len(lines) <= 2 and len(lines[0]) <= 40 and _CLOSING_RE.match(lines[0]):
            if len(lines) == 1 or (sender_name and lines[1].casefold() == sender_name.casefold()):
                closing = lines[0]
                blocks.pop()
    return greeting, blocks, closing


def _letter_meta(directory: Path) -> dict[str, Any] | None:
    meta = directory / "meta.json"
    if not meta.is_file():
        return None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def list_letters(paths: DataPaths, application_id: int | None = None) -> list[dict[str, Any]]:
    root = paths.artifacts_dir / LETTERS_DIR
    if application_id is not None:
        app_dirs = [letters_dir(paths, application_id)]
    else:
        app_dirs = sorted((d for d in root.iterdir() if d.is_dir() and d.name.isdigit()), key=lambda d: int(d.name)) if root.is_dir() else []
    out = []
    for app_dir in app_dirs:
        if not app_dir.is_dir():
            continue
        for d in sorted((d for d in app_dir.iterdir() if d.is_dir() and d.name.isdigit()), key=lambda d: int(d.name)):
            meta = _letter_meta(d)
            if meta is not None:
                out.append({**meta, "dir": str(d)})
    return out


def get_letter(paths: DataPaths, application_id: int, number: int | None = None) -> dict[str, Any]:
    letters = list_letters(paths, application_id)
    if not letters:
        raise NotFound(f"Application {application_id} has no cover letter yet")
    if number is None:
        return letters[-1]
    for letter in letters:
        if letter.get("number") == number:
            return letter
    raise NotFound(f"Application {application_id} has no cover letter #{number}")


def _company_terms(session: Session, offer: Offer | None) -> list[str]:
    from ..models import Company

    terms: list[str] = []
    if offer is None:
        return terms
    for cid in (offer.company_id, offer.agency_id):
        company = session.get(Company, cid) if cid else None
        if company:
            terms.append(company.name)
            terms += [w for w in re.split(r"[\s,.()]+", company.name) if len(w) > 1]
    return terms


def _audit_letter_text(text: str, master: MasterCV, terms: list[str], today: _dt.date | None, source: str) -> AuditReport:
    return audit_text(text, master, allowed_terms=terms, today=today, source=source)


def render_letter(
    session: Session,
    paths: DataPaths,
    application_id: int,
    body: str,
    *,
    language: str | None = None,
    subject: str | None = None,
    footer_note: str | None = None,
    actor: str = "agent",
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Render a cover letter for an application from its Markdown body and audit the body.

    The body holds the paragraphs (greeting and closing lines are recognised; the
    defaults for the language are used otherwise). Sender details come from the
    master CV, the company and role from the offer.
    """
    check_actor(actor)
    app = get_or_404(session, Application, application_id, "Application")
    offer = session.get(Offer, app.offer_id)
    master = load_master_cv(paths)
    from ..models import Company

    company = session.get(Company, offer.company_id) if offer and offer.company_id else None
    agency = session.get(Company, offer.agency_id) if offer and offer.agency_id else None
    lang = (language or (offer.language if offer else None) or "en").strip().lower()
    if lang.split("-")[0] not in i18n.SUPPORTED_LANGUAGES:
        raise ServiceError(f"No letter texts for language '{lang}' (available: {', '.join(i18n.SUPPORTED_LANGUAGES)})")
    greeting, paragraphs, closing = split_letter_body(body or "", master.person.name)
    if not paragraphs:
        raise ServiceError("The letter body is empty: write the paragraphs in Markdown, separated by blank lines.")
    note_text = ""
    if footer_note:
        fact = master.fact(footer_note)
        if fact is None or fact.kind != "footer_note":
            raise ServiceError(f"'{footer_note}' is not a footer note in the master CV")
        note_text = fact.obj.text
    day = today or to_local(now_utc()).date()
    title = offer.title if offer else ""
    context = {
        "sender": {
            "name": master.person.name,
            "email": master.person.email,
            "phone": master.person.phone,
            "location": master.person.location,
        },
        "date": i18n.letter_date(day, lang),
        "recipient": "",
        "company": (company or agency).name if (company or agency) else "",
        "subject": subject or i18n.letter_text(lang, "subject").format(title=title),
        "greeting": greeting or i18n.letter_text(lang, "greeting"),
        "paragraphs": paragraphs,
        "closing": closing or i18n.letter_text(lang, "closing"),
        "footer_note": note_text,
    }
    root = letters_dir(paths, application_id)
    existing = [int(d.name) for d in root.iterdir() if d.is_dir() and d.name.isdigit()] if root.is_dir() else []
    number = max(existing, default=0) + 1
    out_dir = root / str(number)
    try:
        result = render_cover_letter(context, out_dir, language=lang)
    except RenderError as exc:
        raise ServiceError(f"Cover letter rendering failed: {exc}") from exc
    body_text = "\n\n".join([context["greeting"], *paragraphs, context["closing"]]) + "\n"
    body_path = out_dir / "body.md"
    body_path.write_text(body_text, encoding="utf-8")
    files = {**{k: str(v) for k, v in result.files.items()}, "body": str(body_path)}
    sha = {**result.sha256, "body": file_sha256(body_path)}
    report = _audit_letter_text(body_text, master, _company_terms(session, offer), today, str(body_path))
    record = _audit_record(report, master, str(body_path))
    _write_json(out_dir / "audit.json", record)
    meta = {
        "application_id": application_id,
        "offer_id": app.offer_id,
        "number": number,
        "language": lang,
        "created_at": now_utc().isoformat(),
        "files": files,
        "sha256": sha,
        "audit_status": report.status,
        "locked_at": None,
    }
    _write_json(out_dir / "meta.json", meta)
    add_event(
        session,
        app,
        type="note",
        summary=f"Cover letter #{number} prepared ({lang}); claim audit: {report.status}",
        actor=actor,
    )
    decision = _confirmation_decision(
        session,
        master,
        [i.fact_id for i in report.findings if i.code == "unconfirmed_fact" and i.fact_id],
        what=f"the cover letter #{number} for application {application_id}",
        entity_type="application",
        entity_id=application_id,
    )
    return {"letter": {**meta, "dir": str(out_dir)}, "audit": record, "decision": decision, "markdown": result.markdown}


def audit_letter(
    session: Session, paths: DataPaths, application_id: int, number: int | None = None, *, today: _dt.date | None = None
) -> dict[str, Any]:
    letter = get_letter(paths, application_id, number)
    master = load_master_cv(paths)
    app = session.get(Application, application_id)
    offer = session.get(Offer, app.offer_id) if app else None
    source = letter.get("files", {}).get("body") or letter.get("files", {}).get("txt")
    if not source or not Path(source).is_file():
        raise ServiceError(f"The text of cover letter #{letter.get('number')} is missing from {letter['dir']}")
    report = _audit_letter_text(Path(source).read_text(encoding="utf-8"), master, _company_terms(session, offer), today, source)
    previous = None
    try:
        previous = json.loads((Path(letter["dir"]) / "audit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    record = _carry_acceptance(_audit_record(report, master, source), previous)
    stored = not letter.get("locked_at")
    if stored:
        directory = Path(letter["dir"])
        _write_json(directory / "audit.json", record)
        meta = {k: v for k, v in letter.items() if k != "dir"}
        meta["audit_status"] = record["status"]
        _write_json(directory / "meta.json", meta)
    return {"letter": letter, "audit": record, "stored": stored}


def lock_letter(paths: DataPaths, application_id: int, number: int | None = None, *, at: _dt.datetime | None = None) -> dict[str, Any]:
    letter = get_letter(paths, application_id, number)
    if letter.get("locked_at"):
        return letter
    meta = {k: v for k, v in letter.items() if k != "dir"}
    meta["locked_at"] = (at or now_utc()).isoformat()
    _write_json(Path(letter["dir"]) / "meta.json", meta)
    return {**meta, "dir": letter["dir"]}


def _letter_for_path(paths: DataPaths, application_id: int, path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    for letter in list_letters(paths, application_id):
        if any(Path(p) == Path(path) for p in (letter.get("files") or {}).values()):
            return letter
    return None


def lock_application_documents(session: Session, paths: DataPaths, application_id: int) -> dict[str, Any]:
    """Lock what was sent for an application: its CV version and its cover letter.

    The letter is the one in the latest application package. Only when the application was sent
    without any package (the user applied on their own) is the newest letter assumed to be the sent one.
    Call this when the application is sent.
    """
    app = get_or_404(session, Application, application_id, "Application")
    locked: dict[str, Any] = {"cv_version_id": None, "letter": None}
    if app.cv_version_id:
        version = session.get(CvVersion, app.cv_version_id)
        if version is not None and version.sha256:
            lock_version(session, version.id)  # type: ignore[arg-type]
            locked["cv_version_id"] = version.id
    package = session.exec(
        select(ApplicationPackage)
        .where(ApplicationPackage.application_id == application_id)
        .order_by(col(ApplicationPackage.id).desc())
    ).first()
    if package is not None:
        letter = _letter_for_path(paths, application_id, package.letter_path) if package.letter_path else None
    else:
        letters = list_letters(paths, application_id)
        letter = letters[-1] if letters else None
    if letter is not None:
        locked["letter"] = lock_letter(paths, application_id, letter.get("number"))
    return locked


# --------------------------------------------------------------- learning loop


def audit_any_file(paths: DataPaths, path: str | Path, *, today: _dt.date | None = None) -> dict[str, Any]:
    """Audit any document (pdf, docx, txt, md, html) against the master CV; nothing is stored."""
    file = Path(path).expanduser()
    if not file.is_file():
        raise NotFound(f"File not found: {file}")
    master = load_master_cv(paths)
    try:
        report = audit_file(file, master, today=today)
    except ImportError_ as exc:
        raise ServiceError(str(exc)) from exc
    return {"file": str(file), "audit": _audit_record(report, master, str(file))}


def recheck_sent(session: Session, paths: DataPaths, *, today: _dt.date | None = None) -> dict[str, Any]:
    """Re-audit every sent (locked or attached to a sent application) CV version and letter
    against the current master CV. Corrections made since sending show up here; nothing
    is stored, the audit kept at sending time stays as it was."""
    master = load_master_cv(paths)
    documents: list[dict[str, Any]] = []
    sent_by_version: dict[int, list[int]] = {}
    sent_app_ids: set[int] = set()
    for app in session.exec(select(Application)).all():
        if app.status in NOT_SENT_STATUSES:
            continue
        sent_app_ids.add(app.id)  # type: ignore[arg-type]
        if app.cv_version_id:
            sent_by_version.setdefault(app.cv_version_id, []).append(app.id)  # type: ignore[arg-type]
    versions = session.exec(select(CvVersion).order_by(col(CvVersion.id))).all()
    for version in versions:
        if version.locked_at is None and version.id not in sent_by_version:
            continue
        report, source = _audit_cv(version, master, today)
        documents.append(
            {
                "kind": "cv",
                "id": version.id,
                "label": version.label,
                "applications": sent_by_version.get(version.id, []),  # type: ignore[arg-type]
                "locked_at": version.locked_at,
                "status_when_sent": version.audit_status,
                "status_now": report.status,
                "file": source,
                "findings": [f.to_dict() for f in report.findings],
            }
        )
    offers_by_app = {a.id: a.offer_id for a in session.exec(select(Application)).all()}
    for letter in list_letters(paths):
        app_id = letter.get("application_id")
        if not letter.get("locked_at") and app_id not in sent_app_ids:
            continue
        source = (letter.get("files") or {}).get("body") or (letter.get("files") or {}).get("txt")
        if not source or not Path(source).is_file():
            documents.append({"kind": "letter", "application_id": app_id, "number": letter.get("number"), "status_now": "missing"})
            continue
        offer = session.get(Offer, offers_by_app.get(app_id)) if offers_by_app.get(app_id) else None
        report = _audit_letter_text(Path(source).read_text(encoding="utf-8"), master, _company_terms(session, offer), today, source)
        documents.append(
            {
                "kind": "letter",
                "application_id": app_id,
                "number": letter.get("number"),
                "locked_at": letter.get("locked_at"),
                "status_when_sent": letter.get("audit_status"),
                "status_now": report.status,
                "file": source,
                "findings": [f.to_dict() for f in report.findings],
            }
        )
    flagged = [d for d in documents if d.get("status_now") in ("flagged", "missing")]
    return {
        "master_sha256": master.sha256,
        "checked": len(documents),
        "flagged": len(flagged),
        "documents": documents,
    }
