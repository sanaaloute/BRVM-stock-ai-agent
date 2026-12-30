"""Investment-advice tools backed by the deterministic scoring engine.

app.services.scoring is imported lazily inside each function: the engine is
built in parallel and this module must import cleanly even when the service
module is not present yet. No URL fetching here — the engine reads local data.

Security: like portfolio_tools, the user identity is NEVER taken from the
model's tool arguments. It is injected server-side from the verified chat
context via RunnableConfig. The pydantic schemas expose no telegram_id field.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from app.utils import user_db
from app.utils.brvm_companies import get_valid_symbols
from .portfolio_tools import _current_telegram_id
from .schemas import (
    GetMarketRecommendationsInput,
    GetPortfolioAdviceInput,
    GetPortfolioHealthInput,
    GetStockAdviceInput,
)

logger = logging.getLogger(__name__)

_NO_USER_CONTEXT = {
    "ok": False,
    "error": "Portfolio advice is only available from a registered chat account (not available in this context).",
}

# Raw metrics surfaced to the advisor agent when the engine exposes them
# (first match wins; technicals are checked before fundamentals).
_METRIC_KEYS = ("close", "rsi", "rsi14", "momentum", "momentum_3m", "per", "pe", "dividend_yield", "yield")


def _key_metrics(*dicts: Any) -> dict[str, Any]:
    """Pick the well-known raw metrics out of the engine's technicals/fundamentals."""
    out: dict[str, Any] = {}
    for d in dicts:
        if not isinstance(d, dict):
            continue
        lower = {str(k).lower(): v for k, v in d.items()}
        for key in _METRIC_KEYS:
            if key in lower and key not in out:
                out[key] = lower[key]
    return out


def _safe_valuation_brief(symbol: str) -> dict[str, Any] | None:
    """Compact fair-value block for advice tools (None on unavailable data)."""
    try:
        from app.services import valuation

        pack = valuation.valuation_for_symbol(symbol) or {}
        if pack.get("error") or pack.get("fair_value") is None:
            return None
        mult = pack.get("multiples") or {}
        return {
            "fair_value": pack.get("fair_value"),
            "price": pack.get("price"),
            "upside_pct": pack.get("upside_pct"),
            "valuation_label": pack.get("label"),
            "confidence": pack.get("confidence"),
            "per": mult.get("per"), "per_sector_median": mult.get("per_sector_median"),
            "pbr": mult.get("pbr"), "roe_pct": mult.get("roe_pct"),
            "dividend_yield_pct": mult.get("dividend_yield_pct"),
            "payout_ratio_pct": mult.get("payout_ratio_pct"),
            "net_debt_to_equity_pct": mult.get("net_debt_to_equity_pct"),
        }
    except Exception:
        return None


def _get_stock_advice(symbol: str, **kwargs: Any) -> str:
    """Score one BRVM symbol and return a compact advice payload."""
    sym = (symbol or "").strip().upper()
    if sym not in get_valid_symbols():
        return json.dumps({"error": f"Symbole inconnu : {symbol}. Utilisez un symbole BRVM valide."}, ensure_ascii=False)
    from app.services.scoring import score_symbol
    result = score_symbol(sym) or {}
    return json.dumps(
        {
            "symbol": sym,
            "company_name": result.get("company_name"),
            "score": result.get("score"),
            "signal": result.get("signal"),
            "reasons": (result.get("reasons") or [])[:5],
            "metrics": _key_metrics(result.get("technicals"), result.get("fundamentals")),
            "data_warnings": result.get("data_warnings") or [],
            "error": result.get("error"),
            "valuation": _safe_valuation_brief(sym),
        },
        ensure_ascii=False,
        default=str,
    )


def _get_market_recommendations(top_n: int = 5, **kwargs: Any) -> str:
    """Rank all BRVM symbols and return the top buy / top sell candidates."""
    from app.services.scoring import score_all
    n = max(1, min(int(top_n or 5), 10))
    data = score_all() or {}
    ranked = [r for r in (data.get("ranked") or []) if r.get("score") is not None]

    def _brief(entry: dict) -> dict:
        return {
            "symbol": entry.get("symbol"),
            "company_name": entry.get("company_name"),
            "score": entry.get("score"),
            "signal": entry.get("signal"),
            "reasons": (entry.get("reasons") or [])[:2],
        }

    top_buys = [_brief(r) for r in ranked[:n]]
    buy_symbols = {b["symbol"] for b in top_buys}
    top_sells = [_brief(r) for r in reversed(ranked[-n:]) if r.get("symbol") not in buy_symbols]
    return json.dumps(
        {
            "as_of": data.get("as_of"),
            "top_buys": top_buys,
            "top_sells": top_sells,
            "insufficient_count": len(data.get("insufficient") or []),
        },
        ensure_ascii=False,
        default=str,
    )


def _get_portfolio_advice(*, config: RunnableConfig, **kwargs: Any) -> str:
    """Score each position of the verified user's portfolio."""
    tid = _current_telegram_id(config)
    if tid is None:
        return json.dumps(_NO_USER_CONTEXT)
    positions = user_db.portfolio_with_prices(tid)
    if not positions:
        return json.dumps(
            {"ok": True, "positions": [], "summary_hint": "Portefeuille vide : aucune position à analyser."},
            ensure_ascii=False,
        )
    from app.services.scoring import score_symbol
    advice = []
    for pos in positions:
        sym = (pos.get("symbol") or "").strip().upper()
        scored = score_symbol(sym) or {}
        reasons = scored.get("reasons") or []
        advice.append(
            {
                "symbol": sym,
                "company_name": scored.get("company_name"),
                "gain_loss_pct": pos.get("gain_loss_pct"),
                "score": scored.get("score"),
                "signal": scored.get("signal"),
                "top_reason": reasons[0] if reasons else None,
                "error": scored.get("error"),
                "valuation_label": (vb or {}).get("valuation_label") if (vb := _safe_valuation_brief(sym)) else None,
                "upside_pct": (vb or {}).get("upside_pct") if vb else None,
            }
        )
    n_buy = sum(1 for a in advice if a.get("signal") in ("Achat", "Accumuler"))
    n_sell = sum(1 for a in advice if a.get("signal") == "Alléger")
    summary_hint = (
        f"{len(advice)} position(s) analysée(s) : {n_buy} en signal achat/accumulation, "
        f"{n_sell} en signal allègement."
    )
    extra = ""
    try:
        an = user_db.portfolio_analytics(tid) or {}
        if an.get("concentration_label") and an.get("positions_count") != 0:
            extra = (
                f" Concentration : {an.get('concentration_label')} (1re position {an.get('top1_weight_pct')} %"
                f"{', top 3 à ' + str(an.get('top3_weight_pct')) + ' %' if an.get('top3_weight_pct') is not None else ''})."
                if an.get("top1_weight_pct") is not None else ""
            )
        if an.get("est_dividend_yield_pct") is not None:
            extra += f" Rendement dividende annualisé estimé du portefeuille : {an['est_dividend_yield_pct']} %."
    except Exception:
        extra = ""
    return json.dumps(
        {"ok": True, "positions": advice, "summary_hint": summary_hint + extra},
        ensure_ascii=False,
        default=str,
    )


get_stock_advice_tool = StructuredTool.from_function(
    func=_get_stock_advice,
    name="get_stock_advice",
    description="Get deterministic investment advice for one BRVM symbol: score (0-100), signal (Achat/Accumuler/Neutre/Alléger), main reasons and key metrics. Use for 'faut-il acheter/vendre X ?', 'avis sur X', 'garder ou vendre X ?'.",
    args_schema=GetStockAdviceInput,
)

get_market_recommendations_tool = StructuredTool.from_function(
    func=_get_market_recommendations,
    name="get_market_recommendations",
    description="Get market-wide BRVM recommendations: top buy candidates and top sell/reduce candidates with scores, signals and reasons. No symbol needed. Use for 'quelles actions acheter ?', 'top actions BRVM', 'quelles actions vendre/alléger ?'.",
    args_schema=GetMarketRecommendationsInput,
)

get_portfolio_advice_tool = StructuredTool.from_function(
    func=_get_portfolio_advice,
    name="get_portfolio_advice",
    description="Analyze the user's portfolio positions with the scoring engine: gain/loss %, score, signal and main reason per position. Use for 'conseil sur mon portefeuille', 'que penses-tu de mon portefeuille ?'.",
    args_schema=GetPortfolioAdviceInput,
)

ADVISOR_TOOLS = [
    get_stock_advice_tool,
    get_market_recommendations_tool,
    get_portfolio_advice_tool,
]


def _get_portfolio_health(*, config: RunnableConfig, **kwargs: Any) -> str:
    tid = _current_telegram_id(config)
    if tid is None:
        return json.dumps(_NO_USER_CONTEXT, ensure_ascii=False)
    try:
        from app.services.portfolio_pro import build_portfolio_overview

        ov = build_portfolio_overview(int(tid))
        perf = (ov.get("performance") or {}).get("gross") or {}
        ai = ov.get("ai_score") or {}
        an = ov.get("analytics") or {}
        goal = ov.get("goal") or {}
        cats = [
            {"label": c["label"], "score": c["score"], "max": c["max"]}
            for c in (ai.get("categories") or [])
        ]
        payload = {
            "ok": True,
            "ai_score": {
                "score": ai.get("score"), "label": ai.get("label"),
                "categories": cats,
                "strengths": ai.get("strengths"),
                "improvements": ai.get("improvements"),
                "methodology_note": ai.get("methodology_note"),
            },
            "performance_gross": {
                "unrealized_pl_fcfa": perf.get("unrealized_pl_fcfa"),
                "realized_pl_fcfa": perf.get("realized_pl_fcfa"),
                "dividends_received_fcfa": perf.get("dividends_received_fcfa"),
                "total_gain_fcfa": perf.get("total_gain_fcfa"),
                "total_gain_pct": perf.get("total_gain_pct"),
                "annualized_return_pct": perf.get("annualized_return_pct"),
                "realized_estimated": (ov.get("performance") or {}).get("realized_estimated"),
            },
            "total_value_fcfa": (ov.get("summary") or {}).get("total_value_fcfa"),
            "sector_weights": (an.get("sector_breakdown") or [])[:6],
            "top1_weight_pct": an.get("top1_weight_pct"),
            "est_dividend_yield_pct": an.get("est_dividend_yield_pct"),
            "goal": ({
                "goal_type": goal.get("goal_type"), "progress_pct": goal.get("progress_pct"),
                "remaining_fcfa": goal.get("remaining_fcfa"),
                "required_monthly_contribution_fcfa": goal.get("required_monthly_contribution_fcfa"),
                "additional_capital_needed_fcfa": goal.get("additional_capital_needed_fcfa"),
            } if goal.get("has_goal") else None),
            "note": "Plus-value réalisée issue des ventes enregistrées (FIFO) ; rendement annualisé = XIRR des flux enregistrés. Montants en F CFA.",
        }
        return json.dumps(payload, ensure_ascii=False, default=str)
    except Exception:
        logger.warning("get_portfolio_health failed", exc_info=True)
        return json.dumps({"ok": False, "error": "Analyse de portefeuille temporairement indisponible."}, ensure_ascii=False)


get_portfolio_health_tool = StructuredTool.from_function(
    func=_get_portfolio_health,
    name="get_portfolio_health",
    description=(
        "Deterministic health & performance overview of the authenticated user's portfolio: 0-100 portfolio score with "
        "4 categories (diversification, financial strength, dividends, risk), unrealized vs realized capital gains, "
        "dividends received, XIRR annualized return, sector weights, concentration and investment goal progress. "
        "Use for 'score de mon portefeuille', 'mon portefeuille est-il diversifié / sain', 'plus-value réalisée', "
        "'où en est mon objectif'. User identity is verified server-side."
    ),
    args_schema=GetPortfolioHealthInput,
)
