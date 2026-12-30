"""Fetch BRVM / UEMOA market news from Sika Finance actualités bourse BRVM page.

Only real article URLs (``/marches/<slug>_<numeric-id>``) are accepted so section
menus, currency converters, index pages and CEMAC landing links never leak into
the news feed. CEMAC-focused items are excluded: BRVM operates in the UEMOA zone.
"""
from __future__ import annotations

import email.utils
import logging
import re
import time
import unicodedata
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

import config
from app.utils.http_client import http_get

logger = logging.getLogger(__name__)

ACTUALITES_URL = getattr(
    config, "SIKAFINANCE_ACTUALITES_URL", "https://www.sikafinance.com/marches/actualites_bourse_brvm"
)
SLEEP = getattr(config, "SLEEP_SECONDS", 2)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"
BASE = "https://www.sikafinance.com"

_ARTICLE_PATH_RE = re.compile(r"^/marches/[^/?#]+_\d{4,}$", re.I)
_MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+)\)\s*([^\n]*)")
_DATE_RE = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")

_CEMAC_TERMS = (
    "cemac",
    "cameroun",
    "gabon",
    "centrafrique",
    "tchad",
    "guinee equatoriale",
    "brazzaville",
    "republique du congo",
)
_BOILERPLATE_MARKERS = (
    "retrouvez toute l'actualite economique",
    "a voir aussi des editions speciales",
    "par les analystes de sika finance",
)
_MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def _norm_ascii(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def is_valid_market_article_url(url: str) -> bool:
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if host not in ("sikafinance.com", "www.sikafinance.com"):
        return False
    if p.query or p.fragment:
        return False
    return bool(_ARTICLE_PATH_RE.match(p.path or ""))


def is_cemac_focused(title: str, url: str = "") -> bool:
    blob = _norm_ascii(f"{title or ''} {url or ''}")
    return any(term in blob for term in _CEMAC_TERMS)


def _clean_snippet(raw: str) -> str:
    s = _MARKDOWN_IMAGE_RE.sub("", raw or "")
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    parts = re.split(r"(?<=[.!?])\s+|\n+", s)
    kept: list[str] = []
    for p in parts:
        p_clean = " ".join(p.split()).strip(" -\u2022\t")
        if not p_clean:
            continue
        norm = _norm_ascii(p_clean)
        if any(m in norm for m in _BOILERPLATE_MARKERS):
            continue
        if not kept and len(p_clean) < 25:
            continue
        kept.append(p_clean)
    joined = " ".join(kept).strip()
    if not joined:
        return ""
    if len(joined) > 280:
        joined = joined[:277].rsplit(" ", 1)[0] + "..."
    return joined


def _article_id(url: str) -> str:
    m = re.search(r"_(\d+)$", urlparse(url).path or "")
    return m.group(1) if m else ""


def _fmt_date_fr(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    m = _DATE_RE.search(s)
    if m:
        d, mo, y = m.group(0).split("/")
        return f"{int(d):02d}/{int(mo):02d}/{y}"
    try:
        return email.utils.parsedate_to_datetime(s).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(s[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def filter_market_news_items(items: list[dict[str, Any]], limit: int = 25) -> list[dict[str, Any]]:
    """Keep only real, non-CEMAC BRVM/West-Africa article entries, deduped and clean."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        url = (str(it.get("url") or it.get("link") or "")).strip()
        if url.startswith("/"):
            url = urljoin(BASE, url)
        if not is_valid_market_article_url(url):
            continue
        canonical = url.replace("https://", "").replace("www.", "").rstrip("/")
        if canonical in seen:
            continue
        title = " ".join(str(it.get("title") or "").split()).strip()
        if len(title) < 12 or is_cemac_focused(title, url):
            continue
        raw_snip = str(it.get("snippet") or it.get("content") or "")
        snippet = _clean_snippet(raw_snip)
        if _norm_ascii(snippet).startswith(_norm_ascii(title)[:25]):
            snippet = _clean_snippet(raw_snip.replace(title, " ", 1))
        seen.add(canonical)
        out.append({
            "date": _fmt_date_fr(it.get("date")),
            "title": title,
            "url": url,
            "snippet": snippet,
        })
        if len(out) >= limit:
            break
    return out


def parse_actualites_markdown(raw_md: str) -> list[dict[str, Any]]:
    """Parse Tavily markdown bullets: ``- ![](img) [Title](url_id) Snippet...``."""
    raw_items: list[dict[str, Any]] = []
    for line in (raw_md or "").splitlines():
        if "sikafinance.com/marches/" not in line:
            continue
        m = _MD_LINK_RE.search(line)
        if not m:
            continue
        title, url, rest = m.group(1).strip(), m.group(2).strip(), m.group(3)
        raw_items.append({"title": title, "url": url, "snippet": rest, "date": ""})
    return filter_market_news_items(raw_items, limit=50)


def parse_actualites_html(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html or "", "html.parser")
    raw_items: list[dict[str, Any]] = []
    for a in soup.find_all("a", href=True):
        href = str(a.get("href") or "").strip()
        if "/marches/" not in href:
            continue
        full_url = urljoin(BASE, href)
        if not is_valid_market_article_url(full_url):
            continue
        title = (a.get_text() or "").strip()
        if not title:
            continue
        date_str = ""
        snippet = ""
        parent = a.parent
        if parent:
            text = parent.get_text(" ", strip=True)
            dm = _DATE_RE.search(text)
            if dm:
                date_str = dm.group(0)
            snippet = _clean_snippet(text.replace(title, " ", 1).replace(date_str, " "))
        raw_items.append({"date": date_str, "title": title, "url": full_url, "snippet": snippet})
    return filter_market_news_items(raw_items, limit=50)


def _enrich_dates_from_search(items: list[dict[str, Any]]) -> None:
    """Best-effort fill missing dates via one Tavily news search (matched by article id)."""
    if not items or not getattr(config, "TAVILY_API_KEY", None):
        return
    try:
        from tavily import TavilyClient

        client = TavilyClient(api_key=config.TAVILY_API_KEY)
        r = client.search(
            query="BRVM bourse actualités marché UEMOA",
            include_domains=["sikafinance.com"],
            topic="news",
            days=45,
            max_results=20,
            search_depth="basic",
        )
        date_by_id: dict[str, str] = {}
        for res in r.get("results") or []:
            url = str(res.get("url") or "")
            aid = _article_id(url) if url else ""
            d = _fmt_date_fr(res.get("published_date"))
            if aid and d and aid not in date_by_id:
                date_by_id[aid] = d
        for it in items:
            if not it.get("date"):
                aid = _article_id(it.get("url") or "")
                if aid in date_by_id:
                    it["date"] = date_by_id[aid]
    except Exception as e:
        logger.info("Date enrichment skipped: %s", e)


def _fetch_tavily_listing(limit: int) -> list[dict[str, Any]]:
    if not getattr(config, "TAVILY_API_KEY", None):
        return []
    from tavily import TavilyClient

    client = TavilyClient(api_key=config.TAVILY_API_KEY)
    r = client.extract([ACTUALITES_URL])
    items: list[dict[str, Any]] = []
    for res in r.get("results") or []:
        raw = res.get("raw_content") or ""
        if raw:
            items.extend(parse_actualites_markdown(raw))
    items = filter_market_news_items(items, limit=limit)
    _enrich_dates_from_search(items)
    return items


def fetch_sikafinance_actualites(limit: int = 20) -> dict[str, Any]:
    """
    Fetch BRVM / UEMOA market news from Sika Finance actualités bourse BRVM page.
    Returns {source, items: [{date, title, url, snippet}], error?}.
    """
    out: dict[str, Any] = {
        "source": "sikafinance_actualites",
        "items": [],
        "error": None,
    }

    # 1) Direct HTML when not blocked (strictly filtered to real article URLs).
    try:
        if SLEEP > 0:
            time.sleep(min(SLEEP, 1.0))
        resp = http_get(ACTUALITES_URL, timeout=20, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        items = parse_actualites_html(resp.text)
        items = filter_market_news_items(items, limit=limit)
        if len(items) >= 3:
            _enrich_dates_from_search(items)
            out["items"] = items
            return out
    except Exception as e:
        logger.info("Direct news fetch unavailable (%s) — using Tavily extract.", type(e).__name__)

    # 2) Tavily server-side extract of the listing page (works past Cloudflare, fast).
    try:
        items = _fetch_tavily_listing(limit)
        if items:
            out["items"] = items[:limit]
            return out
    except Exception as e:
        logger.warning("Tavily listing extract failed: %s", type(e).__name__)
        out["error"] = "News listing extract unavailable"

    # 3) Headless browser render (last resort, strictly filtered).
    try:
        from app.utils.browser_fetch import fetch_html_browser

        html = fetch_html_browser(ACTUALITES_URL, wait_selector="a[href*='/marches/']")
        if html:
            items = filter_market_news_items(parse_actualites_html(html), limit=limit)
            if items:
                _enrich_dates_from_search(items)
                out["items"] = items
                out["error"] = None
                return out
    except Exception as e:
        logger.info("Browser news fetch failed: %s", type(e).__name__)

    if not out.get("error"):
        out["error"] = "Aucune actualité de marché récupérée."
    return out
