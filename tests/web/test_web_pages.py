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
    "/cv": "No CV facts yet",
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
    assert "Standard answers" in page and "Your settings" in page and "Rules Claude follows" not in page
    # Settings in plain words, not raw keys and values.
    for text in ("Who sends applications", "I send every application myself", "Apply only to",
                 "good or strong matches (grade B or better)", "remind me after 10 days without a reply",
                 "Optional consent boxes on forms", "ask me each time", "Filling in forms in a browser"):
        assert text in page, text
    for raw in ("prepare_only", "Min grade to apply", "Autonomy", "Followup after days"):
        assert raw not in page, raw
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


def test_web_settings_link_on_profile_and_in_nav_with_the_approvals_module(client):
    client.app.state.optional_routers = ["ajs.web.approvals"]
    page = client.get("/profile").text
    assert 'href="/settings/autonomy"' in page  # "change" next to "Who sends applications"
    assert 'href="/settings/autonomy"' in client.get("/").text  # Settings under "More"


def test_web_nav_puts_the_pages_a_new_user_needs_first(client):
    client.app.state.optional_routers = ["ajs.web.approvals"]
    nav = client.get("/").text.split("<nav>", 1)[1].split("</nav>", 1)[0]
    first = ['href="/"', 'href="/decisions"', 'href="/approvals"', 'href="/applications"', 'href="/offers"']
    positions = [nav.index(h) for h in first]
    assert positions == sorted(positions)
    more = nav.index(">More<")
    assert all(p < more for p in positions)
    for later in ('href="/companies"', 'href="/recruiters"', 'href="/categories"', 'href="/rules"', 'href="/metrics"'):
        assert nav.index(later) > more, later
    assert 'href="/cv"' in nav


def test_web_setup_banner_while_onboarding_is_not_finished(client, home):
    assert "Your setup is not finished" not in client.get("/").text
    home.profile_file.write_text(
        home.profile_file.read_text(encoding="utf-8").replace("completed: true", "completed: false"), encoding="utf-8"
    )
    for path in ("/", "/profile"):
        assert "let&#39;s continue the setup" in client.get(path).text or "let's continue the setup" in client.get(path).text


def test_web_plurals_and_match_legend(client, api, seeded):
    offer = api.post("/api/offers", {"title": "Backend Engineer"})
    api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    home = client.get("/").text
    assert "1 draft<" in home and "1 drafts" not in home
    assert "the number is the score out of 100" in client.get("/offers").text


def test_web_decisions_show_dashboard_addresses_as_relative_links(client, session):
    from ajs.services import decisions

    decisions.add_decision(session, question="Look at the summary at http://127.0.0.1:8765/rules first?", options=["Yes", "No"])
    session.commit()
    page = client.get("/decisions").text
    assert '<a href="/rules">/rules</a>' in page and "127.0.0.1:8765" not in page
    assert "Claude sees your answers the next time you write to it. Nothing is sent from this page." in page
    assert '<a href="/rules">' in client.get("/").text


def _write_master(home):
    from pathlib import Path

    import yaml

    fixture = Path(__file__).resolve().parents[1] / "cv" / "fixtures" / "master.yaml"
    data = yaml.safe_load(fixture.read_text(encoding="utf-8"))
    data["do_not_mention"] = [{"phrase": "Initrode", "reason": "short internship"}]
    home.master_cv_file.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def test_web_cv_page_lists_confirmed_and_unconfirmed_facts_by_job(client, home):
    _write_master(home)
    page = client.get("/cv").text
    assert "Software Engineer @ Acme Robotics" in page and "03/2021 – present" in page
    acme = page.split("Software Engineer @ Acme Robotics", 1)[1].split("</article>", 1)[0]
    assert "Built a REST API in Python and FastAPI" in acme and "✓ confirmed" in acme
    assert "Deployed the dashboard services on Kubernetes." in acme and "not confirmed yet" in acme
    assert "Never mention" in page and "Initrode" in page and "short internship" in page
    assert "fact not confirmed yet" in page or "facts not confirmed yet" in page
    assert "acme-k8s" not in page  # no internal ids


def test_web_cv_versions_open_only_files_inside_the_artifacts(client, session, home, tmp_path):
    from ajs.models import CvVersion

    folder = home.artifacts_dir / "cv" / "1"
    folder.mkdir(parents=True)
    (folder / "cv.html").write_text("<html><body><h1>Alex Example</h1><script>alert(1)</script></body></html>", encoding="utf-8")
    (folder / "cv.pdf").write_bytes(b"%PDF-1.4 test")
    outside = tmp_path / "outside.html"
    outside.write_text("<html>secret</html>", encoding="utf-8")
    inside = CvVersion(label="backend-en", html_path=str(folder / "cv.html"), pdf_path=str(folder / "cv.pdf"))
    sneaky = CvVersion(label="sneaky", html_path=str(folder / ".." / ".." / ".." / ".." / outside.name), pdf_path=str(outside))
    wrong_type = CvVersion(label="wrong", html_path=str(folder / "cv.pdf"), pdf_path=str(folder / "cv.html"))
    session.add_all([inside, sneaky, wrong_type])
    session.commit()

    page = client.get("/cv").text
    assert "backend-en" in page and f'href="/cv/versions/{inside.id}/html"' in page and f'href="/cv/versions/{inside.id}/pdf"' in page
    assert f'href="/cv/versions/{sneaky.id}/html"' not in page and "Save as PDF" in page

    html = client.get(f"/cv/versions/{inside.id}/html")
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    assert "sandbox" in html.headers["content-security-policy"]  # no scripts, no access to the dashboard
    assert "attachment" not in html.headers.get("content-disposition", "")
    pdf = client.get(f"/cv/versions/{inside.id}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    for path in (f"/cv/versions/{sneaky.id}/html", f"/cv/versions/{sneaky.id}/pdf", f"/cv/versions/{wrong_type.id}/html",
                 f"/cv/versions/{wrong_type.id}/pdf", f"/cv/versions/{inside.id}/txt", "/cv/versions/999/html"):
        assert client.get(path).status_code == 404, path
