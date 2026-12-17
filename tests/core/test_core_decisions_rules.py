"""Decisions (questions for the user), local rules (never deleted), session notes."""

from datetime import timedelta

import pytest

from ajs.models import LocalRule
from ajs.services.decisions import add_decision, list_decisions, resolve_decision
from ajs.services.errors import Conflict, ServiceError
from ajs.services.rules import add_rule, retire_rule, rule_history, rules_due_for_review, supersede_rule
from ajs.timeutil import now_utc


def test_decision_lifecycle(session):
    decision = add_decision(session, question="Apply to Acme Robotics?", options=["Yes", "No"], recommendation="Yes", entity_type="offer", entity_id=1)
    session.commit()
    assert [d.id for d in list_decisions(session)] == [decision.id]
    resolved = resolve_decision(session, decision.id, answer="Yes, go ahead", via="dashboard")
    assert (resolved.status, resolved.answer, resolved.answered_via) == ("answered", "Yes, go ahead", "dashboard")
    assert resolved.answered_at is not None
    assert list_decisions(session) == []
    with pytest.raises(Conflict):
        resolve_decision(session, decision.id, answer="No", via="chat")
    with pytest.raises(ServiceError):
        add_decision(session, question="  ")
    other = add_decision(session, question="Which CV?")
    with pytest.raises(ServiceError):
        resolve_decision(session, other.id, answer="x", via="telepathy")


def test_decisions_cli(home, cli):
    added = cli("decisions", "add", "--question", "Apply to Acme Robotics?", "--option", "Yes", "--option", "No", "--recommendation", "Yes", "--json")
    assert added.code == 0, added.err
    decision_id = added.json()["id"]
    pending = cli("decisions", "list", "--json").json()
    assert [d["id"] for d in pending] == [decision_id] and pending[0]["options"] == ["Yes", "No"]
    resolved = cli("decisions", "resolve", str(decision_id), "--answer", "Yes", "--json").json()
    assert (resolved["status"], resolved["answered_via"]) == ("answered", "chat")
    assert cli("decisions", "list", "--json").json() == []
    assert len(cli("decisions", "list", "--status", "all", "--json").json()) == 1
    assert cli("decisions", "resolve", str(decision_id), "--answer", "No").code == 1
    second = cli("decisions", "add", "--question", "Still relevant?", "--json").json()["id"]
    assert cli("decisions", "cancel", str(second), "--reason", "offer closed", "--json").json()["status"] == "cancelled"


def test_rules_supersede_and_retire_never_delete(session):
    rule = add_rule(session, kind="preference", text="Remote only", reason="user said so", origin="onboarding")
    newer = supersede_rule(session, rule.id, text="Remote or hybrid near home", reason="user corrected")
    session.commit()
    session.refresh(rule)
    assert rule.status == "superseded" and newer.supersedes_id == rule.id and newer.status == "active"
    assert newer.kind == "preference" and newer.origin == "user_correction"
    assert [r.id for r in rule_history(session, newer.id)] == [newer.id, rule.id]
    with pytest.raises(Conflict):
        supersede_rule(session, rule.id, text="again", reason="no")
    retired = retire_rule(session, newer.id, reason="search finished")
    assert retired.status == "retired" and "search finished" in (retired.reason or "")
    assert session.query(LocalRule).count() == 2
    with pytest.raises(ServiceError):
        add_rule(session, kind="wish", text="x", reason="y")


def test_rules_review_at(session):
    due = add_rule(session, kind="policy", text="No applications to Acme until spring", reason="hiring freeze", review_at=now_utc() - timedelta(days=1))
    add_rule(session, kind="policy", text="Later", reason="r", review_at=now_utc() + timedelta(days=30))
    add_rule(session, kind="lesson", text="No date", reason="r")
    session.commit()
    assert [r.id for r in rules_due_for_review(session)] == [due.id]


def test_rules_cli(home, cli):
    added = cli("rules", "add", "--kind", "lesson", "--text", "Check the salary period", "--reason", "hourly rate looked monthly", "--review-at", "2027-03-01", "--json")
    assert added.code == 0, added.err
    rule_id = added.json()["id"]
    assert added.json()["review_at"].startswith("2027-03-01T00:00:00")
    replaced = cli("rules", "supersede", str(rule_id), "--text", "Check salary period and currency", "--reason", "clarified", "--json").json()
    assert replaced["supersedes_id"] == rule_id
    assert [r["id"] for r in cli("rules", "list", "--json").json()] == [replaced["id"]]
    assert {r["status"] for r in cli("rules", "list", "--status", "all", "--json").json()} == {"active", "superseded"}
    assert [r["id"] for r in cli("rules", "history", str(replaced["id"]), "--json").json()] == [replaced["id"], rule_id]
    assert cli("rules", "retire", str(replaced["id"]), "--reason", "done").code == 0
    assert cli("rules", "list", "--json").json() == []
    assert cli("rules", "add", "--kind", "lesson", "--text", "x").code != 0  # reason is required


def test_session_notes_and_brief(home, cli):
    assert cli("session", "note", "--summary", "Imported offers", "--next", "Evaluate them", "--open", "Ask about salary").code == 0
    notes = cli("session", "notes", "--json").json()
    assert notes[0]["summary"] == "Imported offers" and notes[0]["open_items"] == ["Ask about salary"]
    brief = cli("session", "brief")
    assert brief.code == 0 and "Imported offers" in brief.out
