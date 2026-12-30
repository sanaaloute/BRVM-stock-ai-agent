"""Tests for deterministic investor-style scorecards (app.services.guru)."""
from __future__ import annotations

import json

from app.services import guru
from app.tools import valuation_tools as vt


def _great_raw() -> dict:
    return {
        "symbol": "SNTS",
        "price": 18000.0,
        "eps": 2000.0,
        "dividend": 1100.0,
        "dividend_series": {"2021": 900, "2022": 950, "2023": 1000, "2024": 1050, "2025": 1100},
        "per": 9.0,
        "pbr": 1.4,
        "per_series": {2021: 10, 2022: 11, 2023: 12, 2024: 9, 2025: 9},
        "eps_cagr3": 0.09,
        "ca_cagr3": 0.08,
        "div_cagr3": 0.05,
        "roe_pct": 16.0,
        "roa_pct": 10.0,
        "net_margin_pct": 22.0,
        "operating_margin_pct": 30.0,
        "net_debt_to_equity_pct": -10.0,
        "cost_to_income_pct": 55.0,
        "solvency_pct": 16.0,
        "loan_to_deposit_pct": 78.0,
        "dividend_yield_pct": 6.1,
        "payout_ratio_pct": 55.0,
        "is_bank": False,
        "sector_name": "TELECOMMUNICATIONS",
    }


def _fin() -> dict:
    return {"income_statement": {"metrics": {"net_income": {"values": {"2025": 1200, "2024": 1100, "2023": 1000, "2022": 950, "2021": 900}}}}}


def test_great_company_scores_strongly_across_grids():
    pack = guru.guru_scorecards_for(
        "SNTS", _great_raw(), _fin(),
        upside_pct=24.0, sector_per_median=12.0, sector_yield_median=4.5,
    )
    strats = {s["key"]: s for s in pack["strategies"]}
    assert set(strats) == {"graham", "lynch", "buffett", "dividend"}
    assert strats["graham"]["score_pct"] >= 80
    assert strats["buffett"]["score_pct"] >= 80
    assert strats["dividend"]["score_pct"] >= 80
    for st in pack["strategies"]:
        assert st["passed"] + st["neutral"] + st["failed"] == st["rated"]
        assert st["rated"] + st["na"] == st["total"] == 8
        assert 0 <= st["score_pct"] <= 100
    assert pack["best_fit"] is not None
    assert "opinion" in pack["disclaimer"]


def test_overvalued_debt_ridden_loss_maker_scores_poorly():
    raw = dict(_great_raw())
    raw.update({
        "per": 38.0, "pbr": 6.5, "eps": -50.0, "per_series": {2022: 20, 2023: 0, 2024: 0, 2025: 0},
        "eps_cagr3": -0.12, "ca_cagr3": -0.05, "roe_pct": -3.0, "roa_pct": -1.0,
        "net_margin_pct": -4.0, "operating_margin_pct": 1.0, "net_debt_to_equity_pct": 160.0,
        "dividend": 0.0, "dividend_yield_pct": 0.0, "payout_ratio_pct": None, "dividend_series": {},
        "div_cagr3": -0.2,
    })
    pack = guru.guru_scorecards_for("BAD", raw, None, upside_pct=-35.0, sector_per_median=12.0, sector_yield_median=4.0)
    for st in pack["strategies"]:
        assert st["score_pct"] < 40, st["key"]
        assert st["label"] in ("Peu aligné", "Mitigé")


def test_missing_data_yields_na_and_never_fake_passes():
    pack = guru.guru_scorecards_for("UNK", {}, None)
    assert pack["strategies"] == []
    raw = {"symbol": "PARTIAL", "is_bank": False}
    pack2 = guru.guru_scorecards_for("PARTIAL", raw, None)
    for st in pack2["strategies"]:
        # Almost all criteria lack data -> na, not counted as pass
        assert st["passed"] == 0
        assert st["score_pct"] is None
        assert st["label"] == "Données insuffisantes"


def test_bank_adapts_leverage_criteria():
    raw = dict(_great_raw())
    raw.update({"is_bank": True, "net_debt_to_equity_pct": 900.0, "solvency_pct": 15.0, "cost_to_income_pct": 55.0, "roa_pct": 2.2})
    pack = guru.guru_scorecards_for("BANK", raw, _fin(), upside_pct=20.0, sector_per_median=11.0, sector_yield_median=4.0)
    graham = next(s for s in pack["strategies"] if s["key"] == "graham")
    fin_crit = next(c for c in graham["criteria"] if c["key"] == "financial_strength")
    assert fin_crit["status"] == "pass"  # uses solvability, not 900% gearing


def test_guru_tool_output_compact_and_grounded(monkeypatch):
    pack = guru.guru_scorecards_for("SNTS", _great_raw(), _fin(), upside_pct=24.0, sector_per_median=12.0, sector_yield_median=4.5)
    monkeypatch.setattr(vt, "get_valid_symbols", lambda: {"SNTS"})
    monkeypatch.setattr(vt.valuation_svc, "valuation_for_symbol", lambda s: {
        "symbol": s, "company_name": "SONATEL", "price": 18000, "fair_value": 22000, "upside_pct": 22.2, "guru": pack, "error": None,
    })
    out = vt.get_guru_scorecard_tool.invoke({"symbol": "snts"})
    data = json.loads(out)
    assert len(out) < 4000, len(out)
    assert len(data["strategies"]) == 4
    assert data["company_name"] == "SONATEL"
