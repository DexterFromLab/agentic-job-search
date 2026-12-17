"""Dashboard writes: HTMX only, through the services, recorded as actor "dashboard"."""

from __future__ import annotations

from sqlmodel import select

from ajs.models import ApplicationEvent, Decision, Flag

HTMX = {"HX-Request": "true"}


def test_web_writes_require_htmx_header(client, seeded):
    app_id = seeded["application"]
    assert client.post(f"/ui/offers/{seeded['offer']}/flags", data={"kind": "green", "text": "x"}).status_code == 403
    assert client.delete(f"/ui/flags/{seeded['flag']}").status_code == 403
    assert client.post(f"/ui/applications/{app_id}/events", data={"summary": "x"}).status_code == 403
    assert client.post(f"/ui/applications/{app_id}/status", data={"to_status": "technical"}).status_code == 403
    assert client.post(f"/ui/applications/{app_id}/sent").status_code == 403
    assert client.post(f"/ui/decisions/{seeded['decision']}/answer", data={"option": "Now"}).status_code == 403


def test_web_flags_add_and_delete(client, session, seeded):
    offer_id, company_id = seeded["offer"], seeded["company"]
    response = client.post(
        f"/ui/offers/{offer_id}/flags", data={"kind": "red", "text": "Unpaid trial task"}, headers=HTMX
    )
    assert response.status_code == 200
    assert f'id="flags-offer-{offer_id}"' in response.text and "Unpaid trial task" in response.text

    response = client.post(f"/ui/companies/{company_id}/flags", data={"kind": "green", "text": "Clear salary bands"}, headers=HTMX)
    assert response.status_code == 200 and f'id="flags-company-{company_id}"' in response.text

    added = session.exec(select(Flag).where(Flag.text == "Unpaid trial task")).one()
    assert added.source == "dashboard"
    assert client.post(f"/ui/offers/{offer_id}/flags", data={"kind": "blue", "text": "x"}, headers=HTMX).status_code == 422
    assert client.post("/ui/offers/999/flags", data={"kind": "red", "text": "x"}, headers=HTMX).status_code == 404

    response = client.delete(f"/ui/flags/{seeded['flag']}?owner=offer", headers=HTMX)
    assert response.status_code == 200 and "Salary range published" not in response.text
    assert client.delete("/ui/flags/999?owner=offer", headers=HTMX).status_code == 404


def test_web_timeline_event_is_recorded_by_dashboard(client, session, seeded):
    app_id = seeded["application"]
    response = client.post(
        f"/ui/applications/{app_id}/events", data={"type": "call", "summary": "Short call about the team"}, headers=HTMX
    )
    assert response.status_code == 200
    assert f'id="timeline-{app_id}"' in response.text and "Short call about the team" in response.text
    event = session.exec(select(ApplicationEvent).where(ApplicationEvent.summary == "Short call about the team")).one()
    assert event.actor == "dashboard" and event.type == "call"
    for bad in ("status_change", "submission_unconfirmed", "nonsense"):
        assert client.post(f"/ui/applications/{app_id}/events", data={"type": bad, "summary": "x"}, headers=HTMX).status_code == 422


def test_web_status_change_writes_event_with_dashboard_actor(client, session, seeded):
    app_id = seeded["application"]
    response = client.post(
        f"/ui/applications/{app_id}/status", data={"to_status": "technical", "summary": "Invited to the tech round"}, headers=HTMX
    )
    assert response.status_code == 200 and response.headers["HX-Refresh"] == "true"
    event = session.exec(
        select(ApplicationEvent).where(ApplicationEvent.application_id == app_id, ApplicationEvent.to_status == "technical")
    ).one()
    assert event.actor == "dashboard" and event.from_status == "screening"
    assert event.summary == "Invited to the tech round"
    assert client.get(f"/api/applications/{app_id}").json()["status"] == "technical"

    # Same status again: nothing changes; unknown status: 422.
    assert client.post(f"/ui/applications/{app_id}/status", data={"to_status": "technical"}, headers=HTMX).status_code == 200
    session.expire_all()
    count = len(session.exec(select(ApplicationEvent).where(ApplicationEvent.to_status == "technical")).all())
    assert count == 1
    assert client.post(f"/ui/applications/{app_id}/status", data={"to_status": "bogus"}, headers=HTMX).status_code == 422


def test_web_decision_answer_is_recorded_via_dashboard(client, session, seeded):
    decision_id = seeded["decision"]
    path = f"/ui/decisions/{decision_id}/answer"
    assert client.post(path, data={}, headers=HTMX).status_code == 422

    response = client.post(path, data={"option": "After the interview", "answer": "let's wait"}, headers=HTMX)
    assert response.status_code == 200 and response.headers["HX-Refresh"] == "true"
    session.expire_all()
    decision = session.get(Decision, decision_id)
    assert decision.status == "answered"
    assert decision.answered_via == "dashboard"
    assert decision.answer == "After the interview: let's wait"

    assert client.post(path, data={"option": "Now"}, headers=HTMX).status_code == 409
    assert client.post("/ui/decisions/999/answer", data={"option": "Now"}, headers=HTMX).status_code == 404

    page = client.get("/decisions").text
    assert "Nothing is waiting for you" in page and "After the interview: let" in page
    assert "Waiting for you:" not in client.get("/").text
