"""Offline unit tests for deterministic technical indicators & gauges."""
from __future__ import annotations

from datetime import date, timedelta

from app.services.technicals import technical_analysis_for_series, sma_series, ema_series, rsi_series


def _make_rows(n: int = 260, start: float = 1000.0, step: float = 2.0) -> list[dict]:
    out = []
    d0 = date(2025, 1, 1)
    for i in range(n):
        p = start + i * step
        out.append({
            "date": d0 + timedelta(days=i),
            "price": p,
            "open": p - 1.0,
            "high": p + 5.0,
            "low": p - 5.0,
            "volume": 1000.0 + (i % 7) * 50.0,
        })
    return out


def test_sma_ema_rsi_helpers():
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    s = sma_series(vals, 3)
    assert s[0] is None and s[1] is None and s[2] == 2.0 and s[-1] == 4.0
    e = ema_series(vals, 3)
    assert e[1] is None and e[2] == 2.0 and abs(e[3] - 3.0) < 1e-9
    up_rsi = rsi_series([float(i) for i in range(1, 40)], 14)[-1]
    assert up_rsi == 100.0


def test_gauges_and_ma_table_on_uptrend():
    res = technical_analysis_for_series(_make_rows(), symbol="TEST")
    assert res["error"] is None
    ma = res["moving_averages"]
    assert len(ma) == 15
    # Strong steady uptrend: short-term SMA/EMA all Haussier.
    sma10 = next(x for x in ma if x["key"] == "sma_10")
    assert sma10["action"] == "Haussier"
    g_ma = res["gauges"]["moving_averages"]
    assert g_ma["up"] > g_ma["down"]
    assert g_ma["label"] in ("Haussier", "Fortement haussier")
    summary = res["gauges"]["summary"]
    assert 0.0 <= summary["position"] <= 1.0
    assert summary["up"] + summary["down"] + summary["neutral"] == summary["total"]

    osc = res["oscillators"]
    assert len(osc) == 13  # 12 directional + ATR reference
    keys = {o["key"] for o in osc}
    assert {"rsi_14", "stoch", "cci_20", "adx_14", "awesome", "momentum_10", "macd", "stoch_rsi", "williams_r", "bull_bear_power", "ultimate", "roc_12", "atr_14"} == keys
    atr = next(o for o in osc if o["key"] == "atr_14")
    assert atr["action"] == "Volatilité" and "%" in atr["display"]
    stats = res["stats"]
    assert stats["week_52_high"] >= stats["week_52_low"]
    assert stats["sma50"] is not None and stats["sma200"] is not None
    assert stats["avg_volume_20d"] > 0


def test_downtrend_and_short_history_graceful():
    down = technical_analysis_for_series(_make_rows(n=120, start=2000.0, step=-8.0), symbol="DN")
    assert down["error"] is None
    assert down["gauges"]["moving_averages"]["down"] > down["gauges"]["moving_averages"]["up"]
    # 200-period MAs unavailable on 120 rows, excluded from counts (not errors)
    sma200 = next(x for x in down["moving_averages"] if x["key"] == "sma_200")
    assert sma200["action"] == "Indisponible" and sma200["value"] is None

    tiny = technical_analysis_for_series(_make_rows(n=1), symbol="T1")
    assert tiny["error"] is not None and tiny["moving_averages"] == []
    empty = technical_analysis_for_series([], symbol="E")
    assert empty["error"] is not None
