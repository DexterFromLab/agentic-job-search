"""Liveness classification: ATS APIs first, then the page; false "expired" is the main risk.

Every case is fictional. The table mixes clear signals with traps that a naive
"closed phrase anywhere" regex gets wrong (footers, hidden templates, conditional
sentences, "other roles", bare words like "expired").
"""

from __future__ import annotations

import pytest

from ajs.sources.http import BlockedError, FetchError, NotFoundError
from ajs.sources.liveness import check, find_closed_phrase

JOB_URL = "https://careers.example.com/jobs/robotics-engineer-123"
TITLE = "Robotics Integration Engineer"
FILLER = (
    "<p>Acme Robotics builds fictional warehouse robots. You will integrate ROS 2 nodes, write C++ and Python, "
    "test on real hardware, and work with a small team of engineers in Exampletown. We offer a modern office, "
    "flexible hours and a learning budget. Apply with your CV in English.</p>"
)


def page(body: str, *, title: str = "Robotics Integration Engineer | Acme Robotics", h1: str | None = TITLE, footer: str = "") -> str:
    heading = f"<h1>{h1}</h1>" if h1 else ""
    foot = f"<footer><p>{footer}</p></footer>" if footer else ""
    return (
        f"<!doctype html><html><head><title>{title}</title></head><body>"
        f"<nav><a href='/'>Home</a> <a href='/jobs'>Jobs</a></nav><main>{heading}{body}</main>{foot}</body></html>"
    )


# (case id, status, html, final url or None, expected status)
PAGE_CASES = [
    ("http-404", 404, "<h1>Not found</h1>", None, "expired"),
    ("http-410", 410, "", None, "expired"),
    ("http-403", 403, "<h1>Forbidden</h1>", None, "blocked"),
    ("http-429", 429, "", None, "blocked"),
    ("challenge-503", 503, "<html><script src='/cdn-cgi/challenge-platform/x.js'></script></html>", None, "blocked"),
    ("challenge-title-200", 200, "<html><head><title>Just a moment...</title></head><body></body></html>", None, "blocked"),
    ("server-error", 500, "<h1>Oops</h1>", None, "unknown"),
    ("live-page", 200, page(FILLER), None, "live"),
    ("trap-footer-other-roles", 200, page(FILLER, footer="Applications closed for other roles. See all jobs."), None, "live"),
    ("closed-heading", 200, page(FILLER, h1="This job is no longer available"), None, "expired"),
    ("closed-alert-box", 200, page("<div role='alert'>We are no longer accepting applications.</div>" + FILLER), None, "expired"),
    ("closed-body-title-absent", 200, page("<p>This position has been filled.</p>" + FILLER.replace("Robotics", "Example"), title="Careers | Acme", h1="Careers"), None, "expired"),
    ("closed-body-title-present", 200, page("<p>This position has been filled.</p>" + FILLER), None, "unknown"),
    ("trap-hidden-template", 200, page("<div style='display:none'>This job has expired.</div>" + FILLER), None, "live"),
    ("trap-hidden-class", 200, page("<div class='alert hidden'>This job has expired.</div>" + FILLER), None, "live"),
    ("trap-conditional", 200, page("<p>If this position is no longer available, we will keep your CV on file.</p>" + FILLER), None, "live"),
    ("trap-some-positions", 200, page(FILLER, footer="Some positions have been filled."), None, "live"),
    ("trap-similar-jobs", 200, page(FILLER + "<aside class='similar-jobs'><h2>Position closed</h2><p>Junior Tester</p></aside>"), None, "live"),
    ("trap-bare-expired", 200, page(FILLER + "<p>Expired certificates are not accepted.</p>"), None, "live"),
    ("trap-page-not-found-in-body", 200, page(FILLER + "<p>Tip: page not found errors are reported to IT.</p>"), None, "live"),
    ("js-shell", 200, "<html><head><title>Careers</title></head><body><div id='root'></div><script>app()</script></body></html>", None, "unknown"),
    ("redirect-to-careers", 200, page("<p>Explore our open roles in engineering, sales and operations across all offices.</p>" * 3, title="Careers | Acme", h1="Join us"), "https://careers.example.com/jobs", "unknown"),
    ("redirect-to-login", 200, "<h1>Sign in</h1>", "https://careers.example.com/login?next=/jobs/123", "blocked"),
    ("pl-closed-heading", 200, page(FILLER, h1="Oferta jest już nieaktualna"), None, "expired"),
    ("pl-closed-body", 200, page("<p>Rekrutacja została zakończona.</p>" + FILLER.replace("Robotics", "Example"), title="Kariera", h1="Kariera"), None, "expired"),
    ("de-closed-heading", 200, page(FILLER, h1="Mechatroniker (m/w/d)") .replace("</h1>", "</h1><h2>Diese Stelle ist bereits besetzt</h2>"), None, "expired"),
    ("de-trap-initiative", 200, page("<p>Wir nehmen derzeit keine Initiativbewerbungen an.</p>" + FILLER), None, "live"),
    ("soft-404-title", 200, page(FILLER, title="Page not found", h1="Oops"), None, "expired"),
]


@pytest.mark.parametrize(("case", "status", "html", "final", "expected"), PAGE_CASES, ids=[c[0] for c in PAGE_CASES])
def test_page_classification(web, case, status, html, final, expected):
    web.add_page(JOB_URL, html, status=status, final_url=final)
    title = "Mechatroniker (m/w/d)" if case.startswith("de-closed") else TITLE
    result = check(JOB_URL, "company_site", title=title, fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert result.status == expected, result.evidence
    assert result.evidence
    assert result.method == "page"


def test_case_table_is_large_enough():
    assert len(PAGE_CASES) >= 20


def test_without_a_title_a_page_is_not_proof(web):
    web.add_page(JOB_URL, page(FILLER))
    result = check(JOB_URL, fetch_text=web.fetch_text)
    assert result.status == "unknown"


def test_without_a_title_only_prominent_phrases_count(web):
    web.add_page(JOB_URL, page("<p>This position has been filled.</p>" + FILLER))
    assert check(JOB_URL, fetch_text=web.fetch_text).status == "unknown"
    web.add_page(JOB_URL, page(FILLER, h1="This position has been filled"))
    assert check(JOB_URL, fetch_text=web.fetch_text).status == "expired"


def test_network_error_is_unknown(web):
    web.add_error(JOB_URL, FetchError("could not connect: timed out"))
    result = check(JOB_URL, title=TITLE, fetch_text=web.fetch_text)
    assert result.status == "unknown" and "timed out" in result.evidence


def test_blocked_error_is_blocked(web):
    web.add_error(JOB_URL, BlockedError("careers.example.com refused access (HTTP 403)", status=403))
    result = check(JOB_URL, title=TITLE, fetch_text=web.fetch_text)
    assert result.status == "blocked" and result.http_status == 403


def test_no_url():
    assert check(None).status == "unknown"
    assert check("mailto:jobs@example.com").status == "unknown"


# ------------------------------------------------------------------ ATS APIs

GH_URL = "https://job-boards.greenhouse.io/acmerobotics/jobs/4000001"
GH_API = "https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs/4000001"
LEVER_ID = "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0"
ASHBY_ID = "7d3f9c2a-1b4e-4c5d-8e6f-a1b2c3d4e5f6"
ASHBY_BOARD = "https://api.ashbyhq.com/posting-api/job-board/bluefin-analytics"


def test_greenhouse_api_live(web, fx):
    web.add_json(GH_API, fx.json("greenhouse_job.json"))
    result = check(GH_URL, "greenhouse", fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert (result.status, result.method, result.http_status) == ("live", "api:greenhouse", 200)
    assert web.calls == [GH_API]  # the page itself is not loaded


def test_board_says_live_but_ats_404_means_expired(web):
    """R5: an aggregator's 'active until' is not evidence; the job's own ATS decides."""
    web.add_json(GH_API, {}, status=404)
    result = check(GH_URL + "?gh_src=board", "job_board", fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert result.status == "expired" and result.http_status == 404


def test_greenhouse_api_blocked(web):
    web.add_json(GH_API, {}, status=403)
    assert check(GH_URL, fetch_json=web.fetch_json, fetch_text=web.fetch_text).status == "blocked"


def test_greenhouse_eu_board_checks_the_page(web):
    url = "https://job-boards.eu.greenhouse.io/acmerobotics/jobs/4000001"
    web.add_page(url, page(FILLER))
    result = check(url, title=TITLE, fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert result.status == "live" and result.method == "page"
    assert web.calls == [url]


@pytest.mark.parametrize(("host", "api"), [("jobs.lever.co", "api.lever.co"), ("jobs.eu.lever.co", "api.eu.lever.co")])
def test_lever_single_posting(web, host, api):
    url = f"https://{host}/northwind-logistics/{LEVER_ID}"
    api_url = f"https://{api}/v0/postings/northwind-logistics/{LEVER_ID}?mode=json"
    web.add_json(api_url, {"id": LEVER_ID, "text": "Platform Engineer"})
    assert check(url, fetch_json=web.fetch_json).status == "live"
    web.add_json(api_url, {"ok": False, "error": "Document not found"}, status=404)
    assert check(url, fetch_json=web.fetch_json).status == "expired"


def test_ashby_listing(web, fx):
    url = f"https://jobs.ashbyhq.com/bluefin-analytics/{ASHBY_ID}"
    web.add_json(ASHBY_BOARD, fx.json("ashby_board.json"))
    assert check(url, fetch_json=web.fetch_json).status == "live"
    other = "https://jobs.ashbyhq.com/bluefin-analytics/00000000-0000-4000-8000-000000000000"
    result = check(other, fetch_json=web.fetch_json)
    assert result.status == "expired" and "not listed" in result.evidence


def test_ashby_empty_board_falls_back_to_the_page(web):
    url = f"https://jobs.ashbyhq.com/bluefin-analytics/{ASHBY_ID}"
    web.add_json(ASHBY_BOARD, {"jobs": []})
    web.add_page(url, "<html><body><div id='root'></div></body></html>")
    result = check(url, title=TITLE, fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert result.status == "unknown" and "inconclusive" in result.evidence


def test_workable_listing(web, fx):
    web.add_json("https://apply.workable.com/api/v1/widget/accounts/kestrel-automation", fx.json("workable_account.json"))
    assert check("https://apply.workable.com/kestrel-automation/j/A1B2C3D4E5/", fetch_json=web.fetch_json).status == "live"
    assert check("https://apply.workable.com/kestrel-automation/j/ZZZZZZZZZZ/", fetch_json=web.fetch_json).status == "expired"


def test_smartrecruiters_single_posting(web):
    api = "https://api.smartrecruiters.com/v1/companies/HarborFoodsExample/postings/744000100000001"
    url = "https://jobs.smartrecruiters.com/HarborFoodsExample/744000100000001-electrical-maintenance-technician"
    web.add_json(api, {"id": "744000100000001", "name": "Electrical Maintenance Technician"})
    assert check(url, fetch_json=web.fetch_json).status == "live"
    web.add_error(api, NotFoundError("HTTP 404", status=404))
    assert check(url, fetch_json=web.fetch_json).status == "expired"


def test_recruitee_listing(web, fx):
    web.add_json("https://bluefin.recruitee.com/api/offers/", fx.json("recruitee_offers.json"))
    assert check("https://bluefin.recruitee.com/o/accounts-payable-specialist", fetch_json=web.fetch_json).status == "live"
    # A closed offer in the feed does not count as listed.
    assert check("https://bluefin.recruitee.com/o/old-closed-role", fetch_json=web.fetch_json).status == "expired"


def test_personio_listing(web, fx):
    web.add_page("https://kestrel.jobs.personio.de/xml", fx.text("personio_feed.xml"))
    assert check("https://kestrel.jobs.personio.de/job/1500001", fetch_text=web.fetch_text).status == "live"
    assert check("https://kestrel.jobs.personio.de/job/1599999?language=en", fetch_text=web.fetch_text).status == "expired"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Unfortunately, this job is no longer available.", True),
        ("We are no longer accepting applications for this role.", True),
        ("Applications closed for other roles.", False),
        ("If the position has been filled, we will tell you.", False),
        ("Once the vacancy is filled the advert will be removed.", False),
        ("Ogłoszenie wygasło.", True),
        ("Jeśli oferta jest nieaktualna, napisz do nas.", False),
        ("Die Bewerbungsfrist ist abgelaufen.", True),
        ("Falls die Stelle bereits besetzt ist, melden wir uns.", False),
        ("The role is open until filled.", False),
    ],
)
def test_closed_phrases(text, found):
    assert (find_closed_phrase(text) is not None) is found


@pytest.mark.parametrize(
    ("url", "source"),
    [("https://www.linkedin.com/jobs/view/1234567890", "linkedin"), ("https://careers.example.com/jobs/1", "linkedin"),
     ("https://www.xing.com/jobs/exampletown-engineer-1", None)],
)
def test_professional_networks_are_never_fetched(web, url, source):
    result = check(url, source, title=TITLE, fetch_json=web.fetch_json, fetch_text=web.fetch_text)
    assert result.status == "unknown" and result.method == "none" and "the user" in result.evidence
    assert web.calls == []


def test_one_board_listing_per_run(web, fx):
    """Several offers on one board cost one request in a run (politeness)."""
    web.add_json(ASHBY_BOARD, fx.json("ashby_board.json"))
    first = check(f"https://jobs.ashbyhq.com/bluefin-analytics/{ASHBY_ID}", fetch_json=web.fetch_json)
    second = check("https://jobs.ashbyhq.com/bluefin-analytics/8e4a0d3b-2c5f-4d6e-9f70-b2c3d4e5f6a7", fetch_json=web.fetch_json)
    assert (first.status, second.status) == ("live", "live")
    assert web.calls == [ASHBY_BOARD]
