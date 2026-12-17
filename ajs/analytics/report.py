"""Search report: funnel, cohorts and segments, with plain-language caveats.

Read-only: it uses a database session but never writes. The same dictionary feeds
``ajs report metrics|segments --json``, the terminal text and the Markdown export.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlmodel import Session

from ..timeutil import to_local
from .cohorts import build_cohorts, split_mature
from .data import load_dataset
from .funnel import summarize
from .segments import DEFAULT_DIMENSIONS, DOWNGRADE_N, SMALL_N, segment_report
from .stats import interval_text, pct

FEW_MATURE = 30

OUTCOME_LABELS = {
    "positive": "Positive (screening or later)",
    "rejected": "Rejected without an interview",
    "other_response": "Other reply",
    "silent": "No reply",
}


def caveats(min_age_days: int, small_n: int) -> list[dict[str, str]]:
    return [
        {
            "id": "correlation",
            "text": "These numbers show what happened together, not why. Segments differ in many ways at once "
            "(role, employer, timing, CV version, how well the offer fitted), so a difference between two segments "
            "does not show what caused it.",
        },
        {
            "id": "small_numbers",
            "text": f"Small numbers swing a lot: with 10 applications one reply moves the rate by 10 points. "
            f"Ranges are 95% Wilson intervals; segments with fewer than {small_n} applications are marked "
            "'too small to compare'. Overlapping ranges mean the data cannot tell the segments apart.",
        },
        {
            "id": "silence",
            "text": f"Silence is not a final answer. Rates use only cohorts sent at least {min_age_days} days ago; newer "
            "applications are shown separately. A reply counts only when it was recorded (status change, e-mail "
            "or interview): an unrecorded reply looks like silence.",
        },
        {
            "id": "survivorship",
            "text": "Unanswered applications stay in every denominator. Looking only at applications that got an "
            "answer, or dropping old silent ones, would make every rate look better than it is. Drafts are not "
            "counted because they were never sent.",
        },
    ]


def build_report(
    session: Session,
    *,
    now: datetime | None = None,
    profile: dict[str, Any] | None = None,
    cohort_days: int = 7,
    min_age_days: int = 14,
    within_days: int = 7,
    dimensions: Iterable[str] = DEFAULT_DIMENSIONS,
    small_n: int = SMALL_N,
    downgrade_n: int = DOWNGRADE_N,
) -> dict[str, Any]:
    if cohort_days < 1 or within_days < 1 or min_age_days < 0:
        raise ValueError("cohort_days and within_days must be at least 1, min_age_days at least 0")
    dataset = load_dataset(session, now=now, profile=profile)
    records = dataset.records
    mature, young = split_mature(records, now=dataset.now, cohort_days=cohort_days, min_age_days=min_age_days)
    warnings = []
    if not records:
        warnings.append("No sent applications yet: there is nothing to measure.")
    elif not mature:
        warnings.append(f"No cohort is {min_age_days}+ days old yet: rates below would mostly measure waiting time.")
    elif len(mature) < FEW_MATURE:
        warnings.append(f"Only {len(mature)} applications are in mature cohorts: treat every rate as a rough hint.")
    return {
        "generated_at": dataset.now,
        "parameters": {
            "cohort_days": cohort_days,
            "min_age_days": min_age_days,
            "within_days": within_days,
            "small_n": small_n,
            "downgrade_n": downgrade_n,
        },
        "totals": {
            "applications": dataset.applications_total,
            "drafts_not_counted": dataset.drafts,
            "sent": len(records),
            "in_mature_cohorts": len(mature),
            "in_young_cohorts": len(young),
            "first_sent": records[0].applied_at if records else None,
            "last_sent": records[-1].applied_at if records else None,
        },
        "mature": summarize(mature, within_days=within_days),
        "all_sent": summarize(records, within_days=within_days),
        "cohorts": build_cohorts(records, now=dataset.now, cohort_days=cohort_days, min_age_days=min_age_days),
        "segments": segment_report(mature, dimensions, small_n=small_n, downgrade_n=downgrade_n),
        "warnings": warnings,
        "caveats": caveats(min_age_days, small_n),
    }


# ------------------------------------------------------------------ rendering


def _funnel_lines(summary: dict[str, Any], bullet: str = "  ") -> list[str]:
    n = summary["sent"]
    if not n:
        return [f"{bullet}(no applications)"]
    resp = summary["responded"]
    lines = [f"{bullet}Any reply: {resp['count']} of {n} ({pct(resp['rate'])}, range {interval_text(resp['ci95'])})"]
    for name, text in OUTCOME_LABELS.items():
        item = summary["outcomes"][name]
        extra = f", range {interval_text(item['ci95'])}" if name == "positive" else ""
        lines.append(f"{bullet}{text}: {item['count']} ({pct(item['rate'])}{extra})")
    median = summary["median_days_to_first_response"]
    if median is not None:
        lines.append(f"{bullet}Median days to the first reply: {median:g} (from {summary['responses_with_timing']} replies)")
    within = summary["answered_within"]
    if within["eligible"]:
        lines.append(
            f"{bullet}Answered within {within['days']} days: {within['count']} of {within['eligible']} "
            f"({pct(within['rate'])}, range {interval_text(within['ci95'])})"
        )
    return lines


def _cohort_rows(report: dict[str, Any]) -> list[list[Any]]:
    return [
        [c["cohort"], c["sent"], c["responded"], c["positive"], c["rejected"], c["silent"], pct(c["response_rate"]),
         "yes" if c["mature"] else "not yet"]
        for c in report["cohorts"]
    ]


COHORT_HEADERS = ["cohort", "sent", "replies", "positive", "rejected", "no reply", "reply rate", "mature"]
SEGMENT_HEADERS = ["segment", "n", "replies", "reply rate (95% range)", "positive", "note"]


def _segment_rows(table: dict[str, Any]) -> list[list[Any]]:
    return [
        [r["label"], r["n"], r["responded"], f"{pct(r['response_rate'])} ({interval_text(r['response_ci95'])})",
         r["positive"], r["note"] or ""]
        for r in table["rows"]
    ]


def render_metrics_text(report: dict[str, Any]) -> str:
    from ..cli._common import table

    p, t = report["parameters"], report["totals"]
    lines = [f"Sent applications: {t['sent']} (drafts not counted: {t['drafts_not_counted']})."]
    lines += [f"! {w}" for w in report["warnings"]]
    lines += ["", f"Mature cohorts (sent {p['min_age_days']}+ days ago): {t['in_mature_cohorts']} applications"]
    lines += _funnel_lines(report["mature"])
    lines += ["", f"All sent, including {t['in_young_cohorts']} recent ones whose silence is not final:"]
    lines += _funnel_lines(report["all_sent"])
    if report["cohorts"]:
        lines += ["", f"Cohorts ({p['cohort_days']} days):", table(_cohort_rows(report), COHORT_HEADERS)]
    lines += ["", "Read with care:"] + [f"- {c['text']}" for c in report["caveats"]]
    return "\n".join(lines)


def render_segments_text(report: dict[str, Any]) -> str:
    from ..cli._common import table

    seg = report["segments"]
    lines = [
        f"Reply rates by segment, mature cohorts only ({seg['population']} applications sent "
        f"{report['parameters']['min_age_days']}+ days ago)."
    ]
    lines += [f"! {w}" for w in report["warnings"]]
    for tbl in seg["tables"]:
        lines += ["", f"{tbl['description']} [{tbl['dimension']}]"]
        lines.append(table(_segment_rows(tbl), SEGMENT_HEADERS) or "  (no data)")
        if tbl["rows"] and not tbl["comparison_possible"]:
            lines.append(f"  Fewer than two segments have {seg['small_n']}+ applications: nothing to compare yet.")
    lines += ["", "Read with care:"] + [f"- {c['text']}" for c in report["caveats"]]
    return "\n".join(lines)


def _md_table(rows: list[list[Any]], headers: list[str]) -> str:
    def cell(value: Any) -> str:
        return ("-" if value is None or value == "" else str(value)).replace("|", "/").replace("\n", " ")

    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(out)


def render_markdown(report: dict[str, Any]) -> str:
    p, t = report["parameters"], report["totals"]
    generated = to_local(report["generated_at"]).strftime("%Y-%m-%d %H:%M")
    first = to_local(t["first_sent"]).date().isoformat() if t["first_sent"] else "-"
    last = to_local(t["last_sent"]).date().isoformat() if t["last_sent"] else "-"
    lines = [
        "# Job search report",
        "",
        f"Generated {generated}. Applications sent: {t['sent']} ({first} to {last}); drafts not counted: "
        f"{t['drafts_not_counted']}. Rates use cohorts of {p['cohort_days']} days sent at least "
        f"{p['min_age_days']} days ago ({t['in_mature_cohorts']} applications).",
        "",
    ]
    if report["warnings"]:
        lines += [f"> {w}" for w in report["warnings"]] + [""]
    lines += ["## Funnel (mature cohorts)", ""] + _funnel_lines(report["mature"], bullet="- ")
    lines += ["", f"## All sent applications (including {t['in_young_cohorts']} recent ones)", ""]
    lines += _funnel_lines(report["all_sent"], bullet="- ")
    stages = report["mature"]["stages"]
    if report["mature"]["sent"]:
        lines += ["", "Stages reached (mature cohorts):", "", _md_table([[s["label"], s["count"]] for s in stages], ["stage", "applications"])]
    lines += ["", "## Cohorts", ""]
    lines.append(_md_table(_cohort_rows(report), COHORT_HEADERS) if report["cohorts"] else "No sent applications yet.")
    seg = report["segments"]
    lines += ["", "## Segments (mature cohorts)", ""]
    lines.append(
        f"Each row: applications, replies, reply rate with a 95% range, positive outcomes. Fewer than {seg['small_n']} "
        f"applications = too small to compare. {seg['downgrade_n']}+ applications and no reply = a signal to lower "
        "priority, not proof."
    )
    for tbl in seg["tables"]:
        lines += ["", f"### {tbl['description']}", ""]
        lines.append(_md_table(_segment_rows(tbl), SEGMENT_HEADERS) if tbl["rows"] else "No data.")
    lines += ["", "## Read with care", ""] + [f"- {c['text']}" for c in report["caveats"]] + [""]
    return "\n".join(lines)
