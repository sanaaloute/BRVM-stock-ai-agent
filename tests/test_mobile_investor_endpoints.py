"""Offline endpoint tests for the investor upgrade mobile API surface."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from app.utils import user_db

config.DATABASE_URL = ""

import app.api.chat as chat_mod  # noqa: E402
import app.api.mobile as mobile_mod  # noqa: E402


@pytest.fixture
def client_and_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(user_db, "DB_PATH", tmp_path / "investor_api.db")
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "JWT_SECRET", "investor-api-test-jwt-secret-0123456789")
    monkeypatch.setattr(config, "AUTH_PROVIDER", "mock")
    monkeypatch.setattr(config, "API_BIND", "127.0.0.1")
    monkeypatch.setattr(config, "CREDITS_ENABLED", False)
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MINUTE", 0)
    user_db.reset_engine()
    user_db.init_db()

    # Keep endpoints offline: stub palmarès, news, sections, announcements
    stocks = [
        {"symbol": "SNTS", "name": "SONATEL", "cours_actuel": 4000.0, "cours_veille": 3950.0, "variation_pct": 1.27, "volume": 50000, "value_fcfa": 200000000, "capitalisation": 4000000000000},
        {"symbol": "BOAC", "name": "BOA CI", "cours_actuel": 11000.0, "cours_veille": 11200.0, "variation_pct": -1.79, "volume": 20000, "value_fcfa": 220000000, "capitalisation": 440000000000},
        {"symbol": "SPHC", "name": "SAPH", "cours_actuel": 7600.0, "cours_veille": 7500.0, "variation_pct": 1.33, "volume": 1500, "value_fcfa": 11400000, "capitalisation": 100000000000},
    ]
    monkeypatch.setattr(mobile_mod, "_safe_palmares", lambda: stocks)
    monkeypatch.setattr("app.services.market_data.palmares_for_api", lambda: stocks)
    monkeypatch.setattr(mobile_mod, "_official_announcements_cached", lambda: [
        {"date": "2026-12-20", "title": "Fractionnement d'actions SNTS", "url": "https://www.brvm.org/doc1.pdf", "company": "SONATEL"},
        {"date": "2026-12-19", "title": "Convocation AG BOAM", "url": "https://www.brvm.org/doc2.pdf", "company": "BOA MALI"},
    ])
    monkeypatch.setattr(mobile_mod, "_market_news_payload", lambda: {
        "items": [
            {"date": "2026-12-28", "title": "Sonatel publie un dividende record", "url": "https://sikafinance.com/a1", "snippet": "SNTS en hausse"},
            {"date": "2026-12-27", "title": "Sujet sans rapport avec la banque centrale", "url": "https://sikafinance.com/a2", "snippet": "macro"},
        ]
    })

    from app.services import symbol_sections

    monkeypatch.setattr(symbol_sections, "dividends_for", lambda s: {"items": [], "source": "test"})
    monkeypatch.setattr(symbol_sections, "all_dividends", lambda: {"items": [], "source": "test"})
    monkeypatch.setattr(symbol_sections, "news_for", lambda s: {"items": [], "source": "test"})
    monkeypatch.setattr(symbol_sections, "prediction_for", lambda s: {})

    c = TestClient(chat_mod.app)
    r = c.post("/mobile/v1/auth/request-code", json={"identifier": "investor@example.com"})
    code = r.json()["dev_code"]
    r2 = c.post("/mobile/v1/auth/verify-code", json={"identifier": "investor@example.com", "code": code})
    tok = r2.json()["access_token"]
    yield c, {"Authorization": f"Bearer {tok}"}
    user_db.reset_engine()


def test_period_mapping_aliases_and_last_point(client_and_auth, monkeypatch):
    from app.utils import _data as data_mod

    d0 = date(2025, 1, 1)
    fake_rows = [{"date": d0 + timedelta(days=i), "price": 1000.0 + i, "open": 1.0, "high": 2.0, "low": 1.0, "volume": 10} for i in range(600)]
    monkeypatch.setattr(data_mod, "load_series", lambda sym, start_date=None, fetch_if_missing=False: [
        r for r in fake_rows if start_date is None or r["date"] >= start_date
    ])

    p_1a = mobile_mod._load_history("SNTS", "1A")
    p_1y = mobile_mod._load_history("SNTS", "1Y")
    assert p_1a == p_1y  # 1A no longer falls back to 90 days!
    assert p_1a[-1]["price"] == fake_rows[-1]["price"]  # last close preserved
    assert len(p_1a) <= mobile_mod._HISTORY_MAX_POINTS

    p_max = mobile_mod._load_history("SNTS", "MAX")
    assert len(p_max) <= mobile_mod._HISTORY_MAX_POINTS and p_max[-1]["price"] == fake_rows[-1]["price"]

    # Real endpoint /history
    c, h = client_and_auth
    monkeypatch.setattr(mobile_mod, "_load_history", lambda sym, period: [
        {"date": "2026-12-01", "price": 100.0}, {"date": "2026-12-28", "price": 110.0},
    ])
    r = c.get("/mobile/v1/market/symbols/SNTS/history?period=1A", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["change_pct"] == 10.0 and body["points"][-1]["price"] == 110.0


def test_overview_and_valuations_endpoints(client_and_auth):
    c, h = client_and_auth
    r = c.get("/mobile/v1/market/overview", headers=h)
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["market_status"]["label"] in ("Marché ouvert", "Marché fermé")
    assert ov["breadth"]["total"] == 3 and ov["breadth"]["up"] == 2 and ov["breadth"]["down"] == 1
    assert "undervalued" in ov and "overvalued" in ov and "high_52w" in ov and "most_active_volume" in ov

    rv = c.get("/mobile/v1/market/valuations?sort=upside&filter=undervalued", headers=h)
    assert rv.status_code == 200
    assert all(it["upside_pct"] > 0 for it in rv.json()["items"])

    rd = c.get("/mobile/v1/market/valuations/SNTS", headers=h)
    assert rd.status_code == 200
    body = rd.json()
    assert "fair_value" in body and "multiples" in body and "key_indicators" in body
    assert "financials" not in body  # slim per-symbol valuation payload
    assert c.get("/mobile/v1/market/valuations/XXXX", headers=h).status_code == 404

    rdiv = c.get("/mobile/v1/market/dividends", headers=h)
    assert rdiv.status_code == 200 and "top_yields" in rdiv.json()


def test_symbol_detail_enriched_sections(client_and_auth, monkeypatch):
    monkeypatch.setattr(mobile_mod, "_load_history", lambda s, p: [{"date": "2026-12-01", "price": 100.0}, {"date": "2026-12-28", "price": 105.0}])
    c, h = client_and_auth
    r = c.get("/mobile/v1/market/symbols/SNTS", headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    for k in ("quote", "quote_stats", "history", "profile", "dividends", "news", "events", "prediction", "score", "valuation", "financials", "technicals_detail"):
        assert k in b, f"missing key {k}"
    assert "technicals_detail" in b and (b["technicals_detail"].get("gauges") is not None or b["technicals_detail"].get("error"))
    # Official events filter includes SNTS announcement, excludes BOAM
    ev_titles = " ".join(i.get("title", "") for i in (b.get("events") or {}).get("items") or [])
    assert "SNTS" in ev_titles and "BOAM" not in ev_titles


def test_rich_watchlist_and_watchlist_news(client_and_auth):
    c, h = client_and_auth
    assert c.post("/mobile/v1/watchlist", json={"symbol": "SNTS"}, headers=h).status_code == 200
    r = c.get("/mobile/v1/watchlist", headers=h)
    assert r.status_code == 200
    syms = r.json()["symbols"]
    assert len(syms) == 1
    item = syms[0]
    assert item["symbol"] == "SNTS" and item["price"] == 4000.0
    assert "variation_pct" in item and "asset_type" in item and "history" in item

    rn = c.get("/mobile/v1/watchlist/news", headers=h)
    assert rn.status_code == 200
    titles = [i["title"] for i in rn.json()["items"]]
    assert any("Sonatel" in t or "SNTS" in t for t in titles), titles
    assert all("banque centrale" not in t for t in titles)


def test_rich_alerts_crud_and_validation(client_and_auth):
    c, h = client_and_auth
    body = {
        "symbol": "SNTS", "target_price": 70.0, "direction": "above",
        "alert_type": "rsi", "frequency": "daily", "note": "Prendre des bénéfices si surachat",
    }
    r1 = c.post("/mobile/v1/alerts", json=body, headers=h)
    assert r1.status_code == 200, r1.text

    # Duplicate identical active alert deduplicates -> still 1 alert
    r2 = c.post("/mobile/v1/alerts", json=body, headers=h)
    assert r2.status_code == 200
    alerts = c.get("/mobile/v1/alerts", headers=h).json()["alerts"]
    assert len(alerts) == 1
    a = alerts[0]
    assert a["alert_type"] == "rsi" and a["frequency"] == "daily" and "Prendre" in a["note"]
    assert "description" in a and a["active"] is True

    # Invalid RSI threshold -> 400 with French detail
    bad = c.post("/mobile/v1/alerts", json={"symbol": "SNTS", "target_price": 150, "alert_type": "rsi"}, headers=h)
    assert bad.status_code == 400

    # Update note & frequency
    upd = c.put(f"/mobile/v1/alerts/{a['id']}", json={"frequency": "once", "note": "Nouvelle note"}, headers=h)
    assert upd.status_code == 200
    a2 = c.get("/mobile/v1/alerts", headers=h).json()["alerts"][0]
    assert a2["frequency"] == "once" and a2["note"] == "Nouvelle note"

    assert c.delete(f"/mobile/v1/alerts/{a['id']}", headers=h).status_code == 200
    assert c.get("/mobile/v1/alerts", headers=h).json()["alerts"] == []
