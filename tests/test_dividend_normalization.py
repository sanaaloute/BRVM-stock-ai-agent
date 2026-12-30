"""Offline tests for dividend DPS split normalization, status parsing and calendar sorting."""
from __future__ import annotations

from types import SimpleNamespace

from app.api import mobile as mobile_mod
from app.scrapers import richbourse_dividends as rb_div
from app.services import valuation


def test_normalize_dps_pre_split_snts_cell():
    # richbourse SNTS cell "1 740" (pre-split nominal) with yield 4,36% on 3 995 FCFA post-split price
    assert valuation.normalize_dps_on_price_basis(1740.0, 4.36, 3995.0) == 174.0


def test_normalize_dps_keeps_consistent_values():
    assert valuation.normalize_dps_on_price_basis(92.0, 3.59, 2565.0) == 92.0
    assert valuation.normalize_dps_on_price_basis(92.0, None, 2565.0) == 92.0
    assert valuation.normalize_dps_on_price_basis(None, 4.36, 3995.0) is None


def test_normalize_dps_non_integer_ratio_falls_back_to_price_times_yield():
    # Inconsistent cell not explained by an integer split factor: align with yield × price
    assert valuation.normalize_dps_on_price_basis(500.0, 5.0, 1000.0) == 50.0


def test_day_month_and_status_parsing():
    assert rb_div.parse_day_month_fr("26\xa0oct.") == (10, 26)
    assert rb_div.parse_day_month_fr("22 mai") == (5, 22)
    assert rb_div.parse_day_month_fr("2026-08-31") == (8, 31)
    assert rb_div.parse_day_month_fr("non annoncée") is None
    assert rb_div.normalize_dividend_status("Versé") == ("paid", "Versé")
    assert rb_div.normalize_dividend_status("À venir officiel, pas encore payé") == ("upcoming", "À venir")
    assert rb_div.normalize_dividend_status("Provisoire") == ("provisional", "Provisoire")
    assert rb_div.normalize_dividend_status("") == (None, None)


HTML_SAMPLE = """
<html><body>
<div class="wrap">Beaucoup de texte janvier 2024 ... <div>Dividendes de l'exercice 2025 versés en 2026 : montant net par action (IRVM déjà retenu), rendement et dates de paiement. Rendements calculés sur les cours du lundi 28 décembre 2026.</div></div>
<table>
<tr><th>#</th><th>Société</th><th>Dividende net FCFA par action</th><th>Rendement Rend. en %</th><th>Détachement ex-dividende</th><th>Paiement</th><th>Statut</th><th></th></tr>
<tr><td>1</td><td><a href="/common/mouvements/index/AAA">Alpha</a></td><td>92</td><td>3,59&nbsp;%</td><td>26&nbsp;oct.</td><td>27&nbsp;oct.</td><td>Versé</td><td>liens</td></tr>
<tr><td>2</td><td><a href="/common/mouvements/index/SNTS">SONATEL</a></td><td>1 740</td><td>4,36&nbsp;%</td><td>22&nbsp;mai</td><td>26&nbsp;mai</td><td>À venir officiel, pas encore payé</td><td>liens</td></tr>
<tr><td>3</td><td><a href="/common/mouvements/index/BBB">Beta</a></td><td>150</td><td>5,00&nbsp;%</td><td>10&nbsp;juin</td><td>12&nbsp;juin</td><td>Provisoire</td><td>liens</td></tr>
</table>
<p>Les sociétés suivantes ont décidé de ne pas verser de dividende cette année : BOA NIGER, SETAO, ORAGROUP.</p>
<p>Les sociétés suivantes n'ont annoncé, à ce jour, ni dividende ni décision de ne pas en verser : SICOR, UNILEVER.</p>
</body></html>
"""


def test_fetch_richbourse_dividends_parses_status_and_meta(monkeypatch):
    monkeypatch.setattr(rb_div, "SLEEP", 0)
    fake_resp = SimpleNamespace(text=HTML_SAMPLE, raise_for_status=lambda: None)
    monkeypatch.setattr(rb_div, "http_get", lambda *a, **k: fake_resp)

    out = rb_div.fetch_richbourse_dividends(limit=50)
    assert out["error"] is None
    assert len(out["items"]) == 3
    assert out["items"][0]["status"] == "paid" and out["items"][0]["status_label"] == "Versé"
    assert out["items"][1]["symbol"] == "SNTS" and out["items"][1]["dividende"] == "1 740"
    assert out["items"][1]["status"] == "upcoming" and out["items"][1]["status_label"] == "À venir"
    assert out["items"][2]["status"] == "provisional" and out["items"][2]["ex_dividende"].endswith("juin")

    meta = out["meta"]
    assert meta["fiscal_year"] == 2025 and meta["payment_year"] == 2026
    assert meta["net_of_tax"] is True
    assert meta["non_payeurs"] == ["BOA NIGER", "SETAO", "ORAGROUP"]
    assert meta["non_annonces"] == ["SICOR", "UNILEVER"]
    assert len(out["date_page"]) < 600

    filtered = rb_div.fetch_richbourse_dividends(limit=50, symbol="SNTS")
    assert [i["symbol"] for i in filtered["items"]] == ["SNTS"]


def test_mobile_dividend_sections_normalizes_and_sorts_upcoming_first(monkeypatch):
    from app.services import symbol_sections as ss_mod

    monkeypatch.setattr(ss_mod, "all_dividends", lambda: {
        "meta": {
            "fiscal_year": 2025, "payment_year": 2026, "net_of_tax": True,
            "price_date_label": "lundi 28 décembre 2026",
            "non_payeurs": ["BOA NIGER"], "non_annonces": ["SICOR"],
        },
        "items": [
            {"symbol": "SNTS", "company": "SONATEL", "dividende": "1 740", "rendement": "4,36 %",
             "ex_dividende": "22 mai", "date_paiement": "26 mai", "statut": "Versé", "status": "paid", "status_label": "Versé"},
            {"symbol": "AAA", "company": "Alpha", "dividende": "100", "rendement": "5 %",
             "ex_dividende": "10 juin", "date_paiement": "12 juin", "status": "upcoming", "status_label": "À venir"},
            {"symbol": "BBB", "company": "Beta", "dividende": "150", "rendement": "5 %",
             "ex_dividende": "1 juin", "date_paiement": "5 juin", "status": "upcoming", "status_label": "À venir"},
        ],
    })
    monkeypatch.setattr(mobile_mod, "_safe_palmares", lambda: [
        {"symbol": "SNTS", "cours_actuel": 3995.0},
        {"symbol": "AAA", "cours_actuel": 2000.0},
        {"symbol": "BBB", "cours_actuel": 3000.0},
    ])
    monkeypatch.setattr(mobile_mod.user_db, "get_valid_symbols", lambda: {"SNTS", "AAA", "BBB"})
    monkeypatch.setattr("app.services.valuation.valuation_screen", lambda **kw: {"items": []})

    out = mobile_mod._dividend_sections()
    assert [r["symbol"] for r in out["upcoming"]] == ["BBB", "AAA", "SNTS"]
    snts_row = out["upcoming"][2]
    assert snts_row["dividend_per_share"] == 174.0 and snts_row["dividende"] == 174.0
    assert snts_row["dividend_yield_pct"] == 4.36
    assert out["meta"]["fiscal_year"] == 2025 and out["meta"]["payment_year"] == 2026
    assert out["non_payeurs"] == ["BOA NIGER"] and out["non_annonces"] == ["SICOR"]


def test_mobile_symbol_dividends_normalized_for_fiche(monkeypatch):
    it = {"symbol": "SNTS", "company": "SONATEL", "dividende": "1 740", "rendement": "4,36 %",
          "ex_dividende": "22 mai", "date_paiement": "26 mai", "status": "paid", "status_label": "Versé"}
    row = mobile_mod._normalize_announced_div_item(it, 3995.0)
    assert row["dividende"] == 174.0
    assert row["dividend_per_share"] == 174.0
    assert row["rendement"] == 4.36
    assert row["status_label"] == "Versé"
