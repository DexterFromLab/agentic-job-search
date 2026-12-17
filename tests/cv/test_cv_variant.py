from __future__ import annotations

import json

import pytest

from ajs.cv import ERROR, NEEDS_CONFIRMATION, WARNING, VariantError, load_variant, resolve_variant, spec_json, validate_variant


def find(issues, code, severity=None):
    return [i for i in issues if i.code == code and (severity is None or i.severity == severity)]


def errors(issues):
    return [i for i in issues if i.severity == ERROR]


def rephrase(spec, bullet_id, text):
    """Set rephrased text for a bullet of exp-acme (adds it when missing)."""
    bullets = spec["experience"][0]["bullets"]
    for n, b in enumerate(bullets):
        if (b if isinstance(b, str) else b["id"]) == bullet_id:
            bullets[n] = {"id": bullet_id, "text": text}
            return spec
    bullets.append({"id": bullet_id, "text": text})
    return spec


def test_base_spec_is_clean(spec, master, today):
    issues = validate_variant(spec, master, today=today)
    assert not errors(issues), [i.render() for i in issues]
    assert not find(issues, "unconfirmed_fact")


def test_resolve_variant_contents(resolved):
    assert resolved.name == "Alex Example"
    assert resolved.headline == "Backend Engineer"
    assert resolved.summary.startswith("Software engineer with 6 years")
    assert [e.id for e in resolved.experience] == ["exp-acme", "exp-globex"]
    acme = resolved.experience[0]
    assert acme.dates == "03/2021 – present"
    assert acme.bullet_ids == ["acme-api", "acme-tests", "acme-ros"]
    assert acme.bullets[1].startswith("Cut the test suite")
    # bullets omitted -> all confirmed bullets of the role
    assert resolved.experience[1].bullet_ids == ["globex-etl", "globex-docker"]
    # omitted sections default to confirmed entries only
    assert [e.id for e in resolved.certifications] == ["cert-istqb"]
    assert resolved.languages == [("English", "B2"), ("Polish", "native")]
    assert [g.label for g in resolved.skills] == ["Programming", "Backend", "DevOps", "Testing"]
    assert resolved.sections[0] == "summary"
    assert "Acme Robotics" in resolved.key_facts and "alex@example.com" in resolved.key_facts
    assert "acme-api" in resolved.fact_ids and "exp-acme" in resolved.fact_ids
    assert resolved.footer_note.startswith("I consent")
    assert resolved.master_sha256


def test_translations_used_for_other_language(spec, master, today):
    spec["language"] = "pl"
    spec["summary"] = "Inżynier oprogramowania, Python i testy."
    spec["experience"][0]["title"] = "Inżynier oprogramowania"  # matches the pl translation
    cv = resolve_variant(spec, master, today=today)
    assert cv.experience[0].title == "Inżynier oprogramowania"
    assert cv.experience[0].bullets[0].startswith("Zbudowałem REST API")
    assert cv.experience[0].dates == "03/2021 – obecnie"
    assert cv.headings["experience"] == "Doświadczenie zawodowe"
    assert ("angielski", "B2") in cv.languages and ("polski", "ojczysty") in cv.languages


def test_unknown_id_and_wrong_kind(spec, master, today):
    spec["experience"].append({"id": "exp-nope"})
    spec["education"] = ["acme-api"]
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unknown_id", ERROR)
    assert find(issues, "wrong_kind", ERROR)


def test_bullet_from_another_role_and_duplicates(spec, master, today):
    spec["experience"][1]["bullets"] = ["acme-api"]
    spec["skills"].append("sk-python")
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "bullet_parent_mismatch", ERROR)
    assert find(issues, "duplicate_fact", ERROR)


def test_unconfirmed_fact_is_error_unless_allowed(spec, master, today):
    spec["experience"][0]["bullets"].append("acme-k8s")
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unconfirmed_fact", ERROR)
    with pytest.raises(VariantError):
        resolve_variant(spec, master, today=today)

    spec["allow_unconfirmed"] = True
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unconfirmed_fact", NEEDS_CONFIRMATION)
    assert not errors(issues)
    cv = resolve_variant(spec, master, today=today)
    assert any(i.severity == NEEDS_CONFIRMATION for i in cv.issues)


def test_child_of_unconfirmed_role_needs_confirmation(spec, master, today):
    spec["experience"].append({"id": "exp-initrode", "bullets": ["initrode-qa"]})
    issues = validate_variant(spec, master, today=today)
    msgs = [i.message for i in find(issues, "unconfirmed_fact", ERROR)]
    assert any("exp-initrode" in m for m in msgs) and any("initrode-qa" in m and "parent" in m for m in msgs)


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("title", "Senior Software Engineer", "title_mismatch"),
        ("org", "Acme Robotics International", "org_mismatch"),
        ("start", "2020-03", "date_mismatch"),
        ("end", "2025-12", "date_mismatch"),
    ],
)
def test_master_fields_cannot_change(spec, master, today, field, value, code):
    spec["experience"][0][field] = value
    assert find(validate_variant(spec, master, today=today), code, ERROR)


def test_matching_fields_and_unknown_fields(spec, master, today):
    spec["experience"][0].update({"title": "software engineer", "org": "Acme Robotics", "start": "2021-03", "end": "present"})
    assert not errors(validate_variant(spec, master, today=today))
    spec["experience"][0]["team_size"] = 12
    spec["bonus"] = True
    issues = validate_variant(spec, master, today=today)
    assert len(find(issues, "unknown_field", ERROR)) == 2


def test_rephrase_new_technology(spec, master, today):
    rephrase(spec, "acme-api", "Built a REST API in Python, FastAPI and Django for the fleet dashboard used by 3 warehouse teams.")
    issues = validate_variant(spec, master, today=today)
    hit = find(issues, "unsupported_technology", ERROR)
    assert hit and hit[0].term == "Django" and hit[0].fact_id == "acme-api"
    assert hit[0].sentence.startswith("Built a REST API")


def test_rephrase_unconfirmed_and_moved_technology(spec, master, today):
    rephrase(spec, "acme-api", "Built a REST API in Python and FastAPI on Kubernetes, shipped as Docker images, used by 3 warehouse teams.")
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unconfirmed_technology", ERROR)[0].term == "Kubernetes"
    assert find(issues, "technology_moved", WARNING)[0].term == "Docker"
    spec["allow_unconfirmed"] = True
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unconfirmed_technology", NEEDS_CONFIRMATION)


@pytest.mark.parametrize(
    "text,term",
    [
        ("Cut the test suite run time from 40 to 10 minutes with parallel pytest runs.", "10"),
        ("Cut the test suite run time by 70% with parallel pytest runs.", "70%"),
        ("Cut the test suite run time from 40 to 12 minutes for five teams with pytest.", "five"),
        ("Since 2015 cut the test suite run time from 40 to 12 minutes with pytest.", "2015"),
    ],
)
def test_rephrase_new_numbers(spec, master, today, text, term):
    rephrase(spec, "acme-tests", text)
    hits = find(validate_variant(spec, master, today=today), "unsupported_number", ERROR)
    assert [h.term for h in hits] == [term]


def test_rephrase_number_formats_are_normalized(spec, master, today):
    rephrase(spec, "acme-api", "Built a REST API (Python, FastAPI) for a fleet dashboard used by three warehouse teams.")
    assert not errors(validate_variant(spec, master, today=today))


def test_rephrase_new_date(spec, master, today):
    rephrase(spec, "acme-ros", "In 03/2019 wrote ROS nodes for a robot arm prototype (proof of concept).")
    assert find(validate_variant(spec, master, today=today), "unsupported_date", ERROR)


def test_rephrase_new_certificate(spec, master, today):
    rephrase(spec, "acme-ros", "Wrote ROS nodes for a robot arm prototype as an AWS Certified engineer.")
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unsupported_certificate", ERROR)[0].term == "AWS Certified"
    rephrase(spec, "acme-ros", "Wrote ROS nodes for a robot arm prototype, CKA holder.")
    assert find(validate_variant(spec, master, today=today), "unconfirmed_certificate", ERROR)


def test_rephrase_years_bounded_by_role(spec, master, today):
    rephrase(spec, "acme-ros", "For 7 years wrote ROS nodes for a robot arm prototype (proof of concept).")
    assert find(validate_variant(spec, master, today=today), "years_claim_unsupported", ERROR)
    rephrase(spec, "acme-ros", "For 5 years wrote ROS nodes for a robot arm prototype (proof of concept).")
    assert not find(validate_variant(spec, master, today=today), "years_claim_unsupported")


def test_rephrase_role_word_and_other_employer(spec, master, today):
    rephrase(spec, "acme-ros", "As tech lead wrote ROS nodes for a robot arm prototype at Globex Logistics (proof of concept).")
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "role_claim", WARNING)
    assert find(issues, "org_mismatch", WARNING)


def test_summary_years_claims(spec, master, today):
    spec["summary"] = "Software engineer with 10+ years of experience in Python and robotics."
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "years_claim_unsupported", ERROR)
    spec["summary"] = "Software engineer with 8+ years of experience in Python."
    assert not find(validate_variant(spec, master, today=today), "years_claim_unsupported")
    spec["summary"] = "Software engineer with over 8 years of experience, including 7 years with ROS."
    hits = find(validate_variant(spec, master, today=today), "years_claim_unsupported", ERROR)
    assert len(hits) == 1 and "ROS" in hits[0].message
    spec["summary"] = "Engineer with 8 years of Git."  # skill-level confirmed years
    assert not find(validate_variant(spec, master, today=today), "years_claim_unsupported")


def test_summary_language_and_certificate_claims(spec, master, today):
    spec["summary"] = "Software engineer, fluent English speaker, native Polish, ISTQB certified."
    issues = validate_variant(spec, master, today=today)
    inflated = find(issues, "language_level_inflated", ERROR)
    assert [i.term for i in inflated] == ["fluent"]
    assert not find(issues, "unsupported_certificate")
    spec["summary"] = "Software engineer with German at C1 level."
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "language_level_inflated", ERROR) and find(issues, "unconfirmed_language", ERROR)
    spec["summary"] = "Software engineer speaking French (B1)."
    assert find(validate_variant(spec, master, today=today), "unsupported_language", ERROR)


def test_summary_unknown_technology_and_seniority(spec, master, today):
    spec["summary"] = "Backend engineer who ships services with Go and Terraform."
    terms = {i.term for i in find(validate_variant(spec, master, today=today), "unsupported_technology", ERROR)}
    assert terms == {"Go", "Terraform"}
    spec["headline"] = "Senior Backend Engineer"
    assert find(validate_variant(spec, master, today=today), "seniority_claim", WARNING)


def test_language_and_skill_level_overrides(spec, master, today):
    spec["languages"] = [{"id": "lang-en", "level": "C1"}, "lang-pl"]
    spec["skills"] = [{"id": "sk-ros", "level": "expert"}, {"id": "sk-python", "level": "intermediate"}]
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "language_level_inflated", ERROR)
    assert find(issues, "skill_level_inflated", ERROR)
    assert not [i for i in find(issues, "skill_level_inflated") if i.fact_id == "sk-python"]
    spec["languages"] = [{"id": "lang-en", "level": "B1"}]
    spec["skills"] = ["sk-python"]
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "language_level_lowered", WARNING) and not errors(issues)


def test_skill_groups_and_labels(spec, master, today):
    spec["skills"] = [{"label": "Core", "items": ["sk-python", "sk-fastapi"]}, {"label": "Ops with Terraform", "items": ["sk-docker"]}]
    issues = validate_variant(spec, master, today=today)
    assert find(issues, "unsupported_technology", ERROR)[0].path == "skills[1].label"
    spec["skills"][1]["label"] = "Ops"
    cv = resolve_variant(spec, master, today=today)
    assert [(g.label, g.items) for g in cv.skills] == [("Core", ["Python", "FastAPI"]), ("Ops", ["Docker"])]


def test_structure_errors(spec, master, today):
    del spec["language"]
    spec["paper"] = "a3"
    spec["sections"] = ["summary", "hobbies", "summary"]
    spec["page_budget"] = 0
    issues = validate_variant(spec, master, today=today)
    assert {"language", "paper", "unknown_section", "duplicate_section", "invalid_type"} <= {i.code for i in errors(issues)}


def test_non_chronological_order_warns(spec, master, today):
    spec["experience"].reverse()
    assert find(validate_variant(spec, master, today=today), "non_chronological", WARNING)


def test_empty_lists_hide_sections(spec, master, today):
    spec["certifications"] = []
    spec["projects"] = []
    cv = resolve_variant(spec, master, today=today)
    assert "certifications" not in cv.sections and "projects" not in cv.sections


def test_load_variant_from_text_and_file(tmp_path, spec):
    p = tmp_path / "spec.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    assert load_variant(p) == spec
    assert load_variant(str(p)) == spec
    assert load_variant("language: en\nlabel: x\n") == {"language": "en", "label": "x"}
    with pytest.raises(VariantError):
        load_variant("- just\n- a list\n")
    assert json.loads(spec_json(spec)) == spec
