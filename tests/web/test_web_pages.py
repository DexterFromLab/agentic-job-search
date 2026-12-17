"""Dashboard pages: empty states, seeded data, safety rules (host, approvals, markdown)."""

from __future__ import annotations

from datetime import timedelta

import pytest

EMPTY_PAGES = {
    "/": "find jobs for me",
    "/offers": "No offers yet",
    "/evaluations": "No offers evaluated yet",
    "/applications": "No applications yet",
    "/decisions": "Nothing is waiting for you",
    "/followups": "Nothing to follow up on right now",
    "/companies": "No companies yet",
    "/recruiters": "No recruiters yet",
    "/categories": "No offers with a category yet",
    "/metrics": "Charts appear after you send your first application",
    "/rules": "No rules yet",
    "/profile": "Your profile",
}


@pytest.mark.parametrize("path,hint", EMPTY_PAGES.items())
def test_web_every_page_renders_empty_with_a_hint(client, path, hint):
    response = client.get(path)
    assert response.status_code == 200, path
    assert hint in response.text, path
    assert "curl" not in response.text.lower()


def test_web_missing_profile_shows_setup_banner(client, home):
    home.profile_file.unlink()
    for path in ("/", "/profile"):
        page = client.get(path)
        assert page.status_code == 200
        assert "help me set up my job search" in page.text


def test_web_profile_page_shows_values_and_validation_errors(client, home):
    page = client.get("/profile").text
    assert "Alex Example" in page and "Robotics Engineer" in page and "on-call duty" in page
    assert "Min grade to apply" in page and "Standard answers" in page
    home.profile_file.write_text(
        home.profile_file.read_text(encoding="utf-8").replace("followup_after_days: 10", "followup_after_days: soon"),
        encoding="utf-8",
    )
    page = client.get("/profile")
    assert page.status_code == 200
    assert "The profile file has problems" in page.text and "followup_after_days" in page.text


def test_web_pages_with_seeded_data(client, seeded):
    expected = {
        "/": ["Robotics Integration Engineer", "Apply to Acme Robotics now or after the interview?", "Reviewed new offers"],
        "/offers": ["Robotics Integration Engineer", "Acme Robotics", "Example Talent Partners"],
        f"/offers/{seeded['offer']}": ["Salary range published", "High team turnover", "ROS 2 and simulation experience", "Sam Example"],
        "/evaluations": ["Robotics Integration Engineer", "No Gazebo plugin work yet"],
        "/companies": ["Acme Robotics", "warehouse robotics"],
        f"/companies/{seeded['company']}": ["Series A", "High team turnover", "Robotics Integration Engineer"],
        "/categories": ["robotics", "ROS 2", "simulation"],
        "/recruiters": ["Sam Example", "Example Talent Partners"],
        f"/recruiters/{seeded['recruiter']}": ["direct and quick", "Phone call from the recruiter"],
        "/applications": ["Robotics Integration Engineer", "Phone call from the recruiter"],
        f"/applications/{seeded['application']}": ["CTO and robotics lead", "robotics-v1", "Follow up with the recruiter"],
        "/metrics": ["How far applications got", "By where the offer was found"],
        "/decisions": ["Apply to Acme Robotics now or after the interview?", "After the interview"],
        "/rules": ["Prefer remote roles in robotics", "Said during onboarding"],
        "/followups": ["Follow-ups"],
    }
    for path, needles in expected.items():
        response = client.get(path)
        assert response.status_code == 200, path
        for needle in needles:
            assert needle in response.text, (path, needle)


def test_web_money_shows_currency_and_time_zone_is_relative_to_you(client, seeded):
    detail = client.get(f"/offers/{seeded['offer']}").text
    assert "EUR/hour" in detail  # salary as published
    assert "10 080–13 440 EUR" in detail  # 60-80 EUR per hour x 168 h
    assert "same as your time" in detail
    assert "10 080–13 440 EUR" in client.get("/offers").text


def test_web_offer_grade_badge_and_blockers(client, api, seeded):
    api.post(
        "/api/evaluations",
        {"offer_id": seeded["offer"], "grade": "X", "score": 10, "reasons": "On-call", "hard_blockers": ["Requires on-call duty"]},
    )
    page = client.get(f"/offers/{seeded['offer']}").text
    assert "Requires on-call duty" in page and "Not possible" in page
    assert "Earlier evaluations (1)" in page


def test_web_missing_records_show_not_found(client):
    for path in ("/offers/999", "/companies/999", "/recruiters/999", "/applications/999"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "does not exist" in response.text


def test_web_markdown_does_not_render_raw_html(client, api, seeded):
    api.post(
        "/api/research-notes",
        {"company_id": seeded["company"], "kind": "other", "content": "<script>alert(1)</script> **bold**"},
    )
    page = client.get(f"/companies/{seeded['company']}").text
    assert "<script>alert(1)</script>" not in page
    assert "<strong>bold</strong>" in page


def test_web_rules_page_shows_history_supersedes_and_review_due(client, session, seeded):
    from ajs.services import rules
    from ajs.timeutil import now_utc

    new = rules.supersede_rule(session, seeded["rule"], text="Prefer remote or hybrid roles in robotics", reason="Changed mind")
    due = rules.add_rule(session, kind="policy", text="Skip offers without a salary", review_at=now_utc() - timedelta(days=1))
    session.commit()
    page = client.get("/rules").text
    assert "Prefer remote or hybrid roles in robotics" in page
    assert f'href="#rule-{seeded["rule"]}"' in page  # the new rule links to the one it replaces
    assert f'href="#rule-{new.id}"' in page  # the old rule links to its replacement
    assert "review due" in page and "Skip offers without a salary" in page
    assert due.id is not None


def test_web_company_group_name_is_shown(client, api):
    company = api.post("/api/companies", {"name": "Acme Robotics Labs", "group_name": "Acme Group"})
    assert "part of Acme Group" in client.get("/companies").text
    assert "Acme Group" in client.get(f"/companies/{company['id']}").text


def test_web_home_shows_waiting_decisions_and_nav_badge(client, seeded):
    page = client.get("/").text
    assert "Waiting for you: 1 decision" in page
    assert 'title="Waiting for your answer">1<' in page


def test_web_no_approval_route_or_nav_without_module(client, seeded):
    assert client.post("/approvals/1/approve").status_code in (404, 405)
    assert client.post("/approvals/1/approve", headers={"HX-Request": "true"}).status_code in (404, 405)
    if "ajs.web.approvals" not in client.app.state.optional_routers:
        assert 'href="/approvals"' not in client.get("/").text


def test_web_approvals_nav_appears_only_when_module_is_present(client):
    client.app.state.optional_routers = ["ajs.web.approvals"]
    page = client.get("/").text
    assert 'href="/approvals"' in page
    assert page.index('href="/decisions"') < page.index('href="/approvals"')


def test_web_only_local_hosts_allowed(client):
    assert client.get("/", headers={"host": "evil.example.com"}).status_code == 400
    assert client.get("/", headers={"host": "localhost"}).status_code == 200
    assert client.get("/", headers={"host": "127.0.0.1"}).status_code == 200


def test_web_static_files_are_served(client):
    for path in ("/static/app.css", "/static/app.js", "/static/vendor/htmx.min.js", "/static/vendor/pico.min.css"):
        assert client.get(path).status_code == 200, path
