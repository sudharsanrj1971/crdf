from fastapi.testclient import TestClient

import patch_llm_retry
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


def test_analyze_rejects_missing_empty_whitespace_and_oversized_claim():
    r_missing = client.post("/analyze", data={})
    assert r_missing.status_code == 400

    r_empty = client.post("/analyze", data={"claim": ""})
    assert r_empty.status_code == 400

    r_ws = client.post("/analyze", data={"claim": "   "})
    assert r_ws.status_code == 400

    r_long = client.post("/analyze", data={"claim": "x" * 2001})
    assert r_long.status_code == 400


def test_cors_allows_vite_5173_and_3000():
    for origin in ("http://localhost:5173", "http://localhost:3000"):
        r = client.options(
            "/analyze",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r.status_code == 200
        assert r.headers.get("access-control-allow-origin") == origin


def test_get_model_name_default_and_env_override(monkeypatch):
    monkeypatch.delenv("MODEL", raising=False)
    assert patch_llm_retry.get_model_name() == "gemini/gemini-3.5-flash-lite"

    monkeypatch.setenv("MODEL", "gemini/gemini-2.5-flash")
    assert patch_llm_retry.get_model_name() == "gemini/gemini-2.5-flash"


def test_generate_pdf_rejects_malformed_json():
    r = client.post(
        "/generate_pdf",
        content=b"{bad json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422
