"""`ajs plan build`: evaluations decide fit; the plan applies policies, limits and exceptions."""

import json
from pathlib import Path

import pytest


def _add(cli, offers):
    result = cli("offers", "add", "--json", "-", stdin=json.dumps(offers))
    assert result.code == 0, result.err
    return [o["id"] for o in result.json()["offers"]]


def _evaluate(cli, rows):
    result = cli("eval", "import", "-", "--json", stdin=json.dumps(rows))
    assert result.code == 0, result.out + result.err


def _plan(cli, *extra):
    result = cli("plan", "build", "--no-decision", "--json", *extra)
    assert result.code == 0, result.err
    data = result.json()
    return [i["offer_id"] for i in data["items"]], {s["offer_id"]: s["reason"] for s in data["skipped"]}, data


def test_exclusions_are_not_matched_as_text(home, cli):
    """The profile excludes "on-call duty"; a posting saying there is none must not be skipped."""
    no_on_call, with_on_call = _add(cli, [
        {"title": "Platform Engineer", "company": "Acme Robotics", "description": "No on-call rotation and no on-call duty, ever."},
        {"title": "SRE", "company": "Example Labs", "description": "Includes on-call duty every other week."},
    ])
    _evaluate(cli, [
        {"offer_id": no_on_call, "grade": "A", "score": 90, "reasons": "Strong fit; explicitly no on-call"},
        {"offer_id": with_on_call, "grade": "X", "reasons": "On-call duty is excluded",
         "hard_blockers": ['exclusion \'on-call duty\': "Includes on-call duty every other week."']},
    ])
    planned, skipped, data = _plan(cli)
    assert planned == [no_on_call]
    # Grade X is not a candidate; when an exclusion caused it, the skip list says which one.
    assert skipped[with_on_call].startswith("your exclusion: exclusion 'on-call duty'")
    assert data["needs_reevaluation"] == []  # graded with the profile's current exclusions


def test_grade_floor_blockers_and_order(home, cli):
    ids = _add(cli, [{"title": f"Role {n}", "company": f"Example Company {n}"} for n in range(5)])
    _evaluate(cli, [
        {"offer_id": ids[0], "grade": "B", "score": 70, "reasons": "r"},
        {"offer_id": ids[1], "grade": "A", "score": 80, "reasons": "r"},
        {"offer_id": ids[2], "grade": "A", "score": 95, "reasons": "r", "hard_blockers": ['relocation: "requires relocation"']},
        {"offer_id": ids[3], "grade": "C", "score": 60, "reasons": "r"},
        {"offer_id": ids[4], "grade": "A", "score": 85, "reasons": "r"},
    ])
    planned, skipped, data = _plan(cli)
    assert data["grades"] == ["A", "B"]  # policies.min_grade_to_apply defaults to B
    assert planned == [ids[4], ids[1], ids[0]]
    assert "relocation" in skipped[ids[2]]
    assert cli("profile", "set", "policies.min_grade_to_apply", "C").code == 0
    assert _plan(cli)[0] == [ids[4], ids[1], ids[0], ids[3]]
    assert _plan(cli, "--grades", "A")[0] == [ids[4], ids[1]]
    assert _plan(cli, "--max", "1")[0] == [ids[4]]


def test_plan_size_is_checked_before_the_company_quota(home, cli):
    ids = _add(cli, [{"title": f"Acme role {n}", "company": "Acme Robotics"} for n in range(4)])
    _evaluate(cli, [{"offer_id": i, "grade": "A", "score": 90 - n, "reasons": "r"} for n, i in enumerate(ids)])
    planned, skipped, _ = _plan(cli, "--max", "1")
    assert planned == ids[:1]
    assert all(skipped[i] == "beyond the requested plan size" for i in ids[1:])


def test_closed_duplicate_and_applied_offers_are_skipped(home, cli):
    ids = _add(cli, [{"title": f"Role {n}", "company": f"Example Company {n}"} for n in range(4)])
    _evaluate(cli, [{"offer_id": i, "grade": "A", "score": 80, "reasons": "r"} for i in ids])
    assert cli("offers", "archive", str(ids[0]), "--reason", "closed").code == 0
    assert cli("offers", "update", str(ids[1]), "--set", "live_status=expired").code == 0
    assert cli("offers", "update", str(ids[2]), "--set", f"duplicate_of_id={ids[3]}").code == 0
    assert cli("apps", "create", "--offer", str(ids[3])).code == 0
    planned, skipped, _ = _plan(cli)
    assert planned == []
    assert "archived" in skipped[ids[0]] and "closed" in skipped[ids[1]]
    assert "repost" in skipped[ids[2]] and "already has an application" in skipped[ids[3]]


def test_company_and_group_limits(home, cli):
    acme = _add(cli, [{"title": f"Acme role {n}", "company": "Acme Robotics"} for n in range(4)])
    sister = _add(cli, [{"title": "Sister role", "company": "Acme Robotics Services"}])
    _evaluate(cli, [{"offer_id": i, "grade": "A", "score": 90 - n, "reasons": "r"} for n, i in enumerate(acme + sister)])
    planned, skipped, _ = _plan(cli)
    assert planned == acme[:3] + sister  # limit 3 per company
    assert "company limit (3)" in skipped[acme[3]]
    for company in cli("companies", "list", "--json").json():
        assert cli("companies", "update", str(company["id"]), "--set", "group_name=Acme Group").code == 0
    planned, skipped, _ = _plan(cli)
    assert planned == acme[:3] and "group Acme Group" in skipped[sister[0]]


def test_reapply_cooldown_skips_recently_applied_role(home, cli):
    first = _add(cli, [{"title": "Robotics Engineer", "company": "Acme Robotics"}])[0]
    assert cli("apps", "create", "--offer", str(first), "--status", "applied").code == 0
    assert cli("apps", "status", "1", "rejected").code == 0
    repost = _add(cli, [{"title": "Robotics Engineer", "company": "Acme Robotics", "location": "Remote"}])[0]
    _evaluate(cli, [{"offer_id": repost, "grade": "A", "score": 90, "reasons": "r"}])
    planned, skipped, _ = _plan(cli)
    assert planned == [] and "reapply_cooldown_days" in skipped[repost]


def test_user_exception_includes_offer_despite_evaluation(home, cli):
    low, blocked, unevaluated = _add(cli, [
        {"title": "Junior role", "company": "Example Labs"},
        {"title": "Onsite role", "company": "Example Works"},
        {"title": "Friend's team", "company": "Example Corp"},
    ])
    _evaluate(cli, [
        {"offer_id": low, "grade": "C", "score": 40, "reasons": "too junior"},
        {"offer_id": blocked, "grade": "X", "reasons": "onsite only", "hard_blockers": ['work mode: "On-site five days a week"']},
    ])
    assert _plan(cli)[0] == []
    for offer_id, reason in ((low, "Wants this team"), (blocked, "yes"), (unevaluated, "Referral from a friend")):
        result = cli("offers", "update", str(offer_id), "--set", f"user_exception={reason}", "--json")
        assert result.code == 0, result.err
    assert cli("offers", "show", str(blocked), "--json").json()["offer"]["user_exception"] == "yes"  # text kept as typed
    planned, _, data = _plan(cli)
    assert sorted(planned) == sorted([low, blocked, unevaluated])
    assert {i["offer_id"]: i["user_exception"] for i in data["items"]}[unevaluated] == "Referral from a friend"
    assert planned[-1] == unevaluated  # no evaluation -> after evaluated offers
    # Exceptions do not bypass limits or closed postings.
    assert cli("offers", "archive", str(low), "--reason", "closed").code == 0
    assert low not in _plan(cli)[0]
    assert cli("offers", "update", str(blocked), "--set", "user_exception=").code == 0
    assert _plan(cli)[0] == [unevaluated]


def test_plan_creates_decision_and_file(home, cli):
    offer = _add(cli, [{"title": "Robotics Engineer", "company": "Acme Robotics", "salary_max": 1000, "salary_currency": "EUR"}])[0]
    _evaluate(cli, [{"offer_id": offer, "grade": "A", "score": 90, "reasons": "r"}])
    assert cli("profile", "set", "compensation.minimum_monthly", "5000").code == 0
    result = cli("plan", "build", "--json")
    data = result.json()
    assert [i["offer_id"] for i in data["items"]] == [offer]  # salary is the evaluator's call; flagged only
    assert data["items"][0]["below_minimum"] is True
    decision = cli("decisions", "list", "--json").json()[0]
    assert decision["id"] == data["decision_id"] and decision["entity_type"] == "plan"
    assert "pays less than your minimum" in decision["context"]
    assert data["file"].startswith(str(home.artifacts_dir))
    text = cli("plan", "build", "--no-decision")
    assert "below your minimum" in text.out


@pytest.mark.parametrize("value", ["5", "true"])
def test_user_exception_text_is_stored_verbatim(home, cli, value):
    offer = _add(cli, [{"title": "Role", "company": "Example Labs"}])[0]
    assert cli("offers", "update", str(offer), "--set", f"user_exception={value}").code == 0
    assert cli("offers", "show", str(offer), "--json").json()["offer"]["user_exception"] == value


def test_new_exclusion_flags_earlier_grades_for_re_evaluation(home, cli, tmp_path):
    graded, later = _add(cli, [
        {"title": "Platform Engineer", "company": "Acme Robotics", "description": "Weekend shifts every month."},
        {"title": "Backend Engineer", "company": "Example Labs"},
    ])
    _evaluate(cli, [{"offer_id": graded, "grade": "A", "score": 90, "reasons": "Strong fit"}])
    planned, _, data = _plan(cli)
    assert planned == [graded] and data["needs_reevaluation"] == []
    assert data["items"][0]["needs_reevaluation"] is False

    # The user adds an exclusion: the earlier A may now be wrong.
    assert cli("profile", "set", "exclusions", "[on-call duty, weekend shifts]").code == 0
    planned, _, data = _plan(cli)
    assert planned == [graded]  # still planned (the plan does not judge text), but flagged
    assert [r["offer_id"] for r in data["needs_reevaluation"]] == [graded]
    assert data["needs_reevaluation"][0]["grade"] == "A"
    assert data["items"][0]["needs_reevaluation"] is True
    assert "re-evaluated" in cli("plan", "build", "--no-decision").out

    # Re-evaluation exports only the stale offer; importing it with the new exclusions clears the flag.
    out = tmp_path / "stale"
    exported = cli("eval", "export", "--status", "new,shortlisted", "--stale", "--out", str(out), "--json").json()
    assert [b["offer_ids"] for b in exported["batches"]] == [[graded]]
    batch = json.loads(Path(exported["batches"][0]["file"]).read_text())
    assert batch["candidate"]["exclusions"] == ["on-call duty", "weekend shifts"]
    result = out / f"{batch['batch_id']}.result.json"
    result.write_text(json.dumps({"batch_id": batch["batch_id"], "evaluations": [
        {"offer_id": graded, "grade": "X", "reasons": "Weekend shifts",
         "hard_blockers": ['exclusion \'weekend shifts\': "Weekend shifts every month."']},
    ]}))
    imported = cli("eval", "import", str(result), "--json")
    assert imported.code == 0, imported.out
    planned, skipped, data = _plan(cli)
    assert planned == [] and data["needs_reevaluation"] == []
    assert skipped[graded].startswith("your exclusion:")
    assert later not in skipped  # never evaluated: neither planned nor flagged


def test_evaluations_without_recorded_exclusions_are_flagged(home, cli, session):
    from ajs.services.evaluations import add_evaluation

    offer = _add(cli, [{"title": "Robotics Engineer", "company": "Acme Robotics"}])[0]
    add_evaluation(session, {"offer_id": offer, "grade": "B", "reasons": "Older evaluation"})  # no exclusions given
    session.commit()
    _, _, data = _plan(cli)
    assert data["needs_reevaluation"][0]["reason"] == "evaluated before exclusions were recorded"


@pytest.mark.parametrize(
    ("offer", "profile_currency", "expected_below", "note"),
    [
        ({"salary_max": 1000, "salary_currency": "EUR", "salary_period": "month"}, "EUR", True, None),
        ({"salary_max": 1000, "salary_currency": "EUR"}, "EUR", True, "read as per month"),
        # 190 PLN with no period looks hourly: about 32 000 PLN a month, not 190.
        ({"salary_min": 150, "salary_max": 190, "salary_currency": "PLN"}, "PLN", False, "read as per hour"),
        ({"salary_max": 15000, "salary_currency": "EUR"}, "EUR", False, "not compared"),  # month or year?
        ({"salary_max": 3000, "salary_currency": "CHF", "salary_period": "month"}, "EUR", False, "cannot compare"),
    ],
)
def test_pay_floor_is_compared_only_when_period_and_currency_allow(home, cli, offer, profile_currency, expected_below, note):
    assert cli("profile", "set", "compensation.currency", profile_currency).code == 0
    assert cli("profile", "set", "compensation.minimum_monthly", "5000").code == 0
    offer_id = _add(cli, [{"title": "Robotics Engineer", "company": "Acme Robotics", **offer}])[0]
    _evaluate(cli, [{"offer_id": offer_id, "grade": "A", "score": 90, "reasons": "r"}])
    item = _plan(cli)[2]["items"][0]
    assert item["below_minimum"] is expected_below
    assert (item["salary_note"] is None) if note is None else (note in item["salary_note"])
