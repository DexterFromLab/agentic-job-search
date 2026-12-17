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
        (190, "PLN", None, None),  # no period -> unknown, never "per month"
    ],
)
def test_monthly_amount(amount, currency, period, expected):
    assert monthly_amount(amount, currency, period, "EUR", RATES) == expected


def test_normalize_without_target_currency_keeps_the_amount():
    result = normalize(100, "hour", "USD", None, {})
    assert result["monthly"] == 16800.0 and result["monthly_currency"] == "USD"
    # Rates without a profile currency do not convert into an unnamed currency.
    assert normalize(100, "hour", "USD", None, RATES)["monthly"] == 16800.0


@pytest.mark.parametrize(
    ("amounts", "currency", "expected"),
    [
        ((190,), "PLN", "hour"),
        ((150, 190), "PLN", "hour"),
        ((60, 80), "EUR", "hour"),
        ((25800,), "PLN", "month"),
        ((9000, 14000), "EUR", "month"),  # 9000 cannot be a yearly salary, so the range is monthly
        ((200000,), "PLN", "year"),
        ((120000,), "USD", "year"),
        ((15000,), "EUR", None),  # a month or a year: unknown
        ((500,), "EUR", None),  # a high hourly rate or a day rate: unknown
        ((60000,), "PLN", None),
        ((5000,), "XYZ", None),  # unknown currency: no inference
        ((), "EUR", None),
    ],
)
def test_infer_period_only_when_unambiguous(amounts, currency, expected):
    from ajs.services.salary import infer_period

    assert infer_period(amounts, currency) == expected


def test_offer_without_period_gets_inferred_or_unknown_monthly_values(api):
    hourly = api.post("/api/offers", {"title": "Contract", "salary_min": 60, "salary_max": 80, "salary_currency": "EUR"})
    assert hourly["salary_period"] is None and hourly["salary_period_inferred"] == "hour"
    assert hourly["salary_monthly_max"] == 80 * 168.0
    unknown = api.post("/api/offers", {"title": "Unclear", "salary_max": 15000, "salary_currency": "EUR"})
    assert unknown["salary_period_inferred"] is None and unknown["salary_monthly_max"] is None
    stated = api.patch(f"/api/offers/{unknown['id']}", {"salary_period": "year"})
    assert stated["salary_period_inferred"] is None and stated["salary_monthly_max"] == 1250.0


def test_batch_export_says_whether_the_period_is_known(home, cli, tmp_path):
    import json

    cli("offers", "add", "--json", "-", stdin=json.dumps([
        {"title": "A", "salary_max": 15000, "salary_currency": "EUR"},
        {"title": "B", "salary_max": 80, "salary_currency": "EUR"},
        {"title": "C", "salary_max": 5000, "salary_currency": "EUR", "salary_period": "month"},
    ]))
    exported = cli("eval", "export", "--out", str(tmp_path), "--json").json()
    batch = json.loads(open(exported["batches"][0]["file"], encoding="utf-8").read())
    states = {o["title"]: (o["salary"]["period_status"], o["salary"]["monthly_max"]) for o in batch["offers"]}
    assert states == {"A": ("unknown", None), "B": ("inferred", 80 * 168.0), "C": ("stated", 5000.0)}


def test_date_only_deadline_stays_upcoming_on_its_last_day(session):
    from datetime import datetime, timedelta

    from ajs.models import Offer
    from ajs.services.upcoming import upcoming
    from ajs.timeutil import local_tz, parse_datetime

    now = datetime.now(local_tz()).replace(hour=15, minute=0, second=0, microsecond=0)
    today = now.date().isoformat()
    session.add(Offer(title="Ends today", deadline_at=parse_datetime(today)))  # date only: the whole day
    session.add(Offer(title="Ended this morning", deadline_at=parse_datetime(f"{today}T09:00:00")))
    session.add(Offer(title="Ended yesterday", deadline_at=parse_datetime((now - timedelta(days=1)).date().isoformat())))
    session.commit()
    titles = [item["subtitle"] for item in upcoming(session, now=now)["items"] if item["type"] == "deadline"]
    assert titles == ["Ends today"]


def test_draft_is_not_counted_as_sent_and_interview_means_screening(api, iso):
    from datetime import timedelta

    sent = api.post("/api/offers", {"title": "Interviewing"})
    app = api.post("/api/applications", {"offer_id": sent["id"], "status": "applied", "applied_at": iso(-timedelta(days=3))})
    api.post("/api/interviews", {"application_id": app["id"], "scheduled_at": iso(timedelta(days=2)), "kind": "hr"})
    draft = api.post("/api/offers", {"title": "Back to draft"})
    moved = api.post("/api/applications", {"offer_id": draft["id"], "status": "applied", "applied_at": iso(-timedelta(days=3))})
    # Moving a sent application back to draft corrects the record: only the user, with their words.
    api.post(f"/api/applications/{moved['id']}/status", {"to_status": "draft"}, status=409)
    api.post(f"/api/applications/{moved['id']}/status", {"to_status": "draft", "summary": "never sent: the form failed"},
             status=200, headers={"X-AJS-Actor": "user"})
    metrics = api.get("/api/metrics")
    assert metrics["sent"] == 1
    funnel = {row["stage"]: row["count"] for row in metrics["funnel"]}
    assert funnel["applied"] == 1 and funnel["screening"] == 1  # the interview counts, status not moved yet
    assert metrics["applications_with_interview"] == 1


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
