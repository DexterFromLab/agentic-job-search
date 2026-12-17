"""Follow-ups are computed from the history, never stored; metrics and upcoming use them."""

from datetime import timedelta

from ajs.services.applications import add_event, change_status, create_application
from ajs.services.followups import followups_due
from ajs.services.offers import add_offer
from ajs.timeutil import now_utc


def _app(session, profile, title, days_ago):
    offer = add_offer(session, {"title": title, "company": f"{title} Ltd"}, profile=profile).offer
    app = create_application(session, {"offer_id": offer.id}, actor="agent", profile=profile)
    change_status(session, app, "applied", actor="agent", at=now_utc() - timedelta(days=days_ago))
    session.commit()
    return app


def test_followups_due_after_policy_days(session, profile):
    quiet = _app(session, profile, "Quiet", days_ago=10)
    _app(session, profile, "Fresh", days_ago=2)
    ghost = _app(session, profile, "Ghost", days_ago=45)
    due = followups_due(session, profile)
    by_id = {item["application_id"]: item for item in due}
    assert set(by_id) == {quiet.id, ghost.id}
    assert by_id[quiet.id]["overdue"] is True and by_id[quiet.id]["days_quiet"] >= 10
    assert by_id[ghost.id]["likely_ghosted"] is True and by_id[quiet.id]["likely_ghosted"] is False


def test_activity_resets_the_clock_and_closed_apps_are_skipped(session, profile):
    app = _app(session, profile, "Answered", days_ago=10)
    add_event(session, app, type="email_out", summary="Follow-up sent", actor="agent")
    closed = _app(session, profile, "Closed", days_ago=20)
    change_status(session, closed, "rejected", actor="agent")
    session.commit()
    assert followups_due(session, profile) == []
    upcoming = followups_due(session, profile, include_upcoming_days=11)
    assert [item["application_id"] for item in upcoming] == [app.id] and upcoming[0]["overdue"] is False


def test_followups_api_and_dashboard_free_state(client, session, profile):
    _app(session, profile, "Quiet", days_ago=10)
    response = client.get("/api/followups")
    assert response.status_code == 200
    assert [item["title"] for item in response.json()] == ["Quiet"]
