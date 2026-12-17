"""Segments: counts, Wilson intervals, 'too small to compare', and the R17 downgrade signal."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ajs.analytics.data import AppRecord
from ajs.analytics.report import build_report
from ajs.analytics.segments import DIMENSIONS, check_dimensions, segment_report, segment_table
from ajs.analytics.stats import wilson_interval


def rec(i: int, *, responded: bool = False, positive: bool = False, **attrs) -> AppRecord:
    outcome = "positive" if positive else ("other_response" if responded else "silent")
    return AppRecord(
        id=i, status="applied", applied_at=datetime(2026, 11, 2, tzinfo=timezone.utc), age_days=40,
        responded=responded or positive, positive=positive, rejected=False, outcome=outcome, stage=1,
        days_to_first_response=None, attrs=attrs,
    )


def records() -> list[AppRecord]:
    out = [rec(i, country="US") for i in range(16)]  # 16 silent
    out += [rec(100 + i, country="DE", responded=i < 3, positive=i == 0) for i in range(12)]
    out += [rec(200 + i, country="PL", responded=True) for i in range(4)]
    out += [rec(300, country=None)]
    return out


def test_counts_rates_and_intervals():
    table = segment_table(records(), "country")
    rows = {r["key"]: r for r in table["rows"]}
    assert [r["key"] for r in table["rows"]] == ["US", "DE", "PL", None]  # by size
    de = rows["DE"]
    assert (de["n"], de["responded"], de["positive"], de["silent"]) == (12, 3, 1, 9)
    assert de["response_rate"] == 0.25 and de["response_ci95"] == [0.0889, 0.5323]
    assert de["note"] is None and not de["too_small"]
    assert rows[None]["label"] == "not given"


def test_small_segments_are_marked():
    rows = {r["key"]: r for r in segment_table(records(), "country")["rows"]}
    assert rows["PL"]["too_small"] and rows["PL"]["note"] == "too small to compare"
    assert rows["PL"]["response_rate"] == 1.0  # shown, but flagged
    assert rows["PL"]["response_ci95"] == [0.5101, 1.0]


def test_r17_downgrade_signal():
    rows = {r["key"]: r for r in segment_table(records(), "country")["rows"]}
    assert rows["US"]["responded"] == 0
    assert "no reply from 16 mature applications" in rows["US"]["note"] and "not proof" in rows["US"]["note"]
    fewer = segment_table(records()[2:], "country")  # 14 US applications: below the threshold
    assert {r["key"]: r for r in fewer["rows"]}["US"]["note"] is None


def test_comparison_possible_needs_two_large_segments():
    assert segment_table(records(), "country")["comparison_possible"] is True
    assert segment_table(records()[:16], "country")["comparison_possible"] is False


def test_labels_from_vocabulary():
    rows = segment_table([rec(1, source="greenhouse"), rec(2, source="job_board")], "source")["rows"]
    assert {r["label"] for r in rows} == {"Greenhouse", "Job board"}


def test_unknown_dimension():
    with pytest.raises(ValueError, match="unknown segment"):
        check_dimensions(["country", "zodiac"])
    assert set(DIMENSIONS) >= {"country", "remote_mode", "seniority", "source", "company_size", "company_type", "grade",
                               "cv_variant", "cv_track", "language"}


def test_segment_report_on_the_database(session, profile, search, now):
    report = build_report(session, now=now, profile=profile, dimensions=["country", "grade", "cv_variant", "company_size"])
    tables = {t["dimension"]: t for t in report["segments"]["tables"]}
    assert report["segments"]["population"] == 9  # mature cohorts only
    country = {r["key"]: r for r in tables["country"]["rows"]}
    assert (country["DE"]["n"], country["DE"]["responded"], country["DE"]["positive"]) == (5, 3, 1)
    assert (country["PL"]["n"], country["PL"]["responded"], country["PL"]["positive"]) == (4, 2, 2)
    assert all(r["too_small"] for r in tables["country"]["rows"])
    grades = {r["key"]: r["n"] for r in tables["grade"]["rows"]}
    assert grades == {"A": 3, "B": 4, "C": 1, None: 1}
    assert {r["label"]: r["n"] for r in tables["cv_variant"]["rows"]} == {"robotics-v1": 5, "not given": 4}
    assert {r["key"] for r in tables["company_size"]["rows"]} == {"51-200", "1001-5000"}


@pytest.mark.parametrize(
    ("k", "n", "expected"),
    [(0, 10, (0.0, 0.2775)), (5, 10, (0.2366, 0.7634)), (10, 10, (0.7225, 1.0)), (1, 1, (0.2065, 1.0)), (17, 58, (0.1918, 0.4201))],
)
def test_wilson_reference_values(k, n, expected):
    assert wilson_interval(k, n) == expected


def test_wilson_edge_cases():
    assert wilson_interval(0, 0) is None
    with pytest.raises(ValueError):
        wilson_interval(3, 2)
    low, high = wilson_interval(1, 100)
    assert 0 < low < 0.01 < high < 0.06
    assert segment_report([], ["country"])["tables"][0]["rows"] == []
