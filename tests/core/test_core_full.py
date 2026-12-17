"""Aggregated views (/full), metrics, salary normalization (ported and generalized)."""

import pytest

from ajs.services.salary import monthly_amount, normalize

RATES = {"USD": 0.9, "GBP": 1.15}


@pytest.mark.parametrize(
    ("amount", "currency", "period", "expected"),
    [
        (50, "EUR", "hour", 8400.0),
        (400, "EUR", "day", 8400.0),
        (6000, "EUR", "month", 6000.0),
        (6000, "usd", "month", 5400.0),
        (120000, "GBP", "year", 11500.0),
        (None, "EUR", "month", None),
        (100, "SEK", "hour", None),  # no exchange rate -> unknown, never guessed
    ],
)
def test_monthly_amount(amount, currency, period, expected):
    assert monthly_amount(amount, currency, period, "EUR", RATES) == expected


def test_normalize_without_target_currency_keeps_the_amount():
    result = normalize(100, "hour", "USD", None, {})
    assert result["monthly"] == 16800.0 and result["monthly_currency"] == "USD"


def test_offer_salary_follows_profile_currency(api):
    offer = api.post("/api/offers", {"title": "US contract", "salary_min": 50, "salary_max": 60, "salary_currency": "USD", "salary_period": "hour"})
    assert offer["salary_monthly_min"] == round(50 * 168 * 0.9, 2) and offer["salary_monthly_currency"] == "EUR"
    patched = api.patch(f"/api/offers/{offer['id']}", {"salary_period": "month", "salary_min": 9000, "salary_max": 10000})
    assert patched["salary_monthly_min"] == 8100.0
    unknown = api.post("/api/offers", {"title": "No rate", "salary_min": 50, "salary_currency": "SEK", "salary_period": "hour"})
    assert unknown["salary_monthly_min"] is None


def test_offer_full(api, seeded):
    data = api.get(f"/api/offers/{seeded['offer']}/full")
    assert data["company"]["name"] == "Acme Robotics"
    assert data["agency"]["name"] == "Example Talent Partners"
    assert data["timezone_diff_hours"] == 0
    assert [f["text"] for f in data["flags"]] == ["Salary range published"]
    assert [f["text"] for f in data["company_flags"]] == ["High team turnover"]
    assert data["latest_evaluation"]["id"] == seeded["evaluation"]
    bundle = data["applications"][0]
    assert bundle["application"]["id"] == seeded["application"]
    assert [e["to_status"] for e in bundle["events"] if e["type"] == "status_change"] == ["applied", "screening"]
    assert bundle["interviews"][0]["kind"] == "technical"
    assert bundle["cv_version"]["label"] == "robotics-v1"
    assert [r["name"] for r in data["recruiters"]] == ["Sam Example"]
    assert data["research_notes"][0]["title"] == "Series A"
    assert [d["id"] for d in data["duplicates"]] == [seeded["duplicate"]]
    assert sorted(data["offer"]["tags"]) == ["ROS 2", "applied", "simulation"]


def test_company_recruiter_application_full(api, seeded):
    company = api.get(f"/api/companies/{seeded['company']}/full")
    assert [o["title"] for o in company["offers"]] == ["Robotics Integration Engineer"]
    assert company["offers"][0]["latest_grade"] == "A" and company["offers"][0]["latest_score"] == 85
    assert company["research_notes"][0]["kind"] == "financials"
    assert company["applications"][0]["status"] == "screening"
    assert [r["name"] for r in company["recruiters"]] == ["Sam Example"]  # through an event in the process

    agency = api.get(f"/api/companies/{seeded['agency']}/full")
    assert len(agency["agency_offers"]) == 2

    recruiter = api.get(f"/api/recruiters/{seeded['recruiter']}/full")
    assert recruiter["events"][0]["offer_title"] == "Robotics Integration Engineer"
    assert recruiter["interviews"][0]["application_id"] == seeded["application"]

    application = api.get(f"/api/applications/{seeded['application']}/full")
    assert application["offer"]["id"] == seeded["offer"]
    assert application["company"]["id"] == seeded["company"]

    for path in ("/api/offers/999/full", "/api/companies/999/full", "/api/recruiters/999/full", "/api/applications/999/full"):
        assert api.client.get(path).status_code == 404


def test_metrics_include_grades(api, seeded):
    metrics = api.get("/api/metrics")
    assert metrics["evaluations_by_grade"]["A"] == 1
    assert metrics["sent"] == 1 and metrics["by_status"]["screening"] == 1


def test_status_summary_cli(seeded, cli):
    data = cli("status", "--json").json()
    assert data["state"] == "ready"
    text = cli("status").out
    assert "Applications" in text
