"""End-to-end and unit tests for the Portfolio Pro suite, inbox notifications,
stock comparison, SGI ranking and education library (offline / local data)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.db import engine as db_engine, migrate as db_migrate
    from app.services import portfolio_pro, valuation
    from app.utils import user_db
    from app.services import auth_service

    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "JWT_SECRET", "test-pro-secret-0123456789abcdef")
    monkeypatch.setattr(config, "AUTH_PROVIDER", "mock")
    monkeypatch.setattr(config, "API_BIND", "127.0.0.1")
    monkeypatch.setattr(config, "API_SECRET_KEY", "")
    monkeypatch.setattr(user_db, "DB_PATH", tmp_path / "pro.db")
    db_engine.reset_engines()
    db_migrate.reset_cache()

    monkeypatch.setattr(user_db, "_valid_symbols_all", lambda: {"NTLC", "SNTS", "SLBC", "BOAC"})
    monkeypatch.setattr(user_db, "get_valid_symbols_all", lambda: {"NTLC", "SNTS", "SLBC", "BOAC"})
    prices = {"NTLC": 12500.0, "SNTS": 20000.0, "SLBC": 40000.0, "BOAC": 9000.0}
    monkeypatch.setattr(user_db, "current_price", lambda s: prices.get(s))
    monkeypatch.setattr(portfolio_pro, "_daily_returns_for_symbols", lambda syms: {})

    fake_raw = {
        "NTLC": {"dividend": 900.0, "dividend_yield_pct": 7.2, "per": 11.0, "roe_pct": 20.0, "net_margin_pct": 25.0, "net_debt_to_equity_pct": 10.0, "dividend_series": {2022: 800, 2023: 850, 2024: 880, 2025: 900}, "beta": 0.8},
        "SNTS": {"dividend": 1200.0, "dividend_yield_pct": 6.0, "per": 10.0, "roe_pct": 22.0, "net_margin_pct": 28.0, "net_debt_to_equity_pct": -5.0, "dividend_series": {2022: 1000, 2023: 1100, 2024: 1150, 2025: 1200}, "beta": 0.7},
        "SLBC": {"dividend": 1000.0, "dividend_yield_pct": 2.5, "per": 18.0, "roe_pct": 14.0, "net_margin_pct": 12.0, "net_debt_to_equity_pct": 30.0, "dividend_series": {2023: 900, 2024: 950, 2025: 1000}, "beta": 1.1},
        "BOAC": {"dividend": 500.0, "dividend_yield_pct": 5.5, "per": 8.0, "roe_pct": 18.0, "roa_pct": 2.0, "solvency_pct": 15.0, "net_debt_to_equity_pct": 50.0, "dividend_series": {2022: 450, 2023: 480, 2024: 490, 2025: 500}, "beta": 0.9},
    }
    monkeypatch.setattr(valuation, "get_context", lambda: {
        "raw": fake_raw, "market_medians": {"dividend_yield_pct": 4.5, "per": 11.0},
    })
    monkeypatch.setattr(user_db, "get_symbol_to_sector", lambda: {"NTLC": "CONSO", "SNTS": "TELECOMS", "SLBC": "CONSO", "BOAC": "BANQUES"})
    monkeypatch.setattr(user_db, "get_symbol_to_name", lambda: {"NTLC": "Nestlé", "SNTS": "Sonatel", "SLBC": "Solibra", "BOAC": "BOA CI"})

    from app.api import mobile as mobile_mod

    app = FastAPI()
    app.include_router(mobile_mod.router)
    client = TestClient(app)
    user = auth_service.get_or_create_app_user(email="pro-investor@example.com")
    tokens = auth_service.issue_tokens(user)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    return client, headers, user, portfolio_pro, user_db, auth_service


# --- Pure math ---------------------------------------------------------------
def test_xirr_known_return_and_short_span():
    from app.services.portfolio_pro import xirr

    d0 = date(2025, 1, 1)
    r = xirr([(d0, -100_000), (d0 + timedelta(days=365), 110_000)])
    assert r is not None and abs(r - 0.10) < 0.002, r
    assert xirr([(d0, -100_000), (d0 + timedelta(days=5), 110_000)]) is None
    assert xirr([(d0, -100_000), (d0 + timedelta(days=365), 90_000)]) < 0


def test_goal_math_capital_and_dividend():
    from app.services.portfolio_pro import compute_goal

    g = compute_goal("capital", 10_000_000, "2028-12-30", 2_000_000, 0, None, expected_return_pct=10.0, today=date(2026, 12, 30))
    assert g["has_goal"] and 19 <= (g["progress_pct"] or 0) <= 21
    assert g["required_monthly_contribution_fcfa"] and g["required_monthly_contribution_fcfa"] > 100_000

    gd = compute_goal("dividend", 1_000_000, None, 5_000_000, 250_000, 5.0)
    assert gd["goal_type"] == "dividend" and gd["progress_pct"] == 25.0
    assert gd["additional_capital_needed_fcfa"] == 15_000_000  # 750k remaining at 5%


def test_ai_score_prefers_diversified_quality():
    from app.services.portfolio_pro import compute_portfolio_ai_score

    good_pos = [
        {"symbol": "NTLC", "asset_type": "stock", "sector": "CONSO", "current_value_fcfa": 30_000, "quantity": 3},
        {"symbol": "SNTS", "asset_type": "stock", "sector": "TELECOMS", "current_value_fcfa": 35_000, "quantity": 1.75},
        {"symbol": "BOAC", "asset_type": "stock", "sector": "BANQUES", "current_value_fcfa": 35_000, "quantity": 3.9},
    ]
    bad_pos = [{"symbol": "SLBC", "asset_type": "stock", "sector": "CONSO", "current_value_fcfa": 100_000, "quantity": 2.5}]
    raw = {
        "NTLC": {"roe_pct": 20, "net_margin_pct": 25, "net_debt_to_equity_pct": 5, "dividend_yield_pct": 7, "dividend_series": {"2022": 5, "2023": 6, "2024": 7, "2025": 8}, "beta": 0.8},
        "SNTS": {"roe_pct": 22, "net_margin_pct": 28, "net_debt_to_equity_pct": -5, "dividend_yield_pct": 6, "dividend_series": {"2022": 5, "2023": 6, "2024": 7, "2025": 8}, "beta": 0.7},
        "BOAC": {"roe_pct": 18, "roa_pct": 2, "solvency_pct": 15, "dividend_yield_pct": 6, "dividend_series": {"2022": 5, "2023": 6, "2024": 7, "2025": 8}, "beta": 0.9},
        "SLBC": {"roe_pct": 3, "net_margin_pct": -2, "net_debt_to_equity_pct": 150, "dividend_yield_pct": 0, "dividend_series": {}, "beta": 1.5},
    }
    s_good = compute_portfolio_ai_score(good_pos, raw, {"dividend_yield_pct": 4.0}, {})
    s_bad = compute_portfolio_ai_score(bad_pos, raw, {"dividend_yield_pct": 4.0}, {})
    assert s_good["score"] > s_bad["score"] + 25
    assert len(s_good["categories"]) == 4 and all(c["max"] == 25 for c in s_good["categories"])
    assert abs(sum(c["score"] for c in s_good["categories"]) - s_good["score"]) <= 0.3
    assert s_good["methodology_note"]
    assert compute_portfolio_ai_score([], raw, {}, {})["score"] is None


# --- Ledger, realized P&L, accounts, goals -----------------------------------
def test_sell_fifo_realized_pl_and_no_double_count(env):
    client, headers, user, ppro, udb, _ = env
    r1 = client.post("/mobile/v1/portfolio/transactions", json={
        "side": "buy", "symbol": "NTLC", "quantity": 10, "price": 10000, "fees": 500, "tx_date": "2026-01-10",
    }, headers=headers)
    assert r1.status_code == 200, r1.text
    r2 = client.post("/mobile/v1/portfolio/transactions", json={
        "side": "sell", "symbol": "NTLC", "quantity": 4, "price": 12500, "tx_date": "2026-06-15",
    }, headers=headers)
    assert r2.status_code == 200, r2.text

    # Oversell refused
    r_bad = client.post("/mobile/v1/portfolio/transactions", json={
        "side": "sell", "symbol": "NTLC", "quantity": 20, "price": 12500,
    }, headers=headers)
    assert r_bad.status_code == 400 and "détenus" in r_bad.json()["detail"]

    ov = client.get("/mobile/v1/portfolio/pro?account=Principal", headers=headers).json()
    pos = ov["positions"]
    assert len(pos) == 1 and abs(pos[0]["quantity"] - 6.0) < 1e-6
    assert pos[0]["total_cost"] == 60000.0
    gross = ov["performance"]["gross"]
    # Realized = 4*(12500-10000) = 10 000; unrealized = 6*(12500-10000) = 15 000
    assert gross["realized_pl_fcfa"] == 10000.0, gross
    assert gross["unrealized_pl_fcfa"] == 15000.0, gross

    # Ledger has ONE buy (not duplicated from the underlying lot) and ONE sell
    txs = client.get("/mobile/v1/portfolio/transactions?account=Principal", headers=headers).json()["items"]
    assert len([t for t in txs if t["side"] == "buy"]) == 1
    assert len([t for t in txs if t["side"] == "sell"]) == 1

    # Legacy dividend and buy via old helpers still merge cleanly once
    assert udb.portfolio_dividend_add(user["principal_id"], "NTLC", 2000, "2026-07-01")["ok"]
    assert udb.portfolio_add(user["principal_id"], "SNTS", 18000, "2026-05-01", 2)["ok"]
    txs2 = client.get("/mobile/v1/portfolio/transactions?account=Principal", headers=headers).json()["items"]
    assert len([t for t in txs2 if t["side"] == "dividend"]) == 1
    assert len([t for t in txs2 if t["side"] == "buy"]) == 2  # 1 NTLC + 1 SNTS
    ov2 = client.get("/mobile/v1/portfolio/pro?account=Principal", headers=headers).json()
    assert ov2["performance"]["gross"]["dividends_received_fcfa"] == 2000.0


def test_legacy_import_sell_realized_backfill(env):
    _, headers, user, ppro, udb, _ = env
    pid = user["principal_id"]
    txs = [
        {"symbol": "NTLC", "side": "buy", "date": "2026-01-10", "quantity": 100, "price": 50000, "amount": 5000000, "sgi": "SGI A"},
        {"symbol": "NTLC", "side": "sell", "date": "2026-03-10", "quantity": 30, "price": 55000, "amount": 1650000, "sgi": "SGI A"},
    ]
    res = udb.portfolio_apply_import(pid, "c" * 64, txs)
    assert res.get("ok"), res
    # New import path logs exact FIFO realized_pl = 30*(55000-50000) = 150 000
    tx_items = ppro.list_transactions(pid, account="Principal", side="sell")
    assert len(tx_items) == 1
    assert tx_items[0]["realized_pl"] == 150000.0


def test_multiple_and_virtual_accounts_isolation(env):
    client, headers, user, _, _, _ = env
    r = client.post("/mobile/v1/portfolio/accounts", json={"name": "Simulation 2027", "is_virtual": True}, headers=headers)
    assert r.status_code == 200, r.text
    # Buy in virtual account only
    assert client.post("/mobile/v1/portfolio/transactions", json={
        "side": "buy", "symbol": "SNTS", "quantity": 5, "price": 19000, "portfolio_name": "Simulation 2027",
    }, headers=headers).status_code == 200
    # Principal untouched
    principal_ov = client.get("/mobile/v1/portfolio/pro?account=Principal", headers=headers).json()
    assert principal_ov["positions"] == []
    sim_ov = client.get("/mobile/v1/portfolio/pro?account=Simulation 2027", headers=headers).json()
    assert len(sim_ov["positions"]) == 1 and sim_ov["positions"][0]["symbol"] == "SNTS"

    # Cannot delete Principal
    assert client.delete("/mobile/v1/portfolio/accounts/Principal", headers=headers).status_code == 400
    # Goal on virtual account
    g = client.put("/mobile/v1/portfolio/accounts/goal", json={
        "account": "Simulation 2027", "goal_type": "capital", "target_amount": 10000000, "target_date": "2029-12-01",
    }, headers=headers)
    assert g.status_code == 200, g.text
    sim_ov2 = client.get("/mobile/v1/portfolio/pro?account=Simulation 2027", headers=headers).json()
    assert sim_ov2["goal"]["has_goal"] and sim_ov2["goal"]["target_amount"] == 10000000

    # Delete virtual account cascades its data
    assert client.delete("/mobile/v1/portfolio/accounts/Simulation 2027", headers=headers).status_code == 200
    assert client.get("/mobile/v1/portfolio/pro?account=Principal", headers=headers).status_code == 200


def test_cash_flows_xirr_and_transaction_deletion_rules(env):
    client, headers, _, _, _, _ = env
    client.post("/mobile/v1/portfolio/transactions", json={"side": "deposit", "amount": 1000000, "tx_date": "2025-12-01"}, headers=headers)
    r = client.post("/mobile/v1/portfolio/transactions", json={"side": "buy", "symbol": "NTLC", "quantity": 10, "price": 10000, "tx_date": "2025-12-05"}, headers=headers)
    buy_tx = r.json()["transaction"]
    r_sell = client.post("/mobile/v1/portfolio/transactions", json={"side": "sell", "symbol": "NTLC", "quantity": 2, "price": 11000}, headers=headers)
    sell_tx = r_sell.json()["transaction"]

    ov = client.get("/mobile/v1/portfolio/pro", headers=headers).json()
    # cash = 1 000 000 - 100 000 (buy) + 22 000 (sell) = 922 000
    assert ov["summary"]["cash_balance_fcfa"] == 922000.0, ov["summary"]
    assert ov["performance"]["gross"]["annualized_return_pct"] is not None

    # Sell deletion refused, buy deletion refused when partially sold, deposit deletion allowed
    assert client.delete(f"/mobile/v1/portfolio/transactions/{sell_tx['id']}", headers=headers).status_code == 400
    assert client.delete(f"/mobile/v1/portfolio/transactions/{buy_tx['id']}", headers=headers).status_code == 400
    txs = client.get("/mobile/v1/portfolio/transactions?side=cash", headers=headers).json()["items"]
    dep_tx = next(t for t in txs if t["side"] == "deposit")
    assert client.delete(f"/mobile/v1/portfolio/transactions/{dep_tx['id']}", headers=headers).status_code == 200
    ov2 = client.get("/mobile/v1/portfolio/pro", headers=headers).json()
    assert ov2["summary"]["deposits_fcfa"] == 0.0


def test_monthly_bilans_exclude_capital_flows_and_keep_sold_lots(env, monkeypatch):
    import app.utils._data as data_mod

    client, headers, user_a, ppro, _, auth_service = env
    pid_a = user_a["principal_id"]
    today = date.today()
    m2 = date(today.year, today.month, 1)
    m1 = (m2 - timedelta(days=1)).replace(day=1)
    m0 = (m1 - timedelta(days=1)).replace(day=1)
    m0_key, m1_key, m2_key = (d.strftime("%Y-%m") for d in (m0, m1, m2))
    d_buy0 = (m0 + timedelta(days=5)).isoformat()
    d_buy1 = (m1 + timedelta(days=4)).isoformat()

    def fake_price(sym, d, lookback_days=10, fetch_if_missing=False):
        if d < m1:
            return {"price": 10000.0}
        if d < m2:
            return {"price": 11000.0}
        return {"price": 12000.0}

    monkeypatch.setattr(data_mod, "load_price_on_or_before", fake_price)

    def post_tx(h, body):
        r = client.post("/mobile/v1/portfolio/transactions", json=body, headers=h)
        assert r.status_code == 200, r.text

    # Scenario A: securities-only ledger (no cash deposit/withdrawal rows)
    post_tx(headers, {"side": "buy", "symbol": "NTLC", "quantity": 10, "price": 10000, "tx_date": d_buy0})
    post_tx(headers, {"side": "buy", "symbol": "NTLC", "quantity": 10, "price": 11000, "tx_date": d_buy1})
    post_tx(headers, {"side": "sell", "symbol": "NTLC", "quantity": 8, "price": 12000, "tx_date": m2.isoformat()})
    post_tx(headers, {"side": "dividend", "symbol": "NTLC", "amount": 3000, "tx_date": d_buy1})

    rows_a = [r for r in ppro.compute_monthly_bilans(pid_a, "Principal", months=4) if r["month"] in (m0_key, m1_key, m2_key)]
    assert [r["month"] for r in rows_a] == [m0_key, m1_key, m2_key]
    assert all(r["basis"] == "securities" for r in rows_a)
    assert [r["change_fcfa"] for r in rows_a] == [0.0, 13000.0, 20000.0], rows_a
    assert rows_a[1]["end_value_fcfa"] == 220000.0  # includes the 8 shares sold later in m2

    # Scenario B: same trades funded by deposits -> wealth basis gives identical gains
    ub = auth_service.get_or_create_app_user(email="cash-bilans@example.com")
    tok_b = auth_service.issue_tokens(ub)
    headers_b = {"Authorization": f"Bearer {tok_b['access_token']}"}
    pid_b = ub["principal_id"] if isinstance(ub, dict) else ub.principal_id

    post_tx(headers_b, {"side": "deposit", "amount": 300000, "tx_date": d_buy0})
    post_tx(headers_b, {"side": "buy", "symbol": "NTLC", "quantity": 10, "price": 10000, "tx_date": d_buy0})
    post_tx(headers_b, {"side": "deposit", "amount": 100000, "tx_date": d_buy1})
    post_tx(headers_b, {"side": "buy", "symbol": "NTLC", "quantity": 10, "price": 11000, "tx_date": d_buy1})
    post_tx(headers_b, {"side": "sell", "symbol": "NTLC", "quantity": 8, "price": 12000, "tx_date": m2.isoformat()})
    post_tx(headers_b, {"side": "dividend", "symbol": "NTLC", "amount": 3000, "tx_date": d_buy1})

    rows_b = [r for r in ppro.compute_monthly_bilans(pid_b, "Principal", months=4) if r["month"] in (m0_key, m1_key, m2_key)]
    assert [r["month"] for r in rows_b] == [m0_key, m1_key, m2_key]
    assert all(r["basis"] == "securities" for r in rows_b)
    assert [r["change_fcfa"] for r in rows_b] == [0.0, 13000.0, 20000.0], rows_b
    assert rows_b[2]["net_deposits_fcfa"] == 0.0 and rows_a[0]["change_fcfa"] == rows_b[0]["change_fcfa"]


def test_owner_isolation_via_api(env):
    client, headers_a, user_a, ppro, _, auth_service = env
    user_b = auth_service.get_or_create_app_user(email="other-pro@example.com")
    tok_b = auth_service.issue_tokens(user_b)
    headers_b = {"Authorization": f"Bearer {tok_b['access_token']}"}

    r = client.post("/mobile/v1/portfolio/transactions", json={
        "side": "buy", "symbol": "NTLC", "quantity": 5, "price": 10000,
    }, headers=headers_a)
    tx_a = r.json()["transaction"]
    assert client.get("/mobile/v1/portfolio/transactions", headers=headers_b).json()["items"] == []
    assert client.delete(f"/mobile/v1/portfolio/transactions/{tx_a['id']}", headers=headers_b).status_code == 404
    # Deleting user A's untouched buy lot IS allowed for owner
    assert client.delete(f"/mobile/v1/portfolio/transactions/{tx_a['id']}", headers=headers_a).status_code == 200
    assert user_db_count_portfolio(ppro, user_a["principal_id"]) == 0


def user_db_count_portfolio(ppro, pid):
    from app.db import engine as db_engine, models
    from sqlalchemy import select, func
    with db_engine.session_scope() as s:
        return int(s.execute(select(func.count()).select_from(models.Portfolio).where(models.Portfolio.telegram_id == pid)).scalar_one())


# --- Notifications inbox -----------------------------------------------------
def test_notification_inbox_persisted_even_without_fcm(env):
    client, headers, user, _, _, _ = env
    from app.services.notify import notify_user

    notify_user(user["principal_id"], "Alerte : NTLC a atteint 12 500 F CFA.", push_title="Kora Bourse — Alerte prix")
    notify_user(user["principal_id"], "Votre revue hebdomadaire", push_title="Kora Bourse — Digest")

    r = client.get("/mobile/v1/notifications", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["unread_count"] == 2
    assert len(data["items"]) == 2
    alert = next(i for i in data["items"] if i["kind"] == "alert")
    assert alert["symbol"] == "NTLC" and not alert["is_read"]

    r_mark = client.post("/mobile/v1/notifications/read", json={"mark_all": True}, headers=headers)
    assert r_mark.json()["unread_count"] == 0
    # Delete own notification
    nid = data["items"][0]["id"]
    assert client.delete(f"/mobile/v1/notifications/{nid}", headers=headers).status_code == 200
    assert client.get("/mobile/v1/notifications", headers=headers).json()["unread_count"] == 0


# --- Comparison, SGI ranking, Learn, AI tool ---------------------------------
def test_comparison_and_learn_and_sgi_endpoints(env, monkeypatch):
    client, headers, _, _, _, _ = env
    from app.services import sgi_service, valuation

    fake_packs = {
        "NTLC": {
            "symbol": "NTLC", "company_name": "Nestlé", "sector": "Conso", "price": 12500, "fair_value": 14500, "upside_pct": 16.0,
            "multiples": {"per": 11.0, "pbr": 2.0, "peg": 1.2, "dividend_yield_pct": 7.2, "payout_ratio_pct": 55.0, "roe_pct": 20.0, "net_margin_pct": 25.0, "net_debt_to_equity_pct": 10.0},
            "health_summary": {"score_pct": 78.0}, "error": None,
        },
        "SNTS": {
            "symbol": "SNTS", "company_name": "Sonatel", "sector": "Télécoms", "price": 20000, "fair_value": 24000, "upside_pct": 20.0,
            "multiples": {"per": 10.0, "pbr": 2.2, "peg": 1.1, "dividend_yield_pct": 6.0, "payout_ratio_pct": 50.0, "roe_pct": 22.0, "net_margin_pct": 28.0, "net_debt_to_equity_pct": -5.0},
            "health_summary": {"score_pct": 85.0}, "error": None,
        },
    }
    monkeypatch.setattr(valuation, "valuation_for_symbol", lambda s, *a, **k: fake_packs[s])
    from app.api import mobile as mobile_mod

    monkeypatch.setattr(mobile_mod, "_latest_score", lambda s: {"score": 72.0 if s == "SNTS" else 65.0, "signal": "Accumuler"})
    monkeypatch.setattr(mobile_mod, "_safe_palmares", lambda: [{"symbol": "NTLC", "variation_pct": 1.2}, {"symbol": "SNTS", "variation_pct": -0.5}])

    r = client.get("/mobile/v1/market/compare?symbols=NTLC,SNTS", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["symbols"] == ["NTLC", "SNTS"]
    assert len(data["rows"]) > 10
    per_row = next(row for row in data["rows"] if row["key"] == "per")
    assert per_row["best_symbol"] == "SNTS"
    assert client.get("/mobile/v1/market/compare?symbols=NTLC", headers=headers).status_code == 400

    # Learn
    lr = client.get("/mobile/v1/market/learn", headers=headers)
    assert lr.status_code == 200 and len(lr.json()["articles"]) >= 8
    slug = lr.json()["articles"][0]["slug"]
    assert client.get(f"/mobile/v1/market/learn/{slug}", headers=headers).status_code == 200
    assert client.get("/mobile/v1/market/learn/not-a-slug", headers=headers).status_code == 404

    # SGI ranking from fake local list (no network)
    monkeypatch.setattr(sgi_service, "list_brokers", lambda country=None: [
        {"id": 1, "name": "Alpha SGI", "country": "Côte d'Ivoire", "note": "4,90 avis", "min_amount": "100 000 FCFA", "website": "https://alpha.example"},
        {"id": 2, "name": "Beta SGI", "country": "Sénégal", "note": "4,10 avis", "min_amount": "50 000 FCFA", "website": None},
    ])
    monkeypatch.setattr("app.scrapers.sgi_brvm.load_sgi_local", lambda: {"sgi": []})
    sr = client.get("/mobile/v1/market/sgi-ranking?sort=rating", headers=headers).json()
    assert sr["items"][0]["name"] == "Alpha SGI" and sr["items"][0]["rating_5"] == 4.9
    assert sr["items"][0]["min_deposit_fcfa"] == 100000.0
    sr_min = client.get("/mobile/v1/market/sgi-ranking?sort=min_deposit", headers=headers).json()
    assert sr_min["items"][0]["name"] == "Beta SGI"  # lowest minimum deposit first


def test_portfolio_health_tool_uses_verified_identity_only(env):
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from app.tools import advisor_tools as at

    _, _, user_a, _, udb, auth_service = env
    user_b = auth_service.get_or_create_app_user(email="attacker-b@example.com")
    udb.portfolio_add(user_a["principal_id"], "NTLC", 10000.0, "2026-01-10", 10)

    schema = convert_to_openai_tool(at.get_portfolio_health_tool)["function"]["parameters"]
    assert not schema.get("properties"), "health tool must expose zero user-id parameters to the model"

    import json

    out_a = json.loads(at.get_portfolio_health_tool.invoke({}, config={"configurable": {"telegram_user_id": user_a["principal_id"]}}))
    out_b = json.loads(at.get_portfolio_health_tool.invoke({"telegram_id": user_a["principal_id"]}, config={"configurable": {"telegram_user_id": user_b["principal_id"]}}))
    out_none = json.loads(at.get_portfolio_health_tool.invoke({}, config={"configurable": {}}))

    assert out_a["ok"] is True and out_a["total_value_fcfa"] > 0
    assert out_b["ok"] is True and out_b["total_value_fcfa"] == 0  # caller B sees own (empty) portfolio
    assert out_none["ok"] is False


def test_pre_0014_import_sell_backfill_no_duplication(env):
    """An import already applied before migration 0014 (lots reduced, no rows in
    portfolio_transactions) gets its realized P&L estimated once from FIFO buys
    in transactions_json and never double-counted."""
    from app.db import engine as db_engine, models

    _, headers, user, ppro, _, _ = env
    pid = user["principal_id"]
    import_json = [
        {"symbol": "NTLC", "side": "buy", "date": "2025-01-10", "quantity": 100, "price": 50000, "amount": 5000000, "sgi": "SGI Old"},
        {"symbol": "NTLC", "side": "sell", "date": "2025-06-10", "quantity": 40, "price": 60000, "amount": 2400000, "sgi": "SGI Old"},
    ]
    # Simulate pre-0014 state: remaining lot in portfolio, import record, NO portfolio_transactions
    import json as _json

    with db_engine.session_scope() as s:
        s.execute(models.Portfolio.__table__.insert().values(
            telegram_id=pid, symbol="NTLC", sgi="SGI Old", buy_price=50000.0, buy_date="2025-01-10", quantity=60.0,
        ))
        s.execute(models.PortfolioImport.__table__.insert().values(
            telegram_id=pid, content_hash="d" * 64, transactions_json=_json.dumps(import_json),
        ))

    items = ppro.list_transactions(pid, account="Principal", side="sell")
    assert len(items) == 1
    assert items[0]["realized_pl"] == 400000.0  # 40 * (60000 - 50000)
    assert items[0]["source"] == "import_sell"

    # Adding a new manual sell via ledger must not duplicate the legacy import sell
    r = env[0].post("/mobile/v1/portfolio/transactions", json={
        "side": "sell", "symbol": "NTLC", "quantity": 10, "price": 62000, "sgi": "SGI Old",
    }, headers=headers)
    assert r.status_code == 200, r.text
    items2 = ppro.list_transactions(pid, account="Principal", side="sell")
    assert len(items2) == 2  # 1 legacy import sell + 1 manual sell
