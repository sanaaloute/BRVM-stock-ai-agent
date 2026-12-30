"""Offline unit tests for the deterministic fair-value & fundamental engine."""
from __future__ import annotations

import pytest

from app.services import valuation as val


@pytest.fixture(autouse=True)
def _clean_cache():
    val.clear_valuation_cache()
    yield
    val.clear_valuation_cache()


def _series_map(vals: dict) -> dict:
    return {"metrics": {}, "years": sorted(vals.keys())}


def make_fin(eps=500.0, ni=100000.0, ca=400000.0, div=200.0, equity=500000.0,
             net_debt=50000.0, roe=20.0, per_year_vals=None, div_vals=None,
             ref_year="2025", sector_peers=None, ebitda=150000.0) -> dict:
    years = ["2021", "2022", "2023", "2024", "2025"]

    def pack(vals):
        return {y: vals.get(y) for y in years if vals.get(y) is not None}

    eps_vals = per_year_vals or {"2021": 380.0, "2022": 420.0, "2023": 450.0, "2024": 470.0, "2025": eps}
    dv = div_vals if div_vals is not None else {"2021": 140.0, "2022": 150.0, "2023": 165.0, "2024": 180.0, ref_year: div}

    inc_metrics = {
        "revenue": {"label": "CA", "kind": "money", "values": pack({"2021": 320000.0, "2022": 340000.0, "2023": 360000.0, "2024": 380000.0, ref_year: ca})},
        "net_income": {"label": "RN", "kind": "money", "values": pack({"2021": 80000.0, "2022": 85000.0, "2023": 90000.0, "2024": 95000.0, ref_year: ni})},
        "ebit": {"label": "EBIT", "kind": "money", "values": pack({ref_year: ebitda * 0.8 if ebitda else 120000.0})},
        "ebitda": {"label": "EBITDA", "kind": "money", "values": pack({ref_year: ebitda} if ebitda else {})},
        "revenue_growth_pct": {"label": "gCA", "kind": "pct", "values": {ref_year: 5.0}},
        "net_income_growth_pct": {"label": "gRN", "kind": "pct", "values": {ref_year: 5.3}},
    }
    # Include dividend key in metrics even when ref year is missing (dash cell)
    inc_metrics["dividend"] = {"label": "Div", "kind": "per_share", "values": pack(dv)}

    bal_metrics = {
        "equity": {"label": "CP", "kind": "money", "values": pack({ref_year: equity})},
        "total_assets": {"label": "TB", "kind": "money", "values": pack({ref_year: equity * 3})},
    }
    if net_debt is not None:
        bal_metrics["net_debt"] = {"label": "DN", "kind": "money", "values": pack({ref_year: net_debt})}

    rat_metrics = {
        "eps": {"label": "EPS", "kind": "per_share", "values": pack(eps_vals)},
        "roe_pct": {"label": "ROE", "kind": "pct", "values": pack({ref_year: roe})},
        "net_margin_pct": {"label": "MN", "kind": "pct", "values": pack({ref_year: 25.0})},
        "operating_margin_pct": {"label": "MO", "kind": "pct", "values": pack({ref_year: 30.0})},
    }

    return {
        "symbol": "TEST",
        "fetched_at": "2099-01-01T00:00:00+00:00",
        "income_statement": {"years": years, "metrics": inc_metrics},
        "balance_sheet": {"years": years, "metrics": bal_metrics},
        "ratios": {"years": years, "metrics": rat_metrics},
        "sector_comparison": {"year": 2025, "peers": sector_peers or []},
        "quant": {"beta": 1.0, "volatility_annual_pct": 22.0, "date": "2025-12-31"},
    }


def test_share_count_and_pbr_from_ni_over_eps():
    fin = make_fin(eps=500.0, ni=100000.0, equity=500000.0)  # 200M shares implied
    raw = val._extract_raw("TEST", fin, {}, {"price": 5000.0, "capitalisation": None}, {})
    assert abs(raw["price"] - 5000.0) < 1e-9
    # shares = 100000 / 500 = 200 millions -> mkt cap = 200M * 5000 FCFA = 1 000 000 MFCFA
    assert abs(raw["mkt_cap_mfcfa"] - 1_000_000.0) < 1e-6
    # equity = 500 000 MFCFA -> PBR = 2.0
    assert abs(raw["pbr"] - 2.0) < 1e-6
    assert raw["per"] == 10.0  # 5000 / 500


def test_split_safe_legacy_fiche_normalization():
    fiche = {
        "performance": {
            "bnpa": {"2022": "2789,00", "2025": "4 136,00"},
            "per": {"2025": "7,50"},
            "dividende": {"2025": "1 740,00"},
            "chiffre_affaires": {"2025": "1 923 122"},
            "resultat_net": {"2025": "413 588"},
        },
        "market": {"beta_1an": 1.2},
    }
    raw = val._extract_raw("SNTS", None, fiche, {"price": 3995.0}, {})
    # bnpa*per = 4136*7.5 = 31020 vs 3995 -> ratio 7.76 -> power of 10 -> scale 0.1
    assert abs(raw["eps"] - 413.6) < 1e-6
    assert raw["dividend"] is not None and abs(raw["dividend"] - 174.0) < 1e-6


def test_dividend_latest_year_discipline_and_special_yield_guard():
    # Special dividend 1726 in 2024 only; 2025 dividend missing ('-' dash) -> div=0 in 2025, no DDM blow-up
    fin = make_fin(div=None, div_vals={"2023": 130.0, "2024": 1726.55}, eps=33.0, ni=6600.0, equity=15703.0)
    raw = val._extract_raw("FTSC", fin, {}, {"price": 1350.0}, {})
    assert raw["dividend"] == 0.0 and raw["div_year"] == 2025
    fv = val.compute_fair_value(raw, {"symbol_sector_medians": {}, "market_medians": {"per": 12.0}})
    assert all(m["key"] != "ddm" for m in fv["methods"])

    # Even if a special dividend is recorded in ref year with >15% yield, DDM refuses to extrapolate it
    fin2 = make_fin(div=200.0, div_vals={"2025": 200.0}, eps=33.0, ni=6600.0)
    raw2 = val._extract_raw("SPEC", fin2, {}, {"price": 1000.0}, {})  # yield = 20%
    fv2 = val.compute_fair_value(raw2, {"market_medians": {"per": 12.0}})
    assert all(m["key"] != "ddm" for m in fv2["methods"])


def test_fair_value_three_methods_blending_and_labels():
    # Cheap quality company: price 3000 vs EPS 500 (PER 6x), div 200 (yield 6.7%), ROE 20%, PBR 1.5
    fin = make_fin(eps=500.0, ni=100000.0, div=200.0, equity=1000000.0, roe=22.0, net_debt=0.0)
    raw = val._extract_raw("CHEAP", fin, {}, {"price": 3000.0}, {})
    raw["fin_fresh"] = True
    ctx = {
        "symbol_sector_medians": {"CHEAP": {"per": 11.0, "pbr": 2.0, "dividend_yield_pct": 4.5}},
        "market_medians": {"per": 12.0, "pbr": 2.2, "dividend_yield_pct": 4.8},
    }
    fv = val.compute_fair_value(raw, ctx)
    assert fv["fair_value"] is not None and fv["fair_value"] > 3000
    assert fv["upside_pct"] > 0
    assert fv["label"] in ("Sous-évaluée", "Plutôt sous-évaluée")
    assert abs(sum(m["weight"] for m in fv["methods"]) - 1.0) < 0.05
    assert fv["fair_value_low"] < fv["fair_value"] < fv["fair_value_high"]
    assert 0.0 <= fv["gauge_position"] <= 1.0

    # Expensive company: price 15000 vs EPS 500 (PER 30x) -> negative upside
    raw_hi = val._extract_raw("EXP", fin, {}, {"price": 15000.0}, {})
    fv_hi = val.compute_fair_value(raw_hi, ctx)
    assert fv_hi["upside_pct"] < 0
    assert fv_hi["label"] in ("Surévaluée", "Plutôt surévaluée")
    assert fv_hi["gauge_position"] < 0.5


def _patch_market(monkeypatch, data_map: dict[str, dict], prices: dict[str, float]):
    names = {s: f"Société {s}" for s in data_map}
    sectors = {s: "TEST SECTOR" for s in data_map}

    monkeypatch.setattr(val, "get_valid_symbols", lambda: set(data_map.keys()))
    monkeypatch.setattr(val, "get_symbol_to_name", lambda: names)
    monkeypatch.setattr(val, "get_symbol_to_sector", lambda: sectors)
    monkeypatch.setattr(val, "load_financials", lambda s: data_map.get(s))
    monkeypatch.setattr(val, "load_company_details", lambda s: {"market": {"beta_1an": 1.0}})
    monkeypatch.setattr(val, "fetch_palmares", lambda **k: [
        {"symbol": s, "cours_actuel": p, "cours_veille": p * 0.99, "variation_pct": 1.0, "volume": 1000, "capitalisation": p * 200_000_000}
        for s, p in prices.items()
    ])
    monkeypatch.setattr(val, "technical_indicators", lambda s: {"price": prices.get(s), "stats": {"price": prices.get(s), "rsi_14": 55.0}})


def test_full_pack_and_screener_rankings(monkeypatch):
    peers = [
        {"symbol": "CHEAP", "name": "CHEAP", "per": 6.0, "pbr": 1.5},
        {"symbol": "FAIR", "name": "FAIR", "per": 10.0, "pbr": 2.0},
        {"symbol": "EXP", "name": "EXP", "per": 25.0, "pbr": 4.0},
    ]
    data = {
        "CHEAP": make_fin(eps=500.0, ni=100000.0, div=220.0, equity=800000.0, roe=22.0, sector_peers=peers),
        "FAIR": make_fin(eps=400.0, ni=80000.0, div=100.0, equity=600000.0, roe=15.0, sector_peers=peers),
        "EXP": make_fin(eps=300.0, ni=60000.0, div=40.0, equity=400000.0, roe=12.0, sector_peers=peers),
    }
    _patch_market(monkeypatch, data, {"CHEAP": 3000.0, "FAIR": 4000.0, "EXP": 7500.0})
    # Assign matching peer tables
    for s in data:
        fin = data[s]
        fin["sector_comparison"]["peers"] = [dict(p, per=next(x["per"] for x in peers if x["symbol"] == p["symbol"])) for p in peers]

    pack = val.valuation_for_symbol("CHEAP")
    assert pack["error"] is None
    assert pack["company_name"] == "Société CHEAP"
    assert pack["fair_value"] is not None and pack["upside_pct"] > 0
    assert len(pack["key_indicators"]) == 20
    cats = {i["category"] for i in pack["key_indicators"]}
    assert cats == {"growth", "profitability", "valuation", "returns", "risk"}
    assert all(i["status"] in ("good", "neutral", "bad", "na") for i in pack["key_indicators"])
    hs = pack["health_summary"]
    assert hs["good"] + hs["neutral"] + hs["bad"] == hs["rated"]

    # Sector comparison uses the 3 Sika peers (not mixed external sector groups)
    assert pack["sector_comparison"][0]["peers_count"] == 3
    assert pack["sector_comparison"][0]["sector_label"].endswith("3 sociétés")
    sc_by_key = {r["key"]: r for r in pack["sector_comparison"]}
    assert sc_by_key["revenue_growth_pct"]["value"] is not None
    assert sc_by_key["net_income_growth_pct"]["value"] is not None
    assert pack["dividend_detail"]["last_amount"] == 220.0
    assert pack["dividend_detail"]["projected_next"]["amount"] is not None
    assert pack["financials"]["has_balance_sheet"] is True

    scr_all = val.valuation_screen(sort="upside")
    assert scr_all["count"] == 3
    ups = [r["upside_pct"] for r in scr_all["items"]]
    assert ups == sorted(ups, reverse=True)

    scr_per = val.valuation_screen(sort="per")
    pers = [r["per"] for r in scr_per["items"]]
    assert pers == sorted(pers)

    scr_under = val.valuation_screen(filter_="undervalued")
    assert all(r["upside_pct"] > 0 for r in scr_under["items"])


def test_financial_statements_fallback_without_fin(monkeypatch):
    monkeypatch.setattr(val, "load_financials", lambda s: None)
    monkeypatch.setattr(val, "load_company_details", lambda s: {
        "performance": {
            "chiffre_affaires": {"2024": "1 000", "2025": "1 200"},
            "resultat_net": {"2024": "100", "2025": "130"},
        }
    })
    fs = val.financial_statements_payload("XYZ")
    assert fs["has_balance_sheet"] is False
    assert fs["income_statement"]["years"] == ["2024", "2025"]
    labels = [r["label"] for r in fs["income_statement"]["rows"]]
    assert "Chiffre d'affaires" in labels and "Résultat net" in labels
