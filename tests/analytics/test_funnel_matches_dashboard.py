"""The dashboard funnel (/api/metrics) and `ajs report` count the same applications the same way."""

from ajs.analytics.data import load_dataset
from ajs.analytics.funnel import summarize
from ajs.services.metrics import compute_metrics


def test_dashboard_funnel_equals_report_funnel(session, profile, search, now):
    metrics = compute_metrics(session, now=now, profile=profile)
    records = load_dataset(session, now=now, profile=profile).records
    report = summarize(records)
    assert metrics["sent"] == report["sent"] == len(records)
    dashboard = {row["stage"]: row["count"] for row in metrics["funnel"]}
    analytics = {row["stage"]: row["count"] for row in report["stages"]}
    assert dashboard == analytics
    # b4 has an interview but its status was never moved: both count it at screening.
    assert dashboard["screening"] == 3
