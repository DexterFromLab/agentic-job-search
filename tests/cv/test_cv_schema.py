from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

import pytest
import yaml

from ajs.cv import (
    ERROR,
    WARNING,
    MasterCVError,
    build_master,
    load_master,
    read_master_yaml,
    unconfirmed_facts,
    validate_master,
)
from ajs.cv.schema import PRESENT, PartialDate, months_between, parse_date

SKELETON = Path(__file__).resolve().parents[2] / "templates" / "profile" / "master-cv.skeleton.yaml"


def codes(issues, severity=None):
    return {i.code for i in issues if severity is None or i.severity == severity}


def test_fixture_is_valid(master_path):
    issues = validate_master(read_master_yaml(master_path))
    assert not [i for i in issues if i.severity == ERROR], [i.render() for i in issues]


def test_load_master_builds_model(master):
    assert master.person.name == "Alex Example"
    assert master.person.email == "alex@example.com"
    acme = master.fact("exp-acme").obj
    assert acme.end == PRESENT
    assert acme.start == PartialDate(2021, 3)
    assert [b.id for b in acme.bullets][:2] == ["acme-api", "acme-tests"]
    # skill refs resolved by id, name ("pytest") and alias ("Postgres")
    assert master.fact("acme-tests").obj.skills == ["sk-pytest"]
    assert master.fact("globex-etl").obj.skills == ["sk-python", "sk-postgres"]
    assert master.fact("acme-api").parent_id == "exp-acme"
    assert len(master.sha256) == 64


def test_unconfirmed_facts_include_children_of_unconfirmed_roles(master):
    ids = {f.id for f in unconfirmed_facts(master)}
    assert {"acme-k8s", "exp-initrode", "initrode-qa", "cert-cka", "lang-de", "sk-kubernetes", "sum-draft"} == ids
    assert not master.is_confirmed("initrode-qa")  # own flag true, parent unconfirmed
    assert master.is_confirmed("acme-api")


def test_skeleton_parses_and_only_lacks_the_name():
    data = read_master_yaml(SKELETON)
    issues = validate_master(data)
    errors = [i for i in issues if i.severity == ERROR]
    assert [(i.code, i.path) for i in errors] == [("missing_field", "person.name")]


def _base(master_path):
    return copy.deepcopy(read_master_yaml(master_path))


def test_duplicate_and_invalid_ids(master_path):
    data = _base(master_path)
    data["skills"].append({"id": "sk-python", "name": "Python again", "confirmed": True})
    data["languages"].append({"id": "Bad Id", "name": "French", "level": "B1", "confirmed": True})
    data["education"].append({"degree": "MSc", "institution": "Somewhere", "confirmed": True})
    issues = validate_master(data)
    assert {"duplicate_id", "invalid_id", "missing_id"} <= codes(issues, ERROR)


def test_confirmed_flag_rules(master_path):
    data = _base(master_path)
    del data["skills"][0]["confirmed"]
    data["skills"][1]["confirmed"] = "yes"
    issues = validate_master(data)
    assert "confirmed_missing" in codes(issues, WARNING)
    assert "invalid_confirmed" in codes(issues, ERROR)
    master, _ = build_master(data)
    assert not master.is_confirmed("sk-python")  # missing flag counts as unconfirmed


def test_dates_levels_refs_and_unknown_keys(master_path):
    data = _base(master_path)
    data["experience"][1]["start"] = "spring 2018"
    data["experience"][0]["bullets"][0]["skills"] = ["sk-nonexistent"]
    data["education"][0]["start"], data["education"][0]["end"] = 2018, 2014
    data["languages"][0]["level"] = "fluent"
    data["hobbies"] = ["chess"]
    data["person"]["contacts"]["email"] = "not-an-email"
    issues = validate_master(data)
    assert {"invalid_date", "unknown_skill_ref", "invalid_range", "language_level", "unknown_section", "invalid_email"} <= codes(issues, ERROR)


def test_missing_required_fields(master_path):
    data = _base(master_path)
    data["experience"][0].pop("org")
    data["experience"][0].pop("start")
    data["experience"][0]["bullets"][0]["text"] = ""
    issues = validate_master(data)
    paths = {i.path for i in issues if i.code == "missing_field"}
    assert {"experience[0].org", "experience[0].start", "experience[0].bullets[0].text"} <= paths


def test_load_master_strict_raises(tmp_path, master_path):
    data = _base(master_path)
    data["languages"][0]["level"] = "Z9"
    p = tmp_path / "master.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(MasterCVError) as exc:
        load_master(p)
    assert any(i.code == "language_level" for i in exc.value.issues)
    assert load_master(p, strict=False).person.name == "Alex Example"


def test_read_master_yaml_errors(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("person: [unclosed", encoding="utf-8")
    with pytest.raises(MasterCVError):
        read_master_yaml(bad)
    lst = tmp_path / "list.yaml"
    lst.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(MasterCVError):
        read_master_yaml(lst)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2021-03", PartialDate(2021, 3)),
        ("03/2021", PartialDate(2021, 3)),
        (2019, PartialDate(2019)),
        ("2019", PartialDate(2019)),
        (dt.date(2020, 5, 17), PartialDate(2020, 5)),
        (None, None),
    ],
)
def test_parse_date(value, expected):
    assert parse_date(value) == expected


def test_parse_date_rejects_garbage_and_present_for_start():
    with pytest.raises(ValueError):
        parse_date("2021-13")
    with pytest.raises(ValueError):
        parse_date("present")
    assert parse_date("present", allow_present=True) == PRESENT


def test_months_between_conventions():
    today = dt.date(2026, 12, 1)
    assert len(months_between(PartialDate(2021, 3), PRESENT, today)) == 70
    assert len(months_between(PartialDate(2019), PartialDate(2020), today)) == 12  # midpoint convention
    assert len(months_between(PartialDate(2019), PartialDate(2019, 3), today)) == 3
