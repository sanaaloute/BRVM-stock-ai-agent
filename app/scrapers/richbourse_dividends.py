"""Fetch announced dividends from Rich Bourse dividende page."""
from __future__ import annotations

import logging
import re
import time
from typing import Any

from bs4 import BeautifulSoup

import config
from app.utils.http_client import http_get

logger = logging.getLogger(__name__)

DIVIDENDE_URL = getattr(
    config, "RICHBOURSE_DIVIDENDE_URL", "https://www.richbourse.com/common/dividende/index"
)
SLEEP = getattr(config, "SLEEP_SECONDS", 2)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"
BASE = "https://www.richbourse.com"

_FR_MONTHS = {
    "janv": 1, "jan": 1, "janvier": 1,
    "févr": 2, "fevr": 2, "février": 2, "fevrier": 2, "fév": 2, "fev": 2,
    "mars": 3, "mar": 3,
    "avr": 4, "avril": 4,
    "mai": 5,
    "juin": 6, "jun": 6,
    "juil": 7, "juillet": 7,
    "août": 8, "aout": 8,
    "sept": 9, "sep": 9, "septembre": 9,
    "oct": 10, "octobre": 10,
    "nov": 11, "novembre": 11,
    "déc": 12, "dec": 12, "décembre": 12, "decembre": 12,
}


def parse_num_fr(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    s = str(value).replace("\xa0", " ").replace(" ", " ").strip()
    s = s.replace(" ", "").replace("%", "").replace(",", ".").strip()
    if not s or s in ("-", "—"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_day_month_fr(value: Any) -> tuple[int, int] | None:
    """Parse '26 oct.' / '22 mai' / ISO dates into (month, day) for sorting."""
    if not value:
        return None
    s = str(value).replace("\xa0", " ").replace(" ", " ").strip().lower()
    m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        mm, dd = int(m_iso.group(2)), int(m_iso.group(3))
        return (mm, dd) if 1 <= mm <= 12 and 1 <= dd <= 31 else None
    m_fr = re.search(r"(\d{1,2})\s*([a-zéûôà]+)", s)
    if m_fr:
        dd = int(m_fr.group(1))
        token = m_fr.group(2).rstrip(".")
        mm = _FR_MONTHS.get(token) or _FR_MONTHS.get(token[:4].rstrip(".")) or _FR_MONTHS.get(token[:3])
        if mm and 1 <= dd <= 31:
            return (mm, dd)
    return None


def normalize_dividend_status(raw: Any) -> tuple[str | None, str | None]:
    s = (str(raw).strip().lower() if raw is not None else "")
    if not s:
        return None, None
    if "versé" in s or "verse" in s or "payé" in s or "paye" in s:
        if "pas encore" in s and ("à venir" in s or "a venir" in s):
            return "upcoming", "À venir"
        return "paid", "Versé"
    if "provisoire" in s:
        return "provisional", "Provisoire"
    if "venir" in s:
        return "upcoming", "À venir"
    return "unknown", str(raw).strip()[:24]


def _split_names(raw: str) -> list[str]:
    parts = re.split(r",|\s+et\s+", raw or "")
    out = []
    for p in parts:
        name = p.strip().strip(".").strip()
        if name and len(name) <= 80:
            out.append(name)
    return out


def extract_dividend_meta(page_text: str) -> dict[str, Any]:
    text = re.sub(r"\s+", " ", page_text or "").strip()
    meta: dict[str, Any] = {
        "fiscal_year": None,
        "payment_year": None,
        "net_of_tax": None,
        "price_date_label": None,
        "non_payeurs": [],
        "non_annonces": [],
    }
    m = re.search(r"Dividendes de l['’]exercice\s+(\d{4})\s+versés en\s+(\d{4})", text, re.IGNORECASE)
    if m:
        meta["fiscal_year"] = int(m.group(1))
        meta["payment_year"] = int(m.group(2))
    if "irvm" in text.lower():
        meta["net_of_tax"] = True
    md = re.search(r"Rendements calculés sur les cours du\s+([^.;]+)", text, re.IGNORECASE)
    if md:
        meta["price_date_label"] = md.group(1).strip()
    mnp = re.search(r"décidé de ne pas verser de dividende cette année\s*:\s*([^.]+)", text, re.IGNORECASE)
    if mnp:
        meta["non_payeurs"] = _split_names(mnp.group(1))
    mna = re.search(r"n['’]ont annoncé, à ce jour, ni dividende ni décision de ne pas en verser\s*:\s*([^.]+)", text, re.IGNORECASE)
    if mna:
        meta["non_annonces"] = _split_names(mna.group(1))
    return meta


def _column_map(header_cells: list[Any]) -> dict[str, int]:
    """Resolve column positions by header label (fallback to legacy positions)."""
    labels = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)).upper() for c in header_cells]
    idx: dict[str, int] = {"company": 1, "dividende": 2, "yield": 3, "ex": 4, "pay": 5, "status": 6}
    for i, lbl in enumerate(labels):
        if "SOCIÉTÉ" in lbl or "SOCIETE" in lbl:
            idx["company"] = i
        if lbl.startswith("DIVIDENDE"):
            idx["dividende"] = i
        if "RENDEMENT" in lbl:
            idx["yield"] = i
        if "DÉTACHEMENT" in lbl or "DETACHEMENT" in lbl or "EX-DIVIDENDE" in lbl or "EX DIVIDENDE" in lbl:
            idx["ex"] = i
        if "PAIEMENT" in lbl and "DÉTACH" not in lbl and "DETACH" not in lbl:
            idx["pay"] = i
        if "STATUT" in lbl:
            idx["status"] = i
    return idx


def fetch_richbourse_dividends(limit: int = 50, symbol: str | None = None) -> dict[str, Any]:
    """
    Fetch announced dividends from Rich Bourse.
    Returns {source, url, date_page, meta, items: [{company, symbol, dividende,
    rendement, ex_dividende, date_paiement, statut, status, status_label}], error?}.
    Amounts are net of IRVM as published by the source; `dividende` may reflect
    pre-split nominal (normalize against current price/yield before display).
    If symbol is set, filter to that company.
    """
    out: dict[str, Any] = {
        "source": "richbourse_dividends",
        "url": DIVIDENDE_URL,
        "date_page": "",
        "meta": {},
        "items": [],
        "error": None,
    }

    try:
        if SLEEP > 0:
            time.sleep(SLEEP)
        resp = http_get(DIVIDENDE_URL, timeout=30, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
    except Exception as e:
        logger.warning("Fetch failed for %s: %s", DIVIDENDE_URL, e)
        out["error"] = str(e)
        return out

    full_text = soup.get_text(" ", strip=True)
    meta = extract_dividend_meta(full_text)
    out["meta"] = meta

    months_re = re.compile(
        r"janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre",
        re.IGNORECASE,
    )
    for p in soup.find_all(["p", "div"]):
        text = re.sub(r"\s+", " ", (p.get_text() or "")).strip()
        if "Dividendes de l'exercice" in text or "Dividendes de l’exercice" in text:
            if len(text) <= 600:
                out["date_page"] = text
                break
    if not out["date_page"]:
        for p in soup.find_all(["p", "div"]):
            text = (p.get_text() or "").strip()
            if months_re.search(text) and re.search(r"\d{4}", text) and len(text) <= 600:
                out["date_page"] = text
                break

    filter_upper = (symbol or "").strip().upper()
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        header = rows[0] if rows else None
        header_text = (header.get_text() or "").upper() if header else ""
        if "SOCIÉTÉ" not in header_text and "SOCIETE" not in header_text:
            continue
        if "DIVIDENDE" not in header_text:
            continue
        hcells = header.find_all(["th", "td"]) if header else []
        col = _column_map(hcells)

        def cell_text(cells: list[Any], key: str, fallback: int) -> str:
            i = col.get(key, fallback)
            if 0 <= i < len(cells):
                return (cells[i].get_text() or "").strip()
            return ""

        max_req = max(col.get("company", 1), col.get("dividende", 2), col.get("yield", 3), col.get("ex", 4), col.get("pay", 5))
        for row in rows[1:]:
            cells = row.find_all("td")
            if len(cells) <= max_req or len(cells) < 4:
                continue
            company_cell = cells[col["company"]]
            company_link = company_cell.find("a", href=True)
            company_name = (company_link.get_text() or "").strip() if company_link else (company_cell.get_text() or "").strip()
            sym = ""
            if company_link:
                href = company_link.get("href", "")
                if "/mouvements/index/" in href:
                    sym = href.split("/mouvements/index/")[-1].split("/")[0].split("?")[0].upper()
            dividende = cell_text(cells, "dividende", 2)
            rendement = cell_text(cells, "yield", 3)
            ex_div = cell_text(cells, "ex", 4)
            date_paiement = cell_text(cells, "pay", 5)
            statut = cell_text(cells, "status", 6)
            status_code, status_label = normalize_dividend_status(statut)
            if symbol and filter_upper and filter_upper not in (company_name.upper() + sym):
                continue
            out["items"].append({
                "company": company_name,
                "symbol": sym or None,
                "dividende": dividende,
                "rendement": rendement,
                "ex_dividende": ex_div,
                "date_paiement": date_paiement,
                "statut": statut,
                "status": status_code,
                "status_label": status_label,
            })
        break

    # Limit applied after the symbol filter, not before
    out["items"] = out["items"][:limit]
    return out
