"""Subscription tiers: entitlements (AI credits, budgets) + commercial plans.

Three tiers — free, standard, pro — differing only in their monthly AI-credit
allotment (1 credit = $0.01 of model list-price cost, see
app.services.pricing). Margin check at ~600 XOF/USD and ~3% aggregator fees:

- standard: 1 500 XOF ≈ $2.50 → net ≈ $2.43; 250 cr = $2.50 if every credit
  burns on the frontier-priced model (break-even worst case).
- pro:      4 000 XOF ≈ $6.65 → net ≈ $6.45; 700 cr = $7.00 same worst case.

The worst case never happens in practice: routing and tool workers run on
deepseek (~13x cheaper than the frontier model), only the deep-analysis
agents run on it, and most users burn a fraction of their allotment. If real
usage ever skews frontier-heavy, tune allotments down via TIER_CATALOG_JSON
(see AI_CREDITS.md §7 for the sizing formula).

The daily token budget is a shared anti-abuse backstop, not a commercial
limit — credits are the real cap and there is no daily request-count limit
when credits are enabled. TIER_CATALOG_JSON (env) overrides numeric fields,
e.g. {"free": {"monthly_credits": 30}, "pro": {"price_xof": 5000}}.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

import config

logger = logging.getLogger(__name__)

TIER_ORDER = ["free", "standard", "pro"]
DEFAULT_TIER = "free"

#: Billing period covered by one subscription purchase.
PERIOD_DAYS = 30

#: XOF price per period by tier.
PRICE_XOF: dict[str, int] = {"free": 0, "standard": 1500, "pro": 4000}

_TIER_BUDGETS: dict[str, dict[str, int]] = {
    "free": {"daily_token_budget": 5_000_000, "monthly_credits": 60},
    "standard": {"daily_token_budget": 5_000_000, "monthly_credits": 250},
    "pro": {"daily_token_budget": 5_000_000, "monthly_credits": 700},
}

_COMMERCIAL: dict[str, dict[str, Any]] = {
    "free": {
        "label": "Gratuit",
        "tagline": "Pour découvrir l'assistant BRVM.",
        "purchasable": False,
        "highlight": False,
        "perks": [
            "60 crédits IA par mois",
            "Cours, palmarès et actualités BRVM",
            "Suivi de portefeuille et alertes",
        ],
    },
    "standard": {
        "label": "Standard",
        "tagline": "Pour suivre vos investissements au quotidien.",
        "purchasable": True,
        "highlight": False,
        "perks": [
            "250 crédits IA par mois",
            "Analyses et conseils d'investissement",
            "Support prioritaire",
        ],
    },
    "pro": {
        "label": "Pro",
        "tagline": "La puissance maximale pour investir en confiance.",
        "purchasable": True,
        "highlight": True,
        "perks": [
            "700 crédits IA par mois",
            "Modèle d'analyse le plus puissant",
            "Analyses et conseils d'investissement",
            "Support prioritaire dédié",
        ],
    },
}


def normalize_tier(tier: Optional[str]) -> str:
    """Canonical tier id; unknown/empty values fall back to the free tier."""
    value = (tier or "").strip().lower()
    return value if value in TIER_ORDER else DEFAULT_TIER


def get_tier(tier: Optional[str]) -> dict[str, Any]:
    """One tier's entitlements: monthly AI credits + daily token backstop."""
    key = normalize_tier(tier)
    entitlements = dict(_TIER_BUDGETS[key])
    entitlements["price_xof"] = PRICE_XOF[key]

    raw = getattr(config, "TIER_CATALOG_JSON", "") or ""
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            logger.warning("invalid TIER_CATALOG_JSON; using built-in tier budgets")
        else:
            override = parsed.get(key, {})
            if isinstance(override, dict):
                for field in ("daily_token_budget", "monthly_credits", "price_xof"):
                    value = override.get(field)
                    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                        entitlements[field] = value
    return entitlements


def get_plan(tier: str) -> dict[str, Any]:
    """One plan = commercial copy + entitlements (served by the payments API)."""
    key = normalize_tier(tier)
    commercial = _COMMERCIAL[key]
    entitlements = get_tier(key)
    return {
        "tier": key,
        "label": commercial["label"],
        "tagline": commercial["tagline"],
        "price_xof": entitlements.get("price_xof", PRICE_XOF[key]),
        "currency": "XOF",
        "period_days": PERIOD_DAYS,
        "purchasable": commercial["purchasable"],
        "highlight": commercial["highlight"],
        "monthly_credits": entitlements.get("monthly_credits", 0),
        "perks": list(commercial["perks"]),
    }


def list_plans() -> list[dict[str, Any]]:
    """All plans in display order (free, standard, pro)."""
    return [get_plan(tier) for tier in TIER_ORDER]


def purchasable_plan(tier: str) -> Optional[dict[str, Any]]:
    """The plan for one checkout, or None when the tier is not sellable."""
    plan = get_plan(tier)
    if not plan["purchasable"] or plan["price_xof"] <= 0:
        return None
    return plan
