"""Offline unit tests for the Sika Finance Pro financials parser & cache."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.scrapers import sikafinance_financials as sf

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_parse_snts_finance_tables_and_sector():
    md = (FIXTURES / "sika_pro_finance_snts.md").read_text(encoding="utf-8")
    parsed = sf.parse_finance_markdown(md)
    assert sf.has_core_data(parsed)
    inc = parsed["income_statement"]["metrics"]
    assert inc["revenue"]["values"]["2025"] == 1923122.0
    assert inc["revenue"]["values"]["2021"] == 1334874.0
    assert inc["net_income"]["values"]["2025"] == 413588.0
    assert inc["dividend"]["values"]["2025"] == 174.0  # split-adjusted DPS
    assert inc["ebitda"]["values"]["2025"] == 921200.0

    bal = parsed["balance_sheet"]["metrics"]
    assert bal["equity"]["values"]["2025"] == 1399263.0
    assert bal["net_debt"]["values"]["2025"] == -113285.0

    rat = parsed["ratios"]["metrics"]
    assert rat["eps"]["values"]["2025"] == 413.588
    assert rat["roe_pct"]["values"]["2025"] == 29.56
    assert rat["net_debt_to_equity_pct"]["values"]["2025"] == -8.1

    peers = parsed["sector_comparison"]["peers"]
    assert len(peers) == 3
    symbols = {p["symbol"] for p in peers}
    assert symbols == {"ONTBF", "ORAC", "SNTS"}
    ontbf = next(p for p in peers if p["symbol"] == "ONTBF")
    assert ontbf["per"] == 11.94 and ontbf["pbr"] == 3.3


def test_parse_bank_multiple_ratio_tables():
    md = (FIXTURES / "sika_pro_finance_boac.md").read_text(encoding="utf-8")
    parsed = sf.parse_finance_markdown(md)
    assert sf.has_core_data(parsed)
    bal = parsed["balance_sheet"]["metrics"]
    assert bal["customer_deposits"]["values"]["2025"] == 850548.0
    assert bal["customer_loans"]["values"]["2025"] == 430433.0
    assert "net_debt" not in bal  # banks do not publish net debt in this table
    rat = parsed["ratios"]["metrics"]
    # Second ratio table (bank ratios) merged into ratios; '%' None on 2025 '-%'
    assert rat["cost_to_income_pct"]["values"]["2024"] == 34.52
    assert "2025" not in rat["cost_to_income_pct"]["values"]
    assert rat["solvency_pct"]["values"]["2025"] == 18.75
    assert len(parsed["sector_comparison"]["peers"]) == 16


def test_parse_quant_latest_row():
    md = (FIXTURES / "sika_pro_quant_snts.md").read_text(encoding="utf-8")
    q = sf.parse_quant_markdown(md)
    assert q is not None
    assert q["date"] == "2026-12-28"
    assert q["beta"] == 1.39 and q["volatility_annual_pct"] == 29.48
    assert sf.parse_number("-%") is None and sf.parse_number("-") is None
    assert sf.parse_number("0,24x") == 0.24


def test_save_load_and_staleness(tmp_path: Path, monkeypatch):
    md = (FIXTURES / "sika_pro_finance_snts.md").read_text(encoding="utf-8")
    data = {"symbol": "SNTS", "fetched_at": datetime.now(timezone.utc).isoformat()}
    data.update(sf.parse_finance_markdown(md))
    saved = sf.save_financials("snts", data, save_dir=tmp_path)
    assert saved is not None and saved.exists()
    loaded = sf.load_financials("SNTS", load_dir=tmp_path)
    assert loaded is not None and sf.financials_is_fresh(loaded)
    assert sf.financials_is_fresh(loaded, max_age_days=7)

    # Stale fetched_at -> not fresh
    old_iso = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    loaded["fetched_at"] = old_iso
    assert not sf.financials_is_fresh(loaded, max_age_days=7)

    # Refuse to overwrite cache with empty/failed payload
    bad = {"symbol": "SNTS", "error": "no_financial_data"}
    assert sf.save_financials("SNTS", bad, save_dir=tmp_path) is None
    assert sf.load_financials("SNTS", load_dir=tmp_path) is not None


def test_parse_variant_b_header_and_absolute_links():
    """Tavily sometimes shifts header years one column left and emits absolute links."""
    md = (
        "# SONATEL\n\n"
        "## Compte de résultat\n"
        "| 2021 | 2022 | 2023 | 2024 | 2025 |  |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| Chiffre d'affaires | 100 | 110 | 120 | 130 | 150 |\n"
        "| Dividende | 5 | 5,5 | 6 | 6,5 | 7,2 |\n\n"
        "## Ratios financiers\n"
        "| 2021 | 2022 | 2023 | 2024 | 2025 |  |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| BNPA | 10,0 | 11,0 | 12,0 | 13,0 | 15,0 |\n"
        "| PER | 8,0 | 8,5 | 9,0 | 9,5 | 10,0 |\n\n"
        "## Comparaison financière au secteur d'activité (2025)\n"
        "| PER | ROE | Marge exploit. | Rendement | Price to book |  |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| ![](https://pro.sikafinance.com/img/br.png)[PEER A](https://pro.sikafinance.com/fiche/ONTBF.bf) | 11,94 | 27,61% | 17,56% | 5,21% | 3,30 |\n"
        "| [SONATEL](/fiche/SNTS.sn) | 9,66 | 29,56% | 34,83% | 4,36% | 2,86 |\n"
    )
    p = sf.parse_finance_markdown(md)
    inc = p["income_statement"]["metrics"]
    assert p["income_statement"]["years"] == ["2021", "2022", "2023", "2024", "2025"]
    assert inc["revenue"]["values"]["2021"] == 100.0
    assert inc["revenue"]["values"]["2025"] == 150.0
    assert inc["dividend"]["values"]["2025"] == 7.2
    assert p["ratios"]["metrics"]["eps"]["values"]["2025"] == 15.0
    peers = p["sector_comparison"]["peers"]
    assert len(peers) == 2
    assert peers[0]["symbol"] == "ONTBF" and peers[0]["name"] == "PEER A"
    assert peers[0]["per"] == 11.94 and peers[0]["pbr"] == 3.3 and peers[0]["dividend_yield_pct"] == 5.21
    assert peers[1]["symbol"] == "SNTS" and peers[1]["roe_pct"] == 29.56
