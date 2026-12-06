"""Payments router: plans, checkout intents, provider webhook, status.

Mounted under /mobile/v1/payments. All subscription logic lives server-side
(here, app.services.tiers and app.services.yengapay): the mobile app only
renders the plan catalog and opens the hosted checkout URL returned by
``POST /payments/intent``.

Flow: the app creates an intent and redirects the user to the YengaPay
checkout page (Orange Money, Moov, Telecel, Coris, Wave…); YengaPay notifies
``POST /payments/webhook`` (HMAC-verified) which grants the purchased tier;
the app polls ``GET /payments/{id}/status`` to learn the outcome (the status
endpoint also reconciles a missed webhook by polling the provider
best-effort).
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import config
from app.api.mobile_auth import require_app_user
from app.services import tiers, yengapay
from app.utils import user_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mobile/v1/payments", tags=["payments"])


def _principal(user: dict[str, Any]) -> int:
    return int(user["principal_id"])


# --- Per-user intent throttle (in-memory, per-process) ------------------------
_INTENT_WINDOW_SEC = 3600.0
_intent_hits: dict[int, list[float]] = {}
_intent_lock = threading.Lock()


def _intent_rate_limited(principal_id: int) -> bool:
    """True when the user created more intents than PAYMENT_INTENT_HOURLY_LIMIT
    within the last hour (provider + DB anti-spam)."""
    limit = config.PAYMENT_INTENT_HOURLY_LIMIT
    if limit <= 0:
        return False
    now = time.monotonic()
    with _intent_lock:
        hits = [t for t in _intent_hits.get(principal_id, []) if now - t < _INTENT_WINDOW_SEC]
        if len(hits) >= limit:
            _intent_hits[principal_id] = hits
            return True
        hits.append(now)
        _intent_hits[principal_id] = hits
        if len(_intent_hits) > 10_000:  # keep the dict bounded
            _intent_hits.clear()
    return False


class IntentRequest(BaseModel):
    tier: str


@router.get("/plans")
def list_plans(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Plan catalog for the app's pricing screen."""
    return {
        "plans": tiers.list_plans(),
        "payments_enabled": yengapay.yengapay_configured(),
        "currency": "XOF",
    }


@router.post("/intent")
async def create_intent(
    payload: IntentRequest,
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    """Create one purchase and its YengaPay hosted-checkout URL."""
    if not yengapay.yengapay_configured():
        raise HTTPException(status_code=503, detail="Les paiements ne sont pas configurés.")
    plan = tiers.purchasable_plan(payload.tier)
    if plan is None:
        raise HTTPException(status_code=400, detail="Forfait inconnu ou non vendable.")
    principal = _principal(user)
    if _intent_rate_limited(principal):
        raise HTTPException(status_code=429, detail="Trop de tentatives de paiement. Réessayez plus tard.")

    reference = f"brvm-{uuid.uuid4().hex[:20]}"
    record = user_db.create_payment(
        principal,
        {"reference": reference, "tier_target": plan["tier"], "amount_xof": plan["price_xof"]},
    )
    if record is None:
        raise HTTPException(status_code=503, detail="Service momentanément indisponible. Réessayez.")

    data = await yengapay.create_payment_intent(
        amount_xof=plan["price_xof"],
        reference=reference,
        articles=[
            {
                "title": f"BRVM AI {plan['label']} — {plan['period_days']} jours",
                "description": plan["tagline"],
                "price": float(plan["price_xof"]),
            }
        ],
    )
    if data is None:
        user_db.transition_payment_status(reference, "failed")
        raise HTTPException(status_code=502, detail="Le prestataire de paiement est injoignable. Réessayez.")

    checkout_url = data["checkoutPageUrlWithPaymentToken"]
    user_db.update_payment_checkout(
        record["id"],
        checkout_url=checkout_url,
        intent_id=yengapay.extract_intent_id(data),
        raw_json=yengapay.compact_json(data),
    )
    return {
        "payment_id": record["id"],
        "reference": reference,
        "tier": plan["tier"],
        "amount_xof": plan["price_xof"],
        "checkout_url": checkout_url,
    }


def _grant_tier_on_paid(payment: dict[str, Any], transitioned: bool, status: str) -> None:
    """Apply the purchased tier exactly once per payment (idempotent)."""
    if transitioned and status == "paid":
        user_db.set_tier(payment["principal_id"], payment["tier_target"], days=tiers.PERIOD_DAYS)
        logger.info(
            "audit tier.grant principal_id=%s tier=%s reference=%s",
            payment["principal_id"],
            payment["tier_target"],
            payment.get("reference"),
        )


@router.post("/webhook")
async def webhook(request: Request) -> dict[str, Any]:
    """YengaPay payment notification (public, HMAC-SHA256 verified).

    Unknown references are acked with 200 so the provider does not retry a
    notification we can never match.
    """
    if not config.YENGAPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="webhook not configured")
    body = await request.body()
    signature = request.headers.get("x-webhook-hash", "")
    if not yengapay.verify_webhook_signature(config.YENGAPAY_WEBHOOK_SECRET, body, signature):
        logger.warning("audit webhook.invalid_signature")
        raise HTTPException(status_code=401, detail="invalid webhook signature")
    try:
        data = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid JSON payload")

    reference = str(data.get("reference") or "")
    status = yengapay.STATUS_MAP.get(str(data.get("paymentStatus") or "").upper(), "")
    transaction_id = str(data.get("id") or "")
    if not reference or not status:
        raise HTTPException(status_code=400, detail="incomplete webhook payload")

    payment, transitioned = user_db.transition_payment_status(
        reference,
        status,
        transaction_id=transaction_id,
        raw_json=yengapay.compact_json(data),
    )
    if payment is None:
        return {"received": True, "matched": False}
    _grant_tier_on_paid(payment, transitioned, status)
    return {"received": True, "matched": True}


@router.get("/me")
def my_payments(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """The caller's purchase history, newest first."""
    return {"payments": user_db.list_payments(_principal(user))}


@router.get("/{payment_id}/status")
async def payment_status(
    payment_id: str,
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    """One purchase's status (owner-scoped), reconciled best-effort live.

    When the row is still pending and we hold a provider intent id, the
    provider is polled once: a missed webhook is then applied exactly as if
    it had arrived (including the tier grant on success).
    """
    payment = user_db.get_payment_for_user(payment_id, _principal(user))
    if payment is None:
        raise HTTPException(status_code=404, detail="Paiement introuvable.")

    if payment["status"] == "pending" and payment["intent_id"]:
        live = await yengapay.get_payment_intent(payment["intent_id"])
        live_status = yengapay.extract_status(live) if live else ""
        if live_status and live_status != "pending":
            updated, transitioned = user_db.transition_payment_status(
                payment["reference"],
                live_status,
                transaction_id=str((live or {}).get("id") or ""),
                raw_json=yengapay.compact_json(live or {}),
            )
            if updated is not None:
                payment = updated
            _grant_tier_on_paid(payment, transitioned, live_status)

    state = user_db.get_credit_state(_principal(user))
    return {
        "payment_id": payment["id"],
        "reference": payment["reference"],
        "status": payment["status"],
        "tier_target": payment["tier_target"],
        "amount_xof": payment["amount_xof"],
        "paid_at": payment["paid_at"],
        # Only a still-payable purchase exposes its checkout URL.
        "checkout_url": payment["checkout_url"] if payment["status"] == "pending" else "",
        "current_tier": (state or {}).get("tier", "free"),
    }
