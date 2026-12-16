from fastapi.testclient import TestClient

import patch_llm_retry
from web_app import app

client = TestClient(app)


def test_health_endpoint_shape():
    for path in ("/health", "/api/health"):
        resp = client.get(path)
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


def test_cors_uses_allowed_origins_env_and_never_wildcard(monkeypatch):
    import importlib
    import web_app as wa

    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example.com, *")
    importlib.reload(wa)
    try:
        assert wa.allowed_origins == ["https://app.example.com"]
        assert "*" not in wa.allowed_origins
        c = TestClient(wa.app)
        r_ok = c.options(
            "/api/analyze",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.headers.get("access-control-allow-origin") == "https://app.example.com"

        r_bad = c.options(
            "/api/analyze",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r_bad.headers.get("access-control-allow-origin") is None
    finally:
        monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
        importlib.reload(wa)


def test_access_code_protection(monkeypatch):
    import web_app as wa

    monkeypatch.setenv("ACCESS_CODE", "secret-demo-123")
    wa.reset_rate_limiter()
    try:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/auth/status").json() == {"access_code_required": True}

        r_no_code = client.post("/api/analyze", data={"claim": "test"})
        assert r_no_code.status_code == 401

        r_bad_code = client.post(
            "/api/analyze",
            data={"claim": "test"},
            headers={"X-Access-Code": "wrong"},
        )
        assert r_bad_code.status_code == 401

        r_verify = client.post(
            "/api/auth/verify",
            headers={"X-Access-Code": "secret-demo-123"},
        )
        assert r_verify.status_code == 200
        assert r_verify.json()["ok"] is True

        # With valid code, passes auth and hits validation (empty claim -> 400)
        r_authed = client.post(
            "/api/analyze",
            data={"claim": ""},
            headers={"X-Access-Code": "secret-demo-123"},
        )
        assert r_authed.status_code == 400
    finally:
        wa.reset_rate_limiter()


def test_rate_limit_per_ip(monkeypatch):
    import web_app as wa

    monkeypatch.delenv("ACCESS_CODE", raising=False)
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "2")
    wa.reset_rate_limiter()
    try:
        headers = {"X-Forwarded-For": "203.0.113.10"}
        # First 2 requests pass rate limit and hit claim validation (400)
        assert client.post("/api/analyze", data={"claim": ""}, headers=headers).status_code == 400
        assert client.post("/api/analyze", data={"claim": ""}, headers=headers).status_code == 400
        # 3rd request from same IP hits rate limit (429)
        r3 = client.post("/api/analyze", data={"claim": ""}, headers=headers)
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers
        # Different IP is still allowed
        assert client.post(
            "/api/analyze",
            data={"claim": ""},
            headers={"X-Forwarded-For": "203.0.113.11"},
        ).status_code == 400
    finally:
        wa.reset_rate_limiter()


def test_upload_mime_and_size_limits(monkeypatch):
    import web_app as wa

    monkeypatch.delenv("ACCESS_CODE", raising=False)
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "0")
    monkeypatch.setenv("MAX_UPLOAD_MB", "0.001")  # ~1 KB limit
    wa.reset_rate_limiter()
    try:
        r_mime = client.post(
            "/api/analyze",
            data={"claim": "test"},
            files={"image": ("bad.exe", b"MZ...", "application/x-msdownload")},
        )
        assert r_mime.status_code == 415

        r_big = client.post(
            "/api/analyze",
            data={"claim": "test"},
            files={"image": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * 5000, "image/png")},
        )
        assert r_big.status_code == 413
    finally:
        wa.reset_rate_limiter()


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
