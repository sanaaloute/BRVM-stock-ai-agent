"""Tests for multi-type investor alerts and portfolio analytics."""
from __future__ import annotations

import pytest

from app.services import alert_rules
from app.utils import user_db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(user_db, "DB_PATH", tmp_path / "alerts_test.db")
    monkeypatch.setattr(user_db, "DB_URL", "", raising=False)
    user_db.reset_engine()
    user_db.init_db()
    yield
    user_db.reset_engine()


def test_describe_alert_french_labels():
    assert "Cours ≥" in alert_rules.describe_alert({"alert_type": "price", "direction": "above", "target_price": 5000})
    assert "MM50" in alert_rules.describe_alert({"alert_type": "sma", "direction": "above", "indicator": "50"})
    assert "Golden cross" in alert_rules.describe_alert({"alert_type": "sma_cross", "direction": "above"})
    assert "PER" in alert_rules.describe_alert({"alert_type": "per", "direction": "below", "target_price": 12})
    assert "juste valeur" in alert_rules.describe_alert({"alert_type": "undervalued", "direction": "above", "target_price": 15})


def test_evaluate_all_alert_types_with_injected_deps():
    deps = {
        "quotes": {"SNTS": {"price": 4000.0, "cours_veille": 3800.0, "variation_pct": 5.26, "volume": 50000.0}},
        "names": {"SNTS": "SONATEL"},
        "_sma_cache": {("SNTS", 50): 3900.0},
        "_tech_cache": {
            "SNTS": {"stats": {"rsi_14": 72.5, "sma50": 3900.0, "sma200": 3700.0}},
        },
        "_val_cache": {
            "SNTS": {"upside_pct": 18.0, "fair_value": 4720.0, "multiples": {"per": 9.5}},
        },
    }

    ok, msg, val = alert_rules.evaluate_alert(
        {"symbol": "SNTS", "alert_type": "price", "direction": "above", "target_price": 3900.0, "note": "sortie partielle"},
        deps,
    )
    assert ok and val == 4000.0 and "Note : sortie partielle" in msg and "SONATEL" in msg

    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "change_pct", "direction": "above", "target_price": 5.0}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "change_pct", "direction": "below", "target_price": -2.0}, deps)
    assert not ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "volume", "direction": "above", "target_price": 40000.0}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "rsi", "direction": "above", "target_price": 70.0}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "rsi", "direction": "below", "target_price": 30.0}, deps)
    assert not ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "sma", "direction": "above", "indicator": "50"}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "sma_cross", "direction": "above"}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "sma_cross", "direction": "below"}, deps)
    assert not ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "per", "direction": "below", "target_price": 10.0}, deps)
    assert ok
    ok, _, _ = alert_rules.evaluate_alert({"symbol": "SNTS", "alert_type": "undervalued", "direction": "above", "target_price": 15.0}, deps)
    assert ok


def test_user_db_rich_alerts_dedup_update_frequency(temp_db, monkeypatch):
    sym = "SNTS"
    # Patch valid symbols so offline tests never depend on live scrapes
    monkeypatch.setattr(user_db, "get_valid_symbols", lambda: {sym, "NTLC"})
    monkeypatch.setattr(user_db, "_valid_symbols_all", lambda: {sym, "NTLC"})
    monkeypatch.setattr(user_db, "_batch_current_prices", lambda syms: {s: 4000.0 for s in syms})

    r1 = user_db.target_add(1001, sym, 4200.0, "above")
    assert r1["ok"] and r1.get("id")
    # Duplicate active identical condition deduplicates
    r2 = user_db.target_add(1001, sym, 4200.0, "above")
    assert r2["ok"] and r2.get("deduplicated") and r2["id"] == r1["id"]
    # Different alert_type same number is NOT a duplicate
    r3 = user_db.target_add(1001, sym, 4200.0, "above", alert_type="rsi")
    assert not r3["ok"]  # RSI 4200 out of range
    r3 = user_db.target_add(1001, sym, 70.0, "above", alert_type="rsi", frequency="daily", note="surachat")
    assert r3["ok"] and r3["id"] != r1["id"]

    # Invalid types / thresholds rejected cleanly
    assert not user_db.target_add(1001, sym, 0, "above")["ok"]
    assert not user_db.target_add(1001, sym, -5, "above")["ok"]
    assert not user_db.target_add(1001, sym, 101, "above", alert_type="rsi")["ok"]
    assert not user_db.target_add(1001, "NOTREAL", 10, "above")["ok"]

    lst = user_db.target_list(1001)
    assert len(lst) == 2
    by_type = {x["alert_type"]: x for x in lst}
    assert by_type["rsi"]["note"] == "surachat" and by_type["rsi"]["frequency"] == "daily"
    assert by_type["price"]["current_price"] == 4000.0 and by_type["price"]["active"] is True

    # Update note/frequency re-arms and updates fields
    upd = user_db.target_update(1001, r1["id"], target_price=4100.0, note="cible ajustée")
    assert upd["ok"]
    row = next(x for x in user_db.target_list(1001) if x["id"] == r1["id"])
    assert row["target_price"] == 4100.0 and row["note"] == "cible ajustée"

    # Ownership enforced
    assert not user_db.target_update(9999, r1["id"], target_price=3000.0)["ok"]
    assert not user_db.target_remove_by_id(9999, r1["id"])["ok"]

    # check_targets_and_notify with price=4000: price target 4100 below current not hit; daily RSI note test via deps quotes
    monkeypatch.setattr(user_db, "fetch_palmares", lambda **k: [{"symbol": sym, "cours_actuel": 4150.0, "cours_veille": 4100.0, "variation_pct": 1.22, "volume": 1000}])
    sent = user_db.check_targets_and_notify()
    # price alert target 4100 above -> current 4150 triggers -> message in French with F CFA
    msgs = [m for pid, m in sent if pid == 1001]
    assert any("4 150 F CFA" in m for m in msgs), msgs
    assert all("Alert:" not in m for m in msgs)
    row_after = next(x for x in user_db.target_list(1001) if x["id"] == r1["id"])
    assert row_after["notified"] == 1 and row_after["active"] is False

    # Daily alert fires once per day: use a volume daily alert that triggers now
    rv = user_db.target_add(1001, sym, 500, "above", alert_type="volume", frequency="daily")
    assert rv["ok"]
    sent1 = user_db.check_targets_and_notify()
    assert any("volume" in m.lower() for pid, m in sent1 if pid == 1001)
    sent2 = user_db.check_targets_and_notify()
    assert not sent2  # max once per day for recurring daily alerts
    vrow = next(x for x in user_db.target_list(1001) if x["id"] == rv["id"])
    assert vrow["triggered_today"] is True and vrow["active"] is True


def test_portfolio_summary_daily_pl_and_analytics(temp_db, monkeypatch):
    monkeypatch.setattr(user_db, "get_valid_symbols", lambda: {"SNTS", "BOAC"})
    monkeypatch.setattr(user_db, "_valid_symbols_all", lambda: {"SNTS", "BOAC"})
    monkeypatch.setattr(user_db, "_current_price", lambda s: {"SNTS": 4200.0, "BOAC": 11000.0}.get(s))
    monkeypatch.setattr(user_db, "fetch_palmares", lambda **k: [
        {"symbol": "SNTS", "cours_veille": 4000.0},
        {"symbol": "BOAC", "cours_veille": 10000.0},
    ])
    monkeypatch.setattr(user_db, "get_symbol_to_sector", lambda: {"SNTS": "TELECOMS", "BOAC": "BANQUES"})
    monkeypatch.setattr(user_db, "get_symbol_to_name", lambda: {"SNTS": "SONATEL", "BOAC": "BOA CI"})
    monkeypatch.setattr("app.scrapers.sikafinance_financials.load_financials", lambda s: {
        "income_statement": {"metrics": {"dividend": {"values": {"2025": 200.0}}}},
        "ratios": {"metrics": {"eps": {"values": {"2025": 400.0}}}},
        "quant": {"beta": 1.1},
    })

    assert user_db.portfolio_add(2002, "SNTS", 3800.0, "2026-01-15", 10.0)["ok"]
    assert user_db.portfolio_add(2002, "BOAC", 10000.0, "2026-02-15", 10.0)["ok"]

    summary = user_db.portfolio_summary(2002)
    # Current value = 10*4200 + 10*11000 = 152000; prev value = 10*4000 + 10*10000 = 140000 -> day P&L = 12000 (+8.57%)
    assert summary["total_value_fcfa"] == 152000.0
    assert summary["gain_loss_today_fcfa"] == 12000.0
    assert abs(summary["gain_loss_today_pct"] - 8.57) < 0.05

    an = user_db.portfolio_analytics(2002)
    assert an["top_position_symbol"] == "BOAC"
    assert an["sectors_count"] == 2
    assert an["est_annual_dividends_fcfa"] == 4000.0  # 10*200 + 10*200
    assert an["est_dividend_yield_pct"] is not None and an["concentration_label"] in ("Concentré", "Modérément concentré", "Diversifié")
