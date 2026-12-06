"""BRVM bond ("obligations") registry, loaded from app/data/BRVM_Bonds.json.

The registry is cumulative: the bonds scraper (app/scrapers/richbourse_bonds.py)
merges new listings in and never removes matured bonds, so historical
positions keep resolving. Bonds carry metadata stocks do not have (coupon
rate, maturity, nominal value).
"""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BRVM_BONDS_FILE = Path(__file__).resolve().parent.parent / "data" / "BRVM_Bonds.json"

_bonds: dict[str, dict[str, Any]] = {}  # symbol -> metadata
_name_to_symbol: dict[str, str] = {}
_loaded = False

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _normalize(s: str) -> str:
    """Lowercase, strip accents and punctuation, collapse spaces for lookup."""
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(_NON_ALNUM_RE.sub(" ", s).split())


def _load() -> None:
    global _bonds, _name_to_symbol, _loaded
    if _loaded:
        return
    _bonds = {}
    _name_to_symbol = {}
    if not BRVM_BONDS_FILE.exists():
        _loaded = True
        return
    try:
        payload = json.loads(BRVM_BONDS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Could not load BRVM bonds from %s: %s", BRVM_BONDS_FILE, e)
        _loaded = True
        return
    for entry in payload.get("bonds") or []:
        if not isinstance(entry, dict):
            continue
        symbol = str(entry.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        _bonds[symbol] = {
            "symbol": symbol,
            "name": str(entry.get("name") or symbol).strip(),
            "issuer": str(entry.get("issuer") or "").strip(),
            "category": str(entry.get("category") or "").strip() or None,
            "coupon_rate": entry.get("coupon_rate"),
            "maturity": entry.get("maturity"),
            "nominal": entry.get("nominal"),
        }
        for key in (symbol, _bonds[symbol]["name"]):
            norm = _normalize(key)
            if norm:
                _name_to_symbol.setdefault(norm, symbol)
                compact = norm.replace(" ", "")
                if compact:
                    _name_to_symbol.setdefault(compact, symbol)
    _loaded = True


def reload_bonds() -> None:
    """Drop the cache (tests, post-scrape refresh)."""
    global _loaded
    _loaded = False


def get_valid_bond_symbols() -> set[str]:
    """Set of known BRVM bond symbols (e.g. FSNLC.O1)."""
    _load()
    return set(_bonds)


def get_bond_metadata() -> dict[str, dict[str, Any]]:
    """symbol -> {name, issuer, coupon_rate, maturity, nominal}."""
    _load()
    return {symbol: dict(meta) for symbol, meta in _bonds.items()}


def asset_type_for(symbol: str) -> str:
    """'bond' when the symbol is a known obligation, else 'stock'."""
    _load()
    return "bond" if (symbol or "").strip().upper() in _bonds else "stock"


def resolve_bond(mention: str) -> str | None:
    """Resolve a bond symbol or designation (e.g. 'FCTC SENELEC SENIOR 8,15%
    2025-2030', as printed on SGI statements) to the canonical symbol."""
    _load()
    mention = (mention or "").strip()
    if not mention:
        return None
    upper = mention.upper()
    if upper in _bonds:
        return upper
    norm = _normalize(mention)
    return _name_to_symbol.get(norm) or _name_to_symbol.get(norm.replace(" ", ""))


def save_bonds(entries: list[dict[str, Any]], *, source_url: str = "", source_name: str = "") -> int:
    """Merge scraped bond listings into the registry (cumulative: existing
    symbols are updated in place, never removed). Returns the total count."""
    from datetime import date

    _load()
    today = date.today().isoformat()
    existing_raw: list[dict[str, Any]] = []
    if BRVM_BONDS_FILE.exists():
        try:
            existing_raw = json.loads(BRVM_BONDS_FILE.read_text(encoding="utf-8")).get("bonds") or []
        except (OSError, json.JSONDecodeError):
            existing_raw = []
    merged: dict[str, dict[str, Any]] = {}
    for entry in existing_raw:
        symbol = str(entry.get("symbol") or "").strip().upper()
        if symbol:
            merged[symbol] = dict(entry)
    for entry in entries:
        symbol = str(entry.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        current = merged.get(symbol) or {"symbol": symbol, "first_seen": today}
        for key in ("name", "issuer", "category", "coupon_rate", "maturity", "nominal"):
            if entry.get(key) is not None:
                current[key] = entry[key]
        current["last_seen"] = today
        merged[symbol] = current
    payload = {
        "source_url": source_url or None,
        "source_name": source_name or None,
        "updated_at": today,
        "count": len(merged),
        "bonds": sorted(merged.values(), key=lambda e: e["symbol"]),
    }
    BRVM_BONDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = BRVM_BONDS_FILE.with_suffix(".json.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, BRVM_BONDS_FILE)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    reload_bonds()
    return len(merged)
