"""AI-credit tests: pricing math, tier catalog, credit lifecycle, and chat
enforcement/metering in credits mode (OpenRouter prod).

The agent run is faked (no LLM); usage/credits live in a throwaway SQLite DB.
Run:
    .venv/bin/python -m pytest tests/test_credits.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langchain_core.messages import AIMessage  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402
config.DATABASE_URL = ""  # force SQLite regardless of local .env
config.API_SECRET_KEY = "k"

import app.api.chat as chat_mod  # noqa: E402
from app.services import pricing, tiers  # noqa: E402
from app.utils import user_db  # noqa: E402

_tmp = Path(tempfile.mkdtemp()) / "credits_test.db"
user_db.DB_PATH = _tmp

CREDITS_MSG = "crédits IA sont épuisés"


def _ok_agent(query, model=None, thread_id=None, telegram_user_id=None, checkpointer=None):
    reply = f"fake reply to: {query}"
    return {
        "messages": [AIMessage(content=reply)],
        "_fresh_reply": reply,
        "_usage": {
            "totals": {"tokens_in": 22_000, "tokens_out": 4_900},
            "by_model": {"deepseek/deepseek-chat-v3.1": {"tokens_in": 22_000, "tokens_out": 4_900}},
        },
    }


chat_mod.run_agent = _ok_agent
client = TestClient(chat_mod.app)

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _pin_env():
    old = chat_mod.run_agent
    old_db_path = user_db.DB_PATH
    chat_mod.run_agent = _ok_agent
    config.API_SECRET_KEY = "k"
    config.CREDITS_ENABLED = True  # simulate prod (OpenRouter) regardless of provider
    config.QUOTA_EXEMPT_IDS = set()
    user_db.DB_PATH = _tmp
    try:
        yield
    finally:
        chat_mod.run_agent = old
        user_db.DB_PATH = old_db_path


def _post(user, key="k"):
    return client.post(
        "/chat",
        json={"query": "cours NTLC ?", "thread_id": str(user), "telegram_user_id": user},
        headers={"X-API-Key": key},
    )


def _set_balance(principal: int, balance: float):
    """Force a user's credit balance (opens the cycle first)."""
    user_db.get_credit_state(principal)
    from app.db import engine as db_engine
    from app.db import models
    from sqlalchemy import update

    with db_engine.session_scope() as s:
        s.execute(
            update(models.User)
            .where(models.User.telegram_id == principal)
            .values(credits_balance=balance)
        )


# --- Pricing math ---------------------------------------------------------------

def test_credits_for_usage_priced_per_model():
    deepseek = pricing.credits_for_usage("deepseek/deepseek-chat-v3.1", 22_000, 4_900)
    claude = pricing.credits_for_usage("anthropic/claude-sonnet-4.5", 22_000, 4_900)
    assert abs(deepseek - 1.0675) < 1e-6
    assert abs(claude - 14.6475) < 1e-6
    # The same usage costs ~14x more on the frontier model.
    assert claude > 10 * deepseek


def test_unknown_model_billed_at_frontier_price():
    unknown = pricing.credits_for_usage("new-vendor/brand-new-model", 1_000, 1_000)
    frontier = pricing.credits_for_usage("anthropic/claude-sonnet-4.5", 1_000, 1_000)
    assert unknown == frontier


def test_bare_model_strips_routing_prefix():
    assert pricing.bare_model("openrouter/deepseek/deepseek-chat-v3.1") == "deepseek/deepseek-chat-v3.1"
    assert pricing.bare_model("deepseek/deepseek-chat-v3.1") == "deepseek/deepseek-chat-v3.1"


def test_meter_run_uses_provider_usage():
    metered = pricing.meter_run(
        {"totals": {"tokens_in": 100, "tokens_out": 50},
         "by_model": {"deepseek/deepseek-chat-v3.1": {"tokens_in": 100, "tokens_out": 50}}},
        query="ignored",
        answer="ignored",
    )
    assert metered["tokens_in"] == 100 and metered["tokens_out"] == 50
    assert metered["credits"] > 0


def test_meter_run_estimates_when_provider_returns_nothing():
    metered = pricing.meter_run(None, query="q" * 400, answer="a" * 800)
    assert metered["tokens_in"] == 100
    assert metered["tokens_out"] == 200
    # No per-model attribution: billed at the default (frontier) rate.
    assert abs(metered["credits"] - pricing.credits_for_usage("", 100, 200)) < 1e-4


def test_credits_enabled_auto_on_openrouter():
    config.CREDITS_ENABLED = None
    config.LLM_PROVIDER = "openrouter"
    assert pricing.credits_enabled() is True
    config.LLM_PROVIDER = "afrikia"
    assert pricing.credits_enabled() is False
    config.CREDITS_ENABLED = True  # forced ON wins over the provider heuristic
    assert pricing.credits_enabled() is True


# --- Tier catalog ---------------------------------------------------------------

def test_tier_catalog_and_prices():
    plans = {p["tier"]: p for p in tiers.list_plans()}
    assert list(plans) == ["free", "standard", "pro"]
    assert plans["free"]["price_xof"] == 0 and plans["free"]["purchasable"] is False
    assert plans["standard"]["price_xof"] == 1500 and plans["standard"]["monthly_credits"] == 250
    assert plans["pro"]["price_xof"] == 4000 and plans["pro"]["monthly_credits"] == 700
    assert tiers.purchasable_plan("free") is None
    assert tiers.purchasable_plan("pro")["tier"] == "pro"
    assert tiers.normalize_tier("nope") == "free"


def test_tier_catalog_json_override():
    config.TIER_CATALOG_JSON = '{"free": {"monthly_credits": 30}, "pro": {"price_xof": 5000}}'
    try:
        assert tiers.get_tier("free")["monthly_credits"] == 30
        assert tiers.get_plan("pro")["price_xof"] == 5000
        assert tiers.get_tier("standard")["monthly_credits"] == 250  # untouched
    finally:
        config.TIER_CATALOG_JSON = ""


# --- Credit lifecycle -----------------------------------------------------------

def test_credit_cycle_opens_at_free_allotment():
    state = user_db.get_credit_state(7001)
    assert state["tier"] == "free"
    assert state["balance"] == 60.0
    assert state["reset_at"]


def test_record_ai_usage_debits_and_counts():
    user_db.get_credit_state(7002)
    user_db.record_ai_usage("app:7002", 7002, 1_000, 500, 2.5)
    state = user_db.get_credit_state(7002)
    assert abs(state["balance"] - 57.5) < 1e-6
    assert user_db.get_today_token_usage("app:7002") == 1_500
    assert user_db.get_daily_usage("app:7002") == 1  # counts one request


def test_debit_floors_at_zero():
    user_db.get_credit_state(7003)
    user_db.record_ai_usage("app:7003", 7003, 0, 0, 10_000.0)
    assert user_db.get_credit_state(7003)["balance"] == 0.0


def test_set_tier_opens_fresh_cycle():
    user_db.get_credit_state(7004)
    user_db.record_ai_usage("app:7004", 7004, 0, 0, 55.0)
    user_db.set_tier(7004, "pro", days=30)
    state = user_db.get_credit_state(7004)
    assert state["tier"] == "pro"
    assert state["balance"] == 700.0  # full allotment, not topped-up
    assert state["reset_at"]


def test_expired_paid_tier_downgrades_to_free():
    user_db.set_tier(7005, "pro", days=30)
    from app.db import engine as db_engine
    from app.db import models
    from sqlalchemy import update

    with db_engine.session_scope() as s:
        s.execute(
            update(models.User)
            .where(models.User.telegram_id == 7005)
            .values(tier_expires_at="2000-01-01T00:00:00+00:00")
        )
    state = user_db.get_credit_state(7005)
    assert state["tier"] == "free"
    assert state["balance"] == 60.0  # cycle reopened at the free allotment


# --- Chat enforcement / metering --------------------------------------------------

def test_chat_debits_credits_after_run():
    user_db.get_credit_state(7101)
    r = _post(7101)
    assert "fake reply" in r.json().get("reply", ""), r.json()
    state = user_db.get_credit_state(7101)
    # 22k in / 4.9k out on deepseek = 1.0675 credits
    assert abs(state["balance"] - (60 - 1.0675)) < 1e-4


def test_chat_rejects_when_balance_empty():
    _set_balance(7102, 0.0)
    r = _post(7102)
    assert CREDITS_MSG in r.json().get("error", ""), r.json()
    # A blocked request is not metered.
    assert user_db.get_credit_state(7102)["balance"] == 0.0


def test_credits_replace_daily_request_quota():
    # With credits active, the legacy 1-request/day quota must NOT apply.
    config.DAILY_FREE_QUOTA = 1
    user_db.get_credit_state(7103)
    for _ in range(3):
        r = _post(7103)
        assert "fake reply" in r.json().get("reply", ""), r.json()
    assert user_db.get_daily_usage("7103") == 3


def test_daily_quota_still_applies_when_credits_disabled():
    config.CREDITS_ENABLED = False
    config.DAILY_FREE_QUOTA = 1
    try:
        assert "fake reply" in _post(7104).json().get("reply", "")
        assert "limite de" in _post(7104).json().get("error", "")
    finally:
        config.DAILY_FREE_QUOTA = 30


def test_exempt_ids_bypass_credits():
    config.QUOTA_EXEMPT_IDS = {"7105"}
    _set_balance(7105, 0.0)
    assert "fake reply" in _post(7105).json().get("reply", "")


def test_thread_only_callers_stay_on_daily_quota():
    # No telegram_user_id: trusted API-key dev clients are unmetered by
    # credits and keep the legacy daily request quota even in credits mode.
    config.DAILY_FREE_QUOTA = 1
    r1 = client.post("/chat", json={"query": "hi", "thread_id": "t-credits"}, headers={"X-API-Key": "k"})
    assert "fake reply" in r1.json().get("reply", ""), r1.json()
    r2 = client.post("/chat", json={"query": "hi", "thread_id": "t-credits"}, headers={"X-API-Key": "k"})
    assert "limite de" in r2.json().get("error", ""), r2.json()


def test_failed_run_is_not_metered():
    def _boom(*a, **k):
        raise RuntimeError("LLM backend down")

    chat_mod.run_agent = _boom
    try:
        user_db.get_credit_state(7106)
        r = _post(7106)
        assert "error" in r.json(), r.json()
        assert user_db.get_credit_state(7106)["balance"] == 60.0
    finally:
        chat_mod.run_agent = _ok_agent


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
