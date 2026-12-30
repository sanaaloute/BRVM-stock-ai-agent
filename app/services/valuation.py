"""Deterministic BRVM fair-value & fundamental analytics engine.

No LLM calls. Reads local caches only (financial statements JSON cache from
app.scrapers.sikafinance_financials, company fiches, price-series CSVs and the
TTL-cached palmarès). Never raises: missing data yields ``None`` fields and
explicit French ``data_warnings``.

Fair value combines up to three standard valuation anchors, weighted over the
methods whose inputs are available:
  1. Dividend anchor: 50% Gordon DDM  D1/(ke-g)  + 50% dividend yield
     capitalisation D0 / sector target yield.  (BRVM is a yield-driven market.)
  2. Earnings multiple: EPS (split-adjusted) × justified PER anchored on
     sector median, own historical PER median and market median, capped by
     earnings growth realism (never pays sector multiple blindly on shrinking
     profits).
  3. Justified PBR: Gordon P/B = (ROE - g) / (ke - g) with sustainable book
     growth g = ROE × retention, blended with sector median PBR.

Every method's individual estimate, weight, cost of equity and assumptions are
returned so investors can audit how the fair value was obtained.
"""
from __future__ import annotations

import logging
import math
import statistics
import threading
import time
from datetime import date, datetime
from typing import Any

import config
# Imported into module namespace so tests can monkeypatch them cleanly.
from app.scrapers.sikafinance_financials import load_financials
from app.scrapers.sikafinance_company import load_company_details
from app.utils._data import fetch_palmares, load_series
from app.utils.brvm_companies import get_symbol_to_name, get_symbol_to_sector, get_valid_symbols
from app.utils.market_hours import expected_data_date, market_note
from app.services.technicals import technical_indicators

logger = logging.getLogger(__name__)

CACHE_TTL_SEC = float(getattr(config, "VALUATION_CACHE_TTL_SECONDS", 300.0) or 300.0)

_lock = threading.RLock()
_context_cache: dict[str, Any] = {"at": 0.0, "data": None}
_symbol_cache: dict[str, tuple[float, dict[str, Any]]] = {}

SECTOR_COMPARISON_SPEC = [
    # (key, label, higher_is_better, unit, tooltip)
    ("per", "PER", False, "x",
     "Cours / bénéfice par action (PER). Plus le PER est bas à qualité comparable, moins cher le titre. "
     "Rang 1 = PER le plus faible du secteur."),
    ("pbr", "PBR", False, "x",
     "Price-to-Book : capitalisation divisée par les capitaux propres. Un PBR inférieur à la médiane du "
     "secteur indique une décote patrimoniale (à rapprocher du ROE)."),
    ("dividend_yield_pct", "Rendement", True, "%",
     "Dividende net par action rapporté au cours actuel. Un rendement supérieur à la médiane du secteur "
     "valorise le revenu courant (vérifiez la soutenabilité du payout)."),
    ("roe_pct", "ROE", True, "%",
     "Return on Equity : résultat net / capitaux propres. Mesure la rentabilité des fonds propres ; "
     "au-dessus de 15 % est généralement bon en zone UEMOA."),
    ("net_margin_pct", "Marge nette", True, "%",
     "Part du chiffre d'affaires qui reste en résultat net. Comparer uniquement à activité comparable."),
    ("net_income_growth_pct", "Croiss. du bénéfice", True, "%",
     "Croissance du résultat net sur le dernier exercice (variation annuelle en %)."),
    ("operating_margin_pct", "Marge opérationnelle", True, "%",
     "Résultat d'exploitation (EBIT) rapporté au chiffre d'affaires : rentabilité du cœur de métier."),
    ("revenue_growth_pct", "Croiss. du CA", True, "%",
     "Croissance du chiffre d'affaires sur le dernier exercice (en %)."),
    ("net_debt_to_equity_pct", "Endettement", False, "%",
     "Dette nette / capitaux propres (gearing). Une valeur négative signifie une trésorerie nette "
     "supérieure aux dettes financières (avantage financier)."),
]

BANK_SECTOR_COMPARISON_EXTRA = (
    ("cost_to_income_pct", "Coef. d'exploitation", False, "%",
     "Coefficient d'exploitation bancaire (charges / produit net bancaire) : plus il est faible, plus "
     "l'efficacité opérationnelle est bonne."),
)


# ---------------------------------------------------------------------------
# Number / series helpers
# ---------------------------------------------------------------------------
def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    s = str(value).strip().replace("\xa0", " ").replace("\u202f", " ").replace("**", "")
    if not s or s in ("-", "—", "-%", "–"):
        return None
    s = s.replace(" ", "").replace(",", ".").strip()
    s = s.rstrip("%").strip()
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _median(vals: list[float | None], lo: float | None = None, hi: float | None = None) -> float | None:
    clean = [v for v in vals if v is not None and math.isfinite(v) and (lo is None or v >= lo) and (hi is None or v <= hi)]
    return float(statistics.median(clean)) if clean else None


def _metric_values(block: dict | None, key: str) -> dict[int, float]:
    if not isinstance(block, dict):
        return {}
    m = (block.get("metrics") or {}).get(key) or {}
    out: dict[int, float] = {}
    for y, v in (m.get("values") or {}).items():
        try:
            yr = int(str(y)[:4])
        except (TypeError, ValueError):
            continue
        fv = _num(v)
        if fv is not None:
            out[yr] = fv
    return dict(sorted(out.items()))


def _perf_values(perf: dict | None, key: str) -> dict[int, float]:
    out: dict[int, float] = {}
    for y, v in ((perf or {}).get(key) or {}).items():
        try:
            yr = int(str(y).strip()[:4])
        except (TypeError, ValueError):
            continue
        fv = _num(v)
        if fv is not None:
            out[yr] = fv
    return dict(sorted(out.items()))


def _latest_pair(series: dict[int, float]) -> tuple[float | None, int | None]:
    if not series:
        return None, None
    y = max(series)
    return series[y], y


def _cagr(series: dict[int, float], n_years: int = 3) -> float | None:
    """Annualized CAGR over the last n_years (exact n-year span when present,
    else earliest available pair with span >= 2 years). Returns a fraction
    (0.097 = 9.7%). Negative bases cannot produce a real CAGR -> None."""
    if len(series) < 2:
        return None
    y_end = max(series)
    v_end = series[y_end]
    if v_end <= 0:
        return None
    target_y = y_end - n_years
    if target_y in series and series[target_y] > 0 and y_end > target_y:
        y0, v0 = target_y, series[target_y]
    else:
        earlier = [(y, v) for y, v in series.items() if y < y_end and y_end - y >= 2 and v > 0]
        if not earlier:
            return None
        y0, v0 = min(earlier, key=lambda t: abs((y_end - t[0]) - n_years))
    span = y_end - y0
    if span <= 0:
        return None
    return (v_end / v0) ** (1.0 / span) - 1.0


def _fmt(x: float | None, decimals: int = 1) -> str:
    if x is None:
        return "—"
    return f"{x:.{decimals}f}".replace(".", ",")


def _is_bank(fin: dict | None, fiche: dict | None, sector_name: str) -> bool:
    sec = (sector_name or "").upper()
    if any(k in sec for k in ("BANQUE", "FINANC", "ASSUR")):
        return True
    bal = (fin or {}).get("balance_sheet") or {}
    metrics = bal.get("metrics") or {}
    if "customer_deposits" in metrics or "customer_loans" in metrics:
        return True
    # Banks typically lack EBITDA and carry customer deposits in fiche sector label.
    if sector_name.strip():
        return False
    return False


# ---------------------------------------------------------------------------
# Price quotes (cached, never scrapes per-symbol)
# ---------------------------------------------------------------------------
def _quotes_map() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    by_sym: dict[str, dict[str, Any]] = {}
    # Local DB snapshot first (instant, never scrapes), then cached live palmarès
    # (allow_live=False so request-time valuation never blocks on Rich Bourse).
    try:
        from app.services import market_data

        for r in market_data.get_snapshot() or []:
            s = (r.get("symbol") or "").strip().upper()
            if s:
                by_sym[s] = r
    except Exception:
        pass
    try:
        stocks = fetch_palmares(period="veille", progression="tout", allow_live=False) or []
    except Exception as e:
        logger.info("Palmarès unavailable in valuation quotes map: %s", e)
        stocks = []
    for s in stocks:
        sym = (s.get("symbol") or "").strip().upper()
        if sym:
            by_sym[sym] = s
    for s in by_sym.values():
        sym = (s.get("symbol") or "").strip().upper()
        if not sym:
            continue
        cours = _num(s.get("cours_actuel"))
        veille = _num(s.get("cours_veille"))
        price = cours if (cours is not None and cours > 0) else veille
        out[sym] = {
            "price": price,
            "prev_price": veille,
            "variation_pct": _num(s.get("variation_pct")),
            "volume": _num(s.get("volume")),
            "value_fcfa": _num(s.get("value_fcfa")),
            "capitalisation": _num(s.get("capitalisation")),
            "name": s.get("name"),
        }
    if not out:
        # Offline fallback: last close from cached CSVs per symbol handled in builder.
        pass
    return out


# ---------------------------------------------------------------------------
# Raw per-symbol metric extraction
# ---------------------------------------------------------------------------
def _split_safe_fiche_series(fiche_perf: dict | None, key: str, scale: float) -> dict[int, float]:
    s = _perf_values(fiche_perf, key)
    return {y: v * scale for y, v in s.items()}


def _infer_split_scale(price: float | None, bnpa: float | None, per: float | None) -> float:
    """Legacy fiches store pre-split EPS/dividends after a stock split while the
    market price is post-split. If implied price (BNPA × PER) differs from the
    current price by roughly a power of 10 (2×..1000×), rescale per-share fiche
    values back to current share units. Returns 1.0 when already consistent."""
    if not price or price <= 0 or not bnpa or bnpa <= 0 or not per or per <= 0:
        return 1.0
    implied = bnpa * per
    ratio = implied / price
    if 0.55 <= ratio <= 1.8:
        return 1.0
    # Nearest power of ten for ratio (10^k, k integer between -4 and 4).
    k = int(round(math.log10(ratio)))
    if -4 <= k <= 4:
        candidate = 10.0 ** k
        # Only accept when candidate explains ratio reasonably well (within 2.5x).
        if 0.4 <= ratio / candidate <= 2.5:
            return 1.0 / candidate
    return 1.0


def _extract_raw(
    sym: str,
    fin: dict | None,
    fiche: dict | None,
    quote: dict[str, Any],
    tech_stats: dict[str, Any],
) -> dict[str, Any]:
    fiche = fiche or {}
    fin = fin or {}
    perf = fiche.get("performance") or {}
    market_fiche = fiche.get("market") if isinstance(fiche.get("market"), dict) else {}

    price = _num(quote.get("price"))
    if price is None or price <= 0:
        price = _num(tech_stats.get("price"))

    # Dividend history from fiche (rich) -> series by year for fallback
    div_hist = market_fiche.get("dividend_history") if isinstance(market_fiche.get("dividend_history"), list) else []
    div_hist_series: dict[int, float] = {}
    div_hist_yield: dict[int, float] = {}
    for item in div_hist:
        if not isinstance(item, dict):
            continue
        try:
            y = int(item.get("year"))
        except (TypeError, ValueError):
            continue
        m = _num(item.get("montant"))
        if m is not None:
            div_hist_series[y] = m
        r = _num(item.get("rendement_pct"))
        if r is not None:
            div_hist_yield[y] = r

    fin_eps = _metric_values(fin.get("ratios"), "eps")
    fin_div = _metric_values(fin.get("income_statement"), "dividend")
    fin_per = _metric_values(fin.get("ratios"), "per")

    # Split scale for legacy fiche per-share metrics when fin is absent.
    f_bpa_last, _ = _latest_pair(_perf_values(perf, "bnpa"))
    f_per_last, _ = _latest_pair(_perf_values(perf, "per"))
    scale = 1.0 if fin_eps else _infer_split_scale(price, f_bpa_last, f_per_last)

    eps_series = fin_eps if fin_eps else _split_safe_fiche_series(perf, "bnpa", scale)
    revenue_series = _metric_values(fin.get("income_statement"), "revenue") or _perf_values(perf, "chiffre_affaires")
    ni_series = _metric_values(fin.get("income_statement"), "net_income") or _perf_values(perf, "resultat_net")
    div_series_raw = fin_div if fin_div else _split_safe_fiche_series(perf, "dividende", scale)
    ca_growth_series = _metric_values(fin.get("income_statement"), "revenue_growth_pct") or _perf_values(perf, "croissance_ca")
    ni_growth_series = _metric_values(fin.get("income_statement"), "net_income_growth_pct") or _perf_values(perf, "croissance_rn")
    per_hist_series = fin_per if fin_per else _perf_values(perf, "per")

    eps, eps_year = _latest_pair(eps_series)
    ca_val, ca_year = _latest_pair(revenue_series)
    ni_val, ni_year = _latest_pair(ni_series)

    # Fiscal reference year: only use a dividend belonging to the latest
    # published exercise — never reuse an old special dividend (e.g. 2 years ago)
    # as current D0. Explicit '-' in the latest-year Dividende row = no payout.
    ref_year = max([y for y in (ni_year, ca_year) if y is not None], default=None)
    div_val = None
    div_year = None
    if ref_year is not None and ref_year in div_series_raw and div_series_raw[ref_year] is not None:
        div_val = div_series_raw[ref_year]
        div_year = ref_year
    elif ref_year is not None and div_hist_series.get(ref_year) is not None:
        div_val = div_hist_series[ref_year]
        div_year = ref_year
    elif ref_year is not None and fin_div and ref_year not in fin_div:
        # Check if Dividende row exists in fin table for ref_year axis (dash cell)
        inc_years = (fin.get("income_statement") or {}).get("years") or []
        if "dividend" in ((fin.get("income_statement") or {}).get("metrics") or {}) and str(ref_year) in inc_years:
            div_val = 0.0
            div_year = ref_year
        elif not fin_div:
            # No fin dividend row at all: last resort, latest DPS only if from ref_year-1 and plausible yield
            cand = div_series_raw.get(ref_year - 1)
            if cand and price and 0.005 <= cand / price <= 0.12:
                div_val = cand
                div_year = ref_year - 1
    if div_val is not None and div_val > 0:
        div_series = {y: v for y, v in div_series_raw.items() if y <= (div_year or ref_year or y) and v > 0}
    else:
        div_series = div_series_raw
    div_cagr3 = _cagr({y: v for y, v in div_series.items() if v > 0}, 3)

    # Income statement margins & balance-sheet values
    ebit_series = _metric_values(fin.get("income_statement"), "ebit")
    ebitda_series = _metric_values(fin.get("income_statement"), "ebitda")
    equity_series = _metric_values(fin.get("balance_sheet"), "equity")
    net_debt_series = _metric_values(fin.get("balance_sheet"), "net_debt")

    ebit_val, _ = _latest_pair(ebit_series)
    ebitda_val, ebitda_year = _latest_pair(ebitda_series)
    equity_mfcfa, equity_year = _latest_pair(equity_series)
    net_debt_mfcfa, _ = _latest_pair(net_debt_series)

    roe_pct, roe_year = _latest_pair(_metric_values(fin.get("ratios"), "roe_pct"))
    roa_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "roa_pct"))
    net_margin_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "net_margin_pct"))
    if net_margin_pct is None and ni_val is not None and ca_val and ca_val > 0:
        net_margin_pct = ni_val / ca_val * 100.0
    operating_margin_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "operating_margin_pct"))
    if operating_margin_pct is None and ebit_val is not None and ca_val and ca_val > 0:
        operating_margin_pct = ebit_val / ca_val * 100.0
    ndte_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "net_debt_to_equity_pct"))
    if ndte_pct is None and net_debt_mfcfa is not None and equity_mfcfa and equity_mfcfa > 0:
        ndte_pct = net_debt_mfcfa / equity_mfcfa * 100.0
    autonomy_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "financial_autonomy_pct"))
    cost_to_income_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "cost_to_income_pct"))
    solvency_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "solvency_pct"))
    ldr_pct, _ = _latest_pair(_metric_values(fin.get("ratios"), "loan_to_deposit_pct"))

    ca_growth_yoy, _ = _latest_pair(ca_growth_series)
    if ca_growth_yoy is None and len(revenue_series) >= 2:
        ys = sorted(revenue_series)
        y1, y0 = ys[-1], ys[-2]
        if y1 - y0 == 1 and revenue_series[y0] != 0:
            ca_growth_yoy = (revenue_series[y1] - revenue_series[y0]) / abs(revenue_series[y0]) * 100.0
    ni_growth_yoy, _ = _latest_pair(ni_growth_series)
    if ni_growth_yoy is None and len(ni_series) >= 2:
        ys = sorted(ni_series)
        y1, y0 = ys[-1], ys[-2]
        if y1 - y0 == 1 and ni_series[y0] != 0:
            ni_growth_yoy = (ni_series[y1] - ni_series[y0]) / abs(ni_series[y0]) * 100.0

    ca_cagr3 = _cagr(revenue_series, 3)
    ni_cagr3 = _cagr(ni_series, 3)
    eps_cagr3 = _cagr(eps_series, 3)

    # Share count in millions from NI(MFCFA) / EPS(FCFA) — split- and unit-proof.
    # Both must refer to the same fiscal year for exact alignment.
    shares_millions = None
    if eps and eps > 0 and ni_val and ni_val > 0 and eps_year is not None and ni_year == eps_year:
        shares_millions = ni_val / eps
    mkt_cap_q = quote.get("capitalisation")
    mkt_cap_mfcfa = (price * shares_millions) if (price and shares_millions) else (
        (mkt_cap_q / 1e6) if (mkt_cap_q and mkt_cap_q > 0) else None
    )
    equity_mfcfa_val = equity_mfcfa
    pbr = (mkt_cap_mfcfa / equity_mfcfa_val) if (mkt_cap_mfcfa and equity_mfcfa_val and equity_mfcfa_val > 0) else None
    if pbr is None and equity_mfcfa_val and equity_mfcfa_val > 0 and price:
        n_shares = _num(fiche.get("nombre_titres"))
        if n_shares and n_shares > 0:
            n_shares_m = (n_shares / scale) / 1e6
            mkt_cap_mfcfa = price * n_shares_m
            pbr = mkt_cap_mfcfa / equity_mfcfa_val

    per_live = (price / eps) if (price and eps and eps > 0) else None
    per_rep, _ = _latest_pair(per_hist_series)
    if per_live is None and per_rep and per_rep > 0 and not (eps is not None and eps <= 0):
        per_live = per_rep
    per_reported = per_rep

    yield_pct = (div_val / price * 100.0) if (div_val is not None and div_val > 0 and price and price > 0) else (0.0 if div_val == 0 else None)
    payout_pct = (div_val / eps * 100.0) if (div_val is not None and div_val >= 0 and eps and eps > 0) else None

    ev_ebitda = None
    if ebitda_val and ebitda_val > 0 and mkt_cap_mfcfa and net_debt_mfcfa is not None:
        ev_ebitda = (mkt_cap_mfcfa + net_debt_mfcfa) / ebitda_val

    quant_fin = fin.get("quant") if isinstance(fin.get("quant"), dict) else {}
    beta = _num(quant_fin.get("beta")) or _num(market_fiche.get("beta_1an"))
    vol_ann = _num(quant_fin.get("volatility_annual_pct"))
    if vol_ann is None:
        vol_ann = tech_stats.get("volatility_annual_pct")

    sector_from_fin = ((fin.get("sector_comparison") or {}).get("peers") or [])
    sector_name_raw = (fiche.get("sector") or {}).get("name") if isinstance(fiche.get("sector"), dict) else None
    if not sector_name_raw:
        sector_name_raw = get_symbol_to_sector().get(sym) or ""
    if sector_name_raw.startswith("BRVM - "):
        sector_name_raw = sector_name_raw[len("BRVM - "):]

    sector_key = (sector_name_raw or "AUTRES").strip().upper()
    bank = _is_bank(fin, fiche, sector_name_raw) or bool(
        ((fin.get("balance_sheet") or {}).get("metrics") or {}).get("customer_deposits")
    )

    fin_fetched_at = fin.get("fetched_at")
    fin_fresh = False
    try:
        from app.scrapers.sikafinance_financials import financials_is_fresh
        fin_fresh = bool(financials_is_fresh(fin))
    except Exception:
        fin_fresh = False

    return {
        "symbol": sym,
        "price": price,
        "quote": quote,
        "eps": eps,
        "eps_year": eps_year,
        "dividend": div_val,
        "div_year": div_year,
        "dividend_series": div_series,
        "dividend_history_yield": div_hist_yield,
        "revenue": ca_val,
        "revenue_year": ca_year,
        "net_income": ni_val,
        "net_income_year": ni_year,
        "eps_cagr3": eps_cagr3,
        "ca_cagr3": ca_cagr3,
        "ni_cagr3": ni_cagr3,
        "div_cagr3": div_cagr3,
        "ca_growth_yoy": ca_growth_yoy,
        "ni_growth_yoy": ni_growth_yoy,
        "revenue_growth_pct": ca_growth_yoy,
        "net_income_growth_pct": ni_growth_yoy,
        "per": per_live,
        "per_reported": per_reported,
        "per_series": per_hist_series,
        "pbr": pbr,
        "roe_pct": roe_pct,
        "roa_pct": roa_pct,
        "net_margin_pct": net_margin_pct,
        "operating_margin_pct": operating_margin_pct,
        "net_debt_to_equity_pct": ndte_pct,
        "financial_autonomy_pct": autonomy_pct,
        "cost_to_income_pct": cost_to_income_pct,
        "solvency_pct": solvency_pct,
        "loan_to_deposit_pct": ldr_pct,
        "ebitda_mfcfa": ebitda_val,
        "ebitda_year": ebitda_year,
        "mkt_cap_mfcfa": mkt_cap_mfcfa,
        "equity_mfcfa": equity_mfcfa_val,
        "net_debt_mfcfa": net_debt_mfcfa,
        "ev_ebitda": ev_ebitda,
        "dividend_yield_pct": yield_pct,
        "payout_ratio_pct": payout_pct,
        "beta": beta if (beta and 0 < beta < 5) else 1.0,
        "quant": quant_fin or None,
        "volatility_annual_pct": vol_ann,
        "sector_key": sector_key,
        "sector_name": sector_name_raw or sector_key,
        "sector_peers_table": sector_from_fin,
        "is_bank": bank,
        "has_fin_cache": bool(fin and fin.get("income_statement")),
        "fin_fresh": fin_fresh,
        "fin_years": (fin.get("income_statement") or {}).get("years") or [],
        "avg_volume_20d": tech_stats.get("avg_volume_20d"),
        "week_52_high": tech_stats.get("week_52_high"),
        "week_52_low": tech_stats.get("week_52_low"),
        "distance_to_52w_high_pct": tech_stats.get("distance_to_52w_high_pct"),
        "distance_to_52w_low_pct": tech_stats.get("distance_to_52w_low_pct"),
        "last_volume": tech_stats.get("last_volume") if tech_stats.get("last_volume") is not None else quote.get("volume"),
        "rsi_14": tech_stats.get("rsi_14"),
    }


# ---------------------------------------------------------------------------
# Market context (medians, sector peer metric sets) — built once per TTL
# ---------------------------------------------------------------------------
def _build_context() -> dict[str, Any]:
    try:
        symbols = sorted(get_valid_symbols())
    except Exception:
        symbols = []
    names = get_symbol_to_name()
    quotes = _quotes_map()
    raw_map: dict[str, dict[str, Any]] = {}
    for sym in symbols:
        try:
            fin = load_financials(sym)
        except Exception:
            fin = None
        try:
            fiche = load_company_details(sym)
        except Exception:
            fiche = None
        try:
            t = technical_indicators(sym)
            t_stats = t.get("stats") or {}
            t_price = t.get("price")
        except Exception:
            t_stats = {}
            t_price = None
        q = dict(quotes.get(sym) or {})
        if (not q.get("price") or q.get("price") <= 0) and t_price:
            q["price"] = t_price
        if not q.get("name"):
            q["name"] = names.get(sym) or sym
        # Inject tech price into tech_stats for _extract_raw convenience
        ts = dict(t_stats)
        ts["price"] = t_price
        raw = _extract_raw(sym, fin, fiche, q, ts)
        raw_map[sym] = raw

    # Market-wide medians (filter outliers for robust multiples)
    market_per_med = _median([r["per"] for r in raw_map.values()], lo=2.0, hi=60.0)
    market_pbr_med = _median([r["pbr"] for r in raw_map.values()], lo=0.2, hi=15.0)
    market_yield_med = _median([r["dividend_yield_pct"] for r in raw_map.values() if r["dividend_yield_pct"] is not None], lo=0.01, hi=25.0)

    # Group symbols by sector_key
    by_sector: dict[str, list[str]] = {}
    for sym, r in raw_map.items():
        by_sector.setdefault(r["sector_key"], []).append(sym)

    sector_medians: dict[str, dict[str, float | None]] = {}
    for skey, syms in by_sector.items():
        sr = [raw_map[s] for s in syms]
        sector_medians[skey] = {
            "per": _median([r["per"] for r in sr], lo=2.0, hi=60.0),
            "pbr": _median([r["pbr"] for r in sr], lo=0.2, hi=15.0),
            "dividend_yield_pct": _median([r["dividend_yield_pct"] for r in sr if r["dividend_yield_pct"] is not None], lo=0.01, hi=25.0),
            "roe_pct": _median([r["roe_pct"] for r in sr]),
            "count": len(syms),
        }

    # Peer group per symbol: Sika's own sector comparison peer set when available
    # (exact industry peers, matching Famaya's sector denominator), else Excel sector group.
    group_syms_for: dict[str, list[str]] = {}
    symbol_sector_medians: dict[str, dict[str, Any]] = {}
    group_med_cache: dict[tuple[str, ...], dict[str, Any]] = {}
    sector_tables: dict[str, list[dict[str, Any]]] = {}
    for sym, r in raw_map.items():
        skey = r["sector_key"]
        peer_syms = list(by_sector.get(skey, []))
        table_peers = r["sector_peers_table"]
        table_by_sym = {p.get("symbol"): p for p in table_peers if isinstance(p, dict) and p.get("symbol")}
        if len(table_by_sym) >= 2:
            ordered = []
            for psym in table_by_sym:
                if psym in raw_map and psym not in ordered:
                    ordered.append(psym)
        else:
            ordered = list(peer_syms)
        if sym not in ordered:
            ordered.append(sym)
        group_syms_for[sym] = ordered

        gkey = tuple(sorted(ordered))
        if gkey not in group_med_cache:
            gr = [raw_map[s] for s in ordered if s in raw_map]
            group_med_cache[gkey] = {
                "per": _median([pr["per"] for pr in gr], lo=2.0, hi=60.0),
                "pbr": _median([pr["pbr"] for pr in gr], lo=0.2, hi=15.0),
                "dividend_yield_pct": _median([pr["dividend_yield_pct"] for pr in gr if pr["dividend_yield_pct"] is not None], lo=0.01, hi=20.0),
                "count": len(ordered),
            }
        symbol_sector_medians[sym] = group_med_cache[gkey]

        rows_spec = [s for s in SECTOR_COMPARISON_SPEC if not (r["is_bank"] and s[0] == "net_debt_to_equity_pct")]
        if r["is_bank"]:
            rows_spec = [s for s in rows_spec if s[0] != "net_debt_to_equity_pct"] + list(BANK_SECTOR_COMPARISON_EXTRA)

        table_rows: list[dict[str, Any]] = []
        for mkey, mlabel, higher_better, unit, tooltip in rows_spec:
            peer_vals: dict[str, float | None] = {}
            for psym in ordered:
                pr = raw_map.get(psym)
                val = pr.get(mkey) if pr else None
                if val is None and psym in table_by_sym:
                    val = _num(table_by_sym[psym].get(mkey))
                peer_vals[psym] = val
            valid_vals = [v for v in peer_vals.values() if v is not None]
            med = _median(valid_vals, lo=(2.0 if mkey == "per" else (0.2 if mkey == "pbr" else None)),
                          hi=(60.0 if mkey == "per" else (15.0 if mkey == "pbr" else None)))
            self_v = peer_vals.get(sym)
            rank_txt = None
            better = None
            if self_v is not None and valid_vals:
                if higher_better:
                    rank = 1 + sum(1 for v in valid_vals if v > self_v + 1e-9)
                    better = True if self_v > med + 1e-9 else (False if self_v < med - 1e-9 else None)
                else:
                    rank = 1 + sum(1 for v in valid_vals if v < self_v - 1e-9)
                    better = True if self_v < med - 1e-9 else (False if self_v > med + 1e-9 else None)
                rank_txt = f"{rank}/{len(valid_vals)}"
            table_rows.append({
                "key": mkey,
                "label": mlabel,
                "value": round(self_v, 2) if self_v is not None else None,
                "median": round(med, 2) if med is not None else None,
                "rank": rank_txt,
                "better_than_median": better,
                "higher_is_better": higher_better,
                "unit": unit,
                "peers_count": len(valid_vals),
                "sector_label": (f"{r['sector_name']} · {len(ordered)} sociétés" if ordered else r["sector_name"]),
                "tooltip": tooltip,
            })
        sector_tables[sym] = table_rows

    return {
        "raw": raw_map,
        "market_medians": {"per": market_per_med, "pbr": market_pbr_med, "dividend_yield_pct": market_yield_med},
        "sector_medians": sector_medians,
        "symbol_sector_medians": symbol_sector_medians,
        "sector_tables": sector_tables,
        "built_at": datetime.now().isoformat(),
    }


def get_context(force: bool = False) -> dict[str, Any]:
    ttl = float(getattr(config, "VALUATION_CACHE_TTL_SECONDS", CACHE_TTL_SEC) or 300.0)
    now = time.monotonic()
    with _lock:
        if not force and _context_cache["data"] is not None and now - _context_cache["at"] < ttl:
            return _context_cache["data"]
    # Build outside lock to avoid holding lock during disk reads; single-flight via _lock below
    with _lock:
        if not force and _context_cache["data"] is not None and time.monotonic() - _context_cache["at"] < ttl:
            return _context_cache["data"]
        data = _build_context()
        _context_cache["data"] = data
        _context_cache["at"] = time.monotonic()
        _symbol_cache.clear()
        return data


def clear_valuation_cache() -> None:
    with _lock:
        _context_cache["data"] = None
        _context_cache["at"] = 0.0
        _symbol_cache.clear()


# ---------------------------------------------------------------------------
# Fair value methods
# ---------------------------------------------------------------------------
def compute_fair_value(raw: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Pure fair-value computation on an extracted raw dict and context."""
    price = raw.get("price")
    warnings: list[str] = []
    methods: list[dict[str, Any]] = []
    rf = float(getattr(config, "VALUATION_RISK_FREE_RATE", 0.065) or 0.065)
    erp = float(getattr(config, "VALUATION_EQUITY_RISK_PREMIUM", 0.06) or 0.06)
    beta = raw.get("beta") if raw.get("beta") else 1.0
    ke = _clamp(rf + beta * erp, 0.095, 0.20)

    smed = ctx.get("symbol_sector_medians", {}).get(raw.get("symbol")) or ctx.get("sector_medians", {}).get(raw.get("sector_key"), {})
    mmed = ctx.get("market_medians", {})

    # Dividend sustainable growth g
    div_cagr = raw.get("div_cagr3")
    roe_dec = (raw.get("roe_pct") or 0.0) / 100.0
    payout_dec = (raw.get("payout_ratio_pct") or 50.0) / 100.0
    g_sust = roe_dec * (1.0 - _clamp(payout_dec, 0.0, 0.95)) if roe_dec > 0 else None
    g_candidates = [g for g in (div_cagr, g_sust) if g is not None and math.isfinite(g)]
    if g_candidates:
        g_raw = sum(g_candidates) / len(g_candidates)
    else:
        g_raw = 0.02
        warnings.append("Croissance du dividende estimée par défaut (2 % faute d'historique complet).")
    g = _clamp(g_raw, 0.0, min(0.06, ke - 0.045))

    # 1. Dividend anchor (DDM + yield capitalization) — skip special yields >15%
    div = raw.get("dividend")
    cur_yield_frac = (div / price) if (div is not None and price and price > 0) else None
    if cur_yield_frac is not None and cur_yield_frac > 0.15:
        warnings.append(f"Rendement courant ({_fmt(cur_yield_frac * 100)} %) atypique (dividende exceptionnel probable) : méthode DDM non retenue.")
        div = None
    if div is not None and div > 0 and price and price > 0:
        v_gordon = div * (1.0 + g) / max(ke - g, 0.04)
        ty = smed.get("dividend_yield_pct") or mmed.get("dividend_yield_pct") or 0.05
        ty = _clamp(ty / 100.0 if ty > 1.0 else ty, 0.035, 0.085)
        v_yield = div / ty
        val_ddm = 0.5 * v_gordon + 0.5 * v_yield
        methods.append({
            "key": "ddm",
            "label": "Dividendes actualisés (DDM + rendement)",
            "value": round(val_ddm, 1),
            "weight": 0.0,
            "detail": f"D0 = {_fmt(div, 2)} FCFA, ke = {_fmt(ke * 100)} %, g = {_fmt(g * 100)} %, rendement cible = {_fmt(ty * 100)} %",
        })
    elif div == 0:
        warnings.append("Aucun dividende versé : valorisation par actualisation des dividendes non applicable.")
    else:
        warnings.append("Dividende unitaire indisponible : méthode par dividende non retenue.")

    # 2. PER multiple
    eps = raw.get("eps")
    if eps is not None and eps > 0 and price and price > 0:
        sec_per = smed.get("per") or mmed.get("per")
        own_per_vals = [v for v in (raw.get("per_series") or {}).values() if v is not None and 2.0 <= v <= 60.0]
        own_per = float(statistics.median(own_per_vals)) if own_per_vals else None
        mkt_per = mmed.get("per") or float(getattr(config, "VALUATION_FALLBACK_PER", 11.0) or 11.0)
        parts = [(own_per, 0.45), (sec_per, 0.35), (mkt_per, 0.20)]
        avail = [(v, w) for v, w in parts if v and v > 0]
        wsum = sum(w for _, w in avail)
        base_per = sum(v * w for v, w in avail) / wsum if wsum > 0 else float(getattr(config, "VALUATION_FALLBACK_PER", 11.0) or 11.0)
        # Persistent holding/structure discounts don't vanish overnight: cap re-rating
        # above own historical PER median at +75% unless extraordinary growth.
        if own_per and own_per > 0:
            base_per = min(base_per, own_per * 1.75)
        growth_ref = raw.get("eps_cagr3") if raw.get("eps_cagr3") is not None else (raw.get("ni_cagr3") if raw.get("ni_cagr3") is not None else (raw.get("ni_growth_yoy") / 100.0 if raw.get("ni_growth_yoy") is not None else None))
        if growth_ref is not None:
            growth_pct = growth_ref * 100.0
            growth_cap = _clamp(growth_pct * 1.2 + 4.0, 4.0, 22.0)
            target_per = _clamp(min(base_per, growth_cap), 4.0, 25.0)
        else:
            target_per = _clamp(base_per, 4.0, 22.0)
        val_pe = eps * target_per
        methods.append({
            "key": "pe",
            "label": "Multiple de bénéfices (PER)",
            "value": round(val_pe, 1),
            "weight": 0.0,
            "detail": f"BPA = {_fmt(eps, 2)} FCFA, PER cible = {_fmt(target_per)}x (base {_fmt(base_per)}x)",
        })
    elif eps is not None and eps <= 0:
        warnings.append("Bénéfice par action négatif ou nul : méthode PER non applicable.")
    else:
        warnings.append("BPA indisponible : méthode par multiple PER non retenue.")

    # 3. Justified PBR
    pbr_cur = raw.get("pbr")
    roe_pct = raw.get("roe_pct")
    if pbr_cur and pbr_cur > 0 and roe_pct is not None and roe_pct > 0 and price and price > 0:
        g_bv = _clamp(roe_dec * (1.0 - _clamp(payout_dec, 0.0, 0.95)), 0.0, min(0.08, ke - 0.045))
        just_pbr = (roe_dec - g_bv) / max(ke - g_bv, 0.04)
        sec_pbr = smed.get("pbr")
        target_pbr = (0.6 * just_pbr + 0.4 * sec_pbr) if (sec_pbr and sec_pbr > 0) else just_pbr
        target_pbr = _clamp(target_pbr, 0.4, 6.0)
        val_pb = (price / pbr_cur) * target_pbr
        methods.append({
            "key": "pb",
            "label": "PBR justifié (ROE / coût du capital)",
            "value": round(val_pb, 1),
            "weight": 0.0,
            "detail": f"ROE = {_fmt(roe_pct)} %, PBR cible = {_fmt(target_pbr, 2)}x (actuel {_fmt(pbr_cur, 2)}x)",
        })
    elif raw.get("equity_mfcfa") is not None and raw["equity_mfcfa"] <= 0:
        warnings.append("Capitaux propres négatifs ou nuls : valorisation patrimoniale fragile.")

    fair_value = None
    upside_pct = None
    low = None
    high = None
    confidence = "limitée"
    if methods and price and price > 0:
        base_weights = {"ddm": 0.30, "pe": 0.30, "pb": 0.40} if raw.get("is_bank") else {"ddm": 0.35, "pe": 0.40, "pb": 0.25}
        wsum = sum(base_weights.get(m["key"], 0.2) for m in methods)
        for m in methods:
            w = base_weights.get(m["key"], 0.2) / wsum if wsum else 1.0 / len(methods)
            m["weight"] = round(w, 2)
            m["weighted_contribution"] = round(m["value"] * w, 1)
        # Renormalize weights to exact 1.0 after rounding display weights
        exact_fv = sum(m["value"] * (base_weights.get(m["key"], 0.2) / wsum) for m in methods)
        fair_value = round(exact_fv)
        vals = [m["value"] for m in methods]
        dispersion = (max(vals) - min(vals)) / exact_fv if exact_fv > 0 and len(vals) > 1 else 0.0
        band = _clamp(0.10 + 0.25 * dispersion, 0.12, 0.28)
        low = round(fair_value * (1.0 - band))
        high = round(fair_value * (1.0 + band))
        upside_pct = round((fair_value - price) / price * 100.0, 2)
        if len(methods) >= 3 and dispersion < 0.35 and raw.get("fin_fresh"):
            confidence = "élevée"
        elif len(methods) >= 2 and dispersion < 0.8:
            confidence = "moyenne"
        else:
            confidence = "limitée"
            if len(methods) == 1:
                warnings.append("Estimation reposant sur une seule méthode : marge d'incertitude élevée.")
    else:
        warnings.append("Cours ou données fondamentales insuffisants pour estimer une juste valeur.")

    if upside_pct is None:
        label = "Indisponible"
        zone = 2
        gauge_pos = 0.5
        mos = None
    else:
        mos = round((1.0 - price / fair_value) * 100.0, 2) if fair_value else None
        if upside_pct >= 20.0:
            label, zone = "Sous-évaluée", 4
        elif upside_pct >= 8.0:
            label, zone = "Plutôt sous-évaluée", 3
        elif upside_pct > -8.0:
            label, zone = "Dans sa juste valeur", 2
        elif upside_pct > -20.0:
            label, zone = "Plutôt surévaluée", 1
        else:
            label, zone = "Surévaluée", 0
        gauge_pos = round(_clamp(0.5 + upside_pct / 120.0, 0.02, 0.98), 4)

    return {
        "price": round(price, 2) if price is not None else None,
        "fair_value": fair_value,
        "fair_value_low": low,
        "fair_value_high": high,
        "upside_pct": upside_pct,
        "margin_of_safety_pct": mos,
        "label": label,
        "zone": zone,
        "gauge_position": gauge_pos,
        "cost_of_equity_pct": round(ke * 100.0, 2),
        "methods": methods,
        "confidence": confidence,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Multiples & 20 key traffic-light indicators
# ---------------------------------------------------------------------------
def _build_multiples(raw: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    smed = ctx.get("symbol_sector_medians", {}).get(raw.get("symbol")) or ctx.get("sector_medians", {}).get(raw.get("sector_key"), {})
    mmed = ctx.get("market_medians", {})
    per = raw.get("per")
    eps_cagr_pct = raw.get("eps_cagr3") * 100.0 if raw.get("eps_cagr3") is not None else None
    peg = (per / eps_cagr_pct) if (per and eps_cagr_pct and eps_cagr_pct > 0) else None
    return {
        "per": round(per, 2) if per else None,
        "per_reported": round(raw["per_reported"], 2) if raw.get("per_reported") else None,
        "per_sector_median": round(smed["per"], 2) if smed.get("per") else None,
        "per_market_median": round(mmed["per"], 2) if mmed.get("per") else None,
        "pbr": round(raw["pbr"], 2) if raw.get("pbr") else None,
        "pbr_sector_median": round(smed["pbr"], 2) if smed.get("pbr") else None,
        "peg": round(peg, 2) if peg and peg > 0 else None,
        "dividend_yield_pct": round(raw["dividend_yield_pct"], 2) if raw.get("dividend_yield_pct") is not None else None,
        "dividend_yield_sector_median_pct": round(smed["dividend_yield_pct"], 2) if smed.get("dividend_yield_pct") else None,
        "payout_ratio_pct": round(raw["payout_ratio_pct"], 2) if raw.get("payout_ratio_pct") is not None else None,
        "earnings_yield_pct": round(100.0 / per, 2) if per and per > 0 else None,
        "ev_ebitda": round(raw["ev_ebitda"], 2) if raw.get("ev_ebitda") else None,
        "beta": round(raw["beta"], 2) if raw.get("beta") else None,
        "roe_pct": round(raw["roe_pct"], 2) if raw.get("roe_pct") is not None else None,
        "roa_pct": round(raw["roa_pct"], 2) if raw.get("roa_pct") is not None else None,
        "net_margin_pct": round(raw["net_margin_pct"], 2) if raw.get("net_margin_pct") is not None else None,
        "operating_margin_pct": round(raw["operating_margin_pct"], 2) if raw.get("operating_margin_pct") is not None else None,
        "net_debt_to_equity_pct": round(raw["net_debt_to_equity_pct"], 2) if raw.get("net_debt_to_equity_pct") is not None else None,
    }


def _build_key_indicators(raw: dict[str, Any], fv: dict[str, Any], mult: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def add(key: str, label: str, value: float | None, display: str, status: str, category: str, tooltip: str) -> None:
        items.append({
            "key": key, "label": label, "value": round(value, 2) if value is not None else None,
            "display": display, "status": status, "category": category, "tooltip": tooltip,
        })

    bank = raw.get("is_bank")

    # Croissance (4)
    g_ca = raw.get("ca_cagr3") * 100.0 if raw.get("ca_cagr3") is not None else None
    add("ca_cagr3", "Croissance du CA (3 ans)", g_ca, (f"{_fmt(g_ca)} %" if g_ca is not None else "—"),
        ("na" if g_ca is None else ("good" if g_ca >= 8 else ("neutral" if g_ca >= 0 else "bad"))), "growth",
        "Taux de croissance annuel moyen (TCAM) du chiffre d'affaires sur 3 ans. ≥ 8 % est bon, 0 à 8 % neutre, négatif défavorable.")
    g_rn = raw.get("ni_cagr3") * 100.0 if raw.get("ni_cagr3") is not None else None
    add("ni_cagr3", "Croissance du résultat net (3 ans)", g_rn, (f"{_fmt(g_rn)} %" if g_rn is not None else "—"),
        ("na" if g_rn is None else ("good" if g_rn >= 10 else ("neutral" if g_rn >= 0 else "bad"))), "growth",
        "TCAM du résultat net sur 3 ans. Une croissance régulière (≥ 10 %) soutient la valeur intrinsèque.")
    g_eps = raw.get("eps_cagr3") * 100.0 if raw.get("eps_cagr3") is not None else None
    add("eps_cagr3", "Croissance du BPA (3 ans)", g_eps, (f"{_fmt(g_eps)} %" if g_eps is not None else "—"),
        ("na" if g_eps is None else ("good" if g_eps >= 10 else ("neutral" if g_eps >= 0 else "bad"))), "growth",
        "Croissance annuelle moyenne du bénéfice par action sur 3 ans (BPA ajusté des fractionnements).")
    g_div = raw.get("div_cagr3") * 100.0 if raw.get("div_cagr3") is not None else None
    add("div_cagr3", "Croissance du dividende (3 ans)", g_div, (f"{_fmt(g_div)} %" if g_div is not None else "—"),
        ("na" if g_div is None else ("good" if g_div >= 5 else ("neutral" if g_div >= 0 else "bad"))), "growth",
        "TCAM du dividende par action sur 3 ans. Mesure la progression du revenu distribué aux actionnaires.")

    # Rentabilité (4)
    roe = raw.get("roe_pct")
    add("roe", "ROE (rentabilité des fonds propres)", roe, (f"{_fmt(roe)} %" if roe is not None else "—"),
        ("na" if roe is None else ("good" if roe >= 15 else ("neutral" if roe >= 8 else "bad"))), "profitability",
        "ROE = Résultat net / Capitaux propres. Un ROE durablement ≥ 15 % couvre largement le coût du capital en zone UEMOA.")
    roa = raw.get("roa_pct")
    roa_hi = 2.0 if bank else 8.0
    roa_neu = 1.0 if bank else 4.0
    add("roa", "ROA (rentabilité des actifs)", roa, (f"{_fmt(roa)} %" if roa is not None else "—"),
        ("na" if roa is None else ("good" if roa >= roa_hi else ("neutral" if roa >= roa_neu else "bad"))), "profitability",
        ("Pour une banque, un ROA ≥ 2 % est solide (seuil adapté au levier bancaire)." if bank else "ROA = Résultat net / Total bilan. Mesure l'efficacité d'utilisation des actifs."))
    nm = raw.get("net_margin_pct")
    add("net_margin", "Marge nette", nm, (f"{_fmt(nm)} %" if nm is not None else "—"),
        ("na" if nm is None else ("good" if nm >= 15 else ("neutral" if nm >= 5 else "bad"))), "profitability",
        "Part du chiffre d'affaires (ou PNB) conservée en bénéfice net.")
    om = raw.get("operating_margin_pct")
    add("operating_margin", "Marge opérationnelle", om, (f"{_fmt(om)} %" if om is not None else "—"),
        ("na" if om is None else ("good" if om >= 20 else ("neutral" if om >= 10 else "bad"))), "profitability",
        "Marge d'exploitation avant résultat financier et impôt : mesure le pouvoir de fixation des prix et la maîtrise des coûts.")

    # Valorisation (4)
    per = mult.get("per")
    sec_per = mult.get("per_sector_median") or mult.get("per_market_median")
    if per is None:
        per_st, per_disp = "na", "—"
    else:
        per_disp = f"{_fmt(per)}x"
        if raw.get("eps") is not None and raw["eps"] <= 0:
            per_st = "bad"
        elif sec_per and sec_per > 0:
            rel = per / sec_per
            per_st = "good" if rel <= 0.85 else ("neutral" if rel <= 1.3 else "bad")
        else:
            per_st = "good" if per <= 10 else ("neutral" if per <= 16 else "bad")
    add("per", "PER (multiple de bénéfices)", per, per_disp, per_st, "valuation",
        "PER = Cours / BPA. Comparé à la médiane du secteur : décote d'au moins 15 % = favorable, surcote > 30 % = chère. Un PER n'a de sens qu'en bénéfice positif.")

    pbr = mult.get("pbr")
    pbr_med = mult.get("pbr_sector_median")
    if pbr is None:
        pbr_st, pbr_disp = "na", "—"
    else:
        pbr_disp = f"{_fmt(pbr, 2)}x"
        ref = pbr_med if (pbr_med and pbr_med > 0) else 2.0
        ratio = pbr / ref
        pbr_st = "good" if ratio <= 0.85 else ("neutral" if ratio <= 1.25 else "bad")
    add("pbr", "PBR (Price-to-Book)", pbr, pbr_disp, pbr_st, "valuation",
        "Capitalisation / Capitaux propres, rapporté à la médiane du secteur. Un PBR bas n'est attractif que si le ROE reste solide (éviter le « value trap »).")

    up = fv.get("upside_pct")
    add("fair_value_upside", "Potentiel vers la juste valeur", up, (f"{up:+.1f} %".replace(".", ",") if up is not None else "—"),
        ("na" if up is None else ("good" if up >= 15 else ("neutral" if up >= -10 else "bad"))), "valuation",
        "Écart entre notre juste valeur estimée (3 méthodes combinées) et le cours actuel : (juste valeur − cours) / cours.")

    peg = mult.get("peg")
    add("peg", "PEG (PER / croissance du BPA)", peg, (f"{_fmt(peg, 2)}" if peg is not None else "—"),
        ("na" if peg is None else ("good" if peg < 1.5 else ("neutral" if peg <= 2.5 else "bad"))), "valuation",
        "PER divisé par la croissance du BPA (en %). Un PEG < 1,5 suggère que le prix payé reste raisonnable au regard de la croissance.")

    # Rémunération / dividendes (4)
    dy = mult.get("dividend_yield_pct")
    add("dividend_yield", "Rendement du dividende", dy, (f"{_fmt(dy)} %" if dy is not None else "—"),
        ("na" if dy is None else ("good" if dy >= 5 else ("neutral" if dy >= 2.5 else "bad"))), "returns",
        "Dividende par action rapporté au cours actuel. Sur la BRVM, ≥ 5 % constitue un rendement attractif (à comparer aux taux obligataires).")
    dseq = raw.get("dividend_series") or {}
    years_sorted = sorted(dseq)
    cuts = sum(1 for i in range(1, len(years_sorted)) if dseq[years_sorted[i]] < dseq[years_sorted[i - 1]] * 0.95)
    never_cut = cuts == 0 and len(years_sorted) >= 3
    add("dividend_consistency", "Régularité du dividende", float(len(years_sorted)) if years_sorted else None,
        (f"{len(years_sorted)} ans · {'stable/croissant' if cuts == 0 else str(cuts) + ' baisse(s)'}" if dseq else "—"),
        ("na" if not dseq else ("good" if never_cut and len(years_sorted) >= 4 else ("neutral" if cuts <= 1 and years_sorted and dseq.get(max(years_sorted), 0) > 0 else "bad"))),
        "returns",
        "Historique du dividende par action sur les derniers exercices. Un dividende jamais réduit témoigne d'une culture de distribution fiable.")
    payout = mult.get("payout_ratio_pct")
    if payout is None:
        p_st = "na"
    elif raw.get("eps") is not None and raw["eps"] <= 0 and raw.get("dividend"):
        p_st = "bad"  # dividende payé en pertes
    elif 25 <= payout <= 70:
        p_st = "good"
    elif 15 <= payout < 25 or 70 < payout <= 85:
        p_st = "neutral"
    elif payout == 0:
        p_st = "neutral"
    else:
        p_st = "bad"
    add("payout_ratio", "Taux de distribution (payout)", payout, (f"{_fmt(payout)} %" if payout is not None else "—"),
        p_st, "returns",
        "Part du bénéfice net distribuée en dividendes. 25–70 % est équilibré ; > 85 % ou dividende payé en pertes menace la durabilité du dividende.")
    # Retention / self-financing capacity
    ni_vs_div = None
    if raw.get("eps") and raw["eps"] > 0 and raw.get("dividend") is not None:
        ni_vs_div = (1.0 - raw["dividend"] / raw["eps"]) * 100.0
    add("retention_rate", "Capacité de réinvestissement", ni_vs_div, (f"{_fmt(ni_vs_div)} %" if ni_vs_div is not None else "—"),
        ("na" if ni_vs_div is None else ("good" if 15 <= ni_vs_div <= 75 else "neutral")), "returns",
        "Part du bénéfice conservée par la société pour financer sa croissance sans endettement excessif.")

    # Solidité & risque (4)
    if bank:
        solv = raw.get("solvency_pct")
        add("bank_solvency", "Ratio de solvabilité (banque)", solv, (f"{_fmt(solv, 2)} %" if solv is not None else "—"),
            ("na" if solv is None else ("good" if solv >= 14 else ("neutral" if solv >= 11.5 else "bad"))), "risk",
            "Fonds propres réglementaires / actifs pondérés du risque. En UEMOA un ratio ≥ 14 % offre une bonne marge de sécurité (seuil prudentiel ~11,5 %).")
    else:
        nd = raw.get("net_debt_to_equity_pct")
        add("net_debt_equity", "Dette nette / capitaux propres", nd, (f"{_fmt(nd)} %" if nd is not None else "—"),
            ("na" if nd is None else ("good" if nd < 30 else ("neutral" if nd <= 70 else "bad"))), "risk",
            "Gearing net : dette financière nette de la trésorerie rapportée aux capitaux propres. Négatif = trésorerie nette (forte solidité).")
    lev_val = raw.get("loan_to_deposit_pct") if bank else raw.get("financial_autonomy_pct")
    if bank:
        add("loan_to_deposit", "Crédits / dépôts (banque)", lev_val, (f"{_fmt(lev_val)} %" if lev_val is not None else "—"),
            ("na" if lev_val is None else ("good" if 50 <= lev_val <= 85 else ("neutral" if lev_val < 100 else "bad"))), "risk",
            "Rapport entre crédits accordés et dépôts collectés : mesure la liquidité structurelle et l'autonomie de financement de la banque.")
    else:
        add("financial_autonomy", "Autonomie financière", lev_val, (f"{_fmt(lev_val)} %" if lev_val is not None else "—"),
            ("na" if lev_val is None else ("good" if lev_val >= 35 else ("neutral" if lev_val >= 20 else "bad"))), "risk",
            "Capitaux propres / total du bilan : part des actifs financée par les fonds propres (marge de sécurité en cas de choc).")
    vol_ann = raw.get("volatility_annual_pct")
    add("volatility", "Volatilité annuelle", vol_ann, (f"{_fmt(vol_ann)} %" if vol_ann is not None else "—"),
        ("na" if vol_ann is None else ("good" if vol_ann <= 25 else ("neutral" if vol_ann <= 40 else "bad"))), "risk",
        "Volatilité annualisée des rendements quotidiens. Plus elle est élevée, plus le cours peut subir de fortes variations.")
    beta = raw.get("beta")
    add("beta", "Bêta (sensibilité au marché)", beta, (f"{_fmt(beta, 2)}" if beta is not None else "—"),
        ("na" if beta is None else ("good" if beta <= 0.9 else ("neutral" if beta <= 1.25 else "bad"))), "risk",
        "Sensibilité du titre aux variations du marché BRVM : bêta < 1 = moins volatile que le marché, bêta > 1,25 = plus nerveux.")

    return items


# ---------------------------------------------------------------------------
# Dividend detail
# ---------------------------------------------------------------------------
def normalize_dps_on_price_basis(dps_raw: float | None, published_yield_pct: float | None, ref_price: float | None) -> float | None:
    """Put a source DPS on the same split-adjusted per-share basis as ref_price.

    Some sources show pre-split nominal DPS in the amount cell while computing
    yield on the post-split price (e.g. SNTS DPS cell "1 740" vs yield "4,36 %"
    at a 3 990 FCFA post-split price). Only rescale when the discrepancy matches
    an integer split factor, otherwise align DPS with yield × price."""
    if dps_raw is None or dps_raw <= 0:
        return dps_raw
    if not ref_price or ref_price <= 0 or not published_yield_pct or published_yield_pct <= 0:
        return dps_raw
    implied_y = dps_raw / ref_price * 100.0
    ratio = implied_y / published_yield_pct
    if 0.8 <= ratio <= 1.25:
        return dps_raw
    nearest = round(ratio)
    if nearest >= 2 and abs(ratio - nearest) / nearest < 0.10:
        return dps_raw / nearest
    if 0 < ratio < 0.5:
        inv = round(1.0 / ratio)
        if inv >= 2 and abs((1.0 / ratio) - inv) / inv < 0.10:
            return dps_raw * inv
    return ref_price * published_yield_pct / 100.0


def _build_dividend_detail(raw: dict[str, Any], dividend_info: dict | None, symbol: str) -> dict[str, Any]:
    dseq = raw.get("dividend_series") or {}
    dvals = {y: v for y, v in dseq.items() if v is not None}
    y_last = max(dvals) if dvals else (raw.get("div_year"))
    last_amount = raw.get("dividend")
    history = []
    for y in sorted(dvals, reverse=True)[:6]:
        history.append({
            "year": y,
            "amount": round(dvals[y], 2),
            "yield_pct": round(dvals[y] / raw["price"] * 100.0, 2) if raw.get("price") else None,
        })
    # Also include historical yields from Sika's dividend_history when available
    div_yields_hist = raw.get("dividend_history_yield") or {}
    y_list = [div_yields_hist[y] for y in sorted(div_yields_hist, reverse=True)[:5]]
    avg_yield_5y = (sum(y_list) / len(y_list)) if y_list else None

    ex_date = None
    payment_date = None
    yield_at_announce = None
    yield_at_ex = None
    if isinstance(dividend_info, dict):
        ex_date = dividend_info.get("ex_dividende") or None
        payment_date = dividend_info.get("date_paiement") or None
        yield_at_announce = _num(dividend_info.get("rendement"))
        div_amt_ann = normalize_dps_on_price_basis(_num(dividend_info.get("dividende")), yield_at_announce, raw.get("price"))
        if yield_at_announce is None and div_amt_ann and raw.get("price"):
            yield_at_announce = round(div_amt_ann / raw["price"] * 100.0, 2)
        # Yield at ex-dividend close from local price CSV (no live fetch)
        ex_iso = _parse_any_date_to_iso(ex_date)
        if ex_iso and div_amt_ann and raw.get("price"):
            try:
                ex_d = date.fromisoformat(ex_iso)
                rows = load_series(symbol, fetch_if_missing=False)
                past = [r for r in rows if r["date"] <= ex_d and r.get("price")]
                if past and past[-1]["price"] > 0:
                    yield_at_ex = round(div_amt_ann / past[-1]["price"] * 100.0, 2)
            except Exception:
                pass

    years_sorted = sorted(dvals)
    cuts = sum(1 for i in range(1, len(years_sorted)) if dvals[years_sorted[i]] < dvals[years_sorted[i - 1]] * 0.95)

    # Projected next dividend (explicit conservative estimate, never presented as fact)
    proj_amount = None
    proj_yield = None
    if last_amount and last_amount > 0:
        g_est = raw.get("div_cagr3")
        if g_est is None:
            g_est = 0.03
        g_est = _clamp(g_est, -0.05, 0.06)
        proj_amount = round(last_amount * (1.0 + g_est), 2)
        proj_yield = round(proj_amount / raw["price"] * 100.0, 2) if raw.get("price") else None

    return {
        "fiscal_year": raw.get("div_year") or y_last,
        "last_amount": round(last_amount, 2) if last_amount is not None else None,
        "ex_date": ex_date,
        "payment_date": payment_date,
        "yield_current_pct": round(raw["dividend_yield_pct"], 2) if raw.get("dividend_yield_pct") is not None else None,
        "yield_at_announcement_pct": round(yield_at_announce, 2) if yield_at_announce is not None else None,
        "yield_at_ex_date_pct": yield_at_ex,
        "avg_yield_5y_pct": round(avg_yield_5y, 2) if avg_yield_5y is not None else None,
        "payout_ratio_pct": round(raw["payout_ratio_pct"], 2) if raw.get("payout_ratio_pct") is not None else None,
        "cagr_3y_pct": round(raw["div_cagr3"] * 100.0, 2) if raw.get("div_cagr3") is not None else None,
        "never_cut": (cuts == 0 and len(years_sorted) >= 3) if years_sorted else None,
        "years_in_history": len(years_sorted),
        "history": history,
        "projected_next": {
            "label": "Estimation prochain dividende (modèle, non officiel)",
            "amount": proj_amount,
            "yield_pct": proj_yield,
        } if proj_amount is not None else None,
    }


def _parse_any_date_to_iso(s: Any) -> str | None:
    if not s:
        return None
    raw = str(s).strip()
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        pass
    months = {
        "jan": 1, "fév": 2, "fev": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6,
        "juil": 7, "aoû": 8, "aou": 8, "sep": 9, "oct": 10, "nov": 11, "déc": 12, "dec": 12,
    }
    import re
    m = re.search(r"(\d{1,2})\s+([A-Za-zéûàô]+)\.?\s+(\d{4})", raw, re.I)
    if m:
        mo = months.get(m.group(2).lower()[:3]) or months.get(m.group(2).lower())
        if mo:
            return f"{int(m.group(3)):04d}-{mo:02d}-{int(m.group(1)):02d}"
    m2 = re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", raw)
    if m2:
        return f"{int(m2.group(3)):04d}-{int(m2.group(2)):02d}-{int(m2.group(1)):02d}"
    return None


# ---------------------------------------------------------------------------
# Financial statements table payload for UI
# ---------------------------------------------------------------------------
_INCOME_DISPLAY_ORDER = [
    ("revenue", "Chiffre d'affaires", "money", "income_statement"),
    ("revenue_growth_pct", "Croissance du CA", "pct", "income_statement"),
    ("ebit", "Résultat d'exploitation", "money", "income_statement"),
    ("ebitda", "EBITDA", "money", "income_statement"),
    ("net_income", "Résultat net", "money", "income_statement"),
    ("net_income_growth_pct", "Croissance du résultat net", "pct", "income_statement"),
    ("eps", "BPA", "per_share", "ratios"),
    ("dividend", "Dividende par action", "per_share", "income_statement"),
    ("operating_margin_pct", "Marge opérationnelle", "pct", "ratios"),
    ("net_margin_pct", "Marge nette", "pct", "ratios"),
]

_BALANCE_DISPLAY_ORDER = [
    ("equity", "Capitaux propres", "money", "balance_sheet"),
    ("net_debt", "Dette nette", "money", "balance_sheet"),
    ("cash", "Trésorerie", "money", "balance_sheet"),
    ("customer_deposits", "Dépôts clientèle", "money", "balance_sheet"),
    ("customer_loans", "Crédits clientèle", "money", "balance_sheet"),
    ("total_assets", "Total bilan", "money", "balance_sheet"),
    ("net_debt_to_equity_pct", "Endettement net / capitaux propres", "pct", "ratios"),
    ("financial_autonomy_pct", "Autonomie financière", "pct", "ratios"),
    ("loan_to_deposit_pct", "Crédits / dépôts", "pct", "ratios"),
    ("cost_to_income_pct", "Coefficient d'exploitation", "pct", "ratios"),
    ("solvency_pct", "Ratio de solvabilité", "pct", "ratios"),
]


def financial_statements_payload(symbol: str, fin: dict | None = None, fiche: dict | None = None) -> dict[str, Any]:
    """Clean financial statement tables for the app (Année / MFCFA / % / FCFA)."""
    sym = (symbol or "").strip().upper()
    fin = fin if fin is not None else load_financials(sym)
    fiche = fiche if fiche is not None else load_company_details(sym)
    has_fin = bool(fin and fin.get("income_statement") and fin["income_statement"].get("metrics"))

    def build_rows(order, default_unit):
        out = []
        if has_fin:
            years = list(fin.get("income_statement", {}).get("years") or [])
            for yb in (fin.get("balance_sheet", {}).get("years") or [], fin.get("ratios", {}).get("years") or []):
                for y in yb:
                    if y not in years:
                        years.append(y)
            years = sorted(years)
        else:
            years = sorted((_perf_values((fiche or {}).get("performance"), "chiffre_affaires").keys() |
                           _perf_values((fiche or {}).get("performance"), "resultat_net").keys()) or [])
            years = [str(y) for y in years]

        for key, label, kind, block_name in order:
            vals: dict[str, Any] = {}
            if has_fin:
                block = fin.get(block_name) or {}
                m = (block.get("metrics") or {}).get(key)
                if m and m.get("values"):
                    for yr in years:
                        v = m["values"].get(yr)
                        vals[yr] = v if isinstance(v, (int, float)) else None
            else:
                perf = (fiche or {}).get("performance") or {}
                fallback_map = {
                    "revenue": "chiffre_affaires",
                    "revenue_growth_pct": "croissance_ca",
                    "net_income": "resultat_net",
                    "net_income_growth_pct": "croissance_rn",
                    "eps": "bnpa",
                    "dividend": "dividende",
                    "per": "per",
                }
                fk = fallback_map.get(key)
                if fk:
                    # Only use raw perf values here; split normalization is applied in valuation detail.
                    for yr, v in (perf.get(fk) or {}).items():
                        ystr = str(yr).strip()[:4]
                        vals[ystr] = _num(v)
            if not years:
                years_dyn = sorted(vals.keys())
            else:
                years_dyn = years
            if any(v is not None for v in vals.values()):
                out.append({
                    "key": key, "label": label, "kind": kind,
                    "unit": ("MFCFA" if kind == "money" else ("%" if kind == "pct" else ("FCFA" if kind == "per_share" else ""))),
                    "values": {y: vals.get(y) for y in years_dyn},
                })
        if has_fin:
            all_years = sorted({y for r in out for y in r["values"].keys()})
        else:
            all_years = sorted({y for r in out for y in r["values"].keys()})
        return all_years, out

    inc_years, income_rows = build_rows(_INCOME_DISPLAY_ORDER, "MFCFA")
    bal_years, balance_rows = build_rows(_BALANCE_DISPLAY_ORDER, "MFCFA")
    # Use common year axis per table (years that appear in rows)
    return {
        "symbol": sym,
        "unit": "MFCFA",
        "has_balance_sheet": bool(balance_rows and has_fin),
        "source_detail": "pro.sikafinance.com" if has_fin else "fiche_societe",
        "income_statement": {"years": inc_years, "rows": income_rows},
        "balance_sheet": {"years": bal_years, "rows": balance_rows},
        "fetched_at": (fin or {}).get("fetched_at") if has_fin else None,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _build_valuation_pack(symbol: str, dividend_info: dict | None = None) -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    ctx = get_context()
    names = get_symbol_to_name()
    raw = ctx.get("raw", {}).get(sym)
    if raw is None:
        return {
            "symbol": sym,
            "company_name": names.get(sym) or sym,
            "error": f"{sym} n'est pas un symbole BRVM coté ou aucune donnée disponible.",
            "fair_value": None, "upside_pct": None, "label": "Indisponible",
        }
    fv = compute_fair_value(raw, ctx)
    mult = _build_multiples(raw, ctx)
    indicators = _build_key_indicators(raw, fv, mult)
    good_n = sum(1 for i in indicators if i["status"] == "good")
    neu_n = sum(1 for i in indicators if i["status"] == "neutral")
    bad_n = sum(1 for i in indicators if i["status"] == "bad")
    rated = good_n + neu_n + bad_n
    health_score = round((good_n + 0.5 * neu_n) / rated * 100.0, 1) if rated else None
    if health_score is None:
        health_label = "Données insuffisantes"
    elif health_score >= 65:
        health_label = "Fondamentaux solides"
    elif health_score >= 45:
        health_label = "Fondamentaux mitigés"
    else:
        health_label = "Fondamentaux fragiles"

    div_detail = _build_dividend_detail(raw, dividend_info, sym)
    fs = financial_statements_payload(sym)

    # Multiples-specific explanatory notes / red flags for investor quick scan
    red_flags: list[str] = []
    green_flags: list[str] = []
    if raw.get("eps") is not None and raw["eps"] <= 0:
        red_flags.append("Société déficitaire sur le dernier exercice (BPA ≤ 0).")
    if raw.get("roe_pct") is not None and raw["roe_pct"] >= 18:
        green_flags.append(f"ROE élevé ({_fmt(raw['roe_pct'])} %) : forte rentabilité des capitaux propres.")
    if raw.get("net_debt_to_equity_pct") is not None and raw["net_debt_to_equity_pct"] < 0:
        green_flags.append("Trésorerie nette positive (dette nette inférieure à la trésorerie).")
    if raw.get("net_debt_to_equity_pct") is not None and raw["net_debt_to_equity_pct"] > 100:
        red_flags.append("Endettement net supérieur à 100 % des capitaux propres.")
    if raw.get("payout_ratio_pct") is not None and raw["payout_ratio_pct"] > 90:
        red_flags.append("Distribution de dividendes supérieure à 90 % du bénéfice (payout tendu).")
    if div_detail.get("never_cut"):
        green_flags.append("Dividende par action jamais réduit sur l'historique disponible.")
    if fv.get("upside_pct") is not None and fv["upside_pct"] >= 20 and fv["confidence"] != "limitée":
        green_flags.append(f"Décote théorique de {upside_display(fv['upside_pct'])} par rapport à la juste valeur estimée.")
    if fv.get("upside_pct") is not None and fv["upside_pct"] <= -20:
        red_flags.append(f"Cours supérieur de {upside_display(abs(fv['upside_pct']))} à la juste valeur estimée.")

    # Quant / market risk block (Sika quant preferred, local fallbacks otherwise)
    qfin = raw.get("quant") or {}
    quant_block = {
        "beta": qfin.get("beta") if qfin.get("beta") is not None else raw.get("beta"),
        "correlation_pct": qfin.get("correlation_pct"),
        "volatility_annual_pct": qfin.get("volatility_annual_pct") if qfin.get("volatility_annual_pct") is not None else raw.get("volatility_annual_pct"),
        "alpha_pct": qfin.get("alpha_pct"),
        "relative_strength_pct": qfin.get("relative_strength_pct"),
        "source": "sika_quant" if qfin else "local",
        "as_of": qfin.get("date"),
    }

    return {
        "symbol": sym,
        "company_name": names.get(sym) or fs.get("company_name") or sym,
        "sector": raw.get("sector_name"),
        "is_bank": bool(raw.get("is_bank")),
        "price": fv.get("price"),
        "price_date": expected_data_date().isoformat(),
        "market_note": market_note(),
        "fair_value": fv.get("fair_value"),
        "fair_value_low": fv.get("fair_value_low"),
        "fair_value_high": fv.get("fair_value_high"),
        "upside_pct": fv.get("upside_pct"),
        "margin_of_safety_pct": fv.get("margin_of_safety_pct"),
        "label": fv.get("label"),
        "zone": fv.get("zone"),
        "gauge_position": fv.get("gauge_position"),
        "cost_of_equity_pct": fv.get("cost_of_equity_pct"),
        "confidence": fv.get("confidence"),
        "methods": fv.get("methods") or [],
        "multiples": mult,
        "sector_comparison": ctx.get("sector_tables", {}).get(sym, []),
        "key_indicators": indicators,
        "health_summary": {
            "score_pct": health_score,
            "label": health_label,
            "good": good_n, "neutral": neu_n, "bad": bad_n, "rated": rated,
        },
        "green_flags": green_flags,
        "red_flags": red_flags,
        "dividend_detail": div_detail,
        "guru": _safe_guru(sym, raw, mult, fv.get("upside_pct")),
        "financials": fs,
        "quant": quant_block,
        "data_warnings": fv.get("warnings") or [],
        "tooltips": {
            "valuation": (
                "La juste valeur est une estimation fondamentale, pas un objectif garanti. Notre modèle combine trois méthodes : "
                "(1) dividendes actualisés (Gordon DDM + capitalisation au rendement cible du secteur), "
                "(2) bénéfice par action × PER justifié (médianes secteur/historique plafonnées par la croissance), "
                "(3) PBR justifié par le ROE (formule de Gordon (ROE − g) / (ke − g)). "
                "Le coût du capital (ke) dépend du taux sans risque UEMOA, du bêta et de la prime de risque actions. "
                "Chaque méthode et son poids sont affichés pour que vous puissiez vérifier le raisonnement."
            ),
            "sector_comparison": (
                "Compare le titre aux sociétés de son secteur sur la BRVM. Médiane = valeur centrale du secteur ; "
                "Rang 1 = meilleure position selon la nature de l'indicateur (PER le plus bas, ROE le plus haut…). "
                "Le vert signale une position meilleure que la médiane, le rouge une position moins bonne."
            ),
            "key_indicators": (
                "Chaque indicateur est comparé à un repère de bonne santé financière : "
                "vert (✓ C'est bon), gris (✓ C'est neutre), rouge (✕ C'est mauvais). Touchez l'icône (i) d'une ligne "
                "pour lire sa définition et son seuil."
            ),
            "dividends": (
                "Le dividende par action provient des comptes publiés (ajusté des fractionnements d'actions). "
                "Les dates ex-dividende et de paiement viennent des avis officiels publiés. "
                "L'estimation du prochain dividende est une projection mathématique indicative, jamais une annonce officielle."
            ),
            "finances": (
                "Comptes annuels consolidés publiés (unités monétaires en millions de FCFA, MFCFA). "
                "Les ratios en % et le BPA/dividende par action en FCFA sont affichés dans leur unité propre. "
                "Les données bancaires incluent des ratios spécifiques (coefficient d'exploitation, solvabilité, crédits/dépôts)."
            ),
        },
        "as_of": date.today().isoformat(),
        "error": None,
    }


def _safe_guru(symbol: str, raw: dict[str, Any], mult: dict[str, Any], upside_pct: float | None) -> dict[str, Any]:
    try:
        from app.services.guru import guru_scorecards_for

        fin = load_financials(symbol)
        sec_per = mult.get("per_sector_median") or mult.get("per_market_median")
        sec_y = mult.get("dividend_yield_sector_median_pct")
        if sec_y is None:
            sec_y = (_context_market_yield_median())
        return guru_scorecards_for(
            symbol, raw, fin,
            upside_pct=upside_pct,
            sector_per_median=sec_per,
            sector_yield_median=sec_y,
        )
    except Exception as e:
        logger.debug("Guru scorecards failed for %s: %s", symbol, e)
        return {"symbol": symbol, "strategies": [], "error": "unavailable"}


def _context_market_yield_median() -> float | None:
    try:
        return (get_context().get("market_medians") or {}).get("dividend_yield_pct")
    except Exception:
        return None


def upside_display(up: float | None) -> str:
    if up is None:
        return "—"
    return f"{up:.1f} %".replace(".", ",")


def valuation_for_symbol(symbol: str, dividend_info: dict | None = None) -> dict[str, Any]:
    """Full cached valuation pack for one symbol (TTL-cached in memory)."""
    sym = (symbol or "").strip().upper()
    now = time.monotonic()
    ttl = float(getattr(config, "VALUATION_CACHE_TTL_SECONDS", CACHE_TTL_SEC) or 300.0)
    if dividend_info is None:
        with _lock:
            hit = _symbol_cache.get(sym)
            if hit and now - hit[0] < ttl:
                return hit[1]
    pack = _build_valuation_pack(sym, dividend_info=dividend_info)
    if dividend_info is None:
        with _lock:
            _symbol_cache[sym] = (now, pack)
    return pack


def _brief_from_pack(pack: dict[str, Any]) -> dict[str, Any]:
    mult = pack.get("multiples") or {}
    hs = pack.get("health_summary") or {}
    return {
        "symbol": pack.get("symbol"),
        "name": pack.get("company_name"),
        "sector": pack.get("sector"),
        "price": pack.get("price"),
        "fair_value": pack.get("fair_value"),
        "fair_value_low": pack.get("fair_value_low"),
        "fair_value_high": pack.get("fair_value_high"),
        "upside_pct": pack.get("upside_pct"),
        "label": pack.get("label"),
        "zone": pack.get("zone"),
        "gauge_position": pack.get("gauge_position"),
        "confidence": pack.get("confidence"),
        "per": mult.get("per"),
        "per_sector_median": mult.get("per_sector_median"),
        "pbr": mult.get("pbr"),
        "dividend_yield_pct": mult.get("dividend_yield_pct"),
        "roe_pct": mult.get("roe_pct"),
        "health_score_pct": hs.get("score_pct"),
    }


def valuation_screen(
    sort: str = "upside",
    filter_: str = "all",
    sector: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Market-wide valuation screener (all symbols from local caches, sorted).

    sort: upside | per | pbr | yield | roe | health | dividend_growth
    filter_: all | undervalued | overvalued | high_yield
    """
    ctx = get_context()
    rows = []
    for sym in sorted(ctx.get("raw", {}).keys()):
        pack = valuation_for_symbol(sym)
        b = _brief_from_pack(pack)
        if b.get("fair_value") is None:
            continue
        rows.append(b)

    sec_filter = (sector or "").strip().upper()
    if sec_filter:
        rows = [r for r in rows if (r.get("sector") or "").upper().find(sec_filter) >= 0]

    if filter_ == "undervalued":
        rows = [r for r in rows if (r.get("upside_pct") or 0) > 0 and r.get("label") in ("Sous-évaluée", "Plutôt sous-évaluée")]
    elif filter_ == "overvalued":
        rows = [r for r in rows if (r.get("upside_pct") or 0) < 0 and r.get("label") in ("Surévaluée", "Plutôt surévaluée")]
    elif filter_ == "high_yield":
        rows = [r for r in rows if (r.get("dividend_yield_pct") or 0) >= 4.0]

    def skey(r: dict[str, Any]):
        if sort == "per":
            v = r.get("per")
            return (0, v) if v is not None and v > 0 else (1, 0.0)
        if sort == "pbr":
            v = r.get("pbr")
            return (0, v) if v is not None and v > 0 else (1, 0.0)
        if sort == "yield":
            return (0, -(r.get("dividend_yield_pct") or 0))
        if sort == "roe":
            return (0, -(r.get("roe_pct") or -999))
        if sort == "health":
            return (0, -(r.get("health_score_pct") or 0))
        if sort == "dividend_growth":
            return (0, -(r.get("dividend_yield_pct") or 0))
        # default upside descending
        return (0, -(r.get("upside_pct") if r.get("upside_pct") is not None else -9999))

    rows.sort(key=skey)
    if filter_ == "overvalued" and sort == "upside":
        # Most overvalued first (largest negative upside at top of list)
        rows.sort(key=lambda r: (r.get("upside_pct") if r.get("upside_pct") is not None else 9999.0))
    total = len(rows)
    if limit is not None and limit > 0:
        rows = rows[:limit]
    return {
        "as_of": date.today().isoformat(),
        "price_date": expected_data_date().isoformat(),
        "sort": sort,
        "filter": filter_,
        "total": total,
        "count": len(rows),
        "items": rows,
    }


def valuation_briefs_for_symbols(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Compact valuation briefs for a list of symbols (e.g. watchlist)."""
    out: dict[str, dict[str, Any]] = {}
    ctx = get_context()
    if not ctx.get("raw"):
        return out
    for sym in symbols:
        s = (sym or "").strip().upper()
        if s in ctx["raw"]:
            out[s] = _brief_from_pack(valuation_for_symbol(s))
    return out
