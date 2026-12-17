"""The dashboard approval page: the only place where an approval is created (N1).

Protection checked here: one-time nonce bound to the package hash, 15-minute expiry,
same-origin requests only, review box and typed code, file hashes re-checked at
approval time, revoke, and the autonomy setting behind the same protection.
"""

from __future__ import annotations

import os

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
