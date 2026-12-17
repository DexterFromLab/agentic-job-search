"""REST API smoke test: reads, non-privileged writes, no approval endpoints, local binding."""

from ajs.config import HOST


def test_meta_status_profile(client):
    meta = client.get("/api/meta").json()
    assert meta["timezone"] == "Europe/Berlin" and "status" in meta["values"]
    assert client.get("/api/status").status_code == 200
    profile = client.get("/api/profile").json()
    assert profile["compensation"]["currency"] == "EUR"


def test_reads_with_seeded_data(api, seeded):
    full = api.get(f"/api/applications/{seeded['application']}/full")
    assert full["application"]["status"] == "screening"
    assert full["latest_evaluation"]["grade"] == "A"
    assert api.get(f"/api/offers/{seeded['offer']}/full")["company"]["name"] == "Acme Robotics"
    assert api.get(f"/api/companies/{seeded['company']}/full")["company"]["name"] == "Acme Robotics"
    assert [d["id"] for d in api.get("/api/decisions")] == [seeded["decision"]]
    assert [r["id"] for r in api.get("/api/local-rules")] == [seeded["rule"]]
    assert len(api.get("/api/session-notes")) == 1
    assert api.get("/api/evaluations", params={"offer_id": seeded["offer"]})[0]["grade"] == "A"


def test_no_privileged_endpoints(client, seeded):
    # The JSON API is what the agent can reach; approvals live only in the dashboard (HTML forms).
    paths = set(client.app.openapi()["paths"])
    assert len(paths) >= 30 and all(p.startswith("/api/") for p in paths)  # the schema really lists the API
    assert not any("approv" in p or "submission" in p or "package" in p for p in paths)
    for method, path, body in (
        ("post", "/api/approvals", {"package_id": 1}),
        ("post", "/api/application-packages", {"application_id": 1}),
        ("post", "/api/submissions", {"package_id": 1}),
        ("post", "/api/decisions", {"question": "x"}),
        ("post", "/api/local-rules", {"kind": "lesson", "text": "x", "reason": "y"}),
        ("put", "/api/profile", {"policies": {"autonomy": "fill_forms"}}),
        ("patch", "/api/profile", {"policies": {"autonomy": "submit_with_approval"}}),
    ):
        assert getattr(client, method)(path, json=body).status_code in (404, 405), (method, path)
    assert client.get("/api/approvals").status_code == 404


def test_offer_dedup_over_api(api):
    first = api.post("/api/offers", {"title": "Robotics Engineer", "company": "Acme Robotics", "url": "https://jobs.example.com/acme/1"})
    response = api.client.post("/api/offers", json={"title": "Robotics Engineer", "url": "https://jobs.example.com/acme/1?utm_source=feed"})
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == first["id"] and body["duplicate"] is True and body["duplicate_reason"] == "url"


def test_company_limit_over_api(api):
    company = api.post("/api/companies", {"name": "Acme Robotics"})
    for n in range(3):
        offer = api.post("/api/offers", {"title": f"Role {n}", "company_id": company["id"]})
        api.post("/api/applications", {"offer_id": offer["id"], "status": "applied"})
    offer = api.post("/api/offers", {"title": "Role 4", "company_id": company["id"]})
    response = api.client.post("/api/applications", json={"offer_id": offer["id"]})
    assert response.status_code == 409 and "max_open_applications_per_company" in response.json()["detail"]


def test_host_header_and_binding(client):
    assert HOST == "127.0.0.1"
    assert client.get("/api/meta", headers={"host": "evil.example.com"}).status_code == 400


def test_optional_approvals_router_hook(home, monkeypatch):
    """`ajs/web/approvals.py` (another component) is mounted when present; absent is fine."""
    import sys
    import types

    from fastapi import APIRouter
    from fastapi.testclient import TestClient

    from ajs.main import create_app

    with TestClient(create_app(home)) as plain:
        assert "ajs.web.approvals" not in plain.app.state.optional_routers or "ajs.web.approvals" in sys.modules
    fake = types.ModuleType("ajs.web.approvals")
    fake.router = APIRouter()

    @fake.router.get("/approvals-hook-test")
    def _probe() -> dict:
        return {"ok": True}

    monkeypatch.setitem(sys.modules, "ajs.web.approvals", fake)
    with TestClient(create_app(home)) as hooked:
        assert hooked.app.state.optional_routers == ["ajs.web.approvals"]
        assert hooked.get("/approvals-hook-test").json() == {"ok": True}
