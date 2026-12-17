"""do_not_mention, expired certificates and localized skill categories (fictional data only)."""

from __future__ import annotations

import copy
import datetime as dt

import yaml

from ajs.cv import audit_text, build_master, resolve_variant, validate_variant
from ajs.cv.i18n import letter_date
from ajs.cv.render import render_text

TODAY = dt.date(2026, 12, 1)


def _master(master_path, **changes):
    data = yaml.safe_load(master_path.read_text(encoding="utf-8"))
    data.update(changes)
    master, issues = build_master(data)
    return master, issues, data


def test_do_not_mention_parsed_and_reported_in_master(master_path):
    master, issues, _ = _master(
        master_path, do_not_mention=["Globex", {"phrase": "route planner", "reason": "private", "aliases": ["planner tool"]}]
    )
    assert [a.phrase for a in master.do_not_mention] == ["Globex", "route planner"]
    assert master.do_not_mention[1].aliases == ["planner tool"]
    hits = {i.fact_id for i in issues if i.code == "do_not_mention_in_master"}
    assert {"exp-globex", "prj-planner"} <= hits
    _, bad, _ = _master(master_path, do_not_mention=[42])
    assert any(i.code == "invalid_type" and i.path == "do_not_mention[0]" for i in bad)


def test_variant_skips_by_default_and_rejects_explicit_mentions(master_path):
    master, _, _ = _master(master_path, do_not_mention=[{"phrase": "Globex", "reason": "left on bad terms"}])
    default = validate_variant({"language": "en"}, master, today=TODAY)
    assert any(i.code == "skipped_do_not_mention" and i.fact_id == "exp-globex" for i in default)
    assert not any(i.severity == "error" for i in default)
    cv = resolve_variant({"language": "en"}, master, today=TODAY)
    assert "Globex" not in render_text(cv)
    explicit = validate_variant({"language": "en", "experience": ["exp-acme", "exp-globex"]}, master, today=TODAY)
    assert any(i.code == "do_not_mention" and i.severity == "error" and i.fact_id == "exp-globex" for i in explicit)
    rephrased = validate_variant({"language": "en", "summary": "Backend engineer, formerly at Globex."}, master, today=TODAY)
    assert any(i.code == "do_not_mention" and i.path == "summary" for i in rephrased)


def test_audit_flags_do_not_mention_case_and_accent_insensitive(master_path):
    master, _, _ = _master(master_path, do_not_mention=["Łódź office"])
    report = audit_text("I worked in the LODZ OFFICE for a year.", master, today=TODAY)
    assert report.status == "flagged"
    assert report.findings[0].code == "do_not_mention"


def test_expired_certificate_is_shown_as_expired(master_path):
    data = yaml.safe_load(master_path.read_text(encoding="utf-8"))
    data["certifications"][0]["expires"] = "2021-05"
    master, _ = build_master(data)
    cv = resolve_variant({"language": "en", "certifications": [data["certifications"][0]["id"]]}, master, today=TODAY)
    assert "(expired 05/2021)" in render_text(cv)
    assert any(i.code == "certificate_expired" for i in cv.issues)
    pl = resolve_variant({"language": "pl", "certifications": [data["certifications"][0]["id"]]}, master, today=TODAY)
    assert "wygasł 05/2021" in render_text(pl)


def test_skill_category_and_field_translations(master_path):
    data = yaml.safe_load(master_path.read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    skill = data["skills"][0]
    skill["category"] = "Programowanie"
    skill["translations"] = {"en": {"category": "Programming"}}
    data["education"][0]["translations"] = {"pl": {"field": "Informatyka"}}
    master, _ = build_master(data)
    en = render_text(resolve_variant({"language": "en", "skills": [skill["id"]]}, master, today=TODAY))
    assert "Programming:" in en and "Programowanie" not in en
    pl = render_text(resolve_variant({"language": "pl"}, master, today=TODAY))
    assert "Informatyka" in pl


def test_letter_dates():
    day = dt.date(2026, 12, 17)
    assert letter_date(day, "en") == "17 December 2026"
    assert letter_date(day, "pl") == "17 grudnia 2026"
    assert letter_date(day, "de-AT") == "17. Dezember 2026"
