"""Offers: URL normalization, fingerprints, deduplication on add, validation, salaries."""

import json

import pytest

from ajs.services.errors import ServiceError
from ajs.services.offers import add_offer, compute_fingerprint, normalize_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://Jobs.Example.com/acme/42/", "https://jobs.example.com/acme/42"),
        ("https://jobs.example.com/acme/42?utm_source=x&utm_medium=y", "https://jobs.example.com/acme/42"),
        ("https://jobs.example.com/a?b=2&gh_jid=7&gh_src=feed#apply", "https://jobs.example.com/a?b=2&gh_jid=7"),
        ("HTTP://example.org:80/x", "http://example.org/x"),
        ("https://example.org:8443/x/", "https://example.org:8443/x"),
        ("  https://example.com  ", "https://example.com"),
        (None, None),
        ("", None),
    ],
)
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "ftp://example.com/x", "example.com/jobs", "mailto:a@example.com"])
def test_normalize_url_rejects_non_http(bad):
    with pytest.raises(ServiceError):
        normalize_url(bad)


def test_fingerprint_ignores_case_accents_legal_form_and_gender_markers():
    a = compute_fingerprint("Acme Robotics GmbH", "Robotics Engineer (m/f/d)", "Remote")
    b = compute_fingerprint("ACME Robotics", "Robotics Engineer", "remote")
    assert a == b == "acme robotics|robotics engineer|remote"
    assert compute_fingerprint("Acme Robotics", "Senior Robotics Engineer", "Remote") != a
    assert compute_fingerprint(None, "Robotics Engineer", "Remote") is None


def test_dedup_by_url_external_id_and_fingerprint(session, profile):
    first = add_offer(session, {"title": "Data Engineer", "company": "Acme Robotics", "url": "https://jobs.example.com/acme/7"}, profile=profile)
    assert first.duplicate is False
    by_url = add_offer(session, {"title": "Something else", "url": "https://JOBS.example.com/acme/7/?utm_campaign=z"}, profile=profile)
    assert (by_url.duplicate, by_url.reason, by_url.offer.id) == (True, "url", first.offer.id)
    by_fp = add_offer(session, {"title": "Data Engineer (f/m/x)", "company": "acme robotics inc"}, profile=profile)
    assert (by_fp.duplicate, by_fp.reason) == (True, "fingerprint")
    ext = add_offer(session, {"title": "Platform Engineer", "source": "greenhouse", "external_id": "123"}, profile=profile)
    again = add_offer(session, {"title": "Platform Engineer (updated)", "source": "greenhouse", "external_id": "123"}, profile=profile)
    assert (again.duplicate, again.reason, again.offer.id) == (True, "external_id", ext.offer.id)
    other_source = add_offer(session, {"title": "Other", "source": "lever", "external_id": "123"}, profile=profile)
    assert other_source.duplicate is False


def test_confidential_offers_are_not_merged(session, profile):
    a = add_offer(session, {"title": "Backend Engineer", "location": "Remote"}, profile=profile)
    b = add_offer(session, {"title": "Backend Engineer", "location": "Remote"}, profile=profile)
    assert a.offer.fingerprint is None
    assert b.duplicate is False and a.offer.id != b.offer.id


def test_duplicate_of_keeps_manual_link_semantics(api, seeded):
    repost = api.get(f"/api/offers/{seeded['duplicate']}")
    assert repost["duplicate_of_id"] == seeded["offer"]
    assert api.patch(f"/api/offers/{seeded['offer']}", {"duplicate_of_id": seeded["offer"]}, status=422)


def test_cli_offers_add_list_and_duplicates(home, cli, tmp_path):
    offers = [
        {"title": "Robotics Engineer", "company": "Acme Robotics", "url": "https://jobs.example.com/acme/1", "salary_min": 5000,
         "salary_max": 6000, "salary_currency": "USD", "salary_period": "month", "_test": {"note": "ignored"}},
        {"title": "Robotics Engineer", "company": "Acme Robotics", "url": "https://jobs.example.com/acme/1/"},
        {"title": "QA Engineer", "company": "Example Labs"},
    ]
    path = tmp_path / "offers.json"
    path.write_text(json.dumps(offers))
    result = cli("offers", "add", "--json", str(path))
    assert result.code == 0, result.err
    data = result.json()
    assert (data["added"], data["duplicates"]) == (2, 1)
    assert data["offers"][1]["duplicate"] is True and data["offers"][1]["id"] == data["offers"][0]["id"]
    listed = cli("offers", "list", "--json").json()
    assert {o["title"] for o in listed} == {"Robotics Engineer", "QA Engineer"}
    robotics = next(o for o in listed if o["title"] == "Robotics Engineer")
    assert robotics["salary_monthly_max"] == 5400.0 and robotics["salary_monthly_currency"] == "EUR"

    single = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Ops Engineer", "company": "Example Labs"}))
    assert single.code == 0 and single.json()["added"] == 1

    human = cli("offers", "add", str(path))
    assert human.code == 0 and "3 already known" in human.out


def test_cli_offers_add_rejects_invalid_and_stores_nothing(home, cli):
    bad = [{"title": "Fine"}, {"title": "Broken", "salary_min": 9, "salary_max": 1}]
    result = cli("offers", "add", "--json", "-", stdin=json.dumps(bad))
    assert result.code == 1
    assert "offer #2" in result.json()["error"]
    assert cli("offers", "list", "--json").json() == []
    for payload in ({"title": "X", "url": "javascript:alert(1)"}, {"title": "X", "remote_mode": "sometimes"}, {"title": "X", "tytle": "typo"}, {}):
        assert cli("offers", "add", "--json", "-", stdin=json.dumps(payload)).code == 1


def test_cli_offers_update_archive_show(home, cli):
    added = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer", "company": "Acme Robotics"})).json()
    offer_id = added["offers"][0]["id"]
    updated = cli("offers", "update", str(offer_id), "--set", "remote_mode=remote", "--set", "salary_max=7000", "--json")
    assert updated.code == 0, updated.err
    assert updated.json()["remote_mode"] == "remote" and updated.json()["salary_monthly_max"] == 7000.0
    assert cli("offers", "update", str(offer_id), "--set", "remote_mode=sometimes").code == 1
    assert cli("offers", "archive", str(offer_id), "--reason", "closed").code == 0
    shown = cli("offers", "show", str(offer_id), "--json").json()
    assert shown["offer"]["triage_status"] == "archived"
    assert "Archived: closed" in shown["offer"]["notes"]


def test_fx_rate_change_recomputes_salaries(home, cli):
    cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "US role", "salary_min": 100, "salary_max": 120, "salary_currency": "USD", "salary_period": "hour"}))
    assert cli("offers", "list", "--json").json()[0]["salary_monthly_min"] == round(100 * 168 * 0.9, 2)
    result = cli("profile", "set", "compensation.fx_rates.USD", "0.8", "--json")
    assert result.code == 0 and result.json()["offers_recomputed"] == 1
    assert cli("offers", "list", "--json").json()[0]["salary_monthly_max"] == round(120 * 168 * 0.8, 2)


def test_companies_cli_dedup_and_update(home, cli):
    first = cli("companies", "add", "--name", "Acme Robotics GmbH", "--set", "industry=robotics", "--json").json()
    again = cli("companies", "add", "--name", "acme robotics", "--json").json()
    assert first["companies"][0]["duplicate"] is False
    assert again["companies"][0] == {**first["companies"][0], "duplicate": True}
    company_id = first["companies"][0]["id"]
    assert cli("companies", "update", str(company_id), "--set", "group_name=Acme Group").code == 0
    shown = cli("companies", "show", str(company_id), "--json").json()
    assert shown["company"]["group_name"] == "Acme Group"
    assert cli("companies", "update", str(company_id), "--set", "timezone=Mars/Olympus").code == 1
