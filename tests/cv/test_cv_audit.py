from __future__ import annotations

import pytest

from ajs.cv import ERROR, NEEDS_CONFIRMATION, WARNING, audit_file, audit_resolved, audit_text, render_text


def codes(report, severity=None):
    return [f.code for f in report.findings if severity is None or f.severity == severity]


def finding(report, code):
    return next(f for f in report.findings if f.code == code)


def test_generated_cv_text_is_clean(resolved, master, today):
    report = audit_resolved(resolved, master, today=today)
    assert report.status == "clean", report.render()
    assert report.sentences_checked > 10


@pytest.mark.latex
def test_sent_pdf_is_clean(rendered_pdf, master, today):
    report = audit_file(rendered_pdf, master, today=today)
    assert report.status == "clean", report.render()


def test_cover_letter_claims(master, today):
    letter = (
        "Dear Hiring Team,\n\n"
        "I have 12 years of experience as a senior backend engineer and I am an expert in Python. "
        "At Acme Robotics I built services on Kubernetes and Terraform, which cut costs by 30%. "
        "I hold the CKA and AWS Certified Solutions Architect certificates. "
        "I speak fluent English and German (C1). "
        "Contact me at alex.private@example.org or +00 111 222 333.\n\n"
        "Kind regards,\nAlex Example"
    )
    report = audit_text(letter, master, today=today)
    assert report.status == "flagged"
    found = set(codes(report))
    assert {
        "years_claim_unsupported",
        "unsupported_technology",
        "unconfirmed_technology",
        "unsupported_number",
        "unconfirmed_certificate",
        "unsupported_certificate",
        "language_level_inflated",
        "unconfirmed_language",
        "contact_mismatch",
        "risky_phrase",
        "seniority_claim",
    } <= found
    tech = finding(report, "unsupported_technology")
    assert tech.term == "Terraform" and tech.sentence.startswith("At Acme Robotics")
    assert finding(report, "years_claim_unsupported").sentence.startswith("I have 12 years")
    assert finding(report, "risky_phrase").term == "expert in"


def test_supported_letter_is_clean(master, today):
    letter = (
        "Dear Hiring Team,\n\n"
        "I am a software engineer with 8+ years of experience. At Acme Robotics I built a REST API in Python and "
        "FastAPI used by 3 warehouse teams and cut test time from 40 to 12 minutes. My English is at B2 level and "
        "Polish is my native language. I hold the ISTQB Certified Tester Foundation Level certificate. "
        "I am available from 1 February 2027.\n\nKind regards,\nAlex Example\nalex@example.com"
    )
    report = audit_text(letter, master, today=today)
    assert report.status == "clean", report.render()


def test_unconfirmed_facts_in_text(master, today):
    text = "Deployed the dashboard services on Kubernetes. Worked as an intern at Initrode Systems."
    report = audit_text(text, master, today=today)
    unconfirmed = [f for f in report.findings if f.code == "unconfirmed_fact"]
    assert {f.fact_id for f in unconfirmed} >= {"acme-k8s", "exp-initrode"}
    assert all(f.severity == ERROR for f in unconfirmed)
    report = audit_text(text, master, today=today, allow_unconfirmed=True)
    assert report.status == "flagged"
    assert {f.severity for f in report.findings if f.code == "unconfirmed_fact"} == {NEEDS_CONFIRMATION}


def test_used_fact_ids(master, today):
    report = audit_text("Software engineer.", master, today=today, used_fact_ids=["acme-api", "acme-k8s", "ghost"])
    assert {(f.code, f.fact_id) for f in report.findings if f.severity == ERROR} == {("unconfirmed_fact", "acme-k8s"), ("unknown_id", "ghost")}


def test_risky_phrases_user_list_and_defaults(master, today):
    text = "A world-class team player and a passionate self-starter. Guaranteed results."
    report = audit_text(text, master, today=today, risky_phrases=["self-starter", {"phrase": "passionate", "severity": "error", "reason": "user dislikes it"}])
    terms = {f.term: f.severity for f in report.findings if f.code == "risky_phrase"}
    assert terms == {"world-class": WARNING, "guaranteed": WARNING, "self-starter": WARNING, "passionate": ERROR}
    report = audit_text(text, master, today=today, include_default_phrases=False)
    assert not report.findings


def test_fluent_and_native_without_language(master, today):
    report = audit_text("Fluent communicator, comfortable with documentation.", master, today=today)
    assert finding(report, "risky_phrase").term == "fluent"


def test_allowed_numbers_and_terms(master, today):
    text = "My salary expectation is 15 000 per month for the ExampleCorp role (reference 4711)."
    report = audit_text(text, master, today=today)
    assert set(codes(report)) >= {"unsupported_number", "new_term"}
    report = audit_text(text, master, today=today, allowed_numbers=["15 000", "4711"], allowed_terms=["ExampleCorp"])
    assert report.status == "clean" and not report.findings, report.render()


def test_polish_text(master, today):
    text = "Mam ponad 10 lat doświadczenia w Pythonie. Angielski: biegły (C1)."
    report = audit_text(text, master, today=today)
    assert {"years_claim_unsupported", "language_level_inflated"} <= set(codes(report, ERROR))


def test_report_dict(master, today):
    report = audit_text("I know Django.", master, today=today)
    d = report.to_dict()
    assert d["status"] == "flagged" and d["counts"]["error"] == 1
    assert d["findings"][0]["sentence"] == "I know Django."


def test_audit_of_rendered_text_matches_resolved(resolved, master, today):
    txt = render_text(resolved)
    assert audit_text(txt, master, today=today).status == "clean"
