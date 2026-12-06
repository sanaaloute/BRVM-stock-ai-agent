"""Bonds (obligations): registry, scraper parsing, snapshots, API, portfolio."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config
from app.api.mobile import router
from app.api.mobile_auth import require_app_user
from app.scrapers import richbourse_bonds
from app.services import market_data
from app.utils import brvm_bonds, user_db

USER_ID = 123

SEED_BONDS = {
    "bonds": [
        {
            "symbol": "FSNLC.O1",
            "name": "FCTC SENELEC SENIOR 8,15% 2025-2030",
            "issuer": "FCTC SENELEC",
            "coupon_rate": 8.15,
            "maturity": "2030",
            "nominal": 10000,
        },
        {
            "symbol": "TPBF.O10",
            "name": "TPBF 6,50% 2020-2028",
            "issuer": "Trésor Public Burkina Faso",
            "coupon_rate": 6.5,
            "maturity": "2028",
            "nominal": None,
        },
    ]
}


@pytest.fixture
def bond_registry(monkeypatch, tmp_path):
    path = tmp_path / "BRVM_Bonds.json"
    path.write_text(json.dumps(SEED_BONDS), encoding="utf-8")
    monkeypatch.setattr(brvm_bonds, "BRVM_BONDS_FILE", path)
    brvm_bonds.reload_bonds()
    yield path
    brvm_bonds.reload_bonds()


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(user_db, "DB_PATH", tmp_path / "test.db")
    user_db.reset_engine()
    user_db.init_db()
    yield
    user_db.reset_engine()


def _client():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_app_user] = lambda: {"id": "user", "principal_id": USER_ID}
    return TestClient(app)


def test_registry_loads_and_resolves(bond_registry):
    assert brvm_bonds.get_valid_bond_symbols() == {"FSNLC.O1", "TPBF.O10"}
    assert brvm_bonds.asset_type_for("FSNLC.O1") == "bond"
    assert brvm_bonds.asset_type_for("NTLC") == "stock"
    # SGI statements print the full designation, not the tranche code.
    assert brvm_bonds.resolve_bond("FCTC SENELEC SENIOR 8,15% 2025-2030") == "FSNLC.O1"
    assert brvm_bonds.resolve_bond("tpbf.o10") == "TPBF.O10"
    assert brvm_bonds.resolve_bond("inconnu") is None
    meta = brvm_bonds.get_bond_metadata()["FSNLC.O1"]
    assert meta["coupon_rate"] == 8.15
    assert meta["maturity"] == "2030"


def test_save_bonds_merges_cumulatively(bond_registry):
    count = brvm_bonds.save_bonds([
        {"symbol": "FSNLC.O1", "coupon_rate": 8.15},  # refresh: kept
        {"symbol": "EOM.O22", "name": "ETAT DU MALI 6,35% 2026-2033", "coupon_rate": 6.35},
    ], source_url="https://example.test", source_name="test")
    assert count == 3
    symbols = brvm_bonds.get_valid_bond_symbols()
    assert symbols == {"FSNLC.O1", "TPBF.O10", "EOM.O22"}


def test_scraper_parses_header_driven_table():
    # Real Rich Bourse obligations table: headers carry a duplicated short
    # label ("SymboleSym.", "Taux du couponTaux"), échéance can be a French
    # month ("juin 2027").
    html = """
    <html><body>
    <table class="table table-striped">
      <tr><th>SymboleSym.</th><th>Obligation</th><th>Catégorie</th><th>Valeur nominaleNominal</th><th>Cours</th><th>Coupon couru</th><th>Taux du couponTaux</th><th>Échéance</th><th>Période</th></tr>
      <tr><td>BABS.O1</td><td>GSS BAOBAB 6,80% 2024-2029</td><td>Privées</td><td>10 000</td><td>9 800</td><td>22,77</td><td>6,80 %</td><td>2029</td><td>Semestrielle</td></tr>
      <tr><td>BIDC.O4</td><td>BIDC-EBID 6.10% 2017-2027</td><td>Régionales</td><td>1 250</td><td>1 250</td><td>29,87</td><td>6,10 %</td><td>juin 2027</td><td>Annuelle</td></tr>
      <tr><td></td><td>TPBF 6,50% 2020-2028 (TPBF.O10)</td><td>État</td><td>10 000</td><td>10 000</td><td>0,00</td><td>6,50 %</td><td>2028</td><td>Annuelle</td></tr>
    </table>
    </body></html>
    """
    bonds = richbourse_bonds._parse_bonds_html(html)
    assert len(bonds) == 3
    assert bonds[0]["symbol"] == "BABS.O1"
    assert bonds[0]["coupon_rate"] == 6.8
    assert bonds[0]["maturity"] == "2029"
    assert bonds[0]["cours_actuel"] == 9800
    assert bonds[0]["nominal"] == 10000
    assert bonds[0]["category"] == "Privées"
    assert bonds[0]["issuer"] == "GSS BAOBAB"
    assert bonds[1]["maturity"] == "2027"
    # Symbol extracted from the designation when the column is empty.
    assert bonds[2]["symbol"] == "TPBF.O10"
    assert bonds[2]["coupon_rate"] == 6.5


def test_scraper_fallback_designations_in_text():
    html = "<html><body><p>FCTC SONABHY 8,10% 2025-2031 (FSNBBF.O1)</p></body></html>"
    bonds = richbourse_bonds._parse_bonds_html(html)
    assert bonds[0]["symbol"] == "FSNBBF.O1"
    assert bonds[0]["coupon_rate"] == 8.10
    assert bonds[0]["maturity"] == "2031"


def test_bond_snapshot_separated_from_stocks(temp_db, bond_registry):
    market_data.save_daily_snapshot(
        [{"symbol": "NTLC", "name": "Nestlé", "cours_actuel": 16900}],
        day="2026-11-05",
    )
    market_data.save_daily_snapshot(
        [{"symbol": "FSNLC.O1", "name": "FCTC SENELEC", "cours_actuel": 10000}],
        day="2026-11-05",
        asset_type="bond",
    )
    stocks = market_data.get_snapshot(day="2026-11-05")
    bonds = market_data.get_snapshot(day="2026-11-05", asset_type="bond")
    assert [s["symbol"] for s in stocks] == ["NTLC"]
    assert [b["symbol"] for b in bonds] == ["FSNLC.O1"]
    assert bonds[0]["asset_type"] == "bond"


def test_bonds_api(temp_db, bond_registry, monkeypatch):
    monkeypatch.setattr(
        market_data,
        "get_snapshot",
        lambda day=None, asset_type="stock": [
            {
                "symbol": "FSNLC.O1",
                "name": "FCTC SENELEC SENIOR 8,15% 2025-2030",
                "asset_type": "bond",
                "cours_actuel": 10000,
                "cours_veille": 9990,
                "variation_pct": 0.1,
                "volume": None,
                "value_fcfa": None,
                "capitalisation": None,
                "day": "2026-11-05",
            }
        ]
        if asset_type == "bond"
        else [],
    )
    client = _client()
    response = client.get("/mobile/v1/market/bonds")
    assert response.status_code == 200, response.text
    bonds = response.json()["bonds"]
    assert bonds[0]["symbol"] == "FSNLC.O1"
    assert bonds[0]["coupon_rate"] == 8.15
    assert bonds[0]["maturity"] == "2030"
    assert bonds[0]["cours_actuel"] == 10000

    detail = client.get("/mobile/v1/market/bonds/FSNLC.O1")
    assert detail.status_code == 200
    assert detail.json()["bond"]["issuer"] == "FCTC SENELEC"
    assert client.get("/mobile/v1/market/bonds/XXXX.Z9").status_code == 404


def test_bonds_api_falls_back_to_registry(temp_db, bond_registry, monkeypatch):
    """No snapshot and no live source (network down): the registry is served
    so the Obligations tab is never empty."""
    monkeypatch.setattr(market_data, "get_snapshot", lambda day=None, asset_type="stock": [])
    monkeypatch.setattr(richbourse_bonds, "fetch_bonds", lambda: [])
    client = _client()
    response = client.get("/mobile/v1/market/bonds")
    assert response.status_code == 200
    symbols = {b["symbol"] for b in response.json()["bonds"]}
    assert symbols == {"FSNLC.O1", "TPBF.O10"}
    detail = client.get("/mobile/v1/market/bonds/TPBF.O10")
    assert detail.status_code == 200
    assert detail.json()["bond"]["coupon_rate"] == 6.5


def test_portfolio_accepts_bonds(temp_db, bond_registry, monkeypatch):
    monkeypatch.setattr(user_db, "_current_price", lambda symbol: 10000.0)
    assert user_db.portfolio_add(USER_ID, "FSNLC.O1", 10000, "2026-01-15", 5)["ok"]
    positions = user_db.portfolio_with_prices(USER_ID)
    assert positions[0]["asset_type"] == "bond"
    assert positions[0]["current_value_fcfa"] == 50000

    # Coupons reuse the dividend pipeline.
    assert user_db.portfolio_dividend_add(USER_ID, "FSNLC.O1", 4075, "2026-06-15")["ok"]
    dividends = user_db.portfolio_dividends_list(USER_ID)
    assert dividends[0]["asset_type"] == "bond"

    # Watchlist and alerts accept bond symbols too.
    assert user_db.tracking_add(USER_ID, "FSNLC.O1")["ok"]
    assert user_db.target_add(USER_ID, "FSNLC.O1", 10100)["ok"]
    assert not user_db.portfolio_add(USER_ID, "XXXX.Z9", 10000, "2026-01-15", 1)["ok"]


def test_import_validation_accepts_bond_symbols(bond_registry):
    from app.services import sgi_import

    transactions, warnings = sgi_import.validate_transactions([
        {"symbol": "FSNLC.O1", "side": "achat", "date": "2026-01-15", "quantity": 5, "price": 10000},
        {"symbol": "TPBF.O10", "side": "coupon", "date": "2026-06-15", "amount": 3250},
    ])
    assert warnings == []
    assert transactions[0]["side"] == "buy"
    assert transactions[1]["side"] == "dividend"
