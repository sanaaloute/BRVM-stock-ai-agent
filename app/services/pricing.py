"""AI-credit pricing: model token prices and credit math.

1 crédit IA = ``CREDIT_VALUE_USD`` of model list-price cost. The prices below
are OpenRouter list prices per 1M tokens plus the ~5% credit top-up fee, so a
burned credit always covers real provider spend. Monthly allotments per
subscription tier live in ``app.services.tiers`` (``monthly_credits``); they
are sized so a full burn keeps the margin ≥30% after ~3% mobile-money
aggregator fees (see AI_CREDITS.md).

Enforcement is automatic on OpenRouter (per-token billing) and off elsewhere
(Afrikia dev runs on flat own-infra costs); ``CREDITS_ENABLED`` in config
forces either behaviour.
"""
from __future__ import annotations

from typing import Any

import config

#: Dollar value of one AI credit.
CREDIT_VALUE_USD = 0.01

#: USD per 1M tokens (input, output) by bare model id (no routing prefix).
#: Prices are the OpenRouter list prices + ~5% credit top-up fee. Only the
#: models this account can actually run need entries (DeepSeek v4 for now;
#: claude-sonnet-4.5 stays for when the Anthropic restriction lifts).
MODEL_PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "deepseek/deepseek-v4-flash": (0.0945, 0.189),
    "deepseek/deepseek-v4-pro": (0.9345, 1.5822),
    "anthropic/claude-sonnet-4.5": (3.15, 15.75),
}

#: Unknown models are billed at frontier prices: never under-charge when a new
#: model id lands before this table is updated.
DEFAULT_PRICE_PER_MTOK: tuple[float, float] = (3.15, 15.75)

#: Routing prefixes that may wrap the bare model id in metered buckets.
_ROUTE_PREFIXES = ("openrouter/", "openai/")


def credits_enabled() -> bool:
    """True when credit enforcement applies (auto-on for OpenRouter)."""
    if config.CREDITS_ENABLED is not None:
        return config.CREDITS_ENABLED
    return (config.LLM_PROVIDER or "").strip().lower() == "openrouter"


def bare_model(model: str) -> str:
    """Strip the routing prefix (``openrouter/``, ``openai/``)."""
    for prefix in _ROUTE_PREFIXES:
        if model.startswith(prefix):
            return model[len(prefix):]
    return model


def credits_for_usage(model: str, tokens_in: int, tokens_out: int) -> float:
    """AI credits for one model's token usage."""
    price_in, price_out = MODEL_PRICES_PER_MTOK.get(bare_model(model), DEFAULT_PRICE_PER_MTOK)
    cost_usd = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
    return cost_usd / CREDIT_VALUE_USD


def credits_from_usage_by_model(by_model: dict[str, dict[str, int]]) -> float:
    """Credits for one run's per-model usage buckets (rounded, never negative)."""
    total = 0.0
    for model, bucket in (by_model or {}).items():
        tokens_in = max(0, int(bucket.get("tokens_in", 0) or 0))
        tokens_out = max(0, int(bucket.get("tokens_out", 0) or 0))
        if tokens_in or tokens_out:
            total += credits_for_usage(model, tokens_in, tokens_out)
    return max(0.0, round(total, 4))


def estimate_tokens(text: str) -> int:
    """Offline heuristic (~4 chars/token) when the provider returns no usage."""
    return max(1, len(text) // 4) if text else 0


def meter_run(usage: dict[str, Any] | None, query: str = "", answer: str = "") -> dict[str, Any]:
    """Turn a run's ``_usage`` snapshot into metered tokens + credits.

    Fallback: runs whose provider returned no usage (mock/offline) are
    estimated from the query and answer text so dev metering stays realistic.
    """
    usage = usage or {}
    totals = usage.get("totals") or {}
    tokens_in = max(0, int(totals.get("tokens_in", 0) or 0))
    tokens_out = max(0, int(totals.get("tokens_out", 0) or 0))
    by_model = usage.get("by_model") or {}
    if tokens_in <= 0 and tokens_out <= 0:
        tokens_in = estimate_tokens(query)
        tokens_out = estimate_tokens(answer)
        by_model = {}
    if by_model:
        credits = credits_from_usage_by_model(by_model)
    elif tokens_in or tokens_out:
        # No per-model split (estimation): price the whole run at the default
        # (frontier) rate — we never under-charge for lack of attribution.
        credits = round(credits_for_usage("", tokens_in, tokens_out), 4)
    else:
        credits = 0.0
    return {"tokens_in": tokens_in, "tokens_out": tokens_out, "credits": max(0.0, credits)}


def meter_import(usage: dict[str, Any] | None, text_chars: int) -> dict[str, Any]:
    """Meter one SGI-import extraction run (several LLM calls per document).

    Same rules as meter_run: provider usage wins; when the provider returned
    nothing, the input is estimated from the extracted-text length (~4
    chars/token) and priced at the default (frontier) rate. The extraction
    output (a small JSON array) is negligible next to the document input.
    """
    usage = usage or {}
    totals = usage.get("totals") or {}
    tokens_in = max(0, int(totals.get("tokens_in", 0) or 0))
    tokens_out = max(0, int(totals.get("tokens_out", 0) or 0))
    by_model = usage.get("by_model") or {}
    if tokens_in <= 0 and tokens_out <= 0:
        tokens_in = max(1, text_chars // 4) if text_chars else 0
        tokens_out = 0
    if by_model:
        credits = credits_from_usage_by_model(by_model)
    elif tokens_in or tokens_out:
        credits = round(credits_for_usage("", tokens_in, tokens_out), 4)
    else:
        credits = 0.0
    return {"tokens_in": tokens_in, "tokens_out": tokens_out, "credits": max(0.0, credits)}
