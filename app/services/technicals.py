"""Deterministic technical analysis from local OHLCV price series.

Computes 15 moving averages, 12 oscillators (+ ATR volatility reference) and
three 5-zone summary gauges (Résumé, Moyennes mobiles, Oscillateurs) with no
network calls. Used by the mobile API, the AI valuation/technical tools and
technical alert rules.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any

from app.utils._data import load_series

logger = logging.getLogger(__name__)

_CACHE_TTL_SEC = 300.0
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Pure math series helpers
# ---------------------------------------------------------------------------
def sma_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0:
        return out
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= period:
            running -= values[i - period]
        if i >= period - 1:
            out[i] = running / period
    return out


def ema_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _wma_last(values: list[float], period: int) -> float | None:
    if period <= 0 or len(values) < period:
        return None
    seg = values[-period:]
    denom = period * (period + 1) / 2.0
    return sum((i + 1) * v for i, v in enumerate(seg)) / denom


def rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if period <= 0 or len(closes) <= period:
        return out
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        avg_gain += max(d, 0.0) / period
        avg_loss += max(-d, 0.0) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss) if avg_gain > 0 else 50.0
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(d, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-d, 0.0)) / period
        if avg_loss == 0:
            out[i] = 100.0 if avg_gain > 0 else 50.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - 100.0 / (1.0 + rs)
    return out


def atr_series(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period or period <= 0:
        return out
    trs: list[float] = [0.0]
    for i in range(1, n):
        h, l, pc = highs[i], lows[i], closes[i - 1]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[1:period + 1]) / period
    out[period] = atr
    for i in range(period + 1, n):
        atr = (atr * (period - 1) + trs[i]) / period
        out[i] = atr
    return out


def _macd_series(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[list[float | None], list[float | None]]:
    ef = ema_series(closes, fast)
    es = ema_series(closes, slow)
    macd: list[float | None] = [None] * len(closes)
    for i in range(len(closes)):
        if ef[i] is not None and es[i] is not None:
            macd[i] = ef[i] - es[i]
    first_valid = next((i for i, v in enumerate(macd) if v is not None), None)
    signal_out: list[float | None] = [None] * len(closes)
    if first_valid is None:
        return macd, signal_out
    compact = [v for v in macd if v is not None]
    sig_compact = ema_series(compact, signal)
    for idx, val in enumerate(sig_compact):
        signal_out[first_valid + idx] = val
    return macd, signal_out


def _fmt_fr(x: float, decimals: int = 2) -> str:
    return f"{x:.{decimals}f}".replace(".", ",")


def _gauge_block(up: int, down: int, neutral: int, label_override: str | None = None, score_override: float | None = None) -> dict[str, Any]:
    total = up + down + neutral
    score = score_override if score_override is not None else ((up - down) / total if total else 0.0)
    score = max(-1.0, min(1.0, score))
    pos = (score + 1.0) / 2.0
    if label_override is not None:
        label = label_override
    elif pos < 0.2:
        label = "Fortement baissier"
    elif pos < 0.4:
        label = "Baissier"
    elif pos < 0.6:
        label = "Neutre"
    elif pos < 0.8:
        label = "Haussier"
    else:
        label = "Fortement haussier"
    return {
        "label": label,
        "position": round(pos, 4),
        "score": round(score, 4),
        "up": up,
        "down": down,
        "neutral": neutral,
        "total": total,
    }


def _counts(items: list[dict[str, Any]]) -> tuple[int, int, int]:
    up = sum(1 for it in items if it.get("action") == "Haussier")
    down = sum(1 for it in items if it.get("action") == "Baissier")
    neutral = sum(1 for it in items if it.get("action") == "Neutre")
    return up, down, neutral


def technical_analysis_for_series(rows: list[dict[str, Any]], symbol: str = "") -> dict[str, Any]:
    """Pure computation of technical indicators on OHLCV rows (never raises)."""
    clean = [r for r in (rows or []) if r.get("price") is not None and (r.get("price") or 0) > 0]
    sym = (symbol or "").strip().upper()
    if len(clean) < 2:
        return {
            "symbol": sym,
            "error": "Historique insuffisant pour l'analyse technique.",
            "as_of": None,
            "price": None,
            "gauges": {},
            "moving_averages": [],
            "oscillators": [],
            "stats": {},
        }

    closes = [float(r["price"]) for r in clean]
    highs = [float(r["high"]) if r.get("high") is not None else float(r["price"]) for r in clean]
    lows = [float(r["low"]) if r.get("low") is not None else float(r["price"]) for r in clean]
    vols = [float(r["volume"]) if r.get("volume") is not None else 0.0 for r in clean]
    price = closes[-1]
    last_date = clean[-1]["date"]
    as_of = last_date.isoformat() if hasattr(last_date, "isoformat") else str(last_date)[:10]

    # --- 15 moving averages ---
    ma_items: list[dict[str, Any]] = []

    def add_ma(key: str, label: str, value: float | None) -> None:
        if value is None or value <= 0:
            ma_items.append({"key": key, "label": label, "value": None, "action": "Indisponible"})
            return
        rel = (price - value) / value
        action = "Haussier" if rel > 0.0005 else ("Baissier" if rel < -0.0005 else "Neutre")
        ma_items.append({"key": key, "label": label, "value": round(value, 2), "action": action})

    for p in (10, 20, 30, 50, 100, 200):
        ema_v = ema_series(closes, p)[-1]
        sma_v = sma_series(closes, p)[-1]
        add_ma(f"ema_{p}", f"Moy. mobile expo. ({p})", ema_v)
        add_ma(f"sma_{p}", f"Moy. mobile simple ({p})", sma_v)

    # VWMA(20)
    vwma = None
    if len(closes) >= 20 and sum(vols[-20:]) > 0:
        vwma = sum(closes[-20:][i] * vols[-20:][i] for i in range(20)) / sum(vols[-20:])
    add_ma("vwma_20", "Moy. pondérée par le volume (20)", vwma)

    # Hull MA (9) = WMA(2*WMA(4) - WMA(9), round(sqrt(9))=3)
    hull_val = None
    if len(closes) >= 9:
        diff_series: list[float] = []
        for i in range(len(closes) - 9, len(closes)):
            w2 = _wma_last(closes[: i + 1], 4)
            w1 = _wma_last(closes[: i + 1], 9)
            if w2 is not None and w1 is not None:
                diff_series.append(2.0 * w2 - w1)
        if len(diff_series) >= 3:
            hull_val = _wma_last(diff_series, 3)
    add_ma("hull_9", "Moy. mobile de Hull (9)", hull_val)

    # Ichimoku base (Kijun-sen): (HH26 + LL26)/2
    kijun = (max(highs[-26:]) + min(lows[-26:])) / 2.0 if len(closes) >= 26 else None
    add_ma("ichimoku_base", "Ichimoku, ligne de base (9, 26, 52, 26)", kijun)

    # --- 12 oscillators (+ ATR reference) ---
    osc_items: list[dict[str, Any]] = []

    def add_osc(key: str, label: str, value: float | None, action: str, display: str | None = None, extra: dict | None = None) -> None:
        item: dict[str, Any] = {
            "key": key,
            "label": label,
            "value": round(value, 2) if value is not None else None,
            "action": action if value is not None else "Indisponible",
            "display": display,
        }
        if extra:
            item.update(extra)
        osc_items.append(item)

    rsi_s = rsi_series(closes, 14)
    rsi_v = rsi_s[-1]
    rsi_action = "Neutre" if rsi_v is None else ("Haussier" if rsi_v < 30 else ("Baissier" if rsi_v > 70 else "Neutre"))
    add_osc("rsi_14", "RSI (14)", rsi_v, rsi_action)

    # Stochastique (14, 3, 3)
    stoch_k: list[float | None] = []
    for i in range(len(closes)):
        if i < 13:
            stoch_k.append(None)
        else:
            hh, ll = max(highs[i - 13:i + 1]), min(lows[i - 13:i + 1])
            stoch_k.append(50.0 if hh == ll else (closes[i] - ll) / (hh - ll) * 100.0)
    stoch_vals = [v for v in stoch_k if v is not None]
    stoch_sma = sma_series(stoch_vals, 3)
    stoch_v = stoch_sma[-1]
    stoch_act = "Neutre" if stoch_v is None else ("Haussier" if stoch_v < 20 else ("Baissier" if stoch_v > 80 else "Neutre"))
    add_osc("stoch", "Stochastique (14, 3, 3)", stoch_v, stoch_act)

    # CCI (20)
    tp = [(highs[i] + lows[i] + closes[i]) / 3.0 for i in range(len(closes))]
    cci_v = None
    if len(tp) >= 20:
        seg = tp[-20:]
        m = sum(seg) / 20.0
        md = sum(abs(x - m) for x in seg) / 20.0
        cci_v = (tp[-1] - m) / (0.015 * md) if md > 0 else 0.0
    cci_act = "Neutre" if cci_v is None else ("Haussier" if cci_v < -100 else ("Baissier" if cci_v > 100 else "Neutre"))
    add_osc("cci_20", "CCI (20)", cci_v, cci_act)

    # ADX (14) + DMI direction
    adx_v, plus_di, minus_di = _compute_adx(highs, lows, closes, 14)
    adx_act = "Neutre"
    if adx_v is not None and plus_di is not None and minus_di is not None:
        adx_act = "Haussier" if plus_di > minus_di else ("Baissier" if minus_di > plus_di else "Neutre")
    add_osc("adx_14", "ADX (14)", adx_v, adx_act, extra={"plus_di": round(plus_di, 2) if plus_di is not None else None, "minus_di": round(minus_di, 2) if minus_di is not None else None})

    # Awesome Oscillator: SMA5(median) - SMA34(median)
    median_p = [(highs[i] + lows[i]) / 2.0 for i in range(len(closes))]
    ao_v = ao_prev = None
    if len(median_p) >= 35:
        ao_s = sma_series(median_p, 5)
        al_s = sma_series(median_p, 34)
        if ao_s[-1] is not None and al_s[-1] is not None and ao_s[-2] is not None and al_s[-2] is not None:
            ao_v = ao_s[-1] - al_s[-1]
            ao_prev = ao_s[-2] - al_s[-2]
    ao_act = "Neutre" if (ao_v is None or ao_prev is None) else ("Haussier" if ao_v > ao_prev else ("Baissier" if ao_v < ao_prev else "Neutre"))
    add_osc("awesome", "Awesome Oscillator", ao_v, ao_act)

    # Momentum (10): C - C[10]; signal by slope of momentum
    mom_v = mom_prev = None
    if len(closes) >= 12:
        mom_v = closes[-1] - closes[-11]
        mom_prev = closes[-2] - closes[-12]
    mom_act = "Neutre" if (mom_v is None or mom_prev is None) else ("Haussier" if mom_v > mom_prev else ("Baissier" if mom_v < mom_prev else "Neutre"))
    add_osc("momentum_10", "Momentum (10)", mom_v, mom_act)

    # MACD (12, 26)
    macd_s, sig_s = _macd_series(closes)
    macd_v, sig_v = macd_s[-1], sig_s[-1]
    macd_act = "Neutre" if (macd_v is None or sig_v is None) else ("Haussier" if macd_v > sig_v else ("Baissier" if macd_v < sig_v else "Neutre"))
    add_osc("macd", "MACD (12, 26)", macd_v, macd_act, extra={"signal": round(sig_v, 2) if sig_v is not None else None})

    # Stoch RSI (3, 3, 14, 14)
    rsi_vals = [v for v in rsi_s if v is not None]
    stoch_rsi_v = None
    if len(rsi_vals) >= 17:
        k_list: list[float] = []
        for i in range(len(rsi_vals) - 3, len(rsi_vals)):
            win = rsi_vals[i - 13:i + 1]
            lo_r, hi_r = min(win), max(win)
            k_list.append(50.0 if hi_r == lo_r else (rsi_vals[i] - lo_r) / (hi_r - lo_r) * 100.0)
        stoch_rsi_v = sum(k_list) / len(k_list) if len(k_list) == 3 else None
    srsi_act = "Neutre" if stoch_rsi_v is None else ("Haussier" if stoch_rsi_v < 20 else ("Baissier" if stoch_rsi_v > 80 else "Neutre"))
    add_osc("stoch_rsi", "RSI stochastique (3, 3, 14, 14)", stoch_rsi_v, srsi_act)

    # Williams %R (14)
    wr_v = None
    if len(closes) >= 14:
        hh, ll = max(highs[-14:]), min(lows[-14:])
        wr_v = -50.0 if hh == ll else (hh - closes[-1]) / (hh - ll) * -100.0
    wr_act = "Neutre" if wr_v is None else ("Haussier" if wr_v < -80 else ("Baissier" if wr_v > -20 else "Neutre"))
    add_osc("williams_r", "Williams %R (14)", wr_v, wr_act)

    # Bull Bear Power (13)
    bbp_v = None
    ema13 = ema_series(closes, 13)[-1]
    if ema13 is not None:
        bbp_v = (highs[-1] - ema13) + (lows[-1] - ema13)
    bbp_act = "Neutre"
    if bbp_v is not None and price > 0:
        rel_bbp = bbp_v / price
        bbp_act = "Haussier" if rel_bbp > 0.005 else ("Baissier" if rel_bbp < -0.005 else "Neutre")
    add_osc("bull_bear_power", "Bull Bear Power (13)", bbp_v, bbp_act)

    # Ultimate Oscillator (7, 14, 28)
    uo_v = _ultimate_oscillator(highs, lows, closes)
    uo_act = "Neutre" if uo_v is None else ("Haussier" if uo_v < 30 else ("Baissier" if uo_v > 70 else "Neutre"))
    add_osc("ultimate", "Oscillateur ultime (7, 14, 28)", uo_v, uo_act)

    # ROC (12)
    roc_v = None
    if len(closes) >= 13 and closes[-13] > 0:
        roc_v = (closes[-1] / closes[-13] - 1.0) * 100.0
    roc_act = "Neutre" if roc_v is None else ("Haussier" if roc_v > 0.01 else ("Baissier" if roc_v < -0.01 else "Neutre"))
    add_osc("roc_12", "ROC (12)", roc_v, roc_act, display=(f"{_fmt_fr(roc_v)} %" if roc_v is not None else None))

    # ATR (14) — volatility reference, excluded from directional counts
    atr_s = atr_series(highs, lows, closes, 14)
    atr_abs = atr_s[-1]
    atr_pct = (atr_abs / price * 100.0) if (atr_abs is not None and price > 0) else None
    add_osc(
        "atr_14",
        "ATR (14)",
        atr_pct,
        "Volatilité",
        display=(f"{_fmt_fr(atr_pct)} % ({_fmt_fr(atr_abs)})" if (atr_pct is not None and atr_abs is not None) else None),
    )

    # --- Gauges ---
    ma_up, ma_down, ma_neu = _counts(ma_items)
    osc_up, osc_down, osc_neu = _counts(osc_items)
    ma_gauge = _gauge_block(ma_up, ma_down, ma_neu)
    osc_gauge = _gauge_block(osc_up, osc_down, osc_neu)
    total_dir = ma_up + ma_down + osc_up + osc_down
    tot_up = ma_up + osc_up
    tot_down = ma_down + osc_down
    tot_neu = ma_neu + osc_neu
    comb_score = ((ma_gauge["score"] + osc_gauge["score"]) / 2.0) if (ma_gauge["total"] and osc_gauge["total"]) else ma_gauge["score"] or osc_gauge["score"]
    summary_gauge = _gauge_block(tot_up, tot_down, tot_neu, score_override=comb_score)

    week = clean[-252:] if len(clean) > 252 else clean
    w_highs = [float(r["high"]) if r.get("high") is not None else float(r["price"]) for r in week]
    w_lows = [float(r["low"]) if r.get("low") is not None else float(r["price"]) for r in week]
    high52 = max(w_highs)
    low52 = min(w_lows)
    vols20 = [v for v in vols[-20:] if v is not None]
    avg_vol20 = sum(vols20) / len(vols20) if vols20 else None
    sma50 = sma_series(closes, 50)[-1]
    sma200 = sma_series(closes, 200)[-1]
    sma20 = sma_series(closes, 20)[-1]

    return {
        "symbol": sym,
        "error": None,
        "as_of": as_of,
        "price": price,
        "gauges": {"summary": summary_gauge, "moving_averages": ma_gauge, "oscillators": osc_gauge},
        "moving_averages": ma_items,
        "oscillators": osc_items,
        "stats": {
            "sma20": round(sma20, 2) if sma20 is not None else None,
            "sma50": round(sma50, 2) if sma50 is not None else None,
            "sma200": round(sma200, 2) if sma200 is not None else None,
            "rsi_14": round(rsi_v, 2) if rsi_v is not None else None,
            "atr_14": round(atr_abs, 2) if atr_abs is not None else None,
            "week_52_high": round(high52, 2),
            "week_52_low": round(low52, 2),
            "distance_to_52w_high_pct": round((price - high52) / high52 * 100.0, 2) if high52 > 0 else None,
            "distance_to_52w_low_pct": round((price - low52) / low52 * 100.0, 2) if low52 > 0 else None,
            "avg_volume_20d": round(avg_vol20, 1) if avg_vol20 is not None else None,
            "last_volume": vols[-1] if vols else None,
            "history_sessions": len(closes),
        },
    }


def _compute_adx(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> tuple[float | None, float | None, float | None]:
    n = len(closes)
    if n <= 2 * period:
        return None, None, None
    trs: list[float] = [0.0]
    pdm: list[float] = [0.0]
    mdm: list[float] = [0.0]
    for i in range(1, n):
        up_move = highs[i] - highs[i - 1]
        down_move = lows[i - 1] - lows[i]
        pdm.append(up_move if (up_move > down_move and up_move > 0) else 0.0)
        mdm.append(down_move if (down_move > up_move and down_move > 0) else 0.0)
        trs.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))

    # Wilder smoothing sums
    str_tr = sum(trs[1:period + 1])
    sp = sum(pdm[1:period + 1])
    sm = sum(mdm[1:period + 1])
    dxs: list[float] = []
    plus_di = minus_di = None
    for i in range(period + 1, n):
        str_tr = str_tr - (str_tr / period) + trs[i]
        sp = sp - (sp / period) + pdm[i]
        sm = sm - (sm / period) + mdm[i]
        plus_di = (sp / str_tr * 100.0) if str_tr > 0 else 0.0
        minus_di = (sm / str_tr * 100.0) if str_tr > 0 else 0.0
        denom = plus_di + minus_di
        dx = (abs(plus_di - minus_di) / denom * 100.0) if denom > 0 else 0.0
        dxs.append(dx)
    if len(dxs) < period:
        return None, plus_di, minus_di
    adx = sum(dxs[:period]) / period
    for dx in dxs[period:]:
        adx = (adx * (period - 1) + dx) / period
    return adx, plus_di, minus_di


def _ultimate_oscillator(highs: list[float], lows: list[float], closes: list[float]) -> float | None:
    n = len(closes)
    if n < 29:
        return None
    bps: list[float] = []
    trs: list[float] = []
    for i in range(1, n):
        tl = min(lows[i], closes[i - 1])
        th = max(highs[i], closes[i - 1])
        bps.append(closes[i] - tl)
        trs.append(th - tl)

    def avg(p: int) -> float:
        s_bp = sum(bps[-p:])
        s_tr = sum(trs[-p:])
        return s_bp / s_tr if s_tr > 0 else 0.5

    a7, a14, a28 = avg(7), avg(14), avg(28)
    raw = (4.0 * a7 + 2.0 * a14 + a28) / 7.0 * 100.0
    return max(0.0, min(100.0, raw))


def technical_indicators(symbol: str) -> dict[str, Any]:
    """Cached read from local CSVs (never triggers a live scrape)."""
    sym = (symbol or "").strip().upper()
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(sym)
        if hit and now - hit[0] < _CACHE_TTL_SEC:
            return hit[1]
    try:
        rows = load_series(sym, fetch_if_missing=False)
    except Exception as e:
        logger.debug("load_series failed in technical_indicators(%s): %s", sym, e)
        rows = []
    data = technical_analysis_for_series(rows, symbol=sym)
    with _cache_lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[sym] = (now, data)
    return data


def clear_technical_cache() -> None:
    with _cache_lock:
        _cache.clear()
