"""Applications: status history with actor, company limit, cooldown, API flow (ported)."""

import json
from datetime import datetime, timedelta

import pytest
from sqlmodel import select

from ajs.models import ApplicationEvent
from ajs.services.applications import change_status, create_application
from ajs.services.offers import add_offer


def test_full_flow_metrics(api, iso):
    company = api.post("/api/companies", {"name": "Acme Robotics"})
    offer = api.post("/api/offers", {"title": "Robotics Software Engineer", "company_id": company["id"], "source": "job_board", "category": "robotics"})
    app = api.post("/api/applications", {"offer_id": offer["id"], "status": "applied", "channel": "form", "applied_at": iso(-timedelta(days=10))})

    for status in ("responded", "screening", "technical"):
        api.post(f"/api/applications/{app['id']}/status", {"to_status": status}, status=200)

    events = api.get("/api/events", params={"application_id": app["id"], "order": "at,id"})
    assert [e["to_status"] for e in events] == ["applied", "responded", "screening", "technical"]
    assert [e["from_status"] for e in events] == [None, "applied", "responded", "screening"]
    assert {e["actor"] for e in events} == {"agent"}
    assert api.get(f"/api/offers/{offer['id']}")["triage_status"] == "applied"

    metrics = api.get("/api/metrics")
    assert metrics["sent"] == 1 and metrics["responded"] == 1 and metrics["response_rate"] == 1.0
    assert [row["count"] for row in metrics["funnel"]] == [1, 1, 1, 1, 0, 0]
    assert 9.9 < metrics["median_days_to_first_response"] < 10.1
    assert metrics["by_status"]["technical"] == 1
    assert sum(week["count"] for week in metrics["applications_per_week"]) == 1

    # A second application sent 40 days ago with no reply counts as ghosted (profile: 30 days).
    other = api.post("/api/offers", {"title": "AI Engineer", "source": "linkedin", "category": "ai"})
    api.post("/api/applications", {"offer_id": other["id"], "status": "applied", "applied_at": iso(-timedelta(days=40))})
    third = api.post("/api/offers", {"title": "Draft only"})
    api.post("/api/applications", {"offer_id": third["id"]})  # drafts are not "sent"

    metrics = api.get("/api/metrics")
    assert metrics["applications_total"] == 3 and metrics["sent"] == 2 and metrics["response_rate"] == 0.5
    assert metrics["ghosted"] == 1 and metrics["ghosted_implicit"] == 1 and metrics["ghost_after_days"] == 30
    by_source = {row["key"]: row for row in metrics["breakdowns"]["source"]}
    assert by_source["job_board"]["response_rate"] == 1.0 and by_source["linkedin"]["response_rate"] == 0.0
    assert {row["key"] for row in metrics["breakdowns"]["category"]} == {"robotics", "ai"}


def test_actor_header_and_patch_status_go_through_history(api):
    offer = api.post("/api/offers", {"title": "X"})
    app = api.post("/api/applications", {"offer_id": offer["id"]}, headers={"X-AJS-Actor": "user"})
    assert app["status"] == "draft" and app["applied_at"] is None
    patched = api.patch(f"/api/applications/{app['id']}", {"status": "applied", "notes": "sent through the form"})
    assert patched["status"] == "applied" and patched["applied_at"] is not None
    events = api.get("/api/events", params={"application_id": app["id"], "order": "id"})
    assert [(e["from_status"], e["to_status"], e["actor"]) for e in events] == [(None, "draft", "user"), ("draft", "applied", "agent")]
    assert api.client.post("/api/offers", json={"title": "Y"}, headers={"X-AJS-Actor": "dashboard"}).status_code == 422


def test_same_status_conflict_unknown_status_missing_app(api):
    offer = api.post("/api/offers", {"title": "X"})
    app = api.post("/api/applications", {"offer_id": offer["id"], "status": "applied"})
    assert api.client.post(f"/api/applications/{app['id']}/status", json={"to_status": "applied"}).status_code == 409
    assert api.client.post(f"/api/applications/{app['id']}/status", json={"to_status": "hired"}).status_code == 422
    assert api.client.post("/api/applications/999/status", json={"to_status": "rejected"}).status_code == 404


def test_status_change_event_updates_application(api):
    offer = api.post("/api/offers", {"title": "X"})
    app = api.post("/api/applications", {"offer_id": offer["id"], "status": "applied"})
    event = api.post("/api/events", {"application_id": app["id"], "type": "status_change", "to_status": "rejected", "summary": "Rejection e-mail"})
    assert event["from_status"] == "applied" and event["actor"] == "agent"
    assert api.get(f"/api/applications/{app['id']}")["status"] == "rejected"
    assert api.client.post("/api/events", json={"application_id": app["id"], "type": "status_change"}).status_code == 422
    assert api.client.post("/api/events", json={"application_id": app["id"], "type": "note", "to_status": "offer"}).status_code == 422
    assert api.client.delete(f"/api/events/{event['id']}").status_code == 405  # history is append-only


def test_interview_creates_event_and_shows_in_upcoming(api, iso):
    offer = api.post("/api/offers", {"title": "Robotics", "deadline_at": iso(timedelta(days=3))})
    app = api.post("/api/applications", {"offer_id": offer["id"], "status": "applied", "next_action": "Follow up", "next_action_at": iso(-timedelta(days=1))})
    interview = api.post("/api/interviews", {"application_id": app["id"], "scheduled_at": iso(timedelta(days=1)), "kind": "technical"})
    assert interview["duration_min"] is None and interview["format"] is None  # never guessed

    types = [e["type"] for e in api.get("/api/events", params={"application_id": app["id"]})]
    assert "interview" in types
    upcoming = api.get("/api/upcoming")
    kinds = {item["type"]: item for item in upcoming["items"]}
    assert set(kinds) == {"interview", "deadline", "next_action"}
    assert kinds["next_action"]["overdue"] is True and upcoming["overdue_count"] == 1


def test_datetimes_are_local_time_with_offset(api):
    offer = api.post("/api/offers", {"title": "TZ", "posted_at": "2026-11-25T09:00:00Z", "deadline_at": "2026-12-01"})
    assert offer["posted_at"] == "2026-11-25T10:00:00+01:00"
    assert offer["deadline_at"] == "2026-12-01T00:00:00+01:00"
    summer = api.post("/api/offers", {"title": "DST", "posted_at": "2026-07-01T10:00:00"})
    assert summer["posted_at"] == "2026-07-01T10:00:00+02:00"
    assert datetime.fromisoformat(offer["found_at"]).tzinfo is not None


def test_validation_errors(api):
    client = api.client
    assert client.post("/api/offers", json={"title": "X", "remote_mode": "sometimes"}).status_code == 422
    assert client.post("/api/offers", json={"title": "X", "tytle": "typo"}).status_code == 422
    assert client.post("/api/offers", json={"title": "X", "salary_min": 200, "salary_max": 100}).status_code == 422
    assert client.post("/api/offers", json={"title": "X", "salary_currency": "euros"}).status_code == 422
    assert client.post("/api/companies", json={"name": "X", "timezone": "Mars/Olympus"}).status_code == 422
    assert client.post("/api/offers", json={"title": "X", "company_id": 999}).status_code == 422
    assert client.post("/api/flags", json={"kind": "red", "text": "no owner"}).status_code == 422
    company = api.post("/api/companies", {"name": "Y"})
    assert client.patch(f"/api/companies/{company['id']}", json={"name": None}).status_code == 422
    assert client.get("/api/offers", params={"unknown": "1"}).status_code == 400


def test_list_filters_tags_and_search(api):
    company = api.post("/api/companies", {"name": "Ångström Robotics", "tags": ["Robotics"]})
    api.post("/api/offers", {"title": "ROS Engineer", "company_id": company["id"], "category": "robotics", "remote_mode": "remote", "tags": ["ros"]})
    api.post("/api/offers", {"title": "Backend Java", "category": "backend", "remote_mode": "onsite"})

    assert [o["title"] for o in api.get("/api/offers", params={"category": "robotics"})] == ["ROS Engineer"]
    assert len(api.get("/api/offers", params=[("remote_mode", "remote"), ("remote_mode", "onsite")])) == 2
    assert [o["title"] for o in api.get("/api/offers", params={"tag": "ROS"})] == ["ROS Engineer"]
    assert [o["title"] for o in api.get("/api/offers", params={"company_id": "null"})] == ["Backend Java"]
    assert [o["title"] for o in api.get("/api/offers", params={"q": "java"})] == ["Backend Java"]
    assert len(api.get("/api/companies", params={"tag": "robotics"})) == 1
    found = api.get("/api/search", params={"q": "ångSTRÖM"})  # Unicode-aware case folding
    assert [c["name"] for c in found["companies"]] == ["Ångström Robotics"]
    assert api.get("/api/search", params={"q": "ros"})["offers"][0]["title"] == "ROS Engineer"


def test_records_with_history_cannot_be_deleted(api, seeded):
    client = api.client
    events_before = api.get("/api/events", params={"application_id": seeded["application"]})
    assert events_before
    for path in (
        f"/api/offers/{seeded['offer']}",
        f"/api/applications/{seeded['application']}",
        f"/api/companies/{seeded['company']}",
        f"/api/interviews/{seeded['interview']}",
        f"/api/decisions/{seeded['decision']}",
        f"/api/local-rules/{seeded['rule']}",
        f"/api/session-notes/{seeded['session_note']}",
        f"/api/evaluations/{seeded['evaluation']}",
    ):
        assert client.delete(path).status_code == 405, path
    assert client.get(f"/api/applications/{seeded['application']}").status_code == 200
    assert api.get("/api/events", params={"application_id": seeded["application"]}) == events_before
    # Offers are archived instead; the application and its history stay.
    archived = api.post(f"/api/offers/{seeded['offer']}/archive", {"reason": "closed"}, status=200)
    assert archived["triage_status"] == "archived" and "Archived: closed" in archived["notes"]
    assert api.get("/api/events", params={"application_id": seeded["application"]}) == events_before


def test_only_history_free_records_have_delete_routes(client):
    paths = client.app.openapi()["paths"]
    deletable = sorted(path for path, methods in paths.items() if "delete" in methods)
    assert deletable == [
        "/api/flags/{item_id}",
        "/api/recruiters/{item_id}",
        "/api/research-notes/{item_id}",
        "/api/tags/{item_id}",
    ]


def test_deleting_a_recruiter_keeps_the_history(api, seeded):
    events = api.get("/api/events", params={"application_id": seeded["application"]})
    assert api.client.delete(f"/api/recruiters/{seeded['recruiter']}").status_code == 204
    after = api.get("/api/events", params={"application_id": seeded["application"]})
    assert [e["id"] for e in after] == [e["id"] for e in events]
    assert all(e["recruiter_id"] is None for e in after)
    assert api.client.get(f"/api/interviews/{seeded['interview']}").status_code == 200


def test_new_application_tags_offer_and_shortlists_it(api):
    offer = api.post("/api/offers", {"title": "Robotics Integration Engineer"})
    assert offer["triage_status"] == "new"
    first = api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    full = api.get(f"/api/offers/{offer['id']}/full")
    assert "applied" in full["offer"]["tags"] and full["offer"]["triage_status"] == "shortlisted"
    # One active application per offer: a second one is refused until the first is withdrawn.
    assert api.client.post("/api/applications", json={"offer_id": offer["id"]}).status_code == 409
    api.post(f"/api/applications/{first['id']}/status", {"to_status": "withdrawn"}, status=200)
    api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    assert api.get(f"/api/offers/{offer['id']}/full")["offer"]["tags"].count("applied") == 1


def test_sent_application_moves_offer_to_applied(api):
    offer = api.post("/api/offers", {"title": "AI Engineer"})
    api.post("/api/applications", {"offer_id": offer["id"], "status": "applied"})
    full = api.get(f"/api/offers/{offer['id']}/full")
    assert full["offer"]["triage_status"] == "applied" and "applied" in full["offer"]["tags"]


def test_status_events_record_actor_and_message_id(session, profile):
    offer = add_offer(session, {"title": "Robotics Engineer", "company": "Acme Robotics"}, profile=profile).offer
    app = create_application(session, {"offer_id": offer.id}, actor="user", profile=profile)
    change_status(session, app, "applied", actor="automation", message_id="<m1@example.com>")
    change_status(session, app, "screening", actor="agent", summary="Recruiter called")
    session.commit()
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == app.id).order_by(ApplicationEvent.id)).all()
    assert [(e.to_status, e.actor, e.message_id) for e in events] == [
        ("draft", "user", None),
        ("applied", "automation", "<m1@example.com>"),
        ("screening", "agent", None),
    ]


def _offers(cli, company, titles):
    payload = [{"title": t, "company": company} for t in titles]
    return [o["id"] for o in cli("offers", "add", "--json", "-", stdin=json.dumps(payload)).json()["offers"]]


def test_company_limit_blocks_with_exit_code_2(home, cli):
    ids = _offers(cli, "Acme Robotics", ["Role A", "Role B", "Role C", "Role D"])
    assert cli("apps", "create", "--offer", str(ids[0]), "--status", "applied").code == 0
    assert cli("apps", "create", "--offer", str(ids[1])).code == 0
    assert cli("apps", "create", "--offer", str(ids[2]), "--status", "applied").code == 0
    blocked = cli("apps", "create", "--offer", str(ids[3]))
    assert blocked.code == 2
    assert "limit is 3" in blocked.err and "policies.max_open_applications_per_company" in blocked.err
    assert len(cli("apps", "list", "--json").json()) == 3
    # The user raises the limit -> allowed.
    assert cli("profile", "set", "policies.max_open_applications_per_company", "4").code == 0
    assert cli("apps", "create", "--offer", str(ids[3])).code == 0


def test_closed_applications_do_not_count_towards_limit(home, cli):
    ids = _offers(cli, "Acme Robotics", ["Role A", "Role B", "Role C", "Role D"])
    for offer_id in ids[:3]:
        assert cli("apps", "create", "--offer", str(offer_id), "--status", "applied").code == 0
    assert cli("apps", "status", "1", "rejected").code == 0
    # A recent rejection blocks other roles at the company until the user makes an exception.
    assert cli("apps", "create", "--offer", str(ids[3])).code == 2
    assert cli("offers", "update", str(ids[3]), "--set", "user_exception=the team lead asked me to apply").code == 0
    assert cli("apps", "create", "--offer", str(ids[3])).code == 0


def test_company_group_counts_together(home, cli):
    a = _offers(cli, "Acme Robotics", ["Role A", "Role B"])
    b = _offers(cli, "Acme Robotics Services", ["Role C", "Role D"])
    for name in ("Acme Robotics", "Acme Robotics Services"):
        company_id = next(c["id"] for c in cli("companies", "list", "--json").json() if c["name"] == name)
        assert cli("companies", "update", str(company_id), "--set", "group_name=Acme Group").code == 0
    for offer_id in (a[0], a[1], b[0]):
        assert cli("apps", "create", "--offer", str(offer_id), "--status", "applied").code == 0
    blocked = cli("apps", "create", "--offer", str(b[1]))
    assert blocked.code == 2 and "group Acme Group" in blocked.err


def test_reapply_cooldown_blocks_same_role_at_same_company(home, cli):
    first = _offers(cli, "Acme Robotics", ["Robotics Engineer"])[0]
    # The same role posted again with another location is a separate offer.
    repost = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer (m/f/d)", "company": "Acme Robotics", "location": "Remote"})).json()["offers"][0]
    assert repost["duplicate"] is False and repost["id"] != first
    assert cli("apps", "create", "--offer", str(first), "--status", "applied").code == 0
    assert cli("apps", "status", "1", "rejected").code == 0
    blocked = cli("apps", "create", "--offer", str(repost["id"]))
    assert blocked.code == 2 and "reapply_cooldown_days" in blocked.err
    other_role = _offers(cli, "Acme Robotics", ["Firmware Engineer"])[0]
    # After a rejection, another role at the same company waits too (methodology R50).
    other = cli("apps", "create", "--offer", str(other_role))
    assert other.code == 2 and "rejected you" in other.err
    assert cli("profile", "set", "policies.reapply_cooldown_days", "0").code == 0
    assert cli("apps", "create", "--offer", str(repost["id"])).code == 0


def test_cli_status_change_with_message_id_and_actor(home, cli):
    offer_id = _offers(cli, "Acme Robotics", ["Role A"])[0]
    assert cli("apps", "create", "--offer", str(offer_id), "--status", "applied").code == 0
    result = cli("apps", "status", "1", "rejected", "--note", "Polite no", "--message-id", "<r1@example.com>", "--actor", "user", "--json")
    assert result.code == 0, result.err
    event = result.json()["event"]
    assert (event["from_status"], event["to_status"], event["actor"], event["message_id"]) == ("applied", "rejected", "user", "<r1@example.com>")
    assert cli("apps", "status", "1", "rejected").code == 1  # same status
    assert cli("apps", "status", "1", "hired").code == 1
    assert cli("apps", "status", "1", "offer", "--actor", "robot").code == 1
    shown = cli("apps", "show", "1", "--json").json()
    assert [e["to_status"] for e in shown["events"] if e["type"] == "status_change"] == ["applied", "rejected"]
    note = cli("apps", "event", "1", "--type", "call", "--summary", "Feedback call", "--json")
    assert note.code == 0 and note.json()["type"] == "call"


def test_a_sent_application_stays_sent_for_the_gate(session):
    """Duplicate-send protection reads the history, not only the editable status (architecture M1)."""
    from ajs.services.applications import change_status, sent_evidence
    from ajs.services.errors import PolicyBlocked
    from ajs.services.offers import add_offer
    from ajs.services.applications import create_application

    offer = add_offer(session, {"title": "QA Engineer", "company": "Bluefin Mobility", "url": "https://jobs.example.com/b/1"}).offer
    app = create_application(session, {"offer_id": offer.id}, actor="agent")
    assert sent_evidence(session, app) == []
    change_status(session, app, "applied", actor="agent", summary="sent by the user")
    with pytest.raises(PolicyBlocked):
        change_status(session, app, "draft", actor="agent", summary="oops")
    with pytest.raises(PolicyBlocked):
        change_status(session, app, "draft", actor="user")  # a correction needs the user's words
    change_status(session, app, "draft", actor="user", summary="it was never sent: the form failed")
    assert app.applied_at is None and sent_evidence(session, app) == []
    change_status(session, app, "applied", actor="user", summary="sent now")
    assert any("history" in r for r in sent_evidence(session, app))
