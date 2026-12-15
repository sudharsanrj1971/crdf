from fastapi.testclient import TestClient

from web_app import app

client = TestClient(app)


def test_health_endpoint_shape():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "ready" in body
    assert "gemini_api_key" in body
    assert "serper_api_key" in body


def test_analyze_rejects_whitespace_and_oversized_claim():
    r_ws = client.post("/analyze", data={"claim": "   "})
    assert r_ws.status_code == 400

    r_long = client.post("/analyze", data={"claim": "x" * 2001})
    assert r_long.status_code == 400


def test_generate_pdf_rejects_malformed_json():
    r = client.post(
        "/generate_pdf",
        content=b"{bad json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422
