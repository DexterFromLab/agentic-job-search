"""Evaluation export/import: validation, coverage, all-or-nothing, plan building."""

import json

import pytest

from ajs.services.errors import ServiceError
from ajs.services.evaluations import import_evaluations, latest_evaluation
from ajs.services.offers import add_offer


@pytest.fixture
def offers(session, profile):
    ids = []
    for index, title in enumerate(["Robotics Engineer", "QA Engineer", "Data Engineer", "Support Engineer"]):
        ids.append(add_offer(session, {"title": title, "company": f"Example Company {index}", "description": f"{title} role."}, profile=profile).offer.id)
    session.commit()
    return ids


def test_import_valid_rows(session, offers):
    rows = [{"offer_id": offers[0], "grade": "a", "score": 88, "reasons": "Strong ROS match", "hard_blockers": []},
            {"offer_id": offers[1], "grade": "X", "reasons": "On-call duty", "hard_blockers": ["on-call duty"]}]
    report = import_evaluations(session, rows, requested=offers[:2])
    session.commit()
    assert report.ok and len(report.stored) == 2 and report.missing == []
    assert latest_evaluation(session, offers[0]).grade == "A"
    assert latest_evaluation(session, offers[1]).hard_blockers == ["on-call duty"]


@pytest.mark.parametrize(
    ("rows", "fragment"),
    [
        ([{"offer_id": 9999, "grade": "A", "reasons": "x"}], "does not exist"),
        ([{"offer_id": "first", "grade": "A", "reasons": "x"}], "offer_id"),
        ([{"grade": "B", "reasons": "x"}], "offer_id"),
        ([{"offer_id": 1, "grade": "D", "reasons": "x"}], "grade"),
        ([{"offer_id": 1, "grade": "X"}], "reasons or hard_blockers"),
        ([{"offer_id": 1, "grade": "A", "reasons": "x", "score": 140}], "score"),
        ([{"offer_id": 1, "grade": "A", "reasons": "x", "verdict": "yes"}], "verdict"),
        ([{"offer_id": 1, "grade": "A", "reasons": "x"}, {"offer_id": 1, "grade": "B", "reasons": "y"}], "twice"),
    ],
)
def test_import_rejects_invalid_rows_and_stores_nothing(session, offers, rows, fragment):
    report = import_evaluations(session, rows)
    session.rollback()
    assert not report.ok and report.stored == []
    assert any(fragment in e for e in report.errors), report.errors
    assert all(latest_evaluation(session, offer_id) is None for offer_id in offers)


def test_coverage_against_requested_batch(session, offers):
    rows = [{"offer_id": offers[0], "grade": "B", "reasons": "ok"}]
    report = import_evaluations(session, rows, requested=offers[:3])
    assert report.ok and report.missing == offers[1:3] and report.warnings
    strict = import_evaluations(session, rows, requested=offers[:3], strict=True)
    assert not strict.ok
    unexpected = import_evaluations(session, [{"offer_id": offers[3], "grade": "C", "reasons": "x"}], requested=offers[:1])
    assert not unexpected.ok and any("not in the requested batch" in e for e in unexpected.errors)


def test_document_shapes(session, offers):
    with pytest.raises(ServiceError):
        import_evaluations(session, {"no": "rows"})
    report = import_evaluations(session, {"batch_id": "eval-1", "evaluations": [{"offer_id": offers[0], "grade": "C", "reasons": "x"}]})
    assert report.ok and report.batch_id == "eval-1"


def test_export_import_round_trip_cli(home, cli, tmp_path):
    payload = [{"title": f"Role {n}", "company": "Acme Robotics", "description": f"Description {n}"} for n in range(5)]
    cli("offers", "add", "--json", "-", stdin=json.dumps(payload))
    out = tmp_path / "batches"
    exported = cli("eval", "export", "--batch-size", "3", "--out", str(out), "--json")
    assert exported.code == 0, exported.err
    batches = exported.json()["batches"]
    assert [len(b["offer_ids"]) for b in batches] == [3, 2]
    batch = json.loads((out / batches[0]["file"].split("/")[-1]).read_text())
    assert batch["requested_ids"] == batches[0]["offer_ids"]
    assert batch["offers"][0]["text"].startswith("Description") or "Description" in batch["offers"][0]["text"]
    assert "email" not in json.dumps(batch["candidate"]).lower() and "phone" not in json.dumps(batch["candidate"]).lower()

    result = {"batch_id": batch["batch_id"], "evaluations": [
        {"offer_id": batch["requested_ids"][0], "grade": "A", "score": 90, "reasons": "Great fit"},
        {"offer_id": batch["requested_ids"][1], "grade": "B", "score": 70, "reasons": "Good fit"},
    ]}
    result_file = out / f"{batch['batch_id']}.result.json"
    result_file.write_text(json.dumps(result))
    assert cli("validate", "evaluations", str(result_file), "--json").json()["ok"] is True
    imported = cli("eval", "import", str(result_file), "--json")
    assert imported.code == 0, imported.err
    data = imported.json()
    assert data["requested"] == 3 and data["missing_offer_ids"] == [batch["requested_ids"][2]]
    assert cli("eval", "import", str(result_file), "--strict").code == 1
    again = cli("eval", "import", str(result_file), "--json").json()
    assert again["stored_evaluation_ids"] == []  # identical rows are not stored twice
    assert [r["grade"] for r in cli("eval", "list", "--grade", "A", "--json").json()] == ["A"]

    # Next export skips evaluated offers.
    assert sum(len(b["offer_ids"]) for b in cli("eval", "export", "--out", str(out), "--json").json()["batches"]) == 3

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"offer_id": 999, "grade": "Q", "reasons": ""}]))
    refused = cli("eval", "import", str(bad))
    assert refused.code == 1 and "Nothing stored" in refused.out
    assert cli("validate", "evaluations", str(bad), "--json").json()["ok"] is False


def test_eval_add_cli(home, cli):
    offer_id = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Role"})).json()["offers"][0]["id"]
    added = cli("eval", "add", "--offer", str(offer_id), "--grade", "c", "--reasons", "Partial match", "--blocker", "relocation", "--json")
    assert added.code == 0, added.err
    assert added.json()["grade"] == "C" and added.json()["hard_blockers"] == ["relocation"]
    assert cli("eval", "add", "--offer", "999", "--grade", "A", "--reasons", "x").code == 1


def test_plan_respects_policies(home, cli):
    payload = [
        {"title": "Role A1", "company": "Acme Robotics"},
        {"title": "Role A2", "company": "Acme Robotics"},
        {"title": "Role A3", "company": "Acme Robotics"},
        {"title": "Role A4", "company": "Acme Robotics"},
        {"title": "Role B", "company": "Example Labs", "description": "Includes on-call duty every other week."},
        {"title": "Role C", "company": "Example Works"},
        {"title": "Role X", "company": "Example Corp"},
    ]
    ids = [o["id"] for o in cli("offers", "add", "--json", "-", stdin=json.dumps(payload)).json()["offers"]]
    grades = ["A", "A", "A", "A", "B", "C", "X"]
    rows = [{"offer_id": i, "grade": g, "score": 90 - n, "reasons": "r"} for n, (i, g) in enumerate(zip(ids, grades))]
    rows[1]["hard_blockers"] = ["requires relocation"]
    assert cli("eval", "import", "-", "--json", stdin=json.dumps(rows)).code == 0
    plan = cli("plan", "build", "--json")
    assert plan.code == 0, plan.err
    data = plan.json()
    assert data["grades"] == ["A", "B"]  # policies.min_grade_to_apply defaults to B
    planned = [item["offer_id"] for item in data["items"]]
    assert planned == [ids[0], ids[2], ids[3]]  # company limit 3, blocker skipped, exclusion skipped
    reasons = {s["offer_id"]: s["reason"] for s in data["skipped"]}
    assert "relocation" in reasons[ids[1]] and "on-call" in reasons[ids[4]]
    assert ids[5] not in planned and ids[6] not in planned
    assert data["decision_id"] is not None
    pending = cli("decisions", "list", "--json").json()
    assert pending[0]["entity_type"] == "plan"
    with_c = cli("plan", "build", "--grades", "A,B,C", "--no-decision", "--json").json()
    assert ids[5] in [item["offer_id"] for item in with_c["items"]] and with_c["decision_id"] is None
