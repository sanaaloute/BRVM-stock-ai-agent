"""Payments tests: plan catalog, YengaPay intent creation, webhook HMAC +
tier grant idempotency, and live status reconciliation.

The mobile auth runs in mock OTP mode; the YengaPay HTTP calls are faked.
Run:
    .venv/bin/python -m pytest tests/test_payments.py
"""
import hashlib
import hmac
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402
config.DATABASE_URL = ""  # force SQLite regardless of local .env
config.API_SECRET_KEY = "k"

import app.api.chat as chat_mod  # noqa: E402
from app.services import auth_service, yengapay  # noqa: E402
from app.utils import user_db  # noqa: E402

_tmp = Path(tempfile.mkdtemp()) / "payments_test.db"
user_db.DB_PATH = _tmp
user_db.reset_engine()
user_db.init_db()

client = TestClient(chat_mod.app)

import pytest  # noqa: E402

JWT_SECRET = "test-jwt-secret-payments"
WEBHOOK_SECRET = "test-webhook-secret"


@pytest.fixture(autouse=True)
def _pin_env(monkeypatch):
    old_db_path = user_db.DB_PATH
    config.JWT_SECRET = JWT_SECRET
    config.AUTH_PROVIDER = "mock"
    config.API_SECRET_KEY = ""
    config.CREDITS_ENABLED = True
    config.YENGAPAY_API_KEY = "yp-key"
    config.YENGAPAY_GROUP_ID = "grp-1"
    config.YENGAPAY_PROJECT_ID = "prj-1"
    config.YENGAPAY_ENVIRONMENT = "sandbox"
    config.YENGAPAY_WEBHOOK_SECRET = WEBHOOK_SECRET
    config.PAYMENT_INTENT_HOURLY_LIMIT = 100  # high default; throttling tests override
    user_db.DB_PATH = _tmp
    import app.api.payments as payments_mod

    payments_mod._intent_hits.clear()
    # Fake the provider: intent creation always returns a checkout URL.
    async def _fake_create(**kwargs):
        return {
            "checkoutPageUrlWithPaymentToken": f"https://pay.yengapay.example/checkout/{kwargs['reference']}",
            "paymentIntentId": f"pi-{kwargs['reference']}",
        }

    monkeypatch.setattr(yengapay, "create_payment_intent", _fake_create)
    try:
        yield
    finally:
        user_db.DB_PATH = old_db_path
        payments_mod._intent_hits.clear()


def _auth(identifier: str) -> dict:
    r = client.post("/mobile/v1/auth/request-code", json={"identifier": identifier})
    assert r.status_code == 200, r.text
    dev_code = r.json().get("dev_code")
    r = client.post("/mobile/v1/auth/verify-code", json={"identifier": identifier, "code": dev_code})
    assert r.status_code == 200, r.text
    return r.json()


def _headers(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _principal_of(tokens: dict) -> int:
    import uuid as _uuid

    user = auth_service.get_app_user_by_id(_uuid.UUID(tokens["user"]["id"]))
    return int(user["principal_id"])


def _signed_post(payload: dict, secret: str = WEBHOOK_SECRET):
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return client.post(
        "/mobile/v1/payments/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Webhook-Hash": signature},
    )


# --- Plans + intent ---------------------------------------------------------------

def test_plans_catalog():
    tokens = _auth("plans@example.com")
    r = client.get("/mobile/v1/payments/plans", headers=_headers(tokens))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["payments_enabled"] is True
    tiers = {p["tier"]: p for p in data["plans"]}
    assert list(tiers) == ["free", "standard", "pro"]
    assert tiers["standard"]["price_xof"] == 1500
    assert tiers["pro"]["price_xof"] == 4000
    assert tiers["pro"]["monthly_credits"] == 700


def test_plans_requires_auth():
    assert client.get("/mobile/v1/payments/plans").status_code == 401


def test_intent_creates_pending_payment():
    tokens = _auth("intent@example.com")
    r = client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(tokens))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tier"] == "standard" and data["amount_xof"] == 1500
    assert data["checkout_url"].startswith("https://pay.yengapay.example/checkout/")
    row = user_db.get_payment_by_reference(data["reference"])
    assert row["status"] == "pending"
    assert row["principal_id"] == _principal_of(tokens)
    assert row["intent_id"] == f"pi-{data['reference']}"


def test_intent_rejects_free_and_unknown_tiers():
    tokens = _auth("badtier@example.com")
    for tier in ("free", "enterprise"):
        r = client.post("/mobile/v1/payments/intent", json={"tier": tier}, headers=_headers(tokens))
        assert r.status_code == 400, (tier, r.text)


def test_intent_503_when_not_configured():
    config.YENGAPAY_API_KEY = ""
    tokens = _auth("nocfg@example.com")
    r = client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens))
    assert r.status_code == 503


# --- Webhook ----------------------------------------------------------------------

def test_webhook_grants_tier_on_done():
    tokens = _auth("webhook@example.com")
    principal = _principal_of(tokens)
    user_db.get_credit_state(principal)  # open the free cycle first
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens)).json()

    r = _signed_post({"reference": intent["reference"], "paymentStatus": "DONE", "id": "tx-1"})
    assert r.status_code == 200 and r.json()["matched"] is True
    state = user_db.get_credit_state(principal)
    assert state["tier"] == "pro"
    assert state["balance"] == 700.0
    row = user_db.get_payment_by_reference(intent["reference"])
    assert row["status"] == "paid" and row["transaction_id"] == "tx-1" and row["paid_at"]


def test_webhook_replay_does_not_regrant():
    tokens = _auth("replay@example.com")
    principal = _principal_of(tokens)
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(tokens)).json()
    assert _signed_post({"reference": intent["reference"], "paymentStatus": "DONE", "id": "tx-2"}).json()["matched"]
    # Burn some credits, then replay the DONE webhook: balance must not reset.
    user_db.record_ai_usage(f"app:{principal}", principal, 0, 0, 100.0)
    before = user_db.get_credit_state(principal)["balance"]
    r = _signed_post({"reference": intent["reference"], "paymentStatus": "DONE", "id": "tx-2"})
    assert r.status_code == 200
    assert user_db.get_credit_state(principal)["balance"] == before


def test_webhook_rejects_bad_signature():
    tokens = _auth("badsig@example.com")
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(tokens)).json()
    r = _signed_post({"reference": intent["reference"], "paymentStatus": "DONE", "id": "tx-3"}, secret="wrong")
    assert r.status_code == 401
    assert user_db.get_payment_by_reference(intent["reference"])["status"] == "pending"


def test_webhook_unknown_reference_is_acked():
    r = _signed_post({"reference": "brvm-unknown", "paymentStatus": "DONE", "id": "tx-4"})
    assert r.status_code == 200 and r.json()["matched"] is False


def test_webhook_failed_marks_failed_without_grant():
    tokens = _auth("failed@example.com")
    principal = _principal_of(tokens)
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(tokens)).json()
    r = _signed_post({"reference": intent["reference"], "paymentStatus": "FAILED", "id": "tx-5"})
    assert r.status_code == 200
    assert user_db.get_payment_by_reference(intent["reference"])["status"] == "failed"
    assert user_db.get_credit_state(principal)["tier"] == "free"


# --- Status + history ---------------------------------------------------------------

def test_status_reconciles_missed_webhook(monkeypatch):
    tokens = _auth("reconcile@example.com")
    principal = _principal_of(tokens)
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens)).json()

    async def _fake_get(intent_id, **kwargs):
        return {"paymentStatus": "DONE", "id": "tx-6"}

    monkeypatch.setattr(yengapay, "get_payment_intent", _fake_get)
    r = client.get(f"/mobile/v1/payments/{intent['payment_id']}/status", headers=_headers(tokens))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    assert r.json()["current_tier"] == "pro"
    assert user_db.get_credit_state(principal)["tier"] == "pro"


def test_status_is_owner_scoped():
    owner = _auth("owner@example.com")
    other = _auth("other@example.com")
    intent = client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(owner)).json()
    r = client.get(f"/mobile/v1/payments/{intent['payment_id']}/status", headers=_headers(other))
    assert r.status_code == 404


def test_payment_history():
    tokens = _auth("history@example.com")
    client.post("/mobile/v1/payments/intent", json={"tier": "standard"}, headers=_headers(tokens))
    client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens))
    r = client.get("/mobile/v1/payments/me", headers=_headers(tokens))
    assert r.status_code == 200
    payments = r.json()["payments"]
    assert len(payments) == 2
    assert {p["tier_target"] for p in payments} == {"standard", "pro"}
    assert all("raw_json" not in p for p in payments)


# --- Throttle + stale cleanup -------------------------------------------------

def test_intent_creation_is_throttled():
    config.PAYMENT_INTENT_HOURLY_LIMIT = 2
    tokens = _auth("throttle@example.com")
    for _ in range(2):
        r = client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens))
        assert r.status_code == 200, r.text
    r = client.post("/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(tokens))
    assert r.status_code == 429, r.text
    # Another user is unaffected.
    other = _auth("throttle-other@example.com")
    assert client.post(
        "/mobile/v1/payments/intent", json={"tier": "pro"}, headers=_headers(other)
    ).status_code == 200


def test_stale_pending_payments_cancelled():
    tokens = _auth("stale@example.com")
    principal = _principal_of(tokens)
    row = user_db.create_payment(
        principal, {"reference": "brvm-stale", "tier_target": "pro", "amount_xof": 4000}
    )
    # Backdate created_at by 10 days (naive UTC, matching the SQLite storage).
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update as sql_update

    from app.db import engine as db_engine
    from app.db import models

    old = (datetime.now(timezone.utc) - timedelta(days=10)).replace(tzinfo=None)
    with db_engine.session_scope() as s:
        s.execute(
            sql_update(models.Payment)
            .where(models.Payment.id == row["id"])
            .values(created_at=old)
        )
    assert user_db.cancel_stale_pending_payments(7) == 1
    assert user_db.get_payment_by_reference("brvm-stale")["status"] == "cancelled"
    # Fresh pending rows are untouched.
    fresh = user_db.create_payment(
        principal, {"reference": "brvm-fresh", "tier_target": "standard", "amount_xof": 1500}
    )
    assert user_db.cancel_stale_pending_payments(7) == 0
    assert user_db.get_payment_by_reference(fresh["reference"])["status"] == "pending"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {t.__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
