"""Recruitment e-mails: idempotent by message id; status changes go through the history."""

import json

from sqlmodel import select

from ajs.models import ApplicationEvent, MailMessage
from ajs.services.applications import create_application
from ajs.services.inbox import record_message, seen_message_ids
from ajs.services.offers import add_offer


def _application(session, profile, status="applied", **extra):
    offer = add_offer(session, {"title": "Robotics Engineer", "company": "Acme Robotics"}, profile=profile).offer
    app = create_application(session, {"offer_id": offer.id, "status": status, **extra}, actor="agent", profile=profile)
    session.commit()
    return app


def test_record_is_idempotent_and_updates_status(session, profile):
    app = _application(session, profile)
    first = record_message(session, message_id="<inv-1@example.com>", kind="invitation", application_id=app.id, subject="Interview")
    session.commit()
    assert first.created and (first.status_from, first.status_to) == ("applied", "screening")
    again = record_message(session, message_id="<inv-1@example.com>", kind="invitation", application_id=app.id)
    session.commit()
    assert not again.created and again.event is None and again.message.id == first.message.id
    assert session.exec(select(MailMessage)).all() == [first.message]
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == app.id, ApplicationEvent.type == "status_change")).all()
    assert [(e.to_status, e.message_id, e.actor) for e in events] == [("applied", None, "agent"), ("screening", "<inv-1@example.com>", "agent")]


def test_rejection_links_by_thread(session, profile):
    app = _application(session, profile, mail_thread_id="thread-9")
    result = record_message(session, message_id="m-2", kind="rejection", thread_id="thread-9")
    session.commit()
    assert result.message.application_id == app.id and app.status == "rejected"


def test_invitation_does_not_move_later_stage_back(session, profile):
    app = _application(session, profile, status="technical")
    result = record_message(session, message_id="m-3", kind="invitation", application_id=app.id)
    session.commit()
    assert result.status_to is None and app.status == "technical"
    assert result.event is not None and result.event.type != "status_change"


def test_unlinked_and_security_messages_are_only_registered(session, profile):
    result = record_message(session, message_id="m-4", kind="security", subject="Verify your account")
    session.commit()
    assert result.created and result.event is None and result.message.application_id is None
    data = seen_message_ids(session)
    assert data["message_ids"] == ["m-4"] and data["count"] == 1


def test_inbox_cli_and_api(home, cli, client):
    offer = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer", "company": "Acme Robotics"})).json()["offers"][0]["id"]
    assert cli("apps", "create", "--offer", str(offer), "--status", "applied").code == 0
    first = cli("inbox", "record", "--message-id", "<r-1@example.com>", "--kind", "rejection", "--app", "1", "--json")
    assert first.code == 0, first.err
    data = first.json()
    assert data["created"] is True and data["status_change"] == {"from": "applied", "to": "rejected"}
    again = cli("inbox", "record", "--message-id", "<r-1@example.com>", "--kind", "rejection", "--app", "1", "--json").json()
    assert again["created"] is False and again["status_change"] is None
    assert cli("inbox", "record", "--message-id", "x", "--kind", "spam").code == 1
    assert cli("inbox", "seen", "--json").json()["message_ids"] == ["<r-1@example.com>"]
    assert len(cli("inbox", "list", "--json").json()) == 1
    # The same through the API: already known -> 200 with created false.
    response = client.post("/api/mail-messages", json={"message_id": "<r-1@example.com>", "kind": "rejection"})
    assert response.status_code == 200 and response.json()["created"] is False
    created = client.post("/api/mail-messages", json={"message_id": "<ack@example.com>", "kind": "acknowledgement"})
    assert created.status_code == 201 and created.json()["created"] is True
