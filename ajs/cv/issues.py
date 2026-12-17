"""Validation and audit findings shared by every CV module."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

# Ordered from most to least severe.
ERROR = "error"
NEEDS_CONFIRMATION = "needs_confirmation"
WARNING = "warning"
INFO = "info"
SEVERITIES = (ERROR, NEEDS_CONFIRMATION, WARNING, INFO)


@dataclass(frozen=True)
class Issue:
    """One finding.

    ``severity``: error (blocks), needs_confirmation (allowed only after the user
    confirms the fact), warning (review), info.
    ``code``: stable machine-readable identifier, e.g. ``unsupported_technology``.
    ``path``: location in the master CV or variant spec, e.g. ``experience[0].bullets[1]``.
    ``sentence``: exact sentence of the checked text (claim checks and audits).
    ``term``: the token that triggered the finding (technology, number, phrase...).
    """

    severity: str
    code: str
    message: str
    path: str = ""
    fact_id: str | None = None
    sentence: str | None = None
    term: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}

    def render(self) -> str:
        where = f" [{self.path}]" if self.path else ""
        return f"{self.severity.upper():<18} {self.code}{where}: {self.message}"


def has_errors(issues: Iterable[Issue]) -> bool:
    return any(i.severity == ERROR for i in issues)


def needs_confirmation(issues: Iterable[Issue]) -> bool:
    return any(i.severity == NEEDS_CONFIRMATION for i in issues)


def count_by_severity(issues: Iterable[Issue]) -> dict[str, int]:
    counts = {s: 0 for s in SEVERITIES}
    for i in issues:
        counts[i.severity] = counts.get(i.severity, 0) + 1
    return counts


def sort_issues(issues: Iterable[Issue]) -> list[Issue]:
    rank = {s: n for n, s in enumerate(SEVERITIES)}
    return sorted(issues, key=lambda i: rank.get(i.severity, len(rank)))


def dedupe(issues: Iterable[Issue]) -> list[Issue]:
    seen: set[tuple] = set()
    out: list[Issue] = []
    for i in issues:
        key = (i.severity, i.code, i.path, i.fact_id, i.sentence, (i.term or "").lower())
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out
