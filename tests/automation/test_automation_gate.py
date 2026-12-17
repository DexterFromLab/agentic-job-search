"""The approval gate for sending: consume-once, invalidation, duplicates, limits, autonomy, mark-sent.

Rule ids: N1 (an approval bound to the exact package, created only in the dashboard, used once,
invalidated by any change), R39 (an unconfirmed sending is never repeated), R42 (company limit);
plus the duplicate guard and the record of a sending the user did themselves.
"""

from __future__ import annotations

import os

import pytest
from sqlmodel import select

from gate_helpers import approve, prepare, set_autonomy_for_test, tiny_pdf


def _gate(paths):
    from ajs.db import open_session
    from ajs.services.approvals import check_submit_gate

    def run(app_id):
        with open_session(paths) as db:
            return check_submit_gate(db, paths, app_id)

    return run


def _approved(ahome, dashboard, make_app, scope="automation_submits", **app_kwargs):
    if scope == "automation_submits":
        set_autonomy_for_test(ahome, "submit_with_approval")
    ids = make_app(**app_kwargs)
    result = prepare(ahome, ids["app"], ids["cv"])
    response = approve(dashboard, result["package_id"], scope)
    assert response.status_code == 303, response.text
    return ids, result


def _begin(paths, app_id):
    from ajs.db import open_session
    from ajs.services.approvals import begin_submission, check_submit_gate

    with open_session(paths) as db:
        return begin_submission(db, paths, check_submit_gate(db, paths, app_id))


def _finish(paths, ticket, result, detail="test"):
    from ajs.db import open_session
    from ajs.services.approvals import finish_submission

    with open_session(paths) as db:
        finish_submission(db, paths, ticket, result=result, detail=detail)
        db.commit()


def test_gate_is_closed_without_autonomy(ahome, dashboard, make_app, cli):
    from ajs.services.errors import PolicyBlocked

    ids, _ = _approved(ahome, dashboard, make_app, scope="user_submits")
    with pytest.raises(PolicyBlocked) as blocked:
        _gate(ahome)(ids["app"])
    text = " ".join(blocked.value.details)
    assert "autonomy setting is 'prepare_only'" in text and "no valid approval for sending by the assistant" in text


def test_approval_is_consumed_once(ahome, dashboard, make_app, session):
    from ajs.models import Approval
    from ajs.services.approvals import begin_submission, check_submit_gate
    from ajs.services.errors import PolicyBlocked

    ids, _ = _approved(ahome, dashboard, make_app)
    from ajs.db import open_session

    with open_session(ahome) as one, open_session(ahome) as two:
        gate_one = check_submit_gate(one, ahome, ids["app"])
        gate_two = check_submit_gate(two, ahome, ids["app"])  # a second run that checked at the same time
        ticket = begin_submission(one, ahome, gate_one)
        with pytest.raises(PolicyBlocked, match="already used"):
            begin_submission(two, ahome, gate_two)
    session.expire_all()
    approval = session.get(Approval, ticket.approval_id)
    assert approval.consumed_at is not None
    with pytest.raises(PolicyBlocked) as again:
        _gate(ahome)(ids["app"])
    assert "interrupted" in " ".join(again.value.details)


def test_changed_file_invalidates_the_approval(ahome, dashboard, make_app, session):
    from ajs.models import ApplicationPackage
    from ajs.services.errors import PolicyBlocked
    from ajs.services.packages import package_file

    ids, result = _approved(ahome, dashboard, make_app)
    package = session.get(ApplicationPackage, result["package_id"])
    copy = package_file(ahome, package, "cv")
    os.chmod(copy, 0o644)
    copy.write_bytes(tiny_pdf("a different CV"))
    with pytest.raises(PolicyBlocked) as blocked:
        _gate(ahome)(ids["app"])
    assert "the package changed after it was approved" in " ".join(blocked.value.details)


def test_new_package_supersedes_the_approval(ahome, dashboard, make_app):
    from ajs.services.errors import PolicyBlocked

    ids, _ = _approved(ahome, dashboard, make_app)
    prepare(ahome, ids["app"], ids["cv"], target_url="https://jobs.example.com/acme/apply-now")
    with pytest.raises(PolicyBlocked, match="gate is closed"):
        _gate(ahome)(ids["app"])


def test_confirmed_result_applies_and_locks_documents(ahome, dashboard, make_app, session):
    from ajs.models import Application, CvVersion, Submission

    ids, _ = _approved(ahome, dashboard, make_app)
    ticket = _begin(ahome, ids["app"])
    _finish(ahome, ticket, "confirmed", "confirmation page /success")
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "applied"
    assert session.get(Submission, ticket.submission_id).result == "confirmed"
    assert session.get(CvVersion, ids["cv"]).locked_at is not None


def test_unconfirmed_result_blocks_resending_and_asks_the_user(ahome, dashboard, make_app, session, cli):
    from ajs.models import Application, ApplicationEvent, CvVersion, Decision
    from ajs.services.errors import PolicyBlocked

    ids, _ = _approved(ahome, dashboard, make_app)
    ticket = _begin(ahome, ids["app"])
    _finish(ahome, ticket, "unconfirmed", "no clear confirmation on the page")
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "draft"
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == ids["app"])).all()
    assert any(e.type == "submission_unconfirmed" for e in events)
    pending = session.exec(select(Decision).where(Decision.status == "pending", Decision.entity_type == "application")).all()
    assert any(d.question.startswith("Did the application") for d in pending)
    assert session.get(CvVersion, ids["cv"]).locked_at is not None  # it may have reached the employer
    with pytest.raises(PolicyBlocked, match="cannot get a new package"):
        prepare(ahome, ids["app"], ids["cv"], target_url="https://jobs.example.com/acme/other-form")
    refused = cli("apply", "mark-sent", str(ids["app"]))
    assert refused.code == 2
    confirmed = cli("apply", "mark-sent", str(ids["app"]), "--message-id", "msg-example-1", "--json")
    assert confirmed.code == 0, confirmed.err
    assert confirmed.json()["recorded"] == "confirmed_earlier_submission"
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "applied"


def test_failed_result_needs_a_new_approval(ahome, dashboard, make_app, session):
    from ajs.models import Application
    from ajs.services.errors import PolicyBlocked

    ids, result = _approved(ahome, dashboard, make_app)
    ticket = _begin(ahome, ids["app"])
    _finish(ahome, ticket, "failed", "validation error")
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "draft"
    with pytest.raises(PolicyBlocked, match="gate is closed"):
        _gate(ahome)(ids["app"])
    assert approve(dashboard, result["package_id"], "automation_submits").status_code == 303
    assert _gate(ahome)(ids["app"]).approval.id != ticket.approval_id


def test_company_limit_and_duplicate_offer(ahome, dashboard, make_app, session):
    from ajs.models import Application
    from ajs.services.errors import PolicyBlocked

    ids, _ = _approved(ahome, dashboard, make_app)
    for n in range(3):  # limit in the test profile: 3 open applications per company
        other = make_app(title=f"Robotics Engineer {n}", url=f"https://jobs.example.com/acme/{n}", company_id=ids["company"])
        app = session.get(Application, other["app"])
        app.status = "applied"
        session.add(app)
    session.add(Application(offer_id=ids["offer"], status="applied"))  # the same offer, sent before
    session.commit()
    with pytest.raises(PolicyBlocked) as blocked:
        _gate(ahome)(ids["app"])
    text = " ".join(blocked.value.details)
    assert "your limit is 3 per company" in text and "the same offer already has application" in text


def test_mark_sent_needs_an_approval_or_the_users_words(ahome, dashboard, make_app, session, cli):
    from ajs.models import Application, ApplicationEvent, Approval, Submission

    ids = make_app()
    result = prepare(ahome, ids["app"], ids["cv"])
    refused = cli("apply", "mark-sent", str(ids["app"]))
    assert refused.code == 2 and "--user-reported" in refused.err
    assert approve(dashboard, result["package_id"], "user_submits").status_code == 303
    done = cli("apply", "mark-sent", str(ids["app"]), "--json")
    assert done.code == 0, done.err
    assert done.json()["recorded"] == "sent_by_user"
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "applied"
    sub = session.exec(select(Submission).where(Submission.application_id == ids["app"])).one()
    assert sub.method == "user" and sub.result == "confirmed"
    assert session.get(Approval, sub.approval_id).consumed_at is not None
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == ids["app"])).all()
    assert any(e.actor == "user" and e.type == "status_change" for e in events)
    again = cli("apply", "mark-sent", str(ids["app"]), "--json")
    assert again.code == 0 and again.json()["recorded"] == "nothing"


def test_mark_sent_with_the_users_report(ahome, make_app, session, cli):
    from ajs.models import Application, Submission

    ids = make_app()
    alone = cli("apply", "mark-sent", str(ids["app"]), "--message-id", "msg-example-2")
    assert alone.code == 2
    done = cli("apply", "mark-sent", str(ids["app"]), "--user-reported", "sent it through the careers page on 2027-01-12")
    assert done.code == 0, done.err
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "applied"
    sub = session.exec(select(Submission).where(Submission.application_id == ids["app"])).one()
    assert sub.approval_id is None and "user reported" in sub.detail


def test_guarded_click_refuses_without_a_live_ticket(ahome, dashboard, make_app):
    from ajs.automation import submit
    from ajs.services.approvals import SubmitTicket

    class NoPage:
        def locator(self, *_args):
            raise AssertionError("the page must not be touched")

    ids, _ = _approved(ahome, dashboard, make_app)
    with pytest.raises(RuntimeError, match="no submission ticket"):
        submit._guarded_click(NoPage(), {"submission_id": 1}, {"k": 0, "text": "Send"}, ahome)  # type: ignore[arg-type]
    forged = SubmitTicket(999, 999, ids["app"], 1, "0" * 64, ahome.artifacts_dir)
    with pytest.raises(RuntimeError, match="not consumed"):
        submit._guarded_click(NoPage(), forged, {"k": 0, "text": "Send"}, ahome)
    ticket = _begin(ahome, ids["app"])
    _finish(ahome, ticket, "failed")
    with pytest.raises(RuntimeError, match="not consumed or the submission is closed"):
        submit._guarded_click(NoPage(), ticket, {"k": 0, "text": "Send"}, ahome)


def test_status_explains_the_next_step(ahome, dashboard, make_app, cli):
    ids = make_app()
    none = cli("apply", "status", str(ids["app"]), "--json").json()
    assert none["package"] is None and none["next_step"]["who"] == "agent"
    result = prepare(ahome, ids["app"], ids["cv"])
    waiting = cli("apply", "status", str(ids["app"]), "--json").json()
    assert waiting["package"]["valid"] and waiting["next_step"]["who"] == "user"
    assert f"/approvals/{result['package_id']}" in waiting["next_step"]["text"]
    approve(dashboard, result["package_id"], "user_submits")
    approved = cli("apply", "status", str(ids["app"]))
    assert approved.code == 0 and "user_submits" in approved.out


# --------------------------------------------------------------------------- result classification


def _after(url="https://jobs.example.com/acme/apply", text="", email_still_there=False, captcha=False, errors=()):
    fields = [{"value": "alex@example.com"}] if email_still_there else []
    return {"url": url, "body_text": text, "fields": fields, "captcha": ["frame"] if captcha else [], "visible_errors": list(errors)}


@pytest.mark.parametrize(
    "after, network, final, expected",
    [
        (_after(url="https://jobs.example.com/acme/success"), [], False, "confirmed"),
        (_after(text="Thank you for applying!"), [], False, "confirmed"),
        (_after(text="Thank you for applying!", email_still_there=True), [], True, "unconfirmed"),
        (_after(text="Thank you for applying!", email_still_there=True), [], False, None),
        (_after(text="Please verify your e-mail to complete the application"), [], False, "unconfirmed"),
        (_after(captcha=True, email_still_there=True), [], False, "unconfirmed"),
        (_after(email_still_there=True, errors=["Please correct the errors: the CV file is invalid."]), [], False, "failed"),
        (_after(text="Your request is being processed."), [{"status": 200}], True, "unconfirmed"),
        (_after(text="Your request is being processed."), [], False, None),
    ],
)
def test_classify_result(after, network, final, expected):
    from ajs.automation.submit import classify_result

    result, why = classify_result(before_url="https://jobs.example.com/acme/apply", before_text="Apply now",
                                  before_errors=[], after=after, email="alex@example.com", network=network, final=final)
    assert result == expected, why


def test_success_text_already_on_the_form_page_is_not_a_confirmation():
    from ajs.automation.submit import classify_result

    before = "Apply now. Thank you for applying to Acme Robotics, we read every application."
    result, _ = classify_result(before_url="https://jobs.example.com/acme/apply", before_text=before, before_errors=[],
                                after=_after(text=before), email="alex@example.com", network=[], final=True)
    assert result == "unconfirmed"
