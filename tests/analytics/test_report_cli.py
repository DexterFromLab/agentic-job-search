"""`ajs report metrics|segments|export` smoke tests (real clock, synthetic data)."""

from __future__ import annotations

import pytest
from sqlmodel import Session


@pytest.fixture
def filled(home, profile, builder):
    from ajs.config import db_url
    from ajs.db import make_engine
    from ajs.timeutil import now_local

    engine = make_engine(db_url(home))
    with Session(engine) as session:
        ids = builder(session, profile, now=now_local())
    engine.dispose()
    return ids


def test_metrics_json(cli, filled):
    result = cli("report", "metrics", "--json")
    assert result.code == 0, result.err
    data = result.json()
    totals = data["totals"]
    assert (totals["sent"], totals["drafts_not_counted"]) == (13, 2)
    assert totals["in_mature_cohorts"] + totals["in_young_cohorts"] == 13
    assert "segments" not in data
    assert {c["id"] for c in data["caveats"]} == {"correlation", "small_numbers", "silence", "survivorship"}
    assert data["parameters"] == {"cohort_days": 7, "min_age_days": 14, "within_days": 7, "small_n": 10, "downgrade_n": 15}


def test_metrics_text_and_parameters(cli, filled):
    from ajs.timeutil import now_local

    result = cli("report", "metrics", "--cohort-days", "14", "--min-age-days", "0")
    assert result.code == 0, result.err
    data = cli("report", "metrics", "--cohort-days", "14", "--min-age-days", "0", "--json").json()
    # Real clock: whether the newest applications are in the current (never complete) cohort depends on the day.
    today = now_local().date().isoformat()
    assert all(c["mature"] == (c["end"] < today) for c in data["cohorts"])
    mature = data["totals"]["in_mature_cohorts"]
    assert mature == sum(c["sent"] for c in data["cohorts"] if c["mature"]) > 0
    assert f"Mature cohorts (sent 0+ days ago): {mature} applications" in result.out
    assert "Cohorts (14 days):" in result.out and "Read with care:" in result.out
    assert cli("report", "metrics", "--cohort-days", "0").code == 1


def test_segments(cli, filled):
    result = cli("report", "segments", "--by", "country,source", "--min-age-days", "0", "--json")
    assert result.code == 0, result.err
    tables = result.json()["segments"]["tables"]
    assert [t["dimension"] for t in tables] == ["country", "source"]
    assert sum(r["n"] for r in tables[0]["rows"]) == result.json()["totals"]["in_mature_cohorts"] > 0
    text = cli("report", "segments", "--by", "country").out
    assert "too small to compare" in text
    bad = cli("report", "segments", "--by", "zodiac")
    assert bad.code == 1 and "unknown segment" in bad.err


def test_export_markdown_and_json(cli, filled, tmp_path):
    md = tmp_path / "out" / "report.md"
    result = cli("report", "export", "--out", str(md), "--json")
    assert result.code == 0, result.err
    text = md.read_text(encoding="utf-8")
    assert text.startswith("# Job search report")
    for heading in ("## Funnel (mature cohorts)", "## Cohorts", "## Segments (mature cohorts)", "## Read with care"):
        assert heading in text
    assert "Acme Robotics" not in text  # aggregates only, no employer names
    js = tmp_path / "report.json"
    assert cli("report", "export", "--out", str(js)).code == 0
    assert '"caveats"' in js.read_text(encoding="utf-8")


def test_export_default_goes_to_drafts(cli, filled, home):
    result = cli("report", "export", "--json")
    assert result.code == 0, result.err
    assert result.json()["out"].startswith(str(home.drafts_dir))


def test_export_refuses_the_repository(cli, filled):
    from ajs.config import REPO_ROOT

    result = cli("report", "export", "--out", str(REPO_ROOT / "report.md"))
    assert result.code == 1 and "inside the product repository" in result.err
    assert not (REPO_ROOT / "report.md").exists()


def test_metrics_on_an_empty_database(cli, home):
    result = cli("report", "metrics", "--json")
    assert result.code == 0, result.err
    assert result.json()["totals"]["sent"] == 0
    assert "No sent applications yet" in cli("report", "metrics").out
