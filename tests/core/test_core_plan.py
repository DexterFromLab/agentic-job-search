"""`ajs plan build`: evaluations decide fit; the plan applies policies, limits and exceptions."""

import json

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
        {"offer_id": with_on_call, "grade": "X", "reasons": "On-call duty is excluded", "hard_blockers": ["on-call duty"]},
    ])
    planned, skipped, _ = _plan(cli)
    assert planned == [no_on_call]
    assert with_on_call not in skipped  # grade X is simply not a candidate


def test_grade_floor_blockers_and_order(home, cli):
    ids = _add(cli, [{"title": f"Role {n}", "company": f"Example Company {n}"} for n in range(5)])
    _evaluate(cli, [
        {"offer_id": ids[0], "grade": "B", "score": 70, "reasons": "r"},
        {"offer_id": ids[1], "grade": "A", "score": 80, "reasons": "r"},
        {"offer_id": ids[2], "grade": "A", "score": 95, "reasons": "r", "hard_blockers": ["requires relocation"]},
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
        {"offer_id": blocked, "grade": "X", "reasons": "onsite only", "hard_blockers": ["onsite"]},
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
