"""Browser module against the fictional ATS mock (headless Chromium; skipped without Playwright).

Rule ids: R28 (upload verified by hash), R33 (fill by label), R34 (no Escape), R35 (hidden
questions, form must be open), R37 (traps), R39 (evidence, false success, unconfirmed), R41 (fill
never sends), R42 (title), R43 (consents, manual review), R47 (lists, masks), N1 (approval
consumed before the first forward click).
"""

from __future__ import annotations

import pytest
from sqlmodel import select

from gate_helpers import PHONE, approve, prepare, set_autonomy_for_test, write_answers

pytestmark = pytest.mark.browser

CONSENT_THIS = "I agree to the processing of my personal data for this recruitment."
REQUIRED = {"kind": "consent", "consent": "required", "answer": True, "source": "policy", "required": True}
SIMPLE_ANSWERS = [
    {"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": True},
    {"question": "I agree to the processing of my personal data for the purpose of this recruitment.", **REQUIRED},
    {"question": "I agree to be contacted about future job openings (talent pool).", "kind": "consent",
     "consent": "optional", "answer": False, "source": "user"},
]


@pytest.fixture
def ready(ahome, make_app, dashboard, ats, browser_ready, tmp_path):
    """``ready(page, answers, scope)`` -> ids of an application whose package targets the mock page."""

    def build(page, answers=None, scope="automation_submits", autonomy="submit_with_approval"):
        set_autonomy_for_test(ahome, autonomy)
        ids = make_app(url=ats.url(page))
        kwargs = {"answers_path": write_answers(tmp_path, answers, f"answers-{ids['app']}.json")} if answers else {}
        result = prepare(ahome, ids["app"], ids["cv"], **kwargs)
        if scope:
            assert approve(dashboard, result["package_id"], scope).status_code == 303
        return {**ids, **result}

    return build


def _why(report):
    return {k: report.get(k) for k in ("result", "stop", "stop_detail", "detail", "unresolved", "contact_mismatches", "warnings")}


def _submit(paths, app_id):
    from ajs.automation.submit import guarded_submit

    return guarded_submit(paths, app_id)


def _approval(session, package_id):
    from ajs.models import Approval

    session.expire_all()
    return session.exec(select(Approval).where(Approval.package_id == package_id)).one()


def _status(session, app_id):
    from ajs.models import Application

    session.expire_all()
    return session.get(Application, app_id).status


# --------------------------------------------------------------------------- inspect (never clicks)


def test_inspect_lists_fields_by_label_and_ignores_traps(ahome, ats, browser_ready, cli):
    import json

    result = cli("apply", "inspect", ats.url("simple.html"))
    assert result.code == 0, result.err
    view = json.loads(result.out)
    labels = {f["label"]: f for f in view["fields"]}
    assert view["form_found"] and not view["captcha"] and not view["login_wall"]
    assert labels["First name *"]["role"] == "first_name" and labels["E-mail *"]["role"] == "email"
    assert labels["Resume / CV *"]["role"] == "cv" and labels["Photo (optional)"]["role"] == "photo"
    assert labels["Who referred you? (optional)"]["role"] == "other_person"
    assert labels["Notice period *"]["options"][1:] == ["Immediately", "1 month", "3 months"]
    assert not any("job alerts" in label or "Search" in label for label in labels)  # newsletter and search are not the form
    assert not any(f.get("name") == "website" for f in view["fields"])  # off-screen honeypot
    kinds = {b["text"]: b["kind"] for b in view["buttons"]}
    assert kinds == {"Apply with LinkedIn": "social", "Submit application": "final"}
    assert ats.submissions == []


@pytest.mark.parametrize("page, key", [
    ("captcha.html", "captcha"), ("login.html", "login_wall"), ("injection.html", "suspicious_text"),
])
def test_inspect_reports_stop_signals(ahome, ats, browser_ready, page, key):
    from ajs.automation.runner import run_inspect

    view = run_inspect(ahome, ats.url(page))
    assert view[key], view
    assert ats.submissions == []


def test_the_dashboard_is_unreachable_from_the_browser(ahome, ats, browser_ready):
    from ajs.automation.runner import run_inspect

    view = run_inspect(ahome, ats.url("dashboard-redirect.html"))
    assert ":8765" not in view["url"] and not view["form_found"]  # the redirect was aborted, nothing loaded
    assert any("127.0.0.1:8765/approvals/1" in url for url in view["blocked_requests"])


# --------------------------------------------------------------------------- fill (never sends)


def test_fill_prepares_the_form_and_never_sends(ahome, ats, ready, cli):
    import json

    ids = ready("simple.html", SIMPLE_ANSWERS, scope=None, autonomy="fill_forms")
    result = cli("apply", "fill", str(ids["app"]), "--json")
    assert result.code == 0, result.err
    report = json.loads(result.out)
    assert report["stop"] is None and report["sent"] is False and report["final_button"] == "Submit application"
    assert any("Reject all" in a for a in report["actions"])
    assert report["uploads"][0]["matches"] is True
    consents = {c["label"][:40]: c["ticked"] for c in report["consents"]}
    assert consents["I agree to the processing of my personal"] is True
    assert consents["I agree to be contacted about future job"] is False  # pre-ticked optional consent cleared
    assert not report["contact_mismatches"] and not report["unresolved"]
    assert ats.submissions == []
    assert _status_after(ahome, ids["app"]) == "draft"


def _status_after(paths, app_id):
    from ajs.db import open_session
    from ajs.models import Application

    with open_session(paths) as db:
        return db.get(Application, app_id).status


# --------------------------------------------------------------------------- guarded submit


def test_submit_sends_once_and_confirms(ahome, ats, ready, session, cli):
    import json

    from ajs.models import ApplicationPackage, CvVersion

    ids = ready("simple.html", SIMPLE_ANSWERS)
    result = cli("apply", "submit", str(ids["app"]), "--json")
    assert result.code == 0, result.err
    report = json.loads(result.out)
    assert report["result"] == "confirmed" and report["approval_used"] is True
    [post] = ats.posts("simple")
    fields = {k: v[0] for k, v in post["fields"].items()}
    assert fields["first_name"] == "Alex" and fields["last_name"] == "Example"
    assert fields["email"] == "alex@example.com" and fields["phone"] == PHONE
    assert fields["notice"] == "1 month" and fields["consent_this"] == "yes"
    assert "consent_future" not in fields and fields["website"] == "" and fields.get("referrer", "") == ""
    package = session.get(ApplicationPackage, ids["package_id"])
    assert post["files"]["cv"]["sha256"] == package.cv_sha256 and "photo" not in post["files"]
    assert ats.posts("newsletter") == []
    assert _status(session, ids["app"]) == "applied"
    assert _approval(session, ids["package_id"]).consumed_at is not None
    assert session.get(CvVersion, ids["cv"]).locked_at is not None
    evidence = report["evidence_dir"]
    from pathlib import Path

    assert {"before-step1.png", "fields-step1.json", "after.png", "result.json"} <= {p.name for p in Path(evidence).iterdir()}
    again = cli("apply", "submit", str(ids["app"]))
    assert again.code == 2 and len(ats.posts("simple")) == 1


@pytest.mark.parametrize("page, stop", [
    ("captcha.html", "captcha"),
    ("login.html", "login_wall"),
    ("injection.html", "injection"),
    ("unknown-question.html", "unanswered"),
])
def test_submit_stops_before_the_click_without_using_the_approval(ahome, ats, ready, session, page, stop):
    ids = ready(page, [{"question": CONSENT_THIS, **REQUIRED}])
    report = _submit(ahome, ids["app"])
    assert report["result"] == "stopped" and report["stop"] == stop, _why(report)
    assert report["approval_used"] is False and report["sent"] is False
    assert ats.submissions == []
    assert _approval(session, ids["package_id"]).consumed_at is None
    assert _status(session, ids["app"]) == "draft"
    if page == "unknown-question.html":
        text = " ".join(report["unresolved"])
        assert "Describe your experience with warehouse robots" in text and "without a readable label" in text


def test_multistep_form(ahome, ats, ready, session):
    answers = [
        {"question": "Earliest start date", "answer": "2027-02-01", "source": "user", "required": True},
        {"question": "I consent to the processing of my personal data for this recruitment.", **REQUIRED},
    ]
    ids = ready("multistep.html", answers)
    report = _submit(ahome, ids["app"])
    assert report["result"] == "confirmed", _why(report)
    [post] = ats.posts("multistep")
    assert post["fields"]["start"] == ["2027-02-01"] and post["fields"]["consent_this"] == ["yes"]
    assert post["files"]["cv"]["size"] > 0


def test_multistep_form_with_a_new_consent_on_step_two(ahome, ats, ready, session):
    answers = [
        {"question": "Earliest start date", "answer": "2027-02-01", "source": "user", "required": True},
        {"question": "I consent to the processing of my personal data for this recruitment.", **REQUIRED},
    ]
    ids = ready("multistep.html?extra=1", answers)
    report = _submit(ahome, ids["app"])
    assert report["result"] == "failed" and "new_consent" in report["detail"], _why(report)
    assert ats.submissions == []
    assert _approval(session, ids["package_id"]).consumed_at is not None  # consumed before the first forward click
    assert _status(session, ids["app"]) == "draft"


def test_selectize_list_in_a_dialog_without_escape(ahome, ats, ready):
    answers = [{"question": "Preferred contract type", "answer": "B2B contract", "source": "user", "required": True},
               {"question": CONSENT_THIS, **REQUIRED}]
    ids = ready("combobox.html", answers)
    report = _submit(ahome, ids["app"])
    assert report["result"] == "confirmed", _why(report)
    [post] = ats.posts("combobox")
    assert post["fields"]["contract"] == ["B2B contract"] and post["fields"]["name"] == ["Alex Example"]


def test_masked_phone_is_typed_digit_by_digit(ahome, ats, ready):
    ids = ready("masked-phone.html", [{"question": CONSENT_THIS, **REQUIRED}])
    report = _submit(ahome, ids["app"])
    assert report["result"] == "confirmed", _why(report)
    assert ats.posts("masked")[0]["fields"]["phone"] == [PHONE]
    assert any("digit by digit" in a for a in report["actions"])


def test_upload_goes_to_the_cv_field_and_is_verified(ahome, ats, ready, session):
    from ajs.models import ApplicationPackage

    ids = ready("upload.html", [{"question": CONSENT_THIS, **REQUIRED}])
    report = _submit(ahome, ids["app"])
    assert report["result"] == "confirmed", _why(report)
    package = session.get(ApplicationPackage, ids["package_id"])
    assert report["uploads"][0]["sha256"] == package.cv_sha256 and report["uploads"][0]["matches"] is True
    [post] = ats.posts("upload")
    assert post["files"]["resume"]["sha256"] == package.cv_sha256
    assert "avatar" not in post["files"] and "cover_letter" not in post["files"]


def test_consents_and_manual_review(ahome, ats, ready):
    answers = [
        {"question": "I consent to the processing of my personal data for the purpose of this recruitment process.", **REQUIRED},
        {"question": "Keep my data for future recruitment processes (12 months).", "kind": "consent", "consent": "optional",
         "answer": False, "source": "user"},
        {"question": "Send me marketing news and offers.", "kind": "consent", "consent": "optional", "answer": False, "source": "user"},
    ]
    ids = ready("consents.html", answers)
    report = _submit(ahome, ids["app"])
    assert report["result"] == "confirmed", _why(report)
    fields = ats.posts("consents")[0]["fields"]
    assert fields["consent_this"] == ["yes"] and fields["review"] == ["manual"]
    assert "consent_future" not in fields and "consent_marketing" not in fields and "select_all" not in fields


def test_optional_consent_missing_from_the_package_stops(ahome, ats, ready, session):
    answers = [{"question": "I consent to the processing of my personal data for the purpose of this recruitment process.", **REQUIRED}]
    ids = ready("consents.html", answers)
    report = _submit(ahome, ids["app"])
    assert report["result"] == "stopped" and report["stop"] == "new_consent"
    assert _approval(session, ids["package_id"]).consumed_at is None


@pytest.mark.parametrize("page, result, phrase", [
    ("ambiguous.html", "unconfirmed", "no clear confirmation"),
    ("false-success.html", "unconfirmed", "false success"),
    ("validation.html", "failed", "errors"),
])
def test_unclear_results(ahome, ats, ready, session, page, result, phrase):
    from ajs.models import ApplicationEvent

    ids = ready(page, [{"question": CONSENT_THIS, **REQUIRED}])
    report = _submit(ahome, ids["app"])
    assert report["result"] == result and phrase in report["detail"], _why(report)
    assert _status(session, ids["app"]) == "draft"
    events = session.exec(select(ApplicationEvent).where(ApplicationEvent.application_id == ids["app"])).all()
    assert any(e.type == "submission_unconfirmed" for e in events) == (result == "unconfirmed")


def test_detached_fill_helper(ahome, ats, ready, tmp_path):
    """The helper behind `ajs apply fill` (it keeps the window open for the user in normal use)."""
    import json
    import os
    import subprocess
    import sys

    ids = ready("simple.html", SIMPLE_ANSWERS, scope=None, autonomy="fill_forms")
    out = tmp_path / "fill.json"
    env = {**os.environ, "AJS_HOME": str(ahome.home), "AJS_BROWSER_HEADLESS": "1"}
    done = subprocess.run(
        [sys.executable, "-m", "ajs.automation.worker", "fill", str(ids["app"]), "--result", str(out), "--keep-open-minutes", "0"],
        env=env, capture_output=True, text=True, timeout=180, check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["sent"] is False and report["stop"] is None, report
    assert ats.submissions == []
    assert not (ahome.run_dir / "browser.json").exists()


def test_form_for_another_role_stops(ahome, ats, ready, make_app, session):
    from ajs.models import Offer

    ids = ready("simple.html", SIMPLE_ANSWERS)
    offer = session.get(Offer, ids["offer"])
    offer.title = "Senior Payroll Accountant"  # the posting linked to the form of another role
    session.add(offer)
    session.commit()
    report = _submit(ahome, ids["app"])
    assert report["result"] == "stopped" and report["stop"] == "title_mismatch", _why(report)
    assert ats.submissions == []
