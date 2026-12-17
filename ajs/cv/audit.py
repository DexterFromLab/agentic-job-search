"""Claim audit of any document text against the master CV.

Works on a CV, a cover letter, a recruiter message or a form answer: every
sentence is checked for technologies, numbers, dates, years-of-experience
claims, certificates and language levels that the master CV does not support,
for unconfirmed facts, for topics on the master CV's ``do_not_mention`` list,
for contact details that differ from the master CV, and for risky phrases
(built-in defaults plus the user's own list).

Status mapping for ``cv_versions.audit_status``: ``flagged`` when there is any
error or needs_confirmation finding, otherwise ``clean`` (warnings are listed
for review but do not flag the document).
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .claims import ClaimChecker, ClaimContext, Scope, fold, split_sentences
from .importer import extract_text
from .issues import ERROR, NEEDS_CONFIRMATION, WARNING, Issue, count_by_severity, dedupe, sort_issues
from .schema import MasterCV, avoided_mentions

_WORD = re.compile(r"[^\W\d_]{4,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w+])\+?\d[\d \-()]{7,}\d")


@dataclass
class AuditReport:
    findings: list[Issue] = field(default_factory=list)
    sentences_checked: int = 0
    source: str = "text"

    @property
    def status(self) -> str:
        return "flagged" if any(f.severity in (ERROR, NEEDS_CONFIRMATION) for f in self.findings) else "clean"

    @property
    def counts(self) -> dict[str, int]:
        return count_by_severity(self.findings)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "source": self.source,
            "sentences_checked": self.sentences_checked,
            "counts": self.counts,
            "findings": [f.to_dict() for f in self.findings],
        }

    def render(self) -> str:
        lines = [f"audit: {self.status} ({', '.join(f'{v} {k}' for k, v in self.counts.items() if v) or 'no findings'})"]
        for f in self.findings:
            lines.append(f"- {f.severity}: {f.code}: {f.message}")
            if f.sentence:
                lines.append(f"    \"{f.sentence}\"")
        return "\n".join(lines)


def _tokens(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def audit_text(
    text: str,
    master: MasterCV,
    *,
    risky_phrases: Iterable | None = None,
    include_default_phrases: bool = True,
    allow_unconfirmed: bool = False,
    used_fact_ids: Iterable[str] | None = None,
    allowed_numbers: Iterable[str] = (),
    allowed_terms: Iterable[str] = (),
    today: _dt.date | None = None,
    source: str = "text",
) -> AuditReport:
    """Audit ``text`` against ``master``.

    risky_phrases: extra phrases to avoid (strings or {phrase, reason, severity}).
    used_fact_ids: fact ids the document was built from (e.g. a CV variant); unconfirmed ones are reported.
    allowed_numbers / allowed_terms: values that are not claims about the candidate
    (salary expectation, offer reference, the company's product name).
    """
    ctx = ClaimContext(master, today)
    checker = ClaimChecker(
        ctx,
        allow_unconfirmed=allow_unconfirmed,
        risky_phrases=risky_phrases,
        include_default_phrases=include_default_phrases,
        allowed_numbers=allowed_numbers,
        allowed_terms=allowed_terms,
    )
    sev_unconfirmed = NEEDS_CONFIRMATION if allow_unconfirmed else ERROR
    sentences = split_sentences(text)
    findings: list[Issue] = []
    scope = Scope(role="text")
    for s in sentences:
        findings += checker.check(s, scope)

    # facts the document was generated from
    for fid in used_fact_ids or ():
        if master.fact(fid) is None:
            findings.append(Issue(ERROR, "unknown_id", f"document uses '{fid}', which is not in the master CV", fact_id=fid))
        elif not master.is_confirmed(fid):
            findings.append(Issue(sev_unconfirmed, "unconfirmed_fact", f"document uses unconfirmed fact '{fid}'", fact_id=fid))

    # text that looks like an unconfirmed fact
    unconfirmed = [f for f in master.facts.values() if f.kind in ("bullet", "summary") and not master.is_confirmed(f.id)]
    for fact in unconfirmed:
        ft = _tokens(fact.obj.text)
        if len(ft) < 4:
            continue
        for s in sentences:
            st = _tokens(s)
            if len(ft & st) / len(ft) >= 0.6:
                findings.append(Issue(sev_unconfirmed, "unconfirmed_fact", f"sentence matches unconfirmed fact '{fact.id}'", fact_id=fact.id, sentence=s))
    for exp in master.experience:
        if master.is_confirmed(exp.id) or len(exp.org) < 3:
            continue
        for s in sentences:
            if re.search(r"(?<![\w])" + re.escape(fold(exp.org)) + r"(?![\w])", fold(s)):
                findings.append(Issue(sev_unconfirmed, "unconfirmed_fact", f"mentions '{exp.org}' from unconfirmed role '{exp.id}'", fact_id=exp.id, sentence=s, term=exp.org))

    # topics the candidate does not want in any document
    for s in sentences:
        for avoid in avoided_mentions(s, master):
            why = f" ({avoid.reason})" if avoid.reason else ""
            findings.append(Issue(ERROR, "do_not_mention", f"mentions '{avoid.phrase}', which the candidate does not want in any document{why}", sentence=s, term=avoid.phrase))

    # contact details must match the master CV (autofill and old drafts drift)
    person = master.person
    for s in sentences:
        for email in _EMAIL.findall(s):
            if person.email and email.lower() != person.email.lower():
                findings.append(Issue(WARNING, "contact_mismatch", f"e-mail '{email}' differs from the master CV", sentence=s, term=email))
        if person.phone:
            own = re.sub(r"\D", "", person.phone)
            for ph in _PHONE.findall(s):
                digits = re.sub(r"\D", "", ph)
                if len(digits) >= 9 and digits != own and not own.endswith(digits) and not digits.endswith(own):
                    findings.append(Issue(WARNING, "contact_mismatch", f"phone '{ph.strip()}' differs from the master CV", sentence=s, term=ph.strip()))

    return AuditReport(sort_issues(dedupe(findings)), len(sentences), source)


def audit_file(path: str | Path, master: MasterCV, **kwargs) -> AuditReport:
    """Audit a file (pdf, docx, odt, txt, md, html) — e.g. the exact PDF that was sent."""
    extracted = extract_text(path)
    report = audit_text(extracted.text, master, source=str(path), **kwargs)
    for w in extracted.warnings:
        report.findings.append(Issue(WARNING, "extraction", w))
    return report


def audit_resolved(resolved, master: MasterCV, **kwargs) -> AuditReport:
    """Audit a resolved CV variant (its plain-text rendering plus the facts it uses)."""
    from .render import render_text

    kwargs.setdefault("used_fact_ids", resolved.fact_ids)
    kwargs.setdefault("allow_unconfirmed", bool(resolved.spec.get("allow_unconfirmed", False)))
    return audit_text(render_text(resolved), master, source="resolved", **kwargs)
