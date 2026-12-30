"""Sika Finance Pro financial statements & quantitative metrics fetcher.

Fetches the public ``/finance/{SYMBOL}.{cc}`` and ``/quantitative/{SYMBOL}.{cc}``
pages of ``pro.sikafinance.com`` via Tavily extract (direct HTTP and headless
browsers are Cloudflare-challenged on this host; Tavily extract returns the
server-rendered markdown tables cleanly).

Per-share values (BNPA, Dividende) are already adjusted for stock splits on
these pages, and money values are expressed in millions of FCFA (MFCFA).

Cache: ``app/data/financials/{SYMBOL}.json`` (atomic write, weekly refresh).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config
from app.utils.http_client import http_get

logger = logging.getLogger(__name__)

SIKAPRO_BASE = "https://pro.sikafinance.com"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "financials"
SLEEP = float(getattr(config, "SLEEP_SECONDS", 2) or 0)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"
MIN_CONTENT_LEN = 400

# label (lowercase) -> (canonical_key, kind, canonical_label)
# kind: money (MFCFA), pct (already in % points, e.g. 18.91 for 18.91%), per_share
# (FCFA/share, split-adjusted), multiple (e.g. PER, levier), number.
_INCOME_MAP = {
    "chiffre d'affaires": ("revenue", "money", "Chiffre d'affaires"),
    "croissance ca": ("revenue_growth_pct", "pct", "Croissance du CA"),
    "ebit": ("ebit", "money", "EBIT (résultat d'exploitation)"),
    "ebitda": ("ebitda", "money", "EBITDA"),
    "charges d'exploitation": ("operating_expenses", "money", "Charges d'exploitation"),
    "résultat net": ("net_income", "money", "Résultat net"),
    "resultat net": ("net_income", "money", "Résultat net"),
    "croissance rn": ("net_income_growth_pct", "pct", "Croissance du résultat net"),
    "dividende": ("dividend", "per_share", "Dividende net / action"),
}

_BALANCE_MAP = {
    "capitaux propres": ("equity", "money", "Capitaux propres"),
    "dette nette": ("net_debt", "money", "Dette nette"),
    "trésorerie": ("cash", "money", "Trésorerie"),
    "tresorerie": ("cash", "money", "Trésorerie"),
    "dépôts clientèle": ("customer_deposits", "money", "Dépôts clientèle"),
    "depots clientèle": ("customer_deposits", "money", "Dépôts clientèle"),
    "depots clientele": ("customer_deposits", "money", "Dépôts clientèle"),
    "crédits clientèle": ("customer_loans", "money", "Crédits clientèle"),
    "credits clientèle": ("customer_loans", "money", "Crédits clientèle"),
    "credits clientele": ("customer_loans", "money", "Crédits clientèle"),
    "total bilan": ("total_assets", "money", "Total bilan"),
}

_RATIO_MAP = {
    "bnpa": ("eps", "per_share", "BPA (BNPA)"),
    "per": ("per", "multiple", "PER"),
    "marge nette": ("net_margin_pct", "pct", "Marge nette"),
    "marge d'exploitation": ("operating_margin_pct", "pct", "Marge opérationnelle"),
    "return on equity": ("roe_pct", "pct", "ROE"),
    "return on assets": ("roa_pct", "pct", "ROA"),
    "levier financier": ("leverage", "multiple", "Levier financier"),
    "autonomie financière": ("financial_autonomy_pct", "pct", "Autonomie financière"),
    "autonomie financiere": ("financial_autonomy_pct", "pct", "Autonomie financière"),
    "ratio endettement net": ("net_debt_to_equity_pct", "pct", "Endettement net / capitaux propres"),
    "crédits/dépôts": ("loan_to_deposit_pct", "pct", "Crédits / dépôts"),
    "credits/depots": ("loan_to_deposit_pct", "pct", "Crédits / dépôts"),
    "coefficient d'exploitation": ("cost_to_income_pct", "pct", "Coefficient d'exploitation"),
    "ratio tier i": ("tier1_pct", "pct", "Ratio Tier I"),
    "ratio de solvabilité": ("solvency_pct", "pct", "Ratio de solvabilité"),
    "ratio de solvabilite": ("solvency_pct", "pct", "Ratio de solvabilité"),
    "coût du risque": ("cost_of_risk", "money", "Coût du risque"),
    "cout du risque": ("cost_of_risk", "money", "Coût du risque"),
}


def _normalize_text(s: str) -> str:
    s = (s or "").replace("\xa0", " ").replace("\u202f", " ").replace("**", "")
    return re.sub(r"\s+", " ", s).strip()


def parse_number(value: Any) -> float | None:
    """Parse a French number cell ("1 923 122", "-76,92%", "0,24x", "-%") to float.

    Percent and 'x' suffixes are stripped: the returned value is the numeric
    value as displayed (18.91 for '18,91%', -76.92 for '-76,92%'). None on '-'.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace("**", "")
    if not s or s in ("-", "—", "-%", "–"):
        return None
    s = s.replace("\xa0", " ").replace("\u202f", " ")
    s = s.replace(" ", "").replace(",", ".").strip()
    s = re.sub(r"(?i)(%|x)$", "", s)
    s = re.sub(r"(?i)fcfa$", "", s)
    try:
        return float(s)
    except ValueError:
        return None


def _split_cells(line: str) -> list[str]:
    """Split '| a | b |' -> ['a', 'b'], preserving an empty first label cell."""
    raw = line.replace("**", "").strip()
    if raw.startswith("|"):
        raw = raw[1:]
    if raw.endswith("|"):
        raw = raw[:-1]
    return [c.strip() for c in raw.split("|")]


def _is_table_line(line: str) -> bool:
    return line.strip().startswith("|")


def _parse_year_table(table_lines: list[str]) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Return (years, [(row_label, values_by_year_position), ...]).

    Tavily markdown tables appear in two header variants on these pages:
      A: "|  | 2021 | 2022 | 2023 | 2024 | 2025 |"
      B: "| 2021 | 2022 | 2023 | 2024 | 2025 |  |"
    Data rows in BOTH variants keep the row label at index 0 followed by the
    year values in order. So we extract ordered years from the header and map
    data cells positionally after the label (cells[1..len(years)]).
    """
    if len(table_lines) < 2:
        return [], []
    header = _split_cells(table_lines[0])
    years: list[str] = []
    for cell in header:
        m = re.fullmatch(r"\s*(20\d{2})\s*", cell.replace("**", ""))
        if m:
            years.append(m.group(1))
    if len(years) < 2:
        return [], []
    rows: list[tuple[str, list[str]]] = []
    for ln in table_lines[1:]:
        if "---" in ln and set(ln.replace(" ", "")) <= set("|-:"):
            continue
        cells = _split_cells(ln)
        if not cells:
            continue
        label = _normalize_text(cells[0])
        if not label:
            continue
        vals = []
        for pos in range(1, len(years) + 1):
            vals.append(cells[pos] if pos < len(cells) else "")
        rows.append((label, vals))
    return years, rows


def _extract_tables(block_lines: list[str]) -> list[list[str]]:
    tables: list[list[str]] = []
    cur: list[str] = []
    for ln in block_lines:
        if _is_table_line(ln):
            cur.append(ln.strip())
        else:
            if cur:
                tables.append(cur)
                cur = []
    if cur:
        tables.append(cur)
    return tables


def _merge_metric_rows(
    sections_lines: list[str],
    key_map: dict[str, tuple[str, str, str]],
) -> dict[str, Any]:
    """Merge every year-header table inside a section into canonical metrics."""
    tables = _extract_tables(sections_lines)
    all_years: list[str] = []
    metrics: dict[str, dict[str, Any]] = {}
    for t in tables:
        years, rows = _parse_year_table(t)
        if not years:
            continue
        for y in years:
            if y not in all_years:
                all_years.append(y)
        for raw_label, vals in rows:
            norm = raw_label.lower().strip()
            mapped = key_map.get(norm)
            if mapped is None:
                continue
            key, kind, label = mapped
            entry = metrics.setdefault(key, {"label": label, "kind": kind, "values": {}})
            for yi, yr in enumerate(years):
                val = parse_number(vals[yi]) if yi < len(vals) else None
                if val is not None:
                    entry["values"][yr] = val
    all_years.sort()
    # Prune metrics that ended up with no numeric value.
    metrics = {k: v for k, v in metrics.items() if v["values"]}
    return {"years": all_years, "metrics": metrics}


def _split_markdown_sections(content: str) -> dict[str, list[str]]:
    """Group body lines by their '## ' heading (level-2 only)."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in content.splitlines():
        line = raw.strip()
        if line.startswith("## ") and not line.startswith("### "):
            current = line[3:].strip().lower()
            sections.setdefault(current, [])
        elif line.startswith("# ") and not line.startswith("## "):
            current = None
        elif current is not None:
            sections[current].append(raw)
    return sections


def parse_finance_markdown(content: str, symbol: str = "") -> dict[str, Any]:
    """Parse Tavily markdown of /finance/{SYM}.{cc} into structured blocks."""
    sections = _split_markdown_sections(content)
    income_lines = sections.get("compte de résultat") or sections.get("compte de resultat") or []
    balance_lines = sections.get("bilan") or []
    ratio_lines = sections.get("ratios financiers") or []

    income = _merge_metric_rows(income_lines, _INCOME_MAP)
    balance = _merge_metric_rows(balance_lines, _BALANCE_MAP)
    ratios = _merge_metric_rows(ratio_lines, _RATIO_MAP)

    # Sector comparison table: header has PER / ROE / ... instead of years.
    sector_peers: list[dict[str, Any]] = []
    sector_year: int | None = None
    for title, lines in sections.items():
        if title.startswith("comparaison financière au secteur") or title.startswith("comparaison financiere au secteur"):
            ym = re.search(r"\b(20\d{2})\b", title)
            if ym:
                sector_year = int(ym.group(1))
            from app.utils.brvm_companies import get_name_to_symbol

            name_to_sym = {}
            try:
                name_to_sym = get_name_to_symbol() or {}
            except Exception:
                name_to_sym = {}

            for t in _extract_tables(lines):
                if not t:
                    continue
                header = [c.lower().strip() for c in _split_cells(t[0])]
                # Ordered metric keys (positional mapping to cells[1:]), immune
                # to leading/trailing empty header cells from Tavily.
                col_fields: list[str] = []
                for h in header:
                    if h in ("", "---") or h.startswith(":-"):
                        continue
                    field = None
                    if h == "per" or h.startswith("per "):
                        field = "per"
                    elif "roe" in h:
                        field = "roe_pct"
                    elif "marge" in h:
                        field = "operating_margin_pct"
                    elif "rendement" in h:
                        field = "dividend_yield_pct"
                    elif "price to book" in h or "pbr" in h:
                        field = "pbr"
                    if field and field not in col_fields:
                        col_fields.append(field)
                if not col_fields:
                    continue
                for ln in t[1:]:
                    if "---" in ln and set(ln.replace(" ", "")) <= set("|-:"):
                        continue
                    cells = _split_cells(ln)
                    if len(cells) < 2:
                        continue
                    first = cells[0]
                    # Drop embedded flag/logo images before reading the link/text
                    first_clean = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", first).strip()
                    m_link = re.search(r"\[([^\]]+)\]\(([^)]+)\)", first_clean)
                    peer_sym = ""
                    if m_link:
                        peer_name = _normalize_text(m_link.group(1))
                        url = m_link.group(2)
                        sm = re.search(r"/fiche/([A-Za-z0-9]+)(?:\.[a-z]{2})?(?:[/?#]|$)", url, re.I)
                        if sm:
                            peer_sym = sm.group(1).upper()
                    else:
                        peer_name = _normalize_text(first_clean)
                    if not peer_name:
                        continue
                    if not peer_sym:
                        # Fallback symbol lookup by normalized company name
                        from app.utils.brvm_companies import resolve_to_symbol
                        peer_sym = resolve_to_symbol(peer_name) or ""
                    entry: dict[str, Any] = {"symbol": peer_sym or None, "name": peer_name}
                    for i, field in enumerate(col_fields):
                        pos = i + 1
                        entry[field] = parse_number(cells[pos]) if pos < len(cells) else None
                    sector_peers.append(entry)
            break

    company_name = ""
    m_title = re.search(r"^#\s+([^\n#]+)$", content, re.M)
    if m_title:
        company_name = _normalize_text(m_title.group(1))

    return {
        "company_name": company_name,
        "income_statement": income,
        "balance_sheet": balance,
        "ratios": ratios,
        "sector_comparison": {"year": sector_year, "peers": sector_peers},
    }


def parse_quant_markdown(content: str) -> dict[str, Any] | None:
    """Parse the latest row of /quantitative/{SYM}.{cc} (Bêta, Corrélation, ...)."""
    for t in _extract_tables(content.splitlines()):
        if len(t) < 2:
            continue
        header = [c.lower() for c in _split_cells(t[0])]
        if not header or "date" not in header[0]:
            continue
        joined = " ".join(header)
        if "volatilité" not in joined and "volatilite" not in joined:
            continue
        for ln in t[1:]:
            if "---" in ln and set(ln.replace(" ", "")) <= set("|-:"):
                continue
            cells = _split_cells(ln)
            if len(cells) < 7:
                continue
            dm = re.match(r"(\d{2})/(\d{2})/(\d{4})", cells[0].strip())
            date_iso = f"{dm.group(3)}-{dm.group(2)}-{dm.group(1)}" if dm else cells[0].strip()
            row = {
                "date": date_iso,
                "beta": parse_number(cells[1]),
                "correlation_pct": parse_number(cells[2]),
                "kelly_pct": parse_number(cells[3]),
                "volatility_annual_pct": parse_number(cells[4]),
                "alpha_pct": parse_number(cells[5]),
                "relative_strength_pct": parse_number(cells[6]),
            }
            if any(v is not None for k, v in row.items() if k != "date"):
                return row
    return None


def has_core_data(data: dict[str, Any] | None) -> bool:
    if not isinstance(data, dict):
        return False
    inc = data.get("income_statement") or {}
    metrics = inc.get("metrics") or {}
    return bool(metrics.get("revenue") or metrics.get("net_income"))


def _tavily_extract(url: str) -> str:
    if not getattr(config, "TAVILY_API_KEY", ""):
        return ""
    sleep_s = float(getattr(config, "SLEEP_SECONDS", 2) or 0)
    if sleep_s > 0:
        time.sleep(min(sleep_s, 5.0))
    from tavily import TavilyClient

    resp = TavilyClient(api_key=config.TAVILY_API_KEY).extract(urls=[url])
    results = (resp or {}).get("results") or []
    if results and isinstance(results[0], dict):
        return (results[0].get("raw_content") or results[0].get("content") or "").strip()
    return ""


def _direct_markdown(url: str) -> str:
    """Fallback direct HTTP parse (rarely passes Cloudflare on pro.sikafinance)."""
    resp = http_get(url, timeout=20, retries=1, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(resp.text, "html.parser")
    out_lines: list[str] = []
    for el in soup.find_all(["h1", "h2", "table"]):
        if el.name == "h1":
            out_lines.append("# " + el.get_text(" ", strip=True))
        elif el.name == "h2":
            out_lines.append("## " + el.get_text(" ", strip=True))
        else:
            for tr in el.find_all("tr"):
                cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
                if cells:
                    out_lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(out_lines)


def fetch_financials(
    symbol: str,
    country_code: str | None = None,
    include_quant: bool | None = None,
) -> dict[str, Any]:
    """Fetch and parse financial statements (+ optional quant) for one symbol.

    Never raises: on failure returns a dict with ``error`` and no core data
    (caller must not overwrite an existing good cache with it).
    """
    from app.utils.brvm_companies import get_country_code_for_symbol

    sym = (symbol or "").strip().upper()
    cc = (country_code or get_country_code_for_symbol(sym) or "ci").strip().lower()[:2]
    url = f"{SIKAPRO_BASE}/finance/{sym}.{cc}"
    out: dict[str, Any] = {
        "symbol": sym,
        "country_code": cc,
        "source": "sikafinance_pro",
        "currency_unit": "MFCFA",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_url": url,
        "company_name": "",
        "income_statement": {"years": [], "metrics": {}},
        "balance_sheet": {"years": [], "metrics": {}},
        "ratios": {"years": [], "metrics": {}},
        "sector_comparison": {"year": None, "peers": []},
        "quant": None,
        "error": None,
    }
    content = ""
    try:
        content = _tavily_extract(url)
    except Exception as e:
        logger.warning("Tavily finance extract failed for %s: %s", sym, e)
    if len(content) < MIN_CONTENT_LEN:
        try:
            content = _direct_markdown(url) or ""
        except Exception as e:
            logger.info("Direct finance fallback failed for %s: %s", sym, e)
            content = ""

    if content:
        parsed = parse_finance_markdown(content, symbol=sym)
        for k in ("company_name", "income_statement", "balance_sheet", "ratios", "sector_comparison"):
            out[k] = parsed[k]

    if include_quant is None:
        include_quant = bool(getattr(config, "SIKA_FINANCIALS_INCLUDE_QUANT", True))
    if include_quant and getattr(config, "TAVILY_API_KEY", ""):
        try:
            qcontent = _tavily_extract(f"{SIKAPRO_BASE}/quantitative/{sym}.{cc}")
            if qcontent:
                out["quant"] = parse_quant_markdown(qcontent)
        except Exception as e:
            logger.info("Quant extract failed for %s: %s", sym, e)

    if not has_core_data(out):
        out["error"] = "no_financial_data"
    return out


def save_financials(symbol: str, data: dict[str, Any], save_dir: Path | None = None) -> Path | None:
    """Atomically persist financials JSON (refuses payloads without core data)."""
    if not has_core_data(data):
        logger.warning("Refusing to save financials without core data for %s", symbol)
        return None
    sym = (symbol or "").strip().upper()
    dir_path = Path(save_dir) if save_dir else DATA_DIR
    dir_path.mkdir(parents=True, exist_ok=True)
    path = dir_path / f"{sym}.json"
    tmp_path = path.with_suffix(".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    return path


def load_financials(symbol: str, load_dir: Path | None = None) -> dict[str, Any] | None:
    """Load cached financials for a symbol (None when absent/corrupt)."""
    dir_path = Path(load_dir) if load_dir else DATA_DIR
    path = dir_path / f"{(symbol or '').strip().upper()}.json"
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception as e:
        logger.warning("Failed to load financials %s: %s", path, e)
        return None


def financials_is_fresh(data: dict[str, Any] | None, max_age_days: int | None = None) -> bool:
    """True when fetched_at is younger than SIKA_FINANCIALS_REFRESH_DAYS."""
    if not data or not has_core_data(data):
        return False
    days = max_age_days if max_age_days is not None else int(getattr(config, "SIKA_FINANCIALS_REFRESH_DAYS", 7))
    raw = data.get("fetched_at") or ""
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    age_sec = (datetime.now(timezone.utc) - dt).total_seconds()
    return age_sec < days * 86400
