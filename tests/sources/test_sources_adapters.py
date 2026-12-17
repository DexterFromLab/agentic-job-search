"""Adapters: recorded (fictional) board responses -> offers in the `ajs offers add` format."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ajs.services.offers import OFFER_FIELDS, INPUT_EXTRA
from ajs.sources import KINDS, ashby, greenhouse, lever, personio, recruitee, smartrecruiters, workable
from ajs.sources.http import NotFoundError

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


def _check_shape(offers):
    for offer in offers:
        assert set(offer) <= OFFER_FIELDS | INPUT_EXTRA, set(offer) - (OFFER_FIELDS | INPUT_EXTRA)
        assert offer["title"] and offer["url"].startswith("https://")
        assert offer["live_status"] == "live"
        assert offer["last_checked_at"] == NOW.isoformat()
        assert "salary_basis" not in offer  # never stated by these APIs
        if "salary_min" in offer or "salary_max" in offer:
            assert offer["salary_currency"] and offer["salary_period"]


def test_all_kinds_registered():
    assert KINDS == ("greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "personio")


def test_greenhouse(web, fx):
    web.add_json("https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs?content=true", fx.json("greenhouse_jobs.json"))
    offers = greenhouse.fetch("acmerobotics", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    assert len(offers) == 2  # the record without a usable link is dropped
    first, second = offers
    assert first["company"] == "Acme Robotics"
    assert first["external_id"] == "4000001"
    assert first["source"] == "greenhouse"
    assert first["remote_mode"] == "remote"
    assert first["category"] == "Engineering"
    assert first["posted_at"].startswith("2026-11-20T10:00:00")
    assert "warehouse robots" in first["description"] and "- ROS 2" in first["description"]
    assert "<" not in first["description"]
    assert "remote_mode" not in second  # "Exampletown, Germany" states no work mode
    assert "salary_min" not in first


def test_greenhouse_company_override_and_region(web, fx):
    web.add_json("https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs?content=true", fx.json("greenhouse_jobs.json"))
    offers = greenhouse.fetch("acmerobotics", company_name="Acme Robotics GmbH", fetch_json=web.fetch_json, now=NOW)
    assert {o["company"] for o in offers} == {"Acme Robotics GmbH"}
    with pytest.raises(ValueError):
        greenhouse.fetch("acmerobotics", region="eu", fetch_json=web.fetch_json)


def test_lever_us_with_salary_and_lists(web, fx):
    web.add_json("https://api.lever.co/v0/postings/northwind-logistics?mode=json", fx.json("lever_postings.json"))
    offers = lever.fetch("northwind-logistics", company_name="Northwind Logistics", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    platform, analyst = offers
    assert platform["salary_min"] == 60000 and platform["salary_max"] == 75000
    assert platform["salary_currency"] == "EUR" and platform["salary_period"] == "year"
    assert platform["remote_mode"] == "onsite"
    assert platform["country"] == "DE"
    assert "contract_type" not in platform  # "Full-time" is not a contract type
    assert "Requirements:" in platform["requirements"] and "Nice to have:" in platform["requirements"]
    assert "Operate the CI/CD platform" in platform["responsibilities"]
    assert "Bike leasing" in platform["description"]
    assert platform["posted_at"] == "2025-11-24T16:00:00+00:00"
    # A weekly salary has no period in the vocabulary: the salary is left out, never converted.
    assert "salary_min" not in analyst and "salary_period" not in analyst
    assert analyst["contract_type"] == "contractor"
    assert analyst["remote_mode"] == "remote"
    assert analyst["location"] == "Remote, Exampletown"
    assert web.calls == ["https://api.lever.co/v0/postings/northwind-logistics?mode=json"]


def test_lever_falls_back_to_eu(web, fx):
    web.add_json("https://api.lever.co/v0/postings/northwind-logistics?mode=json", {"ok": False}, status=404)
    web.add_json("https://api.eu.lever.co/v0/postings/northwind-logistics?mode=json", fx.json("lever_postings.json"))
    offers = lever.fetch("northwind-logistics", company_name="Northwind Logistics", fetch_json=web.fetch_json, now=NOW)
    assert len(offers) == 2
    assert web.calls[-1].startswith("https://api.eu.lever.co/")


def test_lever_unknown_site_raises_not_found(web):
    web.add_json("https://api.lever.co/v0/postings/nobody?mode=json", {}, status=404)
    web.add_json("https://api.eu.lever.co/v0/postings/nobody?mode=json", {}, status=404)
    with pytest.raises(NotFoundError):
        lever.fetch("nobody", fetch_json=web.fetch_json)


def test_ashby(web, fx):
    web.add_json(
        "https://api.ashbyhq.com/posting-api/job-board/bluefin-analytics?includeCompensation=true", fx.json("ashby_board.json")
    )
    offers = ashby.fetch("bluefin-analytics", company_name="Bluefin Analytics", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    assert [o["title"] for o in offers] == ["Machine Learning Engineer", "Internal Tools Intern"]  # unlisted skipped
    ml, intern = offers
    assert (ml["salary_min"], ml["salary_max"], ml["salary_currency"], ml["salary_period"]) == (70000, 90000, "EUR", "year")
    assert ml["remote_mode"] == "hybrid" and ml["country"] == "DE"
    assert ml["location"] == "Exampletown, Remote (EU)"
    assert "contract_type" not in ml  # FullTime says nothing about the contract
    assert intern["contract_type"] == "internship" and intern["remote_mode"] == "remote"
    assert "salary_min" not in intern  # equity only


def test_workable(web, fx):
    web.add_json("https://apply.workable.com/api/v1/widget/accounts/kestrel-automation?details=true", fx.json("workable_account.json"))
    offers = workable.fetch("kestrel-automation", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    junior, writer = offers
    assert junior["company"] == "Kestrel Automation"  # the account name from the API
    assert junior["external_id"] == "A1B2C3D4E5"
    assert junior["country"] == "GB" and junior["location"] == "Exampleton, England, United Kingdom"
    assert junior["seniority"] == "junior"
    assert "remote_mode" not in junior  # telecommuting false does not prove on-site
    assert "Siemens S7" in junior["description"]
    assert writer["remote_mode"] == "remote" and writer["contract_type"] == "contractor"
    assert "seniority" not in writer  # "Mid-Senior level" is ambiguous


def test_smartrecruiters_pages(web, fx):
    base = "https://api.smartrecruiters.com/v1/companies/HarborFoodsExample/postings?limit=100"
    web.add_json(base + "&offset=0", fx.json("smartrecruiters_page1.json"))
    web.add_json(base + "&offset=2", fx.json("smartrecruiters_page2.json"))
    offers = smartrecruiters.fetch("HarborFoodsExample", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    assert len(offers) == 3 and len(web.calls) == 2
    tech, planner, inspector = offers
    assert tech["url"] == "https://jobs.smartrecruiters.com/HarborFoodsExample/744000100000001"
    assert tech["company"] == "Harbor Foods Example"
    assert tech["country"] == "PL" and tech["language"] == "pl"
    assert tech["contract_type"] == "employment" and "seniority" not in tech
    assert "remote_mode" not in tech
    assert planner["seniority"] == "junior" and planner["contract_type"] == "internship"
    assert planner["remote_mode"] == "hybrid" and planner["language"] == "en"
    assert inspector["remote_mode"] == "remote" and inspector["contract_type"] == "fixed_term"


def test_recruitee(web, fx):
    web.add_json("https://bluefin.recruitee.com/api/offers/", fx.json("recruitee_offers.json"))
    offers = recruitee.fetch("bluefin", fetch_json=web.fetch_json, now=NOW)
    _check_shape(offers)
    assert len(offers) == 2  # the closed one is skipped
    ap, trainee = offers
    assert (ap["salary_min"], ap["salary_max"], ap["salary_currency"], ap["salary_period"]) == (3800, 4600, "EUR", "month")
    assert ap["remote_mode"] == "hybrid" and ap["country"] == "NL"
    assert ap["contract_type"] == "employment" and ap["seniority"] == "mid"
    assert ap["posted_at"] == "2026-12-01T09:15:00+00:00"
    assert "Two years in accounts payable" in ap["requirements"]
    assert trainee["url"] == "https://bluefin.recruitee.com/o/finance-trainee"
    assert "salary_min" not in trainee  # no period given: never inferred
    assert "remote_mode" not in trainee  # remote and on-site both true: ambiguous
    assert trainee["contract_type"] == "internship" and "seniority" not in trainee


def test_personio_tries_de_then_com(web, fx):
    web.add_page("https://kestrel.jobs.personio.de/xml", "<html>Not here</html>", status=404)
    web.add_page("https://kestrel.jobs.personio.com/xml", fx.text("personio_feed.xml"), headers={"content-type": "application/xml"})
    offers = personio.fetch("kestrel", fetch_text=web.fetch_text, now=NOW)
    _check_shape(offers)
    mech, trainee = offers
    assert mech["url"] == "https://kestrel.jobs.personio.com/job/1500001"
    assert mech["company"] == "Kestrel Automation GmbH"
    assert mech["contract_type"] == "employment" and "seniority" not in mech
    assert mech["location"] == "Exampletown, Remote" and mech["remote_mode"] == "remote"
    assert "Ihre Aufgaben:" in mech["description"] and "Abgeschlossene Ausbildung & Erfahrung" in mech["description"]
    assert trainee["seniority"] == "junior" and "contract_type" not in trainee


def test_personio_refuses_entities(web):
    evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><workzag-jobs></workzag-jobs>'
    web.add_page("https://kestrel.jobs.personio.de/xml", evil)
    with pytest.raises(Exception, match="DOCTYPE"):
        personio.fetch("kestrel", region="de", fetch_text=web.fetch_text)


@pytest.mark.parametrize(
    ("module", "token"),
    [(greenhouse, "../admin"), (lever, "a b"), (ashby, "x?y=1"), (workable, ""), (recruitee, "evil.example.com"), (personio, "a_b")],
)
def test_board_tokens_are_validated(module, token, web):
    with pytest.raises(ValueError):
        module.fetch(token, fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert web.calls == []


def test_fetched_offers_are_accepted_by_core(session, profile, web, fx):
    """The adapters' output goes through the core offers service unchanged, with deduplication."""
    from ajs.services.offers import add_many

    web.add_json("https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs?content=true", fx.json("greenhouse_jobs.json"))
    web.add_json("https://api.lever.co/v0/postings/northwind-logistics?mode=json", fx.json("lever_postings.json"))
    web.add_json("https://bluefin.recruitee.com/api/offers/", fx.json("recruitee_offers.json"))
    offers = (
        greenhouse.fetch("acmerobotics", fetch_json=web.fetch_json, now=NOW)
        + lever.fetch("northwind-logistics", company_name="Northwind Logistics", fetch_json=web.fetch_json, now=NOW)
        + recruitee.fetch("bluefin", fetch_json=web.fetch_json, now=NOW)
    )
    first = add_many(session, offers, profile=profile)
    assert not any(r.duplicate for r in first)
    again = add_many(session, offers, profile=profile)
    assert all(r.duplicate for r in again)
    platform = next(r.offer for r in first if r.offer.title == "Platform Engineer")
    assert platform.salary_monthly_max == pytest.approx(75000 / 12, abs=0.01)
    assert platform.live_status == "live" and platform.last_checked_at is not None
