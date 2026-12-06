"""Scraper for BRVM bonds ("obligations") — Rich Bourse obligations table.

Target URL: https://www.richbourse.com/common/variation/obligation
Page: "Cours des obligations" — columns (labels may carry a duplicated short
form, e.g. "SymboleSym."): Symbole | Obligation | Catégorie | Valeur nominale |
Cours | Coupon couru | Taux du coupon | Échéance | Période.

Bond symbols follow the issuer-code + tranche convention (FSNLC.O1,
TPBF.O10...). Listings are merged cumulatively into the local registry
(app/data/BRVM_Bonds.json) so matured bonds stay resolvable.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup

from app.utils.http_client import http_get

logger = logging.getLogger(__name__)

RICHBOURSE_BONDS_URL = "https://www.richbourse.com/common/variation/obligation"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"

# BRVM bond symbol: issuer code + tranche (FSNLC.O1, TPBF.O10); some sources
# drop the separator (FSNLCO1).
_BOND_SYMBOL_RE = re.compile(r"\b([A-Z0-9]{2,12}\.?[OB]\d{1,2})\b")
# Designation pattern: "FCTC SENELEC SENIOR 8,15% 2025-2030 (FSNLC.O1)".
_DESIGNATION_RE = re.compile(
    r"(?P<name>.*?)(?P<rate>\d+[,.]\d+)\s*%\s*(?P<years>(?:19|20)\d{2}\s*[-–]\s*(?:19|20)\d{2})\s*(?:\((?P<symbol>[^)]+)\))?",
    re.DOTALL,
)

# Header-cell prefix (normalized, lowercase) → canonical row key. The site
# appends a short label to some headers ("SymboleSym.", "Taux du couponTaux"),
# so matching is by prefix, never exact equality. Columns mapped to None are
# recognized and ignored (e.g. accrued interest).
_HEADER_PREFIXES: tuple[tuple[str, str | None], ...] = (
    ("symbole", "symbol"),
    ("obligation", "name"),
    ("titre", "name"),
    ("libellé", "name"),
    ("libelle", "name"),
    ("émetteur", "issuer"),
    ("emetteur", "issuer"),
    ("catégorie", "category"),
    ("categorie", "category"),
    ("valeur nominale", "nominal"),
    ("nominal", "nominal"),
    ("coupon couru", None),
    ("taux", "coupon_rate"),
    ("coupon", "coupon_rate"),
    ("échéance", "maturity"),
    ("echeance", "maturity"),
    ("maturité", "maturity"),
    ("maturite", "maturity"),
    ("cours de la veille", "cours_veille"),
    ("cours", "cours_actuel"),
    ("variation", "variation_pct"),
    ("volume", "volume"),
    ("valeur", "value_fcfa"),
    ("période", None),
    ("periode", None),
)


def _parse_float(s: str) -> float | None:
    s = (s or "").replace("\xa0", "").replace(" ", "").replace(",", ".").replace("%", "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_maturity(value: str) -> str | None:
    """Échéance as a year string: accept '2028', '2020-2028', 'juin 2027',
    '12/06/2028' (the year is what matters for display)."""
    years = re.findall(r"(?:19|20)\d{2}", value or "")
    return years[-1] if years else None


def _build_column_map(texts: list[str]) -> dict[str, int] | None:
    """Map canonical row keys to cell indices from a header row (prefix
    matching); None when the table has no bond columns at all."""
    colmap: dict[str, int] = {}
    for i, raw in enumerate(texts):
        normalized = re.sub(r"\s+", " ", (raw or "").strip().lower()).rstrip(".")
        for prefix, key in _HEADER_PREFIXES:
            if normalized.startswith(prefix):
                if key is not None and key not in colmap:
                    colmap[key] = i
                break
    # A bond table must at least name a rate or a maturity column.
    if "coupon_rate" in colmap or "maturity" in colmap:
        return colmap
    return None


def _bond_from_texts(texts: list[str], colmap: dict[str, int]) -> dict[str, Any] | None:
    def cell(key: str) -> str:
        idx = colmap.get(key)
        return texts[idx] if idx is not None and idx < len(texts) else ""

    name = cell("name").strip()
    symbol = cell("symbol").strip().upper()
    # Symbol may ride inside the designation: "… 2025-2030 (FSNLC.O1)".
    match = _BOND_SYMBOL_RE.search(symbol) or _BOND_SYMBOL_RE.search(name)
    if match:
        symbol = match.group(1)
    elif len(symbol) not in (4, 5) or not symbol.isalpha():
        return None
    if not name:
        name = symbol
    coupon = _parse_float(cell("coupon_rate"))
    maturity = _parse_maturity(cell("maturity"))
    issuer = cell("issuer").strip() or None
    # Rate / maturity / issuer often appear only inside the designation
    # ("GSS BAOBAB 6,80% 2024-2029").
    designation = _DESIGNATION_RE.search(name.replace("\n", " "))
    if designation:
        if coupon is None:
            coupon = _parse_float(designation.group("rate"))
        if maturity is None:
            maturity = _parse_maturity(designation.group("years"))
        if issuer is None:
            issuer = " ".join(designation.group("name").split()) or None
    return {
        "symbol": symbol,
        "name": name,
        "coupon_rate": coupon,
        "maturity": maturity,
        "issuer": issuer,
        "category": cell("category").strip() or None,
        "nominal": _parse_float(cell("nominal")),
        "cours_actuel": _parse_float(cell("cours_actuel")),
        "cours_veille": _parse_float(cell("cours_veille")),
        "variation_pct": _parse_float(cell("variation_pct")),
        "volume": _parse_float(cell("volume")),
        "value_fcfa": _parse_float(cell("value_fcfa")),
    }


def _parse_bonds_html(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html.replace("\xa0", ""), "html.parser")
    out: list[dict[str, Any]] = []
    for table in soup.find_all("table"):
        colmap: dict[str, int] | None = None
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if len(cells) < 2:
                continue
            texts = [c.get_text(strip=True) for c in cells]
            # Header row: its cells map to known columns. Data rows mentioning
            # "taux"/"obligation" must not be swallowed as headers.
            if colmap is None:
                colmap = _build_column_map(texts)
                if colmap:
                    continue
                continue
            if any(t.strip().upper() == "TOTAL" for t in texts):
                continue
            row = _bond_from_texts(texts, colmap)
            if row:
                out.append(row)
        if out:
            break  # first bond-looking table wins
    # Fallback: designations in plain text ("… 8,15% 2025-2030 (FSNLC.O1)").
    if not out:
        text = soup.get_text(separator="\n")
        for line in text.splitlines():
            match = _DESIGNATION_RE.search(line.strip())
            if not match:
                continue
            name = " ".join((match.group("name") or "").split())
            symbol = (match.group("symbol") or "").strip().upper()
            if not symbol or not _BOND_SYMBOL_RE.fullmatch(symbol):
                continue
            if len(name) < 4:
                continue
            out.append({
                "symbol": symbol,
                "name": f"{name} {match.group('rate')}% {match.group('years')}",
                "coupon_rate": _parse_float(match.group("rate")),
                "maturity": _parse_maturity(match.group("years")),
                "issuer": name or None,
                "category": None,
                "nominal": None,
                "cours_actuel": None,
                "cours_veille": None,
                "variation_pct": None,
                "volume": None,
                "value_fcfa": None,
            })
    # Dedupe by symbol (keep first).
    seen: set[str] = set()
    unique = []
    for row in out:
        if row["symbol"] not in seen:
            seen.add(row["symbol"])
            unique.append(row)
    return unique


def fetch_bonds() -> list[dict[str, Any]]:
    """Current BRVM bond listings from Rich Bourse. Empty list when the source
    is down — callers must tolerate it (registry/snapshot fallbacks)."""
    try:
        resp = http_get(RICHBOURSE_BONDS_URL, timeout=30, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
    except Exception as e:
        logger.warning("Bond page fetch failed (%s): %s", RICHBOURSE_BONDS_URL, e)
        return []
    return _parse_bonds_html(resp.text)


def fetch_and_save_bonds() -> dict[str, Any]:
    """Refresh the local registry with the current listings (cumulative merge)."""
    from app.utils.brvm_bonds import save_bonds

    bonds = fetch_bonds()
    if not bonds:
        return {"count": 0, "saved": False}
    total = save_bonds(bonds, source_url=RICHBOURSE_BONDS_URL, source_name="Rich Bourse")
    return {"count": total, "saved": True}
