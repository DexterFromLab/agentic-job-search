"""Offer list sorting (pure functions) and the sort links in the table header."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ajs.web.offer_sort import SORT_OPTIONS, header_links, normalize_sort, sort_briefs

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


def brief(id_, posted=None, found=0, low=None, high=None, grade=None, score=None):
    return {
        "id": id_,
        "posted_at": NOW - timedelta(days=posted) if posted is not None else None,
        "found_at": NOW - timedelta(days=found),
        "salary_monthly_min": low,
        "salary_monthly_max": high,
        "latest_grade": grade,
        "latest_score": score,
    }


OFFERS = [
    brief(1, posted=10, found=0, low=5000, high=6000),
    brief(2, posted=None, found=3, grade="A", score=70),  # no publication date, no salary
    brief(3, posted=1, found=1, low=5500, high=None, grade="B", score=95),  # lower bound only
    brief(4, posted=5, found=2, low=4000, high=8000, grade="A", score=88),
]


def ids(sort):
    return [b["id"] for b in sort_briefs(OFFERS, sort)]


def test_web_date_sorts_use_found_date_when_publication_date_is_missing():
    assert ids("posted_desc") == [3, 2, 4, 1]
    assert ids("posted_asc") == [1, 4, 2, 3]
    assert ids("found_desc") == [1, 3, 4, 2]
    assert ids("found_asc") == [2, 4, 3, 1]


def test_web_salary_sorts_put_offers_without_salary_last_in_both_directions():
    assert ids("salary_max_desc") == [4, 1, 3, 2]
    assert ids("salary_max_asc") == [3, 1, 4, 2]
    assert ids("salary_min_desc") == [3, 1, 4, 2]
    assert ids("salary_min_asc") == [4, 1, 3, 2]


def test_web_grade_sort_ranks_grade_first_then_score():
    assert ids("grade") == [4, 2, 3, 1]


def test_web_unknown_and_legacy_sort_values():
    assert normalize_sort(None) == "posted_desc"
    assert normalize_sort("bogus") == "posted_desc"
    assert normalize_sort("salary") == "salary_max_desc"
    assert normalize_sort("found") == "found_desc"
    assert normalize_sort("score") == "grade"


def test_web_header_links_toggle_direction_and_keep_filters():
    links = header_links({"category": "robotics", "q": None, "sort": "salary_max_desc"}, "salary_max_desc")
    assert links["salary"]["arrow"] == "▼"
    assert links["salary"]["url"] == "/offers?category=robotics&sort=salary_max_asc"
    assert links["posted"]["url"] == "/offers?category=robotics&sort=posted_desc"
    assert header_links({}, "salary_min_asc")["salary"]["arrow"] == "from ▲"


def test_web_offers_page_renders_every_sort_option(seeded, client):
    for sort in SORT_OPTIONS:
        response = client.get(f"/offers?sort={sort}")
        assert response.status_code == 200, sort
        assert "Salary per month" in response.text
        assert "Robotics Integration Engineer" in response.text
