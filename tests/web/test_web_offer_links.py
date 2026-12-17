"""The original job ad is linked everywhere; unsafe URLs never become links."""

from __future__ import annotations

URL = "https://jobs.example.com/acme/lead-ros-engineer"


def test_web_original_posting_is_linked_from_list_offer_and_application(api, client):
    offer = api.post("/api/offers", {"title": "Lead ROS Engineer", "url": URL})
    application = api.post("/api/applications", {"offer_id": offer["id"], "status": "draft"})

    assert f'href="{URL}"' in client.get("/offers").text
    detail = client.get(f"/offers/{offer['id']}").text
    assert "Open the job ad ↗" in detail and f'href="{URL}"' in detail
    assert f'href="{URL}"' in client.get(f"/applications/{application['id']}").text


def test_web_unsafe_offer_url_is_never_rendered_as_link(client):
    response = client.post("/api/offers", json={"title": "Example role", "url": "javascript:alert(1)"})
    if response.status_code != 201:  # rejecting it in the API is fine too
        assert response.status_code == 422
        return
    offer_id = response.json()["id"]
    for path in ("/offers", f"/offers/{offer_id}"):
        assert 'href="javascript:' not in client.get(path).text
