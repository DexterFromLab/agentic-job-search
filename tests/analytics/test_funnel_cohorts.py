"""Funnel and cohort math on the synthetic search described in conftest.py."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from ajs.analytics.cohorts import cohort_bounds, cohort_label, split_mature
from ajs.analytics.data import load_dataset, title_level
from ajs.analytics.report import build_report


@pytest.fixture
def report(session, profile, search, now):
    return build_report(session, now=now, profile=profile)


def test_totals_exclude_drafts(report):
    assert report["totals"] == {
        "applications": 15,
        "drafts_not_counted": 2,
        "sent": 13,
        "in_mature_cohorts": 9,
        "in_young_cohorts": 4,
        "first_sent": report["totals"]["first_sent"],
        "last_sent": report["totals"]["last_sent"],
    }


def test_mature_funnel(report):
    m = report["mature"]
    assert m["sent"] == 9
    assert m["responded"]["count"] == 5 and m["responded"]["rate"] == pytest.approx(5 / 9, abs=1e-4)
    assert {k: v["count"] for k, v in m["outcomes"].items()} == {"positive": 3, "rejected": 1, "other_response": 1, "silent": 4}
    assert sum(v["count"] for v in m["outcomes"].values()) == m["sent"]
    assert m["rejected_any_stage"] == 2  # a1, and a2 after its screening
    assert m["withdrawn"] == 1 and m["ghosted_status"] == 1
    assert m["median_days_to_first_response"] == 4.0  # 2, 3, 4, 5, 10
    assert m["responses_with_timing"] == 5
    assert (m["answered_within"]["eligible"], m["answered_within"]["count"]) == (9, 4)
    assert m["responded"]["ci95"] == [0.2667, 0.8112]
    stages = {s["stage"]: s["count"] for s in m["stages"]}
    assert stages == {"applied": 9, "responded": 5, "screening": 3, "technical": 0, "final": 0, "offer": 0}


def test_all_sent_funnel(report):
    a = report["all_sent"]
    assert a["sent"] == 13
    assert a["responded"]["count"] == 6
    assert a["outcomes"]["silent"]["count"] == 7 and a["outcomes"]["rejected"]["count"] == 2
    assert a["median_days_to_first_response"] == 3.5  # 1, 2, 3, 4, 5, 10
    # c1-c3 are 3 days old: they cannot be judged on "answered within 7 days" yet.
    assert (a["answered_within"]["eligible"], a["answered_within"]["count"]) == (10, 4)


def test_cohorts(report):
    rows = {c["cohort"]: c for c in report["cohorts"]}
    assert list(rows) == ["2026-W47", "2026-W48", "2026-W49", "2026-W50"]
    assert [rows[k]["mature"] for k in rows] == [True, True, False, False]
    w47, w50 = rows["2026-W47"], rows["2026-W50"]
    assert (w47["sent"], w47["responded"], w47["positive"], w47["rejected"], w47["silent"]) == (5, 3, 1, 1, 2)
    assert (w50["sent"], w50["responded"], w50["rejected"], w50["silent"]) == (3, 1, 1, 2)
    assert w47["start"] == "2026-11-16" and w47["end"] == "2026-11-22"


def test_maturity_parameters(session, profile, search, now):
    everything = build_report(session, now=now, profile=profile, min_age_days=0)
    assert everything["totals"]["in_mature_cohorts"] == 13
    none = build_report(session, now=now, profile=profile, min_age_days=31)
    assert none["totals"]["in_mature_cohorts"] == 0
    assert any("No cohort is 31+ days old" in w for w in none["warnings"])
    assert none["mature"]["sent"] == 0 and none["mature"]["responded"]["rate"] is None


def test_within_days_window(session, profile, search, now):
    wide = build_report(session, now=now, profile=profile, within_days=10)
    assert wide["mature"]["answered_within"]["count"] == 5  # b1 answered on day 10


def test_cohort_level_maturity_not_per_application(session, profile, search, now):
    """d1 is exactly 10 days old, but its week (ending the next midnight) is not complete 10 days ago."""
    dataset = load_dataset(session, now=now, profile=profile)
    d1 = next(r for r in dataset.records if r.id == search["d1"])
    assert d1.age_days == 10
    mature, young = split_mature(dataset.records, now=now, min_age_days=10)
    assert d1 in young
    mature, young = split_mature(dataset.records, now=now, min_age_days=9)
    assert d1 in mature


def test_cohort_helpers():
    assert cohort_bounds(date(2026, 11, 26)) == (date(2026, 11, 23), date(2026, 11, 30))
    assert cohort_label(date(2026, 11, 23)) == "2026-W48"
    assert cohort_label(date(2026, 11, 23), 1) == "2026-11-23"
    start, end = cohort_bounds(date(2026, 11, 26), 14)
    assert (end - start).days == 14 and start <= date(2026, 11, 26) < end
    assert cohort_label(start, 14).count("..") == 1
    with pytest.raises(ValueError):
        cohort_bounds(date(2026, 11, 26), 0)


def test_empty_database(session, profile, now):
    report = build_report(session, now=now, profile=profile)
    assert report["totals"]["sent"] == 0
    assert report["warnings"] == ["No sent applications yet: there is nothing to measure."]
    assert report["cohorts"] == []


def test_naive_now_is_local_time(session, profile, search, now):
    naive = datetime(2026, 12, 16, 12, 0)
    assert build_report(session, now=naive, profile=profile)["totals"] == build_report(session, now=now, profile=profile)["totals"]


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Staff Software Engineer", "principal/staff"),
        ("Team Lead Backend", "lead/head/architect"),
        ("Senior Accountant", "senior"),
        ("Starszy Księgowy", "senior"),
        ("Werkstudent Controlling", "junior/entry"),
        ("Latest Tech QA Tester", "no level in title"),  # no word-boundary false positives
        ("Engineering Manager", "manager/director"),
        (None, "no level in title"),
    ],
)
def test_title_level(title, level):
    assert title_level(title) == level
