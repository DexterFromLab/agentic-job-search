"""The dashboard approval page: the only place where an approval is created (N1).

Protection checked here: one-time nonce bound to the package hash, 15-minute expiry,
same-origin requests only, review box and typed code, file hashes re-checked at
approval time, revoke, and the autonomy setting behind the same protection.
"""

from __future__ import annotations

import os

import pytest

from sqlmodel import select

from gate_helpers import approve, form_fields, prepare, set_autonomy_for_test, tiny_pdf, write_answers


def _approvals(session):
    from ajs.models import Approval

    session.expire_all()
    return session.exec(select(Approval)).all()


def _ready(ahome, make_app, tmp_path=None, answers=None):
    ids = make_app()
    kwargs = {}
    if answers is not None:
        kwargs["answers_path"] = write_answers(tmp_path, answers)
    return ids, prepare(ahome, ids["app"], ids["cv"], **kwargs)


def test_list_and_detail_show_the_whole_package(ahome, dashboard, make_app, tmp_path):
    answers = [
        {"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": True},
        {"question": "I agree to the processing of my personal data for this recruitment", "kind": "consent",
         "consent": "required", "answer": True, "source": "policy", "required": True},
    ]
    ids, result = _ready(ahome, make_app, tmp_path, answers)
    listing = dashboard.get("/approvals")
    assert listing.status_code == 200 and f"/approvals/{result['package_id']}" in listing.text
    page = dashboard.get(f"/approvals/{result['package_id']}")
    assert page.status_code == 200
    for text in ("Robotics Integration Engineer", "Acme Robotics", "Notice period", "1 month",
                 "I agree to the processing of my personal data", "I reviewed the CV, the letter and the answers",
                 result["short_hash"]):
        assert text in page.text, text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    cv = dashboard.get(f"/approvals/{result['package_id']}/cv")
    assert cv.status_code == 200 and cv.content.startswith(b"%PDF")


def test_approve_creates_one_approval_bound_to_the_hash(ahome, dashboard, make_app, session):
    from ajs.models import Decision

    ids, result = _ready(ahome, make_app)
    response = approve(dashboard, result["package_id"])
    assert response.status_code == 303 and response.headers["location"].endswith("?done=approved")
    rows = _approvals(session)
    assert len(rows) == 1
    approval = rows[0]
    assert approval.scope == "user_submits" and approval.approved_via == "dashboard"
    assert approval.package_hash == result["package_hash"] and approval.consumed_at is None
    assert session.get(Decision, result["decision_id"]).status == "answered"


def test_wrong_origin_missing_origin_and_cross_site_are_refused(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    pid = result["package_id"]
    assert approve(dashboard, pid, origin="https://evil.example.com").status_code == 403
    assert approve(dashboard, pid, origin="").status_code == 403  # no Origin and no Referer
    page = dashboard.get(f"/approvals/{pid}").text
    fields = form_fields(page, f"/approvals/{pid}/approve")
    cross = dashboard.post(f"/approvals/{pid}/approve", data={**fields, "reviewed": "yes", "scope": "user_submits"},
                           headers={"Origin": "http://testserver", "Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
    assert cross.status_code == 403
    assert _approvals(session) == []
    page = dashboard.get(f"/approvals/{pid}").text
    fields = form_fields(page, f"/approvals/{pid}/approve")
    by_referer = dashboard.post(f"/approvals/{pid}/approve", data={**fields, "reviewed": "yes", "scope": "user_submits"},
                                headers={"Referer": f"http://testserver/approvals/{pid}"}, follow_redirects=False)
    assert by_referer.status_code == 303
    assert len(_approvals(session)) == 1


def test_nonce_is_single_use(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    assert approve(dashboard, result["package_id"], html=page).status_code == 303
    replay = approve(dashboard, result["package_id"], html=page)
    assert replay.status_code == 403 and "already used" in replay.text
    assert len(_approvals(session)) == 1


def test_expired_nonce_is_refused(ahome, dashboard, make_app, session):
    import time

    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    dashboard.app.state.approval_nonces.clock = lambda: time.monotonic() + 15 * 60 + 1
    assert approve(dashboard, result["package_id"], html=page).status_code == 403
    assert _approvals(session) == []


def test_review_box_and_code_are_required(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    assert approve(dashboard, result["package_id"], reviewed=False).status_code == 422
    assert approve(dashboard, result["package_id"], code="ZZZZ").status_code == 422
    assert approve(dashboard, result["package_id"], code="").status_code == 422
    assert _approvals(session) == []


def test_file_changed_after_the_page_was_shown(ahome, dashboard, make_app, session):
    from ajs.models import ApplicationPackage
    from ajs.services.packages import package_file

    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    copy = package_file(ahome, session.get(ApplicationPackage, result["package_id"]), "cv")
    os.chmod(copy, 0o644)
    copy.write_bytes(tiny_pdf("swapped after review"))
    response = approve(dashboard, result["package_id"], html=page)
    assert response.status_code == 409 and "changed" in response.text
    assert _approvals(session) == []


def test_package_replaced_after_the_page_was_shown(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    newer = prepare(ahome, ids["app"], ids["cv"], target_url="https://jobs.example.com/acme/apply-v2")
    assert approve(dashboard, result["package_id"], html=page).status_code == 409
    assert _approvals(session) == []
    assert approve(dashboard, newer["package_id"]).status_code == 303


def test_automation_scope_needs_the_autonomy_level(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    assert 'value="automation_submits"' not in page
    assert approve(dashboard, result["package_id"], "automation_submits").status_code == 422
    set_autonomy_for_test(ahome, "submit_with_approval")
    assert 'value="automation_submits"' in dashboard.get(f"/approvals/{result['package_id']}").text
    assert approve(dashboard, result["package_id"], "automation_submits").status_code == 303
    assert [a.scope for a in _approvals(session)] == ["automation_submits"]


def test_revoke(ahome, dashboard, make_app, session):
    ids, result = _ready(ahome, make_app)
    pid = result["package_id"]
    approve(dashboard, pid)
    page = dashboard.get(f"/approvals/{pid}").text
    fields = form_fields(page, f"/approvals/{pid}/revoke")
    assert dashboard.post(f"/approvals/{pid}/revoke", data={"nonce": fields["nonce"]},
                          headers={"Origin": "https://evil.example.com"}, follow_redirects=False).status_code == 403
    response = dashboard.post(f"/approvals/{pid}/revoke", data={"nonce": fields["nonce"]},
                              headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert response.status_code == 303
    assert all(a.revoked_at is not None for a in _approvals(session))


def test_missing_package_is_404(dashboard):
    assert dashboard.get("/approvals/999").status_code == 404
    assert dashboard.post("/approvals/999/approve", headers={"Origin": "http://testserver"}).status_code == 404


def test_autonomy_settings_page(ahome, dashboard):
    from ajs.services.profile import load_profile, policies

    def level():
        return policies(load_profile(ahome)).get("autonomy")

    def post(page, data, origin="http://testserver"):
        fields = form_fields(page, "/settings/autonomy")
        payload = {"nonce": fields["nonce"], **data}
        return dashboard.post("/settings/autonomy", data=payload, headers={"Origin": origin}, follow_redirects=False)

    page = dashboard.get("/settings/autonomy").text
    assert "prepare_only" in page or "Prepare only" in page
    code = form_fields(page, "/settings/autonomy")["code"]
    assert post(page, {"level": "submit_with_approval", "code": code, "understood": "yes"}, origin="https://evil.example.com").status_code == 403
    page = dashboard.get("/settings/autonomy").text
    assert post(page, {"level": "submit_with_approval"}).status_code == 422  # raising needs the box and the code
    assert level() == "prepare_only"
    page = dashboard.get("/settings/autonomy").text
    code = form_fields(page, "/settings/autonomy")["code"]
    assert post(page, {"level": "submit_with_approval", "code": code, "understood": "yes"}).status_code == 303
    assert level() == "submit_with_approval"
    page = dashboard.get("/settings/autonomy").text
    assert post(page, {"level": "prepare_only"}).status_code == 303  # lowering is always allowed
    assert level() == "prepare_only"


# --------------------------------------------------------------------------- sending after the approval (M1, M2, M3, M4)

HTMX = {"HX-Request": "true"}


def _letter(tmp_path, text="Dear Acme Robotics team,\n\nI would like to join you.\n\nKind regards,\nAlex Example\n"):
    path = tmp_path / "letter.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_unapproved_package_has_no_sent_button_and_cannot_be_marked_sent(ahome, dashboard, make_app, session, tmp_path):
    from ajs.models import Application, Decision

    ids, result = _ready(ahome, make_app)
    page = dashboard.get("/applications").text
    assert "Waiting for your approval" in page and f'href="/approvals/{result["package_id"]}"' in page
    assert "Review and approve" in page
    assert "Ready to send" not in page and "I have sent it" not in page
    # Neither a bare click nor a "report" may get around the approval of a sealed package.
    assert dashboard.post(f"/ui/applications/{ids['app']}/sent", headers=HTMX).status_code == 409
    assert dashboard.post(f"/ui/applications/{ids['app']}/sent", data={"reported": "sent it"}, headers=HTMX).status_code == 409
    session.expire_all()
    assert session.get(Application, ids["app"]).status == "draft"
    assert session.get(Decision, result["decision_id"]).status == "pending"
    assert _approvals(session) == []


def test_approved_package_is_sent_through_the_approval(ahome, dashboard, make_app, session, tmp_path):
    from ajs.models import Application, CvVersion, Decision, Submission
    from ajs.services.decisions import add_decision

    answers = [{"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": True}]
    ids, result = _ready(ahome, make_app, tmp_path, answers)
    pid = result["package_id"]
    prepare_again = prepare(ahome, ids["app"], ids["cv"], letter_path=_letter(tmp_path), answers_path=write_answers(tmp_path, answers))
    assert prepare_again["package_id"] != pid
    pid = prepare_again["package_id"]
    follow_up = add_decision(session, question="Did the application for 'Robotics Integration Engineer' arrive?",
                             entity_type="application", entity_id=ids["app"])
    session.commit()
    assert approve(dashboard, pid).status_code == 303

    # The approval page now says what happens next, with the package's own files.
    detail = dashboard.get(f"/approvals/{pid}").text
    assert "What happens next" in detail and "Open the form" in detail
    assert f'href="/approvals/{pid}/cv?download=1"' in detail and "Alex_Example_CV.pdf" in detail
    assert "I would like to join you." in detail and f'hx-post="/ui/applications/{ids["app"]}/sent"' in detail

    # The Applications page lists it as ready, built from the sealed package (not from the CV version's path).
    page = dashboard.get("/applications").text
    ready = page.split("Ready to send", 1)[1].split("<h2>", 1)[0]
    assert "Robotics Integration Engineer" in ready and "Alex_Example_CV.pdf" in ready
    assert "https://jobs.example.com/acme/robotics-integration-engineer" in ready
    assert "Notice period" in ready and "1 month" in ready and "Kind regards,\nAlex Example" in ready
    assert str(ids["pdf"]) not in page and "Ctrl+L" not in page
    download = dashboard.get(f"/approvals/{pid}/cv?download=1")
    assert download.status_code == 200 and download.headers["content-disposition"].startswith("attachment")
    assert "Alex_Example_CV.pdf" in download.headers["content-disposition"]

    response = dashboard.post(f"/ui/applications/{ids['app']}/sent", headers=HTMX)
    assert response.status_code == 200 and response.headers["HX-Refresh"] == "true"
    session.expire_all()
    app = session.get(Application, ids["app"])
    assert app.status == "applied" and app.applied_at is not None
    (approval,) = _approvals(session)
    assert approval.consumed_at is not None  # the approval was used, once
    (sub,) = session.exec(select(Submission).where(Submission.application_id == ids["app"])).all()
    assert sub.method == "user" and sub.approval_id == approval.id and sub.package_id == pid
    assert session.get(Decision, prepare_again["decision_id"]).status != "pending"
    assert session.get(Decision, follow_up.id).status == "cancelled"
    assert session.get(CvVersion, ids["cv"]).locked_at is not None  # the sent CV stays as it was
    assert dashboard.post(f"/ui/applications/{ids['app']}/sent", headers=HTMX).status_code == 200  # nothing more happens
    assert len(session.exec(select(Submission).where(Submission.application_id == ids["app"])).all()) == 1
    after = dashboard.get(f"/approvals/{pid}").text
    assert "Recorded as sent" in after and "What happens next" not in after


def test_approval_page_lists_the_flagged_claims_in_plain_words(ahome, dashboard, make_app, session):
    from ajs.models import CvVersion

    ids = make_app()
    sentence = "Reduced failed nightly runs from about 10 to about 2 per month."
    cv = session.get(CvVersion, ids["cv"])
    cv.audit_status = "accepted_by_user"  # unaccepted flags never reach a package (see test_flagged_cv_is_refused)
    cv.audit_json = {"status": "accepted_by_user", "accepted": {"keys": [], "reason": "true, from my notes"}, "findings": [
        {"severity": "error", "code": "unsupported_number", "message": "'10' is not supported by the master CV",
         "sentence": sentence, "term": "10"},
        {"severity": "error", "code": "unsupported_number", "message": "'2' is not supported by the master CV",
         "sentence": sentence, "term": "2"},
        {"severity": "error", "code": "unknown_id", "message": "document uses fact 'acme-k8s'", "fact_id": "acme-k8s"},
        {"severity": "warning", "code": "risky_phrase", "message": "only a warning", "sentence": "Not shown.", "term": "x"},
    ]}
    session.add(cv)
    session.commit()
    result = prepare(ahome, ids["app"], ids["cv"])
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    assert sentence in page and "Numbers that are not in your confirmed CV facts: 10, 2." in page
    # A finding that names only a fact shows the fact's text from the master CV, not its id.
    assert "Deployed the dashboard services on Kubernetes." in page and "This is not among your CV facts." in page
    assert "acme-k8s" not in page and "Not shown." not in page
    assert "Tell Claude “remove it” or “it is true”; it will prepare a new version for you to approve." in page
    assert ">Approve anyway<" in page
    assert "fingerprint" not in page.lower() and "Check code" in page and result["short_hash"] in page


def test_clean_package_has_a_plain_approve_button(ahome, dashboard, make_app):
    ids, result = _ready(ahome, make_app)
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    assert ">Approve<" in page and "Approve anyway" not in page and "Please look at this first" not in page


def test_automation_approval_says_claude_sends_it_later(ahome, dashboard, make_app):
    ids, result = _ready(ahome, make_app)
    set_autonomy_for_test(ahome, "submit_with_approval")
    assert approve(dashboard, result["package_id"], "automation_submits").status_code == 303
    page = dashboard.get(f"/approvals/{result['package_id']}").text
    assert "Claude will send it the next time you ask it to continue; you will see the result here." in page
    assert "I have sent it" not in page
    assert "Ready to send" not in dashboard.get("/applications").text


def test_package_decision_links_to_the_approval_page_relatively(ahome, dashboard, make_app):
    ids, result = _ready(ahome, make_app)
    for path in ("/decisions", "/"):
        page = dashboard.get(path).text
        assert f'href="/approvals/{result["package_id"]}"' in page and "Review and approve" in page, path
        assert "127.0.0.1:" not in page and "localhost:" not in page, path
    decisions = dashboard.get("/decisions").text
    assert "I approved it in the dashboard" not in decisions  # no self-report button for an approval
    assert "Nothing is sent from this page." in decisions


@pytest.mark.parametrize("status", ["flagged", "not_run"])
def test_flagged_or_unaudited_cv_is_refused(ahome, make_app, session, status):
    from ajs.models import CvVersion
    from ajs.services.errors import PolicyBlocked

    ids = make_app()
    cv = session.get(CvVersion, ids["cv"])
    cv.audit_status = status
    session.add(cv)
    session.commit()
    with pytest.raises(PolicyBlocked) as info:
        prepare(ahome, ids["app"], ids["cv"])
    assert any(f"CV version {ids['cv']}" in d for d in info.value.details)
    assert not list((ahome.artifacts_dir / "applications" / str(ids["app"])).glob("package-*"))


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/123/", "https://www.xing.com/jobs/x-123"])
def test_professional_network_targets_are_refused(ahome, make_app, url):
    from ajs.services.errors import PolicyBlocked

    ids = make_app()
    with pytest.raises(PolicyBlocked):
        prepare(ahome, ids["app"], ids["cv"], target_url=url)
