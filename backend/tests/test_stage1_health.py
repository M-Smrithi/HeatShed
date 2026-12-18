def test_health_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["buildings_loaded"] == 16


def test_openapi_docs_available(client):
    assert client.get("/openapi.json").status_code == 200
