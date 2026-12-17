"""Evaluation export/import: validation, coverage, all-or-nothing, plan building."""

import json

import pytest

from ajs.services.errors import ServiceError
from ajs.services.evaluations import import_evaluations, latest_evaluation
from ajs.services.offers import add_offer

ON_CALL_BLOCKER = 'exclusion \'on-call duty\': "You will join the 24/7 on-call rotation"'


@pytest.fixture
def offers(session, profile):
    ids = []
    for index, title in enumerate(["Robotics Engineer", "QA Engineer", "Data Engineer", "Support Engineer"]):
        ids.append(add_offer(session, {"title": title, "company": f"Example Company {index}", "description": f"{title} role."}, profile=profile).offer.id)
    session.commit()
    return ids


def test_import_valid_rows(session, offers):
    rows = [{"offer_id": offers[0], "grade": "a", "score": 88, "reasons": "Strong ROS match", "hard_blockers": []},
            {"offer_id": offers[1], "grade": "X", "reasons": "On-call duty", "hard_blockers": [ON_CALL_BLOCKER]}]
    report = import_evaluations(session, rows, requested=offers[:2])
    session.commit()
    assert report.ok and len(report.stored) == 2 and report.missing == []
    assert latest_evaluation(session, offers[0]).grade == "A"
    assert latest_evaluation(session, offers[1]).hard_blockers == [ON_CALL_BLOCKER]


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
        # Evaluator results: A/B/C need reasons, every blocker quotes the posting.
        ([{"offer_id": 1, "grade": "A"}], "grade A needs reasons"),
        ([{"offer_id": 1, "grade": "B", "reasons": "  "}], "grade B needs reasons"),
        ([{"offer_id": 1, "grade": "X", "hard_blockers": ["on-call duty"]}], "without a quote"),
        ([{"offer_id": 1, "grade": "X", "reasons": "r", "hard_blockers": [ON_CALL_BLOCKER, "remote: onsite"]}], "without a quote"),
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
    assert not report.ok and report.missing == offers[1:3] and report.stored == []
    assert any("have no evaluation" in e and "--allow-partial" in e for e in report.errors)
    partial = import_evaluations(session, rows, requested=offers[:3], allow_partial=True)
    assert partial.ok and partial.missing == offers[1:3] and partial.warnings and len(partial.stored) == 1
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
    validated = cli("validate", "evaluations", str(result_file), "--json").json()
    assert validated["ok"] is False and validated["missing_offer_ids"] == [batch["requested_ids"][2]]
    assert cli("validate", "evaluations", str(result_file), "--allow-partial", "--json").json()["ok"] is True
    refused_partial = cli("eval", "import", str(result_file), "--json")
    assert refused_partial.code == 1 and refused_partial.json()["stored_evaluation_ids"] == []
    imported = cli("eval", "import", str(result_file), "--allow-partial", "--json")
    assert imported.code == 0, imported.err
    data = imported.json()
    assert data["requested"] == 3 and data["missing_offer_ids"] == [batch["requested_ids"][2]]
    again = cli("eval", "import", str(result_file), "--allow-partial", "--json").json()
    assert again["stored_evaluation_ids"] == []  # identical rows are not stored twice
    assert [r["grade"] for r in cli("eval", "list", "--grade", "A", "--json").json()] == ["A"]

    # Next export skips evaluated offers.
    assert sum(len(b["offer_ids"]) for b in cli("eval", "export", "--out", str(out), "--json").json()["batches"]) == 3

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"offer_id": 999, "grade": "Q", "reasons": ""}]))
    refused = cli("eval", "import", str(bad))
    assert refused.code == 1 and "Nothing stored" in refused.err
    assert cli("validate", "evaluations", str(bad), "--json").json()["ok"] is False


def test_eval_add_cli(home, cli):
    offer_id = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Role"})).json()["offers"][0]["id"]
    added = cli("eval", "add", "--offer", str(offer_id), "--grade", "c", "--reasons", "Partial match", "--blocker", "relocation", "--json")
    assert added.code == 0, added.err
    assert added.json()["grade"] == "C" and added.json()["hard_blockers"] == ["relocation"]
    assert cli("eval", "add", "--offer", "999", "--grade", "A", "--reasons", "x").code == 1
