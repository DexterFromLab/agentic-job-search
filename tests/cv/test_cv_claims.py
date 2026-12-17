"""Unit tests of the claim extractors used by variants and audits."""

from __future__ import annotations

import pytest

from ajs.cv.claims import (
    LanguageMatcher,
    build_lexicon,
    find_certificate_terms,
    find_dates,
    find_numbers,
    find_years_claims,
    split_sentences,
    years_supported,
)


@pytest.mark.parametrize(
    "text,values",
    [
        ("from 40 to 12 minutes", ["40", "12"]),
        ("by 35% and 2,5 times", ["35", "2.5"]),
        ("1,500 users and 10 000 rows and 1.500 orders", ["1500", "10000", "1500"]),
        ("10k requests, 3M events", ["10000", "3000000"]),
        ("Python 3.11 on version 1.2.3", ["3.11", "1.2.3"]),
        ("three teams, pięć zespołów, fünf Teams", ["3", "5", "5"]),
        ("3D printing, 5G, EC2, S3, AZ-900, HTML5", []),
        ("5-10 engineers", ["5", "10"]),
    ],
)
def test_find_numbers(text, values):
    assert [n.value for n in find_numbers(text)] == values


def test_percent_flag():
    nums = find_numbers("grew 40 % and 12 percent")
    assert [n.percent for n in nums] == [True, True]


def test_find_dates():
    assert [d[2] for d in find_dates("03/2021 – present, 2019-11, Jan 2020, styczeń 2018")] == [2021, 2019, 2020, 2018]


@pytest.mark.parametrize(
    "text,years,qual",
    [
        ("5+ years of experience", 5, "plus"),
        ("over 8 years", 8, "over"),
        ("almost 3 years", 3, "almost"),
        ("a decade of work", 10, "exact"),
        ("ponad 5 lat doświadczenia", 5, "over"),
        ("z ponad 8 latami doświadczenia", 8, "over"),
        ("10-letnie doświadczenie", 10, "exact"),
        ("mehr als 4 Jahre Erfahrung", 4, "over"),
        ("two years", 2, "exact"),
    ],
)
def test_find_years_claims(text, years, qual):
    (claim,) = find_years_claims(text)
    assert (claim.years, claim.qualifier) == (years, qual)


def test_calendar_years_are_not_durations():
    assert find_years_claims("w 2021 roku zbudowałem API") == []


def test_years_supported_rules():
    (plus,) = find_years_claims("5+ years")
    (over,) = find_years_claims("over 5 years")
    (exact,) = find_years_claims("5 years")
    assert years_supported(plus, 60) and not years_supported(plus, 59)
    assert years_supported(over, 61) and not years_supported(over, 60)
    assert years_supported(exact, 54) and not years_supported(exact, 53)


def test_language_pairing(master):
    lm = LanguageMatcher(master)
    claims = {c.language: c.level_rank for c in lm.find("Polish (native), English (C1)")}
    assert claims == {"polish": 7, "english": 5}
    claims = {c.language: c.level_rank for c in lm.find("Native Polish speaker with fluent English")}
    assert claims == {"polish": 7, "english": 5}
    claims = {c.language: c.level_rank for c in lm.find("angielski B2+ i niemiecki podstawowy")}
    assert claims == {"english": 4.5, "german": 2}
    assert lm.find("polish the UI and build cloud-native apps") == []
    assert lm.find("advanced Python") == []


def test_lexicon_merges_master_aliases_with_builtin(master):
    lex = build_lexicon(master)
    assert lex.lookup("Postgres") == lex.lookup("PostgreSQL") == "skill:sk-postgres"
    assert lex.lookup("k8s") == "skill:sk-kubernetes"
    assert lex.lookup("Django") == "tech:Django"
    assert lex.lookup("go") is None and lex.lookup("Go") == "tech:Go"  # common word: case-sensitive
    found = [m.concept for m in lex.find("Used Python/Django, Spring Boot and Node.js; w Pythonie też.")]
    assert found == ["skill:sk-python", "tech:Django", "tech:Spring Boot", "tech:Node.js", "skill:sk-python"]


def test_certificate_terms():
    assert find_certificate_terms("Holds CKA and AWS Certified Developer, PMP pending") == ["CKA", "PMP", "AWS Certified"]
    assert find_certificate_terms("the cka file") == []


def test_split_sentences_handles_bullets_and_wrapped_lines():
    text = "Summary\nBuilt things with\npython and tools. Second sentence here.\n- bullet one\n• bullet two"
    assert split_sentences(text) == [
        "Summary",
        "Built things with python and tools.",
        "Second sentence here.",
        "bullet one",
        "bullet two",
    ]
