"""The "Ready to send" queue, the CV preview and the "I have sent it" button."""

from __future__ import annotations

from sqlmodel import select

from ajs.models import ApplicationEvent, CvVersion
from ajs.web.routes import split_sections

HTMX = {"HX-Request": "true"}


def add_cv(session, label, path):
    cv = CvVersion(label=label, pdf_path=str(path))
    session.add(cv)
    session.commit()
    session.refresh(cv)
    return cv.id


def test_web_split_sections_by_level_two_headings():
    text = "Intro\n\n## Q1\nAnswer one\n\n## Q2\n- a\n- b\n"
    assert split_sections(text) == [
        {"title": None, "body": "Intro"},
        {"title": "Q1", "body": "Answer one"},
        {"title": "Q2", "body": "- a\n- b"},
    ]
    assert split_sections(None) == [] and split_sections("  \n") == []


def test_web_queue_shows_drafts_oldest_first_with_link_cv_and_text(api, client, session, home):
    pdf = home.artifacts_dir / "Alex_Example_CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    cv_id = add_cv(session, "backend-en", pdf)
    first_offer = api.post("/api/offers", {"title": "Senior QA Engineer", "url": "https://jobs.example.com/qa"})
    second_offer = api.post("/api/offers", {"title": "Lead ROS Engineer"})
    first = api.post(
        "/api/applications",
        {
            "offer_id": first_offer["id"],
            "status": "draft",
            "cv_version_id": cv_id,
            "cover_text": "## Message to the employer\nHello,\nI'm applying.",
        },
    )
    second = api.post("/api/applications", {"offer_id": second_offer["id"], "status": "draft"})

    page = client.get("/applications").text
    queue = page.split("Ready to send", 1)[1].split("<h2>History</h2>", 1)[0]
    assert queue.index("Senior QA Engineer") < queue.index("Lead ROS Engineer")
    assert 'href="https://jobs.example.com/qa"' in queue
    assert str(pdf) in queue and "Message to the employer" in queue and "I&#39;m applying." in queue
    assert f'hx-post="/ui/applications/{first["id"]}/sent"' in queue

    response = client.get(f"/applications/{first['id']}/cv")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert client.get(f"/applications/{second['id']}/cv").status_code == 404

    detail = client.get(f"/applications/{first['id']}").text
    assert "Application text" in detail and "Message to the employer" in detail


def test_web_cv_preview_serves_only_pdf_files_inside_the_data_home(api, client, session, home, tmp_path):
    outside_pdf = tmp_path / "outside.pdf"
    outside_pdf.write_bytes(b"%PDF-1.4 test")
    inside_text = home.artifacts_dir / "notes.txt"
    inside_text.write_text("not for the browser")
    missing_pdf = home.artifacts_dir / "missing.pdf"

    for label, path in (("outside", outside_pdf), ("text", inside_text), ("missing", missing_pdf)):
        offer = api.post("/api/offers", {"title": f"Example role {label}"})
        app = api.post("/api/applications", {"offer_id": offer["id"], "cv_version_id": add_cv(session, label, path)})
        assert client.get(f"/applications/{app['id']}/cv").status_code == 404, label


def test_web_sent_button_marks_application_as_sent(api, client, session, profile):
    from ajs.services.followups import followups_due

    offer = api.post("/api/offers", {"title": "Backend Engineer"})
    app = api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    path = f"/ui/applications/{app['id']}/sent"
    assert client.post(path).status_code == 403  # dashboard (HTMX) only

    response = client.post(path, headers=HTMX)
    assert response.status_code == 200 and response.headers["HX-Refresh"] == "true"
    data = api.get(f"/api/applications/{app['id']}")
    assert data["status"] == "applied" and data["applied_at"]
    assert api.get(f"/api/offers/{offer['id']}")["triage_status"] == "applied"

    client.post(path, headers=HTMX)  # a second click changes nothing
    events = session.exec(
        select(ApplicationEvent).where(ApplicationEvent.application_id == app["id"], ApplicationEvent.to_status == "applied")
    ).all()
    assert len(events) == 1 and events[0].actor == "dashboard"
    assert path not in client.get("/applications").text  # gone from the queue

    # The follow-up reminder is computed from the send date and the profile policy.
    upcoming = followups_due(session, profile, include_upcoming_days=11)
    assert [item["application_id"] for item in upcoming] == [app["id"]]
