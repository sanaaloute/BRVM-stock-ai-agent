"""Regression tests for account pre-hijacking defense and step-up OTP on
passwordless accounts outside mock mode (December 2026 review)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.db import engine as db_engine, migrate as db_migrate, models
    from app.services import auth_service

    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "JWT_SECRET", "test-stepup-secret-0123456789abcdef")
    monkeypatch.setattr(config, "AUTH_PROVIDER", "mock")
    monkeypatch.setattr(config, "API_BIND", "127.0.0.1")
    monkeypatch.setattr(config, "AUTH_IP_RATE_LIMIT_PER_MINUTE", 0)
    monkeypatch.setattr("app.utils.user_db.DB_PATH", tmp_path / "stepup.db")
    db_engine.reset_engines()
    db_migrate.reset_cache()

    from app.api import mobile as mobile_mod, mobile_auth as auth_mod

    app = FastAPI()
    app.include_router(auth_mod.router)
    app.include_router(mobile_mod.router)
    client = TestClient(app)
    return client, auth_service, db_engine, models


def test_otp_claims_password_pre_registered_account_and_revokes_attacker_sessions(env, monkeypatch):
    client, auth_service, _, _ = env
    victim_ident = "prehijack-victim@example.com"

    # Attacker pre-registers victim's email with a password (no OTP proof).
    attacker_user, err = auth_service.register_user(victim_ident, "AttackerPass123")
    assert err is None and attacker_user["identifier_verified"] == 0
    attacker_tokens = auth_service.issue_tokens(attacker_user)
    assert auth_service.authenticate_user(victim_ident, "AttackerPass123") is not None

    # Victim requests an OTP (mock provider returns dev_code).
    r = client.post("/mobile/v1/auth/request-code", json={"identifier": victim_ident})
    assert r.status_code == 200, r.text
    code = r.json()["dev_code"]
    r2 = client.post("/mobile/v1/auth/verify-code", json={"identifier": victim_ident, "code": code})
    assert r2.status_code == 200, r2.text

    # Attacker's password no longer works, refresh token revoked, account now verified.
    assert auth_service.authenticate_user(victim_ident, "AttackerPass123") is None
    assert auth_service.refresh_tokens(attacker_tokens["refresh_token"]) is None
    fresh = auth_service.find_user_by_identifier(victim_ident)
    assert fresh["has_password"] is False and fresh["identifier_verified"] == 1


def _capture_otp(monkeypatch, auth_service, identifier: str) -> str:
    sent: list[str] = []
    monkeypatch.setattr(auth_service, "_deliver_code", lambda ch, ident, code: sent.append(code) or True)
    res = auth_service.request_code(identifier)
    assert res.get("ok"), res
    return sent[-1]


def test_passwordless_account_requires_otp_outside_mock_mode(env, monkeypatch):
    client, auth_service, _, _ = env
    monkeypatch.setattr(config, "AUTH_PROVIDER", "smtp")
    ident = "otp-only-user@example.com"
    user = auth_service.get_or_create_app_user(email=ident)
    tokens = auth_service.issue_tokens(user)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # 1. Cannot change email without OTP
    r = client.put("/mobile/v1/me", json={"email": "newmail@example.com"}, headers=headers)
    assert r.status_code == 400 and "vérification" in r.json()["detail"].lower()
    assert auth_service.get_app_user_by_id(user["id"])["email"] == ident

    # 2. Cannot set a password without OTP
    r = client.post("/mobile/v1/me/password", json={"new_password": "MyNewPass123"}, headers=headers)
    assert r.status_code == 400 and "vérification" in r.json()["detail"].lower()
    assert auth_service.authenticate_user(ident, "MyNewPass123") is None

    # 3. Cannot delete account without OTP
    r = client.request("DELETE", "/mobile/v1/me", json={}, headers=headers)
    assert r.status_code == 400
    assert auth_service.get_app_user_by_id(user["id"]) is not None

    # 4. With a valid OTP code for the account identifier: setting password succeeds
    code = _capture_otp(monkeypatch, auth_service, ident)
    r = client.post("/mobile/v1/me/password", json={"new_password": "MyNewPass123", "otp_code": code}, headers=headers)
    assert r.status_code == 200, r.text
    assert auth_service.authenticate_user(ident, "MyNewPass123") is not None

    # 5. Wrong OTP on another passwordless account rejected & user survives
    user2 = auth_service.get_or_create_app_user(email="otp-only-2@example.com")
    t2 = auth_service.issue_tokens(user2)
    h2 = {"Authorization": f"Bearer {t2['access_token']}"}
    code2 = _capture_otp(monkeypatch, auth_service, "otp-only-2@example.com")
    bad = "000000" if code2 != "000000" else "111111"
    r = client.request("DELETE", "/mobile/v1/me", json={"otp_code": bad}, headers=h2)
    assert r.status_code == 400
    assert auth_service.get_app_user_by_id(user2["id"]) is not None
    r = client.request("DELETE", "/mobile/v1/me", json={"otp_code": code2}, headers=h2)
    assert r.status_code == 200, r.text
    assert auth_service.get_app_user_by_id(user2["id"]) is None


def test_login_per_account_throttle_across_distinct_ips(env, monkeypatch):
    client, auth_service, _, _ = env
    monkeypatch.setattr(config, "AUTH_PROVIDER", "smtp")
    ident = "spray-target@example.com"
    last_status = 0
    for i in range(25):
        r = client.post(
            "/mobile/v1/auth/login",
            json={"identifier": ident, "password": f"wrong-pass-{i}"},
            headers={"cf-connecting-ip": f"203.0.113.{i + 1}"},
        )
        last_status = r.status_code
        if r.status_code == 429:
            break
    assert last_status == 429, "distributed password spraying from 25 IPs must be throttled"
