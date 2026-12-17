"""`ajs sources list|detect|fetch|check-live` end to end, offline (fake web, fictional data)."""

from __future__ import annotations

import json

from ajs.sources.http import BlockedError

GH_BOARD = "https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs?content=true"
ASHBY_BOARD = "https://api.ashbyhq.com/posting-api/job-board/bluefin-analytics?includeCompensation=true"


def test_list(cli):
    result = cli("sources", "list", "--json")
    assert result.code == 0, result.err
    kinds = [row["kind"] for row in result.json()]
    assert kinds == ["greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "personio"]
    assert all(row["board_token"] and row["endpoint"] for row in result.json())
    assert "sources/README.md" in cli("sources", "list").out


def test_detect(cli):
    data = cli("sources", "detect", "https://jobs.eu.lever.co/northwind-logistics/0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0", "--json").json()
    assert data == {"supported": True, "kind": "lever", "board": "northwind-logistics",
                    "job_id": "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0", "region": "eu"}
    assert cli("sources", "detect", "https://careers.example.com/jobs/1", "--json").json()["supported"] is False


def test_fetch_prints_offers_json(home, cli, patched_web, fx):
    patched_web.add_json(GH_BOARD, fx.json("greenhouse_jobs.json"))
    result = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics")
    assert result.code == 0, result.err
    offers = json.loads(result.out)
    assert [o["title"] for o in offers] == ["Senior Robotics Software Engineer", "Field Service Technician"]


def test_fetch_match_and_out(home, cli, patched_web, fx, tmp_path):
    patched_web.add_json(GH_BOARD, fx.json("greenhouse_jobs.json"))
    out = tmp_path / "drafts" / "acme.json"
    result = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics", "--match", "robotics", "--out", str(out), "--json")
    assert result.code == 0, result.err
    assert result.json()["fetched"] == 1
    assert [o["title"] for o in json.loads(out.read_text())] == ["Senior Robotics Software Engineer"]


def test_fetch_refuses_to_write_into_the_repository(home, cli, patched_web, fx):
    from ajs.config import REPO_ROOT

    patched_web.add_json(GH_BOARD, fx.json("greenhouse_jobs.json"))
    result = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics", "--out", str(REPO_ROOT / "offers.json"))
    assert result.code == 1 and "inside the product repository" in result.err
    assert not (REPO_ROOT / "offers.json").exists()


def test_fetch_add_reports_new_and_known(home, cli, patched_web, fx):
    patched_web.add_json(GH_BOARD, fx.json("greenhouse_jobs.json"))
    first = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics", "--add", "--json")
    assert first.code == 0, first.err
    assert (first.json()["added"], first.json()["duplicates"]) == (2, 0)
    second = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics", "--add", "--json").json()
    assert (second["added"], second["duplicates"]) == (0, 2)
    listed = cli("offers", "list", "--json").json()
    assert {o["title"] for o in listed} == {"Senior Robotics Software Engineer", "Field Service Technician"}


def test_fetch_add_needs_a_company_name_when_the_board_has_none(home, cli, patched_web, fx):
    patched_web.add_json(ASHBY_BOARD, fx.json("ashby_board.json"))
    result = cli("sources", "fetch", "ashby", "--board", "bluefin-analytics", "--add")
    assert result.code == 1 and "--company" in result.err
    ok = cli("sources", "fetch", "ashby", "--board", "bluefin-analytics", "--company", "Bluefin Analytics", "--add", "--json")
    assert ok.code == 0 and ok.json()["added"] == 2


def test_fetch_blocked_exits_2_without_workarounds(home, cli, patched_web):
    patched_web.add_error(GH_BOARD, BlockedError("boards-api.greenhouse.io refused access (HTTP 403)", status=403))
    result = cli("sources", "fetch", "greenhouse", "--board", "acmerobotics", "--json")
    assert result.code == 2
    assert "not worked around" in result.json()["error"]
    assert patched_web.calls == [GH_BOARD]


def test_fetch_unknown_board_and_kind(home, cli, patched_web):
    patched_web.add_json(GH_BOARD, {}, status=404)
    assert cli("sources", "fetch", "greenhouse", "--board", "acmerobotics").code == 1
    assert cli("sources", "fetch", "monster", "--board", "x").code == 1
    assert cli("sources", "fetch", "greenhouse", "--board", "../etc").code == 1


def _add_offers(cli, offers):
    result = cli("offers", "add", "--json", "-", stdin=json.dumps(offers))
    assert result.code == 0, result.err
    return [row["id"] for row in result.json()["offers"]]


def test_check_live_updates_status_and_never_archives(home, cli, patched_web, fx):
    ids = _add_offers(
        cli,
        [
            {"title": "Senior Robotics Software Engineer", "company": "Acme Robotics", "source": "greenhouse",
             "url": "https://job-boards.greenhouse.io/acmerobotics/jobs/4000001"},
            {"title": "Field Service Technician", "company": "Acme Robotics", "source": "job_board",
             "url": "https://job-boards.greenhouse.io/acmerobotics/jobs/4000002"},
            {"title": "Robotics Integration Engineer", "company": "Acme Robotics", "source": "company_site",
             "url": "https://careers.example.com/jobs/robotics-integration"},
            {"title": "Office Manager", "company": "Acme Robotics", "source": "referral"},
        ],
    )
    patched_web.add_json("https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs/4000001", fx.json("greenhouse_job.json"))
    patched_web.add_json("https://boards-api.greenhouse.io/v1/boards/acmerobotics/jobs/4000002", {}, status=404)
    patched_web.add_page("https://careers.example.com/jobs/robotics-integration", "", status=403)
    result = cli("sources", "check-live", "--all-open", "--json")
    assert result.code == 0, result.err
    data = result.json()
    by_id = {row["id"]: row for row in data["results"]}
    assert by_id[ids[0]]["status"] == "live"
    assert by_id[ids[1]]["status"] == "expired"
    assert by_id[ids[2]]["status"] == "blocked"
    assert by_id[ids[3]]["status"] == "skipped"
    assert data["counts"] == {"live": 1, "expired": 1, "blocked": 1, "unknown": 0}
    assert data["expired_ids"] == [ids[1]] and "ajs offers archive" in data["next_step"]

    shown = cli("offers", "show", str(ids[1]), "--json").json()
    offer = shown.get("offer", shown)
    assert offer["live_status"] == "expired" and offer["last_checked_at"]
    assert offer["triage_status"] == "new"  # reported, not archived

    # Expired offers are skipped by --all-open next time; explicit ids are always checked.
    again = cli("sources", "check-live", "--all-open", "--limit", "1", "--json").json()
    assert len(again["results"]) == 1 and again["results"][0]["id"] != ids[1]
    explicit = cli("sources", "check-live", str(ids[1]), "--json").json()
    assert [r["id"] for r in explicit["results"]] == [ids[1]]


def test_check_live_needs_ids_or_all_open(home, cli):
    assert cli("sources", "check-live").code == 1
    assert cli("sources", "check-live", "999").code == 1


def test_check_live_text_output(home, cli, patched_web):
    _add_offers(cli, [{"title": "Robotics Integration Engineer", "company": "Acme Robotics",
                       "url": "https://careers.example.com/jobs/robotics-integration"}])
    patched_web.add_page("https://careers.example.com/jobs/robotics-integration", "<h1>Gone</h1>", status=410)
    result = cli("sources", "check-live", "--all-open")
    assert result.code == 0, result.err
    assert "1 expired" in result.out and "nothing archived automatically" in result.out
