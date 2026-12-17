"""Research notes (`ajs research`), run log (`ajs log`, `ajs inbox checked`) and the brief line."""

import json
from datetime import datetime, timedelta, timezone

from ajs.brief import build_brief, render_brief

RESEARCHER_DOC = {
    "company_name": "Acme Robotics",
    "company_id": None,
    "researched_at": "2026-12-17T10:00:00+01:00",
    "company_fields": {"website": "https://acme.example.com", "industry": "Warehouse robotics", "size_bucket": "51-200",
                       "employees_estimate": 120, "company_type": "product", "group_name": None},
    "notes": [
        {"kind": "news", "title": "Series A", "content": "Raised a Series A round.", "source_url": "https://news.example.org/acme",
         "source_name": "Example News", "published_at": "2026-10-02", "reliability": "high"},
        {"kind": "tech", "title": "Stack", "content": "Python and ROS 2 according to the job ad.", "source_url": "https://jobs.example.com/acme/1",
         "source_name": "Job ad", "reliability": "medium"},
    ],
    "flags": [{"kind": "green", "text": "Salary range published", "source_url": "https://jobs.example.com/acme/1"}],
    "people": [],
    "questions_to_ask": ["How is the team split across time zones?"],
    "not_established": ["Office location"],
    "sources_checked": [{"url": "https://news.example.org/acme", "status": "ok", "fetched_at": "2026-12-17T09:40:00+01:00"}],
    "budget_used": {"web_searches": 2, "fetches": 3},
}


def test_research_add_researcher_document(home, cli, client, tmp_path):
    existing = cli("companies", "add", "--name", "Acme Robotics", "--set", "industry=Robotics", "--json").json()["companies"][0]["id"]
    path = tmp_path / "research.json"
    path.write_text(json.dumps(RESEARCHER_DOC))
    result = cli("research", "add", "--json", str(path))
    assert result.code == 0, result.err
    data = result.json()
    assert data["company_id"] == existing
    assert len(data["stored_note_ids"]) == 2 and len(data["stored_flag_ids"]) == 1
    assert "industry" not in data["company_fields_filled"]  # never overwritten
    assert {"website", "size_bucket", "company_type"} <= set(data["company_fields_filled"])
    company = cli("companies", "show", str(existing), "--json").json()
    assert company["company"]["industry"] == "Robotics" and company["company"]["website"] == "https://acme.example.com"

    notes = cli("research", "list", "--company", str(existing), "--json").json()
    assert {n["title"] for n in notes} == {"Series A", "Stack"}
    series = next(n for n in notes if n["title"] == "Series A")
    assert series["published_at"].startswith("2026-10-02") and series["source_name"] == "Example News"

    again = cli("research", "add", "--json", str(path)).json()
    assert again["stored_note_ids"] == [] and again["duplicate_notes"] == [1, 2] and again["stored_flag_ids"] == []

    page = client.get(f"/companies/{existing}")
    assert page.status_code == 200 and "Series A" in page.text and "published" in page.text


def test_research_add_list_of_notes_and_validation(home, cli):
    offer = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer", "company": "Example Labs"})).json()["offers"][0]["id"]
    notes = [
        {"company": "Example Labs", "kind": "hiring", "title": "Hiring", "content": "Growing the robotics team.", "source_url": "https://example.org/blog"},
        {"offer_id": offer, "kind": "other", "content": "The ad mentions a take-home task.", "reliability": "medium"},
    ]
    result = cli("research", "add", "--json", "-", stdin=json.dumps(notes))
    assert result.code == 0, result.err
    assert len(result.json()["stored_note_ids"]) == 2
    company_id = cli("companies", "list", "--json").json()[0]["id"]
    listed = cli("research", "list", "--company", str(company_id), "--json").json()
    assert len(listed) == 2  # the offer note belongs to the offer's company too
    assert [n["offer_id"] for n in cli("research", "list", "--offer", str(offer), "--json").json()] == [offer]

    bad = [
        {"company": "Example Labs", "kind": "gossip", "content": "x"},
        {"company": "Example Labs", "kind": "news", "content": ""},
        {"offer_id": 999, "content": "x"},
        {"content": "no owner"},
        {"company": "Example Labs", "content": "x", "rating": 5},
        {"company": "Example Labs", "content": "x", "reliability": "certain"},
    ]
    refused = cli("research", "add", "--json", "-", stdin=json.dumps(bad))
    assert refused.code == 1
    details = refused.json()["details"]
    assert len(details) == 6 and all(d.startswith("note #") for d in details)
    good_then_bad = [{"company": "Brand New Co", "content": "fine"}, {"company": "Example Labs", "kind": "gossip", "content": "x"}]
    assert cli("research", "add", "--json", "-", stdin=json.dumps(good_then_bad)).code == 1
    assert len(cli("research", "list", "--json").json()) == 2  # all or nothing
    assert "Brand New Co" not in {c["name"] for c in cli("companies", "list", "--json").json()}
    assert cli("research", "add").code == 1


def test_run_log_and_inbox_checked(home, cli, client):
    added = cli("log", "add", "--kind", "search_scan", "--source", "Example Jobs", "--seen", "40", "--new", "3", "--note", "page 2 blocked", "--json")
    assert added.code == 0, added.err
    assert (added.json()["items_seen"], added.json()["items_new"]) == (40, 3)
    checked = cli("inbox", "checked", "--provider", "gmail", "--json")
    assert checked.code == 0 and checked.json()["kind"] == "mail_check" and checked.json()["items_new"] is None
    assert [r["kind"] for r in cli("log", "list", "--json").json()] == ["mail_check", "search_scan"]
    assert [r["source"] for r in cli("log", "list", "--kind", "search_scan", "--json").json()] == ["Example Jobs"]
    assert cli("log", "add", "--kind", "coffee", "--source", "x").code == 1
    assert cli("log", "add", "--kind", "other", "--source", "x", "--seen", "1", "--new", "2").code == 1
    assert cli("log", "add", "--kind", "other", "--source", "x", "--seen", "-1").code == 1
    assert cli("log", "add", "--kind", "other").code == 1  # source is required
    assert len(client.get("/api/run-log").json()) == 2
    assert client.post("/api/run-log", json={"kind": "other"}).status_code in (404, 405)


def test_brief_shows_last_checks(home, cli):
    brief = render_brief(build_brief(home))
    assert "Routine checks: no mail check recorded yet; no search scan recorded yet." in brief
    finished = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    assert cli("inbox", "checked", "--provider", "gmail").code == 0
    assert cli("log", "add", "--kind", "search_scan", "--source", "Example Jobs", "--finished-at", finished).code == 0
    assert cli("log", "add", "--kind", "liveness_check", "--source", "all offers").code == 0
    brief = render_brief(build_brief(home))
    assert "last mail check 1 min ago (gmail)" in brief
    assert "last search scan 5 h ago (Example Jobs)" in brief
    data = cli("status", "--brief", "--json").json()
    assert data["runs"]["mail_check"]["source"] == "gmail"


def test_brief_tolerates_database_without_run_log(home):
    import sqlite3

    with sqlite3.connect(home.db_file) as connection:
        connection.execute("DROP TABLE run_log")
    data = build_brief(home)
    assert data["runs"] is None and "runs" not in data["unavailable"]
    assert "Routine checks" not in render_brief(data)
