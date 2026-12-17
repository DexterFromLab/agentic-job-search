"""Applying tags the offer "applied" and the tag filter on the offer list finds it."""

from __future__ import annotations


def test_web_new_application_tags_offer_and_shortlists_it(api, client):
    offer = api.post("/api/offers", {"title": "Robotics Integration Engineer"})
    assert offer["triage_status"] == "new"

    first = api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    full = api.get(f"/api/offers/{offer['id']}/full")
    assert "applied" in full["offer"]["tags"]
    assert full["offer"]["triage_status"] == "shortlisted"

    # A second active application for the same offer is refused; after withdrawing the
    # first one a new one is allowed and the tag is not duplicated.
    api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"}, status=409)
    api.post(f"/api/applications/{first['id']}/status", {"to_status": "withdrawn"}, status=200)
    api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})
    full = api.get(f"/api/offers/{offer['id']}/full")
    assert full["offer"]["tags"].count("applied") == 1

    page = client.get("/offers?tag=applied")
    assert page.status_code == 200 and "Robotics Integration Engineer" in page.text


def test_web_sent_application_moves_offer_to_applied(api):
    offer = api.post("/api/offers", {"title": "Backend Engineer"})
    api.post("/api/applications", {"offer_id": offer["id"], "status": "applied"})
    full = api.get(f"/api/offers/{offer['id']}/full")
    assert full["offer"]["triage_status"] == "applied"
    assert "applied" in full["offer"]["tags"]
