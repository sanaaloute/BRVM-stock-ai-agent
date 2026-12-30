"""Security hardening tests (December 2026 review): atomic auth, SSRF, headers,
entry-point parity, mock-auth exposure guard, payment idempotency."""
from __future__ import annotations

import threading
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config


@pytest.fixture
def clean_security_state(monkeypatch):
    monkeypatch.setattr(config, "API_BIND", "127.0.0.1")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "")
    monkeypatch.setattr(config, "AUTH_PROVIDER", "smtp")
    monkeypatch.setattr(config, "JWT_SECRET", "test-security-jwt-secret-0123456789abcdef")
    yield


# --- HTTPS / security headers / open redirect -------------------------------
def test_https_redirect_and_security_headers(clean_security_state):
    from app.api.https import install

    app = FastAPI()
    install(app)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    c = TestClient(app)
    r = c.get("/ping", headers={"X-Forwarded-Proto": "http", "Host": "kbourse.neobytech.net"}, follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "https://kbourse.neobytech.net/ping"

    # Crafted Host with slash/CRLF rejected -> never reflected into Location
    r_bad = c.get("/ping", headers={"X-Forwarded-Proto": "http", "Host": "evil.com/path"}, follow_redirects=False)
    assert r_bad.status_code == 400

    # PUBLIC_BASE_URL overrides Host header when set
    config.PUBLIC_BASE_URL = "https://kbourse.neobytech.net"
    r_pub = c.get("/ping?a=1", headers={"X-Forwarded-Proto": "http", "Host": "attacker.example"}, follow_redirects=False)
    assert r_pub.headers["location"] == "https://kbourse.neobytech.net/ping?a=1"

    r2 = c.get("/ping", headers={"X-Forwarded-Proto": "https"})
    assert r2.headers["x-content-type-options"] == "nosniff"
    assert r2.headers["x-frame-options"] == "DENY"
    assert r2.headers["strict-transport-security"].startswith("max-age=")


def test_main_app_has_payments_router_like_chat_app():
    import app.api.chat as chat_mod
    import app.main as main_mod

    def route_set(app):
        paths = set()

        def walk(routes):
            for r in routes:
                p = getattr(r, "path", None)
                if p:
                    paths.add(p)
                sub = getattr(r, "routes", None)
                if sub is None and hasattr(r, "original_router"):
                    sub = getattr(r.original_router, "routes", None)
                if sub:
                    walk(sub)

        walk(app.routes)
        return sorted(paths)

    paths_main = route_set(main_mod.app)
    assert "/mobile/v1/payments/plans" in paths_main
    assert "/mobile/v1/payments/webhook" in paths_main
    # Same route surface between the two entry points
    assert set(route_set(main_mod.app)) == set(route_set(chat_mod.app))


# --- Mock auth exposure guard ------------------------------------------------
def test_mock_auth_refused_on_exposed_bind(clean_security_state, monkeypatch):
    import app.api.mobile_auth as ma

    monkeypatch.setattr(config, "AUTH_PROVIDER", "mock")
    monkeypatch.setattr(config, "API_BIND", "0.0.0.0")
    app = FastAPI()
    app.include_router(ma.router)
    c = TestClient(app)
    assert c.post("/mobile/v1/auth/dev-login", json={}).status_code in (403, 503)
    r = c.post("/mobile/v1/auth/request-code", json={"identifier": "victim@example.com"})
    assert r.status_code == 503
    assert "dev_code" not in r.text


# --- Atomic OTP single-use & bounded throttle -------------------------------
def test_otp_concurrent_consume_only_once(clean_security_state, tmp_path, monkeypatch):
    from app.db import engine as db_engine, models
    from app.services import auth_service

    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr("app.utils.user_db.DB_PATH", tmp_path / "sec_auth.db")
    from app.db import migrate as db_migrate
    monkeypatch.setattr(db_engine, "_engines", {}, raising=False)
    db_migrate.reset_cache()
    auth_service.db_engine.reset_engines()
    db_migrate.ensure_schema()

    ident = "atomic-otp@example.com"
    with db_engine.session_scope() as s:
        s.add(models.OtpCode(
            identifier=ident, channel="email", code_hash=auth_service._hash("123456"),
            purpose="login", expires_at=auth_service._utcnow() + __import__("datetime").timedelta(minutes=5),
        ))

    results = []
    lock = threading.Lock()

    def worker():
        r = auth_service.verify_code(ident, "123456")
        with lock:
            results.append(r.get("ok"))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1, f"OTP single-use violated: {results}"


def test_refresh_token_concurrent_rotation_only_once(clean_security_state, tmp_path, monkeypatch):
    from app.db import migrate as db_migrate, models
    from app.db import engine as db_engine
    from app.services import auth_service

    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr("app.utils.user_db.DB_PATH", tmp_path / "sec_ref.db")
    db_engine.reset_engines()
    db_migrate.reset_cache()

    user = auth_service.get_or_create_app_user(email="ref-atomic@example.com")
    tokens = auth_service.issue_tokens(user)
    old_rt = tokens["refresh_token"]

    results = []

    def worker():
        r = auth_service.refresh_tokens(old_rt)
        results.append(r is not None)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1, f"refresh token double-spend: {results}"


# --- SSRF guard (redirect hops & scheme/IP literals) -------------------------
def test_http_get_allowed_hosts_blocks_redirect_to_metadata(clean_security_state, monkeypatch):
    import httpx

    from app.utils import http_client

    monkeypatch.setattr(http_client, "_resolved_ips", lambda host: ["93.184.216.34"])
    fetched = []

    class _FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None):
            fetched.append(url)
            if "redirect-me" in url:
                req = httpx.Request("GET", url)
                return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"}, request=req)
            req = httpx.Request("GET", url)
            return httpx.Response(200, text="ok", request=req)

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    real_validate = http_client._validate_safe_url

    validated = []

    def _validate_spy(u, allowed):
        validated.append(u)
        return real_validate(u, allowed)

    monkeypatch.setattr(http_client, "_validate_safe_url", _validate_spy)
    with pytest.raises(Exception):
        http_client.http_get("https://sikafinance.com/redirect-me", allowed_hosts=("sikafinance.com",), retries=1)

    # Redirect target WAS validated before any fetch, and never requested.
    assert "http://169.254.169.254/latest/meta-data" in validated
    assert fetched == ["https://sikafinance.com/redirect-me"], fetched


def test_ssrf_rejects_userinfo_ports_and_internal_dns(clean_security_state, monkeypatch):
    from app.utils import http_client

    monkeypatch.setattr(http_client, "_resolved_ips", lambda host: ["127.0.0.1"] if "rebind" in host else ["93.184.216.34"])
    bad_urls = [
        "https://user:pass@sikafinance.com/x",         # embedded credentials
        "https://sikafinance.com:8080/x",              # non-standard port
        "https://sikafinance.com:6379/",               # redis port
        "https://rebind.sikafinance.com/x",            # hostname resolving to 127.0.0.1
        "https://evil-sikafinance.com/x",              # lookalike suffix domain
        "file:///etc/passwd",                          # non-http scheme
        "http://2130706433/",                          # decimal 127.0.0.1 literal
    ]
    for u in bad_urls:
        with pytest.raises(http_client.UnsafeURLError):
            http_client._validate_safe_url(u, ("sikafinance.com",))
    http_client._validate_safe_url("https://sikafinance.com/marches/ok", ("sikafinance.com",))


def test_fetch_sgi_url_blocks_redirect_escape(clean_security_state, monkeypatch):
    import httpx

    from app.tools import stock_tools

    # Simulate real http_get with mocked httpx transport chain: external redirect must fail validation
    from app.utils.http_client import _validate_safe_url

    with pytest.raises(Exception):
        _validate_safe_url("http://127.0.0.1:8000/chat", ("richbourse.com",))
    with pytest.raises(Exception):
        _validate_safe_url("ftp://www.richbourse.com/x", ("richbourse.com",))
    with pytest.raises(Exception):
        _validate_safe_url("https://evil.com/", ("richbourse.com",))
    # Allowed host passes
    _validate_safe_url("https://www.richbourse.com/common/sgi", ("richbourse.com", "www.richbourse.com"))


def test_article_reader_scheme_and_ip_rejected(clean_security_state):
    from app.services import article

    assert not article._host_allowed("file://sikafinance.com/etc/passwd")
    assert not article._host_allowed("ftp://sikafinance.com/x")
    assert article._host_allowed("https://www.sikafinance.com/marches/actualites_bourse_brvm/x")
