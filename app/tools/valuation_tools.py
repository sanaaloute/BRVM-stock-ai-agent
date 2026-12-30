"""Investor valuation, financial statements and technical indicator tools.

All tools are deterministic wrappers over local caches / pure engines
(app.services.valuation, app.services.technicals). No LLM calls inside tools,
compact JSON outputs sized to fit under the graph's 4000-char tool cap so the
model sees complete, untruncated figures with explicit units.
"""
from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import StructuredTool

from app.scrapers.sikafinance_financials import load_financials
from app.services import valuation as valuation_svc
from app.services.technicals import technical_indicators
from app.utils.brvm_companies import get_valid_symbols

from .schemas import (
    GetFinancialStatementsInput,
    GetGuruScorecardInput,
    GetStockValuationInput,
    GetTechnicalIndicatorsInput,
    GetValuationScreenInput,
)

_UNITS_NOTE = (
    "Montants du bilan et du compte de résultat en MFCFA (millions de FCFA) ; "
    "les cours, BPA et dividendes par action sont en FCFA (ajustés des fractionnements) ; "
    "les ratios en % sauf mention 'x' (PER, PBR)."
)


def _valid_symbol_or_error(symbol: str) -> str | None:
    sym = (symbol or "").strip().upper()
    if sym not in get_valid_symbols():
        return json.dumps({"error": f"Symbole inconnu ou non action : {symbol}. Utilisez un symbole BRVM coté."}, ensure_ascii=False)
    return None


def _get_stock_valuation(symbol: str, **kwargs: Any) -> str:
    err = _valid_symbol_or_error(symbol)
    if err:
        return err
    sym = symbol.strip().upper()
    pack = valuation_svc.valuation_for_symbol(sym)
    if pack.get("error"):
        return json.dumps({"error": pack["error"], "symbol": sym}, ensure_ascii=False)
    mult = pack.get("multiples") or {}
    dd = pack.get("dividend_detail") or {}
    payload = {
        "symbol": sym,
        "company_name": pack.get("company_name"),
        "sector": pack.get("sector"),
        "price": pack.get("price"),
        "price_date": pack.get("price_date"),
        "market_note": pack.get("market_note"),
        "fair_value": pack.get("fair_value"),
        "fair_value_range": [pack.get("fair_value_low"), pack.get("fair_value_high")],
        "upside_pct": pack.get("upside_pct"),
        "valuation_label": pack.get("label"),
        "margin_of_safety_pct": pack.get("margin_of_safety_pct"),
        "confidence": pack.get("confidence"),
        "cost_of_equity_pct": pack.get("cost_of_equity_pct"),
        "methods": [
            {"method": m.get("label"), "value": m.get("value"), "weight": m.get("weight"), "assumptions": m.get("detail")}
            for m in (pack.get("methods") or [])
        ],
        "key_multiples": {
            "per": mult.get("per"), "per_sector_median": mult.get("per_sector_median"), "per_market_median": mult.get("per_market_median"),
            "pbr": mult.get("pbr"), "pbr_sector_median": mult.get("pbr_sector_median"), "peg": mult.get("peg"),
            "ev_ebitda": mult.get("ev_ebitda"), "dividend_yield_pct": mult.get("dividend_yield_pct"),
            "payout_ratio_pct": mult.get("payout_ratio_pct"), "roe_pct": mult.get("roe_pct"), "roa_pct": mult.get("roa_pct"),
            "net_margin_pct": mult.get("net_margin_pct"), "operating_margin_pct": mult.get("operating_margin_pct"),
            "net_debt_to_equity_pct": mult.get("net_debt_to_equity_pct"),
        },
        "dividend": {
            "fiscal_year": dd.get("fiscal_year"), "amount": dd.get("last_amount"),
            "ex_date": dd.get("ex_date"), "payment_date": dd.get("payment_date"),
            "cagr_3y_pct": dd.get("cagr_3y_pct"), "never_cut": dd.get("never_cut"),
            "projected_next_amount_est": (dd.get("projected_next") or {}).get("amount"),
        },
        "fundamental_health": pack.get("health_summary"),
        "green_flags": (pack.get("green_flags") or [])[:3],
        "red_flags": (pack.get("red_flags") or [])[:3],
        "data_warnings": (pack.get("data_warnings") or [])[:4],
        "units": "fair_value, price, ranges en FCFA/action ; upside_pct en % ; ratios en % (sauf x).",
        "disclaimer_method": "Juste valeur estimée par modèle (moyenne pondérée DDM/rendement, PER justifié, PBR justifié) : ordre de grandeur indicatif, jamais un prix garanti. Précise toujours le niveau de confiance.",
    }
    return json.dumps(payload, ensure_ascii=False, default=str)


def _get_valuation_screen(sort: str = "upside", filter: str = "all", limit: int = 8, **kwargs: Any) -> str:
    allowed_sorts = {"upside", "per", "pbr", "yield", "roe", "health"}
    sort_key = sort if sort in allowed_sorts else "upside"
    flt = filter if filter in ("all", "undervalued", "overvalued", "high_yield") else "all"
    n = max(1, min(int(limit or 8), 15))
    data = valuation_svc.valuation_screen(sort=sort_key, filter_=flt, limit=n)
    items = [
        {
            "symbol": r.get("symbol"), "name": r.get("name"), "price": r.get("price"),
            "fair_value": r.get("fair_value"), "upside_pct": r.get("upside_pct"),
            "valuation_label": r.get("label"), "per": r.get("per"), "pbr": r.get("pbr"),
            "dividend_yield_pct": r.get("dividend_yield_pct"), "roe_pct": r.get("roe_pct"),
            "confidence": r.get("confidence"),
        }
        for r in (data.get("items") or [])
    ]
    return json.dumps({
        "as_of": data.get("as_of"), "price_date": data.get("price_date"),
        "sort": sort_key, "filter": flt, "count": len(items), "items": items,
        "note": "Classement calculé par le moteur déterministe de valorisation sur le dernier cours connu. " + _UNITS_NOTE,
    }, ensure_ascii=False, default=str)


def _series_values(block: dict, key: str, years: list[str]) -> dict[str, float | None]:
    m = ((block.get("metrics") or {}).get(key) or {}).get("values") or {}
    return {y: m.get(y) for y in years}


def _get_financial_statements(symbol: str, **kwargs: Any) -> str:
    err = _valid_symbol_or_error(symbol)
    if err:
        return err
    sym = symbol.strip().upper()
    fin = load_financials(sym) or {}
    fiche = valuation_svc.load_company_details(sym) or {}
    fs = valuation_svc.financial_statements_payload(sym, fin=fin or None, fiche=fiche)
    inc_rows = (fs.get("income_statement") or {}).get("rows") or []
    inc_years = (fs.get("income_statement") or {}).get("years") or []
    last_two = inc_years[-2:] if inc_years else []

    inc_compact: dict[str, Any] = {}
    for r in inc_rows:
        vals = r.get("values") or {}
        entry: dict[str, Any] = {y: vals.get(y) for y in last_two}
        # Include 3-year series for growth context (compact)
        if len(inc_years) >= 4:
            entry["series"] = {y: vals.get(y) for y in inc_years[-4:]}
        inc_compact[r["label"]] = entry

    bs_block = fs.get("balance_sheet") or {}
    bs_years = bs_block.get("years") or []
    bs_last = bs_years[-2:] if bs_years else []
    bal_compact: dict[str, Any] = {}
    for r in (bs_block.get("rows") or []):
        vals = r.get("values") or {}
        bal_compact[r["label"]] = {y: vals.get(y) for y in bs_last}

    pack = valuation_svc.valuation_for_symbol(sym)
    ratios = pack.get("multiples") or {}
    name = pack.get("company_name") or sym
    payload = {
        "symbol": sym,
        "company_name": name,
        "sector": pack.get("sector"),
        "is_bank": pack.get("is_bank"),
        "years_income_statement": last_two,
        "unit": _UNITS_NOTE,
        "income_statement_key_lines": inc_compact,
        "balance_sheet_and_ratios_last_years": bal_compact if bal_compact else "Indisponible (données de bilan non chargées)",
        "latest_key_ratios": {k: v for k, v in ratios.items() if v is not None},
        "valuation_label": pack.get("label"),
        "fair_value": pack.get("fair_value"),
        "upside_pct": pack.get("upside_pct"),
        "has_full_balance_sheet": fs.get("has_balance_sheet"),
        "source_freshness": fs.get("fetched_at"),
    }
    # Guard against oversized payloads
    raw = json.dumps(payload, ensure_ascii=False, default=str)
    if len(raw) > 3900:
        for d in inc_compact.values():
            if isinstance(d, dict):
                d.pop("series", None)
        raw = json.dumps(payload, ensure_ascii=False, default=str)
    return raw


def _get_technical_indicators(symbol: str, **kwargs: Any) -> str:
    sym = (symbol or "").strip().upper()
    valid = get_valid_symbols()
    if sym not in valid:
        return json.dumps({"error": f"Symbole inconnu ou non action : {symbol}."}, ensure_ascii=False)
    t = technical_indicators(sym)
    if t.get("error"):
        return json.dumps({"symbol": sym, "error": t["error"]}, ensure_ascii=False)
    osc_compact = [
        {
            "name": o.get("label"),
            "value": o.get("display") if o.get("display") else o.get("value"),
            "signal": o.get("action"),
        }
        for o in (t.get("oscillators") or [])
        if o.get("key") != "atr_14"
    ]
    ma_compact = [
        {"name": m.get("label"), "value": m.get("value"), "signal": m.get("action")}
        for m in (t.get("moving_averages") or [])
        if m.get("value") is not None
    ]
    # Compact MA list: keep values + signals (15 rows of short strings)
    payload = {
        "symbol": sym,
        "company_name": valuation_svc.get_symbol_to_name().get(sym) or sym,
        "as_of": t.get("as_of"),
        "price": t.get("price"),
        "gauges": t.get("gauges"),
        "moving_averages": ma_compact,
        "oscillators": osc_compact,
        "key_stats": t.get("stats"),
        "note": "Signal Haussier/Baissier/Neutre par indicateur calculé localement sur les clôtures quotidiennes jusqu'à as_of. ATR (dans key_stats) mesure la volatilité (utile pour les stop-loss).",
    }
    return json.dumps(payload, ensure_ascii=False, default=str)


get_stock_valuation_tool = StructuredTool.from_function(
    func=_get_stock_valuation,
    name="get_stock_valuation",
    description=(
        "Evaluate whether one BRVM stock is undervalued or overvalued: model fair value vs current price, "
        "upside %, confidence, 3 valuation method estimates, multiples vs sector medians (PER, PBR, PEG, EV/EBITDA), "
        "dividend yield/payout, fundamental health flags. Use for 'SNTS est-elle sous-évaluée ?', 'juste valeur de X', "
        "'PER/PBR de X', 'combien vaut X', 'potentiel de hausse fondamental de X'."
    ),
    args_schema=GetStockValuationInput,
)

get_valuation_screen_tool = StructuredTool.from_function(
    func=_get_valuation_screen,
    name="get_valuation_screen",
    description=(
        "Screen all BRVM stocks by valuation or dividend criteria: most undervalued vs fair value (sort=upside), "
        "cheapest on PER (sort=per), highest dividend yield (sort=yield), lowest PBR (sort=pbr), highest ROE, or filter "
        "undervalued/overvalued/high_yield. Use for 'quelles actions sont sous-évaluées ?', 'actions décotées BRVM', "
        "'meilleurs dividendes', 'actions les moins chères en PER'."
    ),
    args_schema=GetValuationScreenInput,
)

get_financial_statements_tool = StructuredTool.from_function(
    func=_get_financial_statements,
    name="get_financial_statements",
    description=(
        "Get 4-5 years of financial statements and ratios for one BRVM company: revenue, EBITDA, EBIT, net income, "
        "EPS, dividend, margins (net and operating), ROE, ROA, equity, net debt, gearing, and bank-specific ratios "
        "(cost-to-income, solvability, loan/deposit). Use for 'bilan', 'endettement', 'EBITDA', 'marges', 'ROE', "
        "'états financiers', 'compte de résultat', 'capitaux propres' questions."
    ),
    args_schema=GetFinancialStatementsInput,
)

get_technical_indicators_tool = StructuredTool.from_function(
    func=_get_technical_indicators,
    name="get_technical_indicators",
    description=(
        "Get complete technical analysis computed locally on daily OHLCV: 15 moving averages (SMA/EMA 10-200, VWMA, "
        "Hull, Ichimoku), 12 oscillators (RSI, Stoch, CCI, ADX, MACD, StochRSI, Williams %R, etc.), ATR volatility, "
        "and 3 gauges (Résumé, Moyennes mobiles, Oscillateurs). Use for 'analyse technique de X', 'MM50/MM200', "
        "'support/résistance/momentum', 'RSI et MACD'."
    ),
    args_schema=GetTechnicalIndicatorsInput,
)

VALUATION_TOOLS = [
    get_stock_valuation_tool,
    get_valuation_screen_tool,
    get_financial_statements_tool,
    get_technical_indicators_tool,
]


def _get_guru_scorecard(symbol: str, **kwargs: Any) -> str:
    err = _valid_symbol_or_error(symbol)
    if err:
        return err
    sym = symbol.strip().upper()
    pack = valuation_svc.valuation_for_symbol(sym)
    if pack.get("error"):
        return json.dumps({"error": pack["error"], "symbol": sym}, ensure_ascii=False)
    guru = pack.get("guru") or {}
    strategies_out = []
    for st in (guru.get("strategies") or []):
        fails = [
            {"label": c["label"], "status": c["status"], "value": c["value"], "rule": c["rule"]}
            for c in (st.get("criteria") or []) if c.get("status") in ("fail", "neutral")
        ][:8]
        strengths = [c["label"] for c in (st.get("criteria") or []) if c.get("status") == "pass"][:4]
        strategies_out.append({
            "key": st["key"],
            "name": st["name"],
            "score_pct": st.get("score_pct"),
            "verdict": st.get("label"),
            "passed": st.get("passed"), "neutral": st.get("neutral"), "failed": st.get("failed"), "na": st.get("na"),
            "strengths": strengths,
            "weak_or_neutral_points": fails,
        })
    payload = {
        "symbol": sym,
        "company_name": pack.get("company_name"),
        "price": pack.get("price"),
        "fair_value": pack.get("fair_value"),
        "upside_pct": pack.get("upside_pct"),
        "best_fit": guru.get("best_fit"),
        "strategies": strategies_out,
        "note": guru.get("disclaimer") or "Grilles éducatives mécaniques, pas l'opinion réelle de ces investisseurs.",
    }
    out = json.dumps(payload, ensure_ascii=False, default=str)
    if len(out) > 3900:
        # Trim neutral details first to stay under the graph's 4000-char cap.
        for st in strategies_out:
            st["weak_or_neutral_points"] = [p for p in st["weak_or_neutral_points"] if p["status"] == "fail"]
        out = json.dumps(payload, ensure_ascii=False, default=str)
    return out


get_guru_scorecard_tool = StructuredTool.from_function(
    func=_get_guru_scorecard,
    name="get_guru_scorecard",
    description=(
        "Evaluate one BRVM stock on four educational investor-style checklists (Value style Graham, GARP style Lynch, "
        "Quality style Buffett, Dividend yield style Higgins): scores, verdicts, strengths and failed criteria. Use for "
        "'Buffett/Graham/Lynch achèterait-il X ?', 'X passe-t-elle les critères value ?', 'dividende durable de X ?'."
    ),
    args_schema=GetGuruScorecardInput,
)

VALUATION_TOOLS.append(get_guru_scorecard_tool)
