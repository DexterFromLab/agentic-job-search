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
        # Hash-routed career sites keep the route (the job id lives there); plain anchors go.
        ("https://careers.example.com/#/job/123", "https://careers.example.com/#/job/123"),
        ("https://careers.example.com#/job/123/", "https://careers.example.com/#/job/123"),
        ("https://careers.example.com/jobs?utm_source=x#!/job/9", "https://careers.example.com/jobs#!/job/9"),
        ("https://careers.example.com/jobs/#/", "https://careers.example.com/jobs"),
        ("https://careers.example.com/jobs#top", "https://careers.example.com/jobs"),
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


def test_hash_routed_offers_are_not_merged(session, profile):
    first = add_offer(session, {"title": "Python Developer", "url": "https://careers.example.com/#/job/123"}, profile=profile)
    second = add_offer(session, {"title": "Data Engineer", "url": "https://careers.example.com/#/job/456"}, profile=profile)
    again = add_offer(session, {"title": "Python Developer", "url": "https://careers.example.com/#/job/123/"}, profile=profile)
    assert not first.duplicate and not second.duplicate and first.offer.id != second.offer.id
    assert again.duplicate and again.offer.id == first.offer.id and again.reason == "url"


def test_text_folding_keeps_every_script():
    from ajs.services.companies import company_key
    from ajs.services.offers import normalize_title
    from ajs.services.text import fold

    assert normalize_title("Аналитик данных") == "аналитик данных"
    assert normalize_title("Разработчик Python") != normalize_title("Аналитик данных")
    assert normalize_title("Główny Inżynier (m/w/d)") == normalize_title("GLOWNY inzynier") == "glowny inzynier"
    assert company_key("Яндекс") == "яндекс" and company_key("Straße GmbH") == "strasse"
    assert fold("C++ / C# Developer") == "c++ c# developer" and fold("data_engineer") == "data engineer"
    assert compute_fingerprint("Ελληνική Εταιρεία", "Μηχανικός", "Αθήνα") is not None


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


@pytest.mark.parametrize("value", ["NO", "no", "yes", "on", "1e3", "1.0", "null", "[a, b]"])
def test_set_keeps_text_fields_as_typed(home, cli, value):
    offer_id = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer"})).json()["offers"][0]["id"]
    result = cli("offers", "update", str(offer_id), "--set", f"country={value}", "--set", f"language={value}",
                 "--set", f"notes={value}", "--json")
    assert result.code == 0, result.err
    assert (result.json()["country"], result.json()["language"], result.json()["notes"]) == (value, value, value)
    company = cli("companies", "add", "--name", "Acme Robotics", "--set", f"hq_country={value}", "--json").json()
    shown = cli("companies", "show", str(company["companies"][0]["id"]), "--json").json()["company"]
    assert shown["hq_country"] == value


def test_set_parses_typed_fields_and_refuses_wrong_types(home, cli):
    offer_id = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Robotics Engineer"})).json()["offers"][0]["id"]
    ok = cli("offers", "update", str(offer_id), "--set", "salary_min=1e3", "--set", "salary_max=2500.5",
             "--set", "salary_period=month", "--set", "tags=[ros, simulation]", "--set", "deadline_at=2027-01-31", "--json")
    assert ok.code == 0, ok.err
    data = ok.json()
    assert (data["salary_min"], data["salary_max"]) == (1000.0, 2500.5) and sorted(data["tags"]) == ["ros", "simulation"]
    assert sorted(cli("offers", "update", str(offer_id), "--set", "tags=ros, c++", "--json").json()["tags"]) == ["c++", "ros"]
    bad = cli("offers", "update", str(offer_id), "--set", "salary_min=lots", "--json")
    assert bad.code == 1 and "salary_min" in bad.json()["error"]
    company = cli("companies", "add", "--name", "Acme Robotics", "--json").json()["companies"][0]["id"]
    assert cli("companies", "update", str(company), "--set", "employees_estimate=250").code == 0
    assert cli("companies", "update", str(company), "--set", "employees_estimate=many").code == 1
    cleared = cli("offers", "update", str(offer_id), "--set", "notes=", "--json").json()
    assert cleared["notes"] is None


def test_services_refuse_true_false_in_text_fields(session, profile):
    with pytest.raises(ServiceError, match="country must be text"):
        add_offer(session, {"title": "Robotics Engineer", "country": False}, profile=profile)
    result = add_offer(session, {"title": "Robotics Engineer", "external_id": 12345}, profile=profile)
    assert result.offer.external_id == "12345"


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
