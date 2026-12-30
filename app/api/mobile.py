"""Mobile app REST API (Flutter). Everything here requires a JWT bearer token
issued by /mobile/v1/auth — the mobile client never uses the shared
API_SECRET_KEY. User data is keyed by the app user's principal id.

Exception: GET /mobile/v1/app-version is public — it only serves the store
release metadata (latest version + changelog) for the app's update prompt.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, model_validator

import config
from app.api.mobile_auth import require_app_user
from app.models.metering import UsageCollector
from app.services import auth_service, company_profile, pricing, sgi_import
from app.utils import user_db
from app.utils.cache import MarketDataCache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mobile/v1", tags=["mobile"])


def _principal(user: dict[str, Any]) -> int:
    return int(user["principal_id"])


# Per-user password confirmation brute-force guard (sliding 60s window, bounded dict)
_PW_WINDOW_SEC = 60.0
_PW_MAX_ATTEMPTS_PER_MIN = 15
_pw_hits: dict[str, list[float]] = {}
_pw_lock = threading.Lock()


def _password_attempt_throttled(user_id: Any) -> bool:
    now = time.monotonic()
    key = str(user_id)
    with _pw_lock:
        hits = [t for t in _pw_hits.get(key, []) if now - t < _PW_WINDOW_SEC]
        if len(hits) >= _PW_MAX_ATTEMPTS_PER_MIN:
            _pw_hits[key] = hits
            return True
        hits.append(now)
        _pw_hits[key] = hits
        if len(_pw_hits) > 5000:
            stale = [k for k, v in _pw_hits.items() if not v or now - v[-1] >= _PW_WINDOW_SEC]
            for k in stale:
                _pw_hits.pop(k, None)
        return False


# --- App release metadata (public, no auth) -----------------------------------

def _app_release_meta() -> dict[str, Any]:
    """Latest store release for the mobile app's update prompt.

    Dashboard-set values (app_settings) override the env fallback
    (MOBILE_APP_LATEST_VERSION / MOBILE_APP_WHATS_NEW). Empty latest_version
    => null => the client never prompts. Env values use literal \\n sequences
    (env-friendly), converted to real newlines here.
    """
    latest_db = user_db.get_setting("app_latest_version")
    whats_new_db = user_db.get_setting("app_whats_new")
    latest = latest_db if latest_db else config.MOBILE_APP_LATEST_VERSION
    whats_new = whats_new_db if whats_new_db is not None else config.MOBILE_APP_WHATS_NEW
    return {
        "latest_version": (latest or "").strip() or None,
        "whats_new": whats_new.replace("\\n", "\n") or None,
    }


@router.get("/app-version")
def mobile_app_version() -> dict[str, Any]:
    return _app_release_meta()


# --- Market data (no AI round-trip) -------------------------------------------

@router.get("/market/palmares")
def market_palmares(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services.market_data import palmares_for_api, sparklines_map

    stocks = palmares_for_api()
    sparklines = sparklines_map([s.get("symbol") for s in stocks])
    for stock in stocks:
        history = sparklines.get((stock.get("symbol") or "").strip().upper())
        if history:
            stock["history"] = history
    return {"stocks": stocks}


@router.get("/market/bonds")
def market_bonds(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Obligations (bonds) listed on the BRVM bond market: registry metadata
    (coupon, échéance) + latest quote from the daily snapshot."""
    from app.services.market_data import bonds_for_api

    return {"bonds": bonds_for_api()}


@router.get("/market/bonds/{symbol}")
def market_bond_detail(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services.market_data import bond_detail_for_api

    data = bond_detail_for_api(symbol)
    if not data:
        raise HTTPException(status_code=404, detail=f"{symbol.strip().upper()} n'est pas une obligation BRVM connue.")
    return {"bond": data}


@router.get("/market/predictions")
def market_predictions(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Latest daily AI predictions (computed post-close), most confident first.
    Empty list + day=None until the first post-close run."""
    from app.utils.brvm_companies import get_symbol_to_name

    rows = user_db.get_latest_predictions()
    names = get_symbol_to_name()
    items = [{
        "symbol": r["symbol"],
        "name": names.get(r["symbol"]),
        "price": r.get("price"),
        "direction": r.get("direction"),
        "confidence_pct": r.get("confidence_pct"),
        "expected_move_pct": r.get("expected_move_pct"),
        "score": r.get("score"),
        "signal": r.get("signal"),
    } for r in rows]
    items.sort(key=lambda r: r["confidence_pct"] or 0.0, reverse=True)
    return {"day": rows[0]["day"] if rows else None, "predictions": items}


@router.get("/market/predictions/{symbol}")
def market_prediction_detail(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Full prediction for one symbol: targets, explanation, computed metrics."""
    from app.utils.brvm_companies import get_symbol_to_name

    sym = symbol.strip().upper()
    if sym not in user_db.get_valid_symbols():
        raise HTTPException(status_code=404, detail=f"{sym} n'est pas un symbole BRVM coté.")
    row = user_db.get_prediction(sym)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Aucune prévision disponible pour {sym}.")
    try:
        details = json.loads(row.get("details_json") or "{}")
    except (TypeError, ValueError):
        details = {}
    if not isinstance(details, dict):
        details = {}
    return {
        "symbol": row["symbol"],
        "name": get_symbol_to_name().get(sym),
        "day": row.get("day"),
        "price": row.get("price"),
        "direction": row.get("direction"),
        "confidence_pct": row.get("confidence_pct"),
        "expected_move_pct": row.get("expected_move_pct"),
        "target_low": row.get("target_low"),
        "target_high": row.get("target_high"),
        "score": row.get("score"),
        "signal": row.get("signal"),
        "explanation": row.get("explanation"),
        "details": details,
    }


@router.get("/market/quotes/{symbol}")
def market_quote(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if sym not in user_db.get_valid_symbols_all():
        raise HTTPException(status_code=404, detail=f"{sym} n'est pas un symbole BRVM coté.")
    return {"symbol": sym, "price": user_db.current_price(sym)}


@router.get("/market/companies/{symbol}")
def market_company(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.scrapers.sikafinance_company import load_company_details

    sym = symbol.strip().upper()
    data = load_company_details(sym)
    if not data:
        raise HTTPException(status_code=404, detail=f"Aucune fiche société pour {sym}.")
    return {"symbol": sym, "details": data}


_sgi_bg_lock = threading.Lock()
_sgi_bg_running = False


def _ensure_sgi_local_nonblocking() -> None:
    """Sync brokers from local sgi_brvm.json into SQLite (instant, no network);
    only schedule a live SGI fetch in a background thread if local JSON has
    nothing either. Never blocks an HTTP request on 40 SGI detail scrapes."""
    global _sgi_bg_running
    from app.services import sgi_service

    try:
        if sgi_service.list_brokers():
            return
        sgi_service.sync_sgi_to_db()
        if sgi_service.list_brokers():
            return
    except Exception:
        logger.debug("SGI local sync failed", exc_info=True)
    with _sgi_bg_lock:
        if _sgi_bg_running:
            return
        _sgi_bg_running = True

        def _bg() -> None:
            global _sgi_bg_running
            try:
                from app.scrapers.sgi_brvm import fetch_and_save_sgi

                fetch_and_save_sgi()
                sgi_service.sync_sgi_to_db()
            except Exception as e:
                logger.warning("Background SGI fetch failed: %s", e)
            finally:
                with _sgi_bg_lock:
                    _sgi_bg_running = False

        threading.Thread(target=_bg, name="sgi-refresh", daemon=True).start()


@router.get("/market/brokers")
def market_brokers(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """SGI broker list from the local DB (fast, no external site involved)."""
    from app.services import sgi_service

    _ensure_sgi_local_nonblocking()
    brokers = sgi_service.list_brokers()
    if not brokers:
        raise HTTPException(status_code=404, detail="Aucune donnée courtier disponible pour le moment.")
    return {"brokers": {"items": brokers, "count": len(brokers)}}


@router.get("/market/brokers/{broker_id}")
def market_broker_detail(broker_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Full in-app SGI profile: conditions, contact, address, countries…"""
    from app.services import sgi_service

    broker = sgi_service.get_broker(broker_id)
    if broker is None:
        raise HTTPException(status_code=404, detail="Courtier introuvable.")
    return {"broker": broker}


# --- Market news ---------------------------------------------------------------
_NEWS_CACHE_TTL = 1800.0  # 30 min: news sections must not re-scrape per request
_news_cache: dict[str, Any] = {"at": 0.0, "payload": None}

# User-facing payloads never name external data vendors: sources are presented
# neutrally and vendor URLs are dropped from the app surface.
_VENDOR_SOURCES = {
    "sikafinance_bourse": "BRVM Invest",
    "sikafinance_actualites": "BRVM Invest",
    "sikafinance_communiques": "BRVM Invest",
    "richbourse": "BRVM Invest",
    "brvm_announcements": "BRVM",
}
_VENDOR_URL_MARKERS = ("sikafinance.com", "richbourse.com")


def _scrub_vendor_refs(section: Any) -> Any:
    """Neutralize source names and vendor listing URLs inside one payload
    section (in place). Item-level article links are kept: opening a news
    article in the browser is expected behavior."""
    if not isinstance(section, dict):
        return section
    src = section.get("source")
    if isinstance(src, str):
        section["source"] = _VENDOR_SOURCES.get(src, src)
    for key in ("url", "tarifs_url", "documents_url", "detail_url", "pdf_url"):
        v = section.get(key)
        if isinstance(v, str) and any(m in v for m in _VENDOR_URL_MARKERS):
            section.pop(key, None)
    section.pop("warning", None)
    return section


def _tavily_site_news(limit: int = 20) -> dict[str, Any]:
    """Discover BRVM / UEMOA market news articles via the search API. Strictly
    filters to real article URLs and excludes CEMAC-specific coverage."""
    import config

    from app.scrapers.sikafinance_actualites import filter_market_news_items

    out: dict[str, Any] = {"source": "search", "items": [], "error": None}
    if not config.TAVILY_API_KEY:
        out["error"] = "Actualités indisponibles pour le moment."
        return out
    try:
        from tavily import TavilyClient

        client = TavilyClient(api_key=config.TAVILY_API_KEY)
        raw_results: list[dict[str, Any]] = []
        for kwargs in (
            {"topic": "news", "days": 45, "search_depth": "basic"},
            {"days": 45, "search_depth": "basic"},
        ):
            try:
                r = client.search(
                    query="BRVM bourse actualités marché UEMOA",
                    include_domains=["sikafinance.com"],
                    max_results=min(limit, 20),
                    **kwargs,
                )
                raw_results.extend(r.get("results") or [])
            except Exception:
                continue
            if filter_market_news_items([
                {"title": x.get("title"), "url": x.get("url"), "snippet": x.get("content"), "date": x.get("published_date")}
                for x in raw_results
            ], limit=limit):
                break
        out["items"] = filter_market_news_items([
            {"title": x.get("title"), "url": x.get("url"), "snippet": x.get("content"), "date": x.get("published_date")}
            for x in raw_results
        ], limit=limit)
        if not out["items"]:
            out["error"] = "Aucune actualité trouvée."
    except Exception:
        import logging

        logging.getLogger(__name__).exception("News search failed")
        out["error"] = "Actualités indisponibles pour le moment."
    return out


def _market_news_payload() -> dict[str, Any]:
    import time

    from app.scrapers.sikafinance_actualites import filter_market_news_items

    now = time.monotonic()
    cached = _news_cache["payload"]
    if cached is not None and now - _news_cache["at"] < _NEWS_CACHE_TTL:
        return cached
    from app.utils.news import get_brvm_official_announcements, get_sikafinance_actualites_bourse

    # Chain: listing (direct → Tavily extract → browser inside scraper) → search
    # API → BRVM official announcements. Navigation links and CEMAC pages are
    # stripped at every step so they never short-circuit the chain.
    payload = get_sikafinance_actualites_bourse(limit=25)
    clean_items = filter_market_news_items(payload.get("items") or [], limit=25)
    if clean_items:
        payload = dict(payload)
        payload["items"] = clean_items
    else:
        payload = {}
    if not payload:
        search_payload = _tavily_site_news(limit=20)
        search_items = filter_market_news_items(search_payload.get("items") or [], limit=20)
        if search_items:
            payload = dict(search_payload)
            payload["items"] = search_items
    if not payload:
        fallback = get_brvm_official_announcements(limit=25)
        fb_items = fallback.get("items") or []
        if fb_items:
            payload = {
                "source": "BRVM",
                "items": [
                    {
                        "date": it.get("date"),
                        "title": f"{it.get('company') or ''} — {it.get('title') or ''}".strip(" —"),
                        "url": it.get("pdf_url") or it.get("url") or "https://www.brvm.org/",
                        "snippet": "Communiqué officiel BRVM",
                    }
                    for it in fb_items
                ],
            }
        else:
            payload = {"source": "BRVM", "items": [], "error": "Actualités indisponibles pour le moment."}
    payload = _scrub_vendor_refs(payload)
    _news_cache["payload"] = payload
    _news_cache["at"] = now
    return payload


@router.get("/market/news")
def market_news(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    return {"news": _market_news_payload()}


@router.get("/news/article")
def news_article(url: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """In-app article reader: fetches the article server-side (the source site
    blocks device browsers) and returns clean readable content."""
    from app.services.article import fetch_article

    article = fetch_article(url)
    if article is None:
        raise HTTPException(status_code=502, detail="Impossible de charger l'article pour le moment.")
    return {"article": article}


# --- Stock detail (aggregated investor view) -----------------------------------

_DETAIL_EXECUTOR = ThreadPoolExecutor(max_workers=12, thread_name_prefix="detail-section")


def _parallel_sections(tasks: dict[str, Any], timeout: float = 15.0) -> dict[str, dict[str, Any]]:
    """Run independent detail section fetchers concurrently under ONE shared
    wall-clock budget. Each task already goes through _safe_section (errors
    degrade to {error}); sections exceeding the budget become {error} without
    delaying the rest of the page."""
    out: dict[str, dict[str, Any]] = {}
    futures = {k: _DETAIL_EXECUTOR.submit(_safe_section, fn) for k, fn in tasks.items()}
    deadline = time.monotonic() + timeout
    for k, fut in futures.items():
        remaining = max(0.05, deadline - time.monotonic())
        try:
            out[k] = fut.result(timeout=remaining) or {}
        except FuturesTimeoutError:
            fut.cancel()
            logger.warning("Detail section %s exceeded %.1fs budget", k, timeout)
            out[k] = {"error": "section_timeout"}
        except Exception:
            out[k] = {"error": "section_unavailable"}
    return out


_PERIOD_DAYS = {
    "1S": 7, "1W": 7, "1M": 30, "3M": 90, "6M": 182,
    "YTD": "ytd", "1Y": 365, "1A": 365, "ALL": None, "MAX": None,
}
_HISTORY_MAX_POINTS = 250


def _load_history(symbol: str, period: str) -> list[dict[str, Any]]:
    """Price history from local CSVs (fetch_if_missing=False — never blocks on
    a live scrape inside an HTTP request). Supports 1S, 1M, 3M, 6M, YTD, 1Y/1A,
    ALL/MAX, and always keeps the first and last close when downsampling."""
    from datetime import date, timedelta

    from app.utils._data import load_series

    key = (period or "3M").strip().upper()
    if key not in _PERIOD_DAYS:
        key = "3M"
    days = _PERIOD_DAYS[key]
    today = date.today()
    if days == "ytd":
        start = date(today.year, 1, 1)
    elif isinstance(days, int):
        start = today - timedelta(days=days)
    else:
        start = None
    rows = load_series(symbol, start_date=start, fetch_if_missing=False) if start else load_series(symbol, fetch_if_missing=False)
    points = [{"date": r["date"].isoformat(), "price": r["price"]} for r in (rows or []) if r.get("price")]
    if len(points) > _HISTORY_MAX_POINTS:
        last_i = len(points) - 1
        idxs = sorted({int(round(i * last_i / (_HISTORY_MAX_POINTS - 1))) for i in range(_HISTORY_MAX_POINTS)})
        points = [points[i] for i in idxs]
    return points


def _history_summary(symbol: str, period: str) -> dict[str, Any]:
    points = _load_history(symbol, period)
    first_p = points[0]["price"] if points else None
    last_p = points[-1]["price"] if points else None
    change_pct = round((last_p / first_p - 1.0) * 100.0, 2) if (first_p and last_p) else None
    change_fcfa = round(last_p - first_p, 2) if (first_p is not None and last_p is not None) else None
    prices = [p["price"] for p in points]
    return {
        "symbol": symbol.strip().upper(),
        "period": period.upper(),
        "points": points,
        "first_price": first_p,
        "last_price": last_p,
        "change_pct": change_pct,
        "change_fcfa": change_fcfa,
        "high": max(prices) if prices else None,
        "low": min(prices) if prices else None,
    }


def _safe_section(fn, *args, **kwargs) -> dict[str, Any]:
    """Run one detail-section fetch; failures degrade to {error} instead of 500.
    The error is an opaque code: internals never leak into the API payload."""
    try:
        return fn(*args, **kwargs) or {}
    except Exception:  # noqa: BLE001 - section-level graceful degradation
        import logging

        logging.getLogger(__name__).exception("Section fetch failed")
        return {"error": "section_unavailable"}


@router.get("/market/symbols/{symbol}/history")
def market_symbol_history(symbol: str, period: str = "3M", user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Lightweight price-history endpoint for period switching on the chart."""
    sym = symbol.strip().upper()
    if sym not in user_db.get_valid_symbols_all():
        raise HTTPException(status_code=404, detail=f"{sym} n'est pas un symbole BRVM coté.")
    return _safe_section(lambda: _history_summary(sym, period))


@router.get("/market/symbols/{symbol}")
def market_symbol_detail(symbol: str, period: str = "3M", user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Aggregated investor view for one stock: quote + price history + fair-value
    valuation (3 methods, multiples, sector comparison, 20 key indicators,
    dividend detail) + financial statements + detailed technical gauges +
    company profile + dividends + news/official events + score & prediction.

    Sections degrade independently via _safe_section (never a whole-page 500)."""
    from app.scrapers.sikafinance_company import load_company_details
    from app.services import symbol_sections, valuation
    from app.services.market_data import palmares_for_api
    from app.services.technicals import technical_indicators

    sym = symbol.strip().upper()
    if sym not in user_db.get_valid_symbols():
        raise HTTPException(status_code=404, detail=f"{sym} n'est pas un symbole BRVM coté.")

    palmares_row = next(
        (s for s in palmares_for_api() if (s.get("symbol") or "").strip().upper() == sym),
        None,
    )
    # fiche is a local JSON read (never scrapes): fetch once and share it.
    fiche = _safe_section(load_company_details, sym)
    sections = _parallel_sections({
        "history": lambda: {"points": _load_history(sym, period)},
        "dividends": lambda: symbol_sections.dividends_for(sym),
        "news": lambda: symbol_sections.news_for(sym),
        "prediction": lambda: symbol_sections.prediction_for(sym),
        "score": lambda: _latest_score(sym),
        "valuation": lambda: valuation.valuation_for_symbol(sym, None),
        "technicals": lambda: technical_indicators(sym),
        "events": lambda: _official_events_for_symbol(sym),
    }, timeout=15.0)
    history = sections.get("history") or {}
    dividends = sections.get("dividends") or {}
    news = sections.get("news") or {}
    prediction = sections.get("prediction") or {}
    score = sections.get("score") or {}
    valuation_pack_raw = sections.get("valuation") or {}
    technicals_detail = sections.get("technicals") or {}
    events = sections.get("events") or {}

    div_items = (dividends or {}).get("items") if isinstance(dividends, dict) else None
    first_div = div_items[0] if div_items and isinstance(div_items[0], dict) else None
    if first_div and isinstance(valuation_pack_raw, dict) and not valuation_pack_raw.get("error"):
        valuation_pack_raw = _safe_section(valuation.valuation_for_symbol, sym, first_div)
    dividends_api = None
    if isinstance(dividends, dict):
        price_now = (palmares_row or {}).get("cours_actuel") or (palmares_row or {}).get("cours_veille")
        dividends_api = dict(dividends)
        dividends_api["items"] = [
            _normalize_announced_div_item(it, price_now)
            for it in div_items or []
            if isinstance(it, dict)
        ]

    valuation_pack = dict(valuation_pack_raw) if isinstance(valuation_pack_raw, dict) else {}
    fin_block = valuation_pack.pop("financials", None)

    # 3x3 quote statistics grid (Famaya-style, computed from real local sources)
    def _quote_stats() -> dict[str, Any]:
        day_m = {}
        mkt = (fiche or {}).get("market") if isinstance(fiche, dict) else {}
        if isinstance(mkt, dict) and isinstance(mkt.get("day"), dict):
            day_m = mkt["day"]
        t_stats = technicals_detail.get("stats") if isinstance(technicals_detail, dict) else {}
        t_stats = t_stats or {}
        mult = (valuation_pack or {}).get("multiples") if isinstance(valuation_pack, dict) else {}
        return {
            "open": day_m.get("ouverture"),
            "high": day_m.get("plus_haut"),
            "low": day_m.get("plus_bas"),
            "prev_close": day_m.get("cloture_veille") or (palmares_row or {}).get("cours_veille"),
            "volume": day_m.get("volume_titres") or (palmares_row or {}).get("volume"),
            "capitalisation": (palmares_row or {}).get("capitalisation"),
            "week_52_high": t_stats.get("week_52_high"),
            "week_52_low": t_stats.get("week_52_low"),
            "avg_volume_20d": t_stats.get("avg_volume_20d"),
            "per": (mult or {}).get("per"),
        }

    # Historical dividends for chart from profile market.dividend_history + fin series.
    # LLM presentation rewrite runs in background on cache miss (never blocks HTTP).
    profile = company_profile.mobile_company_profile(sym, _scrub_vendor_refs(fiche), background_on_miss=True)

    return {
        "symbol": sym,
        "period": period.upper(),
        "quote": palmares_row,
        "quote_stats": _safe_section(_quote_stats),
        "history": history.get("points") if "points" in history else history,
        "profile": profile,
        "dividends": _scrub_vendor_refs(dividends_api if dividends_api is not None else dividends),
        "news": _scrub_vendor_refs(news),
        "events": _scrub_vendor_refs(events),
        "prediction": _scrub_vendor_refs(prediction),
        "score": score,
        "valuation": _scrub_vendor_refs(valuation_pack) if isinstance(valuation_pack, dict) else valuation_pack,
        "financials": fin_block,
        "technicals_detail": technicals_detail,
    }


# 5-minute cache for the deterministic score block on detail pages
_score_block_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _latest_score(symbol: str) -> dict[str, Any]:
    """Full deterministic score + French signal + reasons from scoring engine,
    falling back to the latest persisted snapshot if the engine lacks history."""
    from app.services import scoring

    sym = symbol.strip().upper()
    now = time.monotonic()
    hit = _score_block_cache.get(sym)
    if hit and now - hit[0] < 300.0:
        return hit[1]
    out: dict[str, Any] = {}
    try:
        res = scoring.score_symbol(sym, _fetch_if_missing=False) or {}
        if res.get("score") is not None:
            tech = res.get("technicals") or {}
            fund = res.get("fundamentals") or {}
            out = {
                "day": None,
                "score": res.get("score"),
                "signal": res.get("signal"),
                "reasons": (res.get("reasons") or [])[:6],
                "technical_block": tech.get("block"),
                "fundamental_block": fund.get("block"),
            }
    except Exception:
        out = {}
    if not out:
        try:
            from app.utils.user_db import get_latest_snapshots

            for snap in get_latest_snapshots()[:200]:
                if snap.get("symbol") == sym:
                    out = {"day": snap.get("day"), "score": snap.get("score"), "signal": snap.get("signal"), "reasons": []}
                    break
        except Exception:
            out = {}
    if out:
        _score_block_cache[sym] = (now, out)
    return out


# --- Overview / fair-value screener / dividend calendar ----------------------

_OVERVIEW_CACHE_TTL = 120.0
_overview_cache: dict[str, Any] = {"at": 0.0, "payload": None}

# Official BRVM announcements: served from memory/disk cache only on requests;
# refreshes run in a single-flight background thread (never on the HTTP thread).
_OFFICIAL_ANN_DISK = MarketDataCache(
    ttl_seconds=3600.0,
    persist_path=Path(__file__).resolve().parent.parent / "data" / "official_announcements_cache.json",
)
_official_ann_cache: dict[str, Any] = {"items": None}
_official_ann_bg_lock = threading.Lock()
_official_ann_bg_running = False


def _refresh_official_announcements_sync() -> list[dict[str, Any]]:
    try:
        from app.utils.news import get_brvm_official_announcements

        data = get_brvm_official_announcements(limit=60) or {}
        items = data.get("items") or []
        if items:
            _OFFICIAL_ANN_DISK.set("brvm:official", items)
            _official_ann_cache["items"] = items
            return items
    except Exception:
        logger.info("Official announcements fetch failed", exc_info=True)
    return _OFFICIAL_ANN_DISK.get_stale("brvm:official") or _official_ann_cache.get("items") or []


def _official_announcements_cached() -> list[dict[str, Any]]:
    global _official_ann_bg_running
    cached = _official_ann_cache.get("items")
    if cached is None:
        cached = _OFFICIAL_ANN_DISK.get_stale("brvm:official") or []
        _official_ann_cache["items"] = cached
    fresh = _OFFICIAL_ANN_DISK.get("brvm:official")
    if fresh is None:
        with _official_ann_bg_lock:
            if not _official_ann_bg_running:
                _official_ann_bg_running = True

                def _bg() -> None:
                    global _official_ann_bg_running
                    try:
                        _refresh_official_announcements_sync()
                    finally:
                        with _official_ann_bg_lock:
                            _official_ann_bg_running = False

                threading.Thread(target=_bg, name="official-ann-refresh", daemon=True).start()
    return list(cached)


def _official_events_for_symbol(symbol: str) -> dict[str, Any]:
    from app.utils.brvm_companies import get_symbol_to_name

    sym = symbol.strip().upper()
    cname = (get_symbol_to_name().get(sym) or "").upper()
    # Distinctive words of company name (len >= 5, not generic corporate words)
    generic = {"BANQUE", "BANK", "COTE", "IVOIRE", "SENEGAL", "TOGO", "MALI", "BENIN", "BURKINA", "GROUPE", "GROUP", "SOCIETE", "CI"}
    words = [w for w in re.split(r"[^A-Z0-9]+", cname) if len(w) >= 5 and w not in generic]
    out: list[dict[str, Any]] = []
    for it in _official_announcements_cached():
        blob = f"{it.get('company') or ''} {it.get('title') or ''}".upper()
        sym_hit = bool(sym and re.search(rf"\b{re.escape(sym)}\b", blob))
        name_hit = bool(cname and cname in blob) or (words and any(w in blob for w in words[:2]))
        if sym_hit or name_hit:
            out.append({
                "date": it.get("date"),
                "title": it.get("title") or it.get("company") or "Annonce officielle BRVM",
                "url": it.get("url") or it.get("pdf_url"),
                "type": "official",
            })
    return {"items": out[:20], "count": len(out[:20])}


def _market_status_payload() -> dict[str, Any]:
    from datetime import datetime, timezone

    from app.utils.market_hours import expected_data_date, is_trading_day, market_note

    now = datetime.now(timezone.utc)
    hm = (now.hour, now.minute)
    trading_day = is_trading_day(now.date())
    pre_open = trading_day and (9, 0) <= hm < (9, 45)
    is_open = trading_day and (9, 45) <= hm < (15, 0)
    label = "Marché ouvert" if is_open else ("Pré-ouverture" if pre_open else "Marché fermé")
    return {
        "is_open": is_open or pre_open,
        "label": label,
        "session_date": expected_data_date(now).isoformat(),
        "note": market_note(now),
    }


def _top_52w_lists() -> dict[str, list[dict[str, Any]]]:
    from app.utils._data import load_series
    from app.utils.brvm_companies import get_symbol_to_name
    from app.services.market_data import palmares_for_api, sparklines_map

    rows = palmares_for_api()
    price_map = {s["symbol"]: s for s in rows if s.get("symbol")}
    names = get_symbol_to_name()
    highs: list[dict[str, Any]] = []
    lows: list[dict[str, Any]] = []
    for sym in sorted(user_db.get_valid_symbols()):
        q = price_map.get(sym) or {}
        price = q.get("cours_actuel") if q.get("cours_actuel") is not None else q.get("cours_veille")
        try:
            series = load_series(sym, fetch_if_missing=False) or []
        except Exception:
            series = []
        closes = [float(r["price"]) for r in series if r.get("price")]
        if not price:
            price = closes[-1] if closes else None
        if not price:
            continue
        window = closes[-252:] if closes else [price]
        h52 = max(window)
        l52 = min(window)
        if h52 <= 0 or l52 <= 0:
            continue
        base = {
            "symbol": sym, "name": q.get("name") or names.get(sym) or sym,
            "price": price, "variation_pct": q.get("variation_pct"),
        }
        highs.append({**base, "week_52_high": round(h52, 2), "week_52_low": round(l52, 2), "distance_pct": round((price - h52) / h52 * 100.0, 2)})
        lows.append({**base, "week_52_high": round(h52, 2), "week_52_low": round(l52, 2), "distance_pct": round((price - l52) / l52 * 100.0, 2)})
    highs.sort(key=lambda r: abs(r["distance_pct"]))
    lows.sort(key=lambda r: r["distance_pct"])
    return {"high_52w": highs[:5], "low_52w": lows[:5]}


def _normalize_announced_div_item(it: dict[str, Any], price: float | None, names: dict | None = None) -> dict[str, Any]:
    from app.scrapers.richbourse_dividends import normalize_dividend_status
    from app.services import valuation

    sym = (it.get("symbol") or "").strip().upper() or None
    company = it.get("company") or (names.get(sym) if (sym and names) else None) or sym
    pub_y = valuation._num(it.get("rendement"))
    dps = valuation.normalize_dps_on_price_basis(valuation._num(it.get("dividende")), pub_y, price)
    if dps is None and pub_y is not None and price and price > 0:
        dps = price * pub_y / 100.0
    y_pct = round(dps / price * 100.0, 2) if (dps and price and price > 0) else (round(pub_y, 2) if pub_y is not None else None)
    if y_pct is None and sym:
        try:
            dd = valuation.valuation_for_symbol(sym).get("dividend_detail") or {}
            y_pct = dd.get("yield_current_pct")
        except Exception:
            pass
    status = it.get("status")
    status_label = it.get("status_label")
    if not status:
        status, status_label = normalize_dividend_status(it.get("statut"))
    return {
        "symbol": sym,
        "company": company,
        "name": company,
        "dividende": round(dps, 4) if dps is not None else None,
        "dividend_per_share": round(dps, 4) if dps is not None else None,
        "rendement": y_pct,
        "dividend_yield_pct": y_pct,
        "ex_dividende": it.get("ex_dividende") or None,
        "date_paiement": it.get("date_paiement") or None,
        "status": status,
        "status_label": status_label,
        "current_price": price,
    }


def _announced_div_sort_key(row: dict[str, Any]) -> tuple:
    from app.scrapers.richbourse_dividends import parse_day_month_fr

    rank = {"upcoming": 0, "provisional": 1, "paid": 2}.get(row.get("status"), 3)
    dm = parse_day_month_fr(row.get("date_paiement")) or parse_day_month_fr(row.get("ex_dividende"))
    sym = row.get("symbol") or ""
    if rank in (0, 1):
        m, d = dm if dm else (99, 99)
        return (rank, m, d, sym)
    m, d = dm if dm else (0, 0)
    return (rank, -m, -d, sym)


def _dividend_sections() -> dict[str, Any]:
    from app.scrapers.richbourse_dividends import extract_dividend_meta
    from app.services import symbol_sections, valuation
    from app.utils.brvm_companies import get_symbol_to_name

    page = symbol_sections.all_dividends()
    names = get_symbol_to_name()
    quotes = {s["symbol"]: s for s in _safe_palmares()}
    rows: list[dict[str, Any]] = []
    for it in (page.get("items") or []):
        if not isinstance(it, dict):
            continue
        sym = (it.get("symbol") or "").strip().upper() or None
        price = (quotes.get(sym) or {}).get("cours_actuel") or (quotes.get(sym) or {}).get("cours_veille")
        rows.append(_normalize_announced_div_item(it, price, names))
    rows.sort(key=_announced_div_sort_key)
    upcoming = rows[:50]

    meta_raw = page.get("meta") if isinstance(page.get("meta"), dict) and page.get("meta") else extract_dividend_meta(str(page.get("date_page") or ""))
    meta = {
        "fiscal_year": meta_raw.get("fiscal_year"),
        "payment_year": meta_raw.get("payment_year"),
        "net_of_tax": meta_raw.get("net_of_tax"),
        "price_date_label": meta_raw.get("price_date_label"),
    }
    non_payeurs = meta_raw.get("non_payeurs") or []
    non_annonces = meta_raw.get("non_annonces") or []

    # Top current dividend yields + 5y average yield from cached financials
    scr = valuation.valuation_screen(sort="yield", limit=10)
    top_yields = [
        {
            "symbol": r.get("symbol"), "name": r.get("name"), "price": r.get("price"),
            "dividend_yield_pct": r.get("dividend_yield_pct"), "fair_value": r.get("fair_value"),
            "upside_pct": r.get("upside_pct"), "payout": None, "roe_pct": r.get("roe_pct"),
        }
        for r in (scr.get("items") or []) if r.get("dividend_yield_pct")
    ]
    for row in top_yields:
        try:
            from app.scrapers.sikafinance_financials import load_financials

            fin = load_financials(row["symbol"]) or {}
            dv = (((fin.get("income_statement") or {}).get("metrics") or {}).get("dividend") or {}).get("values") or {}
            years = sorted(dv.keys(), reverse=True)
            row["dividend_per_share"] = dv.get(years[0]) if years else None
            dd = valuation.valuation_for_symbol(row["symbol"]).get("dividend_detail") or {}
            row["payout"] = dd.get("payout_ratio_pct")
            row["avg_yield_5y_pct"] = dd.get("avg_yield_5y_pct")
            row["never_cut"] = dd.get("never_cut")
        except Exception:
            pass

    return {
        "upcoming": upcoming,
        "top_yields": top_yields[:10],
        "meta": meta,
        "non_payeurs": non_payeurs,
        "non_annonces": non_annonces,
    }


def _safe_palmares() -> list[dict[str, Any]]:
    try:
        from app.services.market_data import palmares_for_api

        return palmares_for_api() or []
    except Exception:
        return []


def _overview_payload() -> dict[str, Any]:
    from app.services import valuation
    from app.services.market_data import sparklines_map

    stocks = [s for s in _safe_palmares() if (s.get("symbol") or "") in user_db.get_valid_symbols()]
    up = sum(1 for s in stocks if (s.get("variation_pct") or 0) > 0)
    down = sum(1 for s in stocks if (s.get("variation_pct") or 0) < 0)
    flat = max(0, len(stocks) - up - down)
    total_vol = sum(s.get("volume") or 0 for s in stocks)
    total_val = sum(s.get("value_fcfa") or 0 for s in stocks)
    total_cap = sum(s.get("capitalisation") or 0 for s in stocks)

    def brief_row(s: dict[str, Any], spark: list[float] | None = None) -> dict[str, Any]:
        p = s.get("cours_actuel") if s.get("cours_actuel") is not None else s.get("cours_veille")
        prev = s.get("cours_veille")
        chg = (p - prev) if (p is not None and prev is not None) else None
        return {
            "symbol": s.get("symbol"), "name": s.get("name"), "price": p,
            "variation_pct": s.get("variation_pct"), "change_fcfa": chg,
            "volume": s.get("volume"), "value_fcfa": s.get("value_fcfa"),
            "history": spark or [],
        }

    by_vol = sorted([s for s in stocks if s.get("volume")], key=lambda s: -(s.get("volume") or 0))[:5]
    by_val = sorted([s for s in stocks if s.get("value_fcfa")], key=lambda s: -(s.get("value_fcfa") or 0))[:5]
    gainers = sorted([s for s in stocks if (s.get("variation_pct") or 0) > 0], key=lambda s: -(s.get("variation_pct") or 0))[:5]
    losers = sorted([s for s in stocks if (s.get("variation_pct") or 0) < 0], key=lambda s: (s.get("variation_pct") or 0))[:5]
    sparks = sparklines_map([s["symbol"] for s in by_vol + gainers + losers])

    undervalued = valuation.valuation_screen(sort="upside", filter_="undervalued", limit=5).get("items") or []
    overvalued = valuation.valuation_screen(sort="upside", filter_="overvalued", limit=5).get("items") or []

    tw52 = _safe_section(_top_52w_lists)
    divs = _safe_section(_dividend_sections)
    tw52 = tw52 if isinstance(tw52, dict) and "high_52w" in tw52 else {"high_52w": [], "low_52w": []}
    divs = divs if isinstance(divs, dict) and "top_yields" in divs else {"upcoming": [], "top_yields": []}

    return {
        "market_status": _market_status_payload(),
        "breadth": {
            "up": up, "down": down, "flat": flat, "total": len(stocks),
            "up_pct": round(up / len(stocks) * 100.0, 1) if stocks else 0.0,
            "total_volume": total_vol, "total_value_fcfa": total_val, "total_capitalisation": total_cap,
        },
        "undervalued": undervalued,
        "overvalued": overvalued,
        "high_52w": tw52.get("high_52w") or [],
        "low_52w": tw52.get("low_52w") or [],
        "most_active_volume": [brief_row(s, sparks.get(s["symbol"])) for s in by_vol],
        "most_active_value": [brief_row(s, sparks.get(s["symbol"])) for s in by_val],
        "top_gainers": [brief_row(s, sparks.get(s["symbol"])) for s in gainers],
        "top_losers": [brief_row(s, sparks.get(s["symbol"])) for s in losers],
        "dividend_top_yields": divs.get("top_yields") or [],
        "dividend_upcoming": (divs.get("upcoming") or [])[:5],
    }


@router.get("/market/overview")
def market_overview(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Market dashboard 'Aperçu': status, breadth, undervalued/overvalued top 5,
    52-week highs/lows, most active, gainers/losers and dividend highlights."""
    now = time.monotonic()
    if _overview_cache["payload"] is not None and now - _overview_cache["at"] < _OVERVIEW_CACHE_TTL:
        return _overview_cache["payload"]
    payload = _overview_payload()
    _overview_cache["payload"] = payload
    _overview_cache["at"] = now
    return payload


@router.get("/market/valuations")
def market_valuations(
    sort: str = Query("upside", pattern="^(upside|per|pbr|yield|roe|health)$"),
    filter: str = Query("all", pattern="^(all|undervalued|overvalued|high_yield)$"),
    sector: str | None = Query(default=None, max_length=60),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    """Full fair-value / multiples screener across BRVM stocks (from local caches)."""
    from app.services import valuation

    data = valuation.valuation_screen(sort=sort, filter_=filter, sector=sector)
    data["disclaimer"] = "Juste valeurs estimées par modèle fondamental (DDM, PER, PBR) — informatif, pas un conseil en investissement."
    return data


@router.get("/market/valuations/{symbol}")
def market_valuation_detail(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import symbol_sections, valuation

    sym = symbol.strip().upper()
    if sym not in user_db.get_valid_symbols():
        raise HTTPException(status_code=404, detail=f"{sym} n'est pas un symbole BRVM coté.")
    div_page = _safe_section(symbol_sections.dividends_for, sym)
    items = div_page.get("items") if isinstance(div_page, dict) else None
    first_div = items[0] if items else None
    pack = valuation.valuation_for_symbol(sym, first_div)
    pack = dict(pack)
    pack.pop("financials", None)
    return pack


@router.get("/market/dividends")
def market_dividends(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Dividend calendar (announced ex/payment dates) and top yields."""
    return _safe_section(_dividend_sections)


# --- Portfolio ----------------------------------------------------------------

class HoldingBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    buy_price: float = Field(gt=0)
    buy_date: str = Field(min_length=8, max_length=10)  # AAAA-MM-JJ
    quantity: float = Field(default=1.0, gt=0)
    sgi: str | None = None


@router.get("/portfolio")
def portfolio_get(
    sgi: str | None = Query(default=None),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    """Aggregated positions and per-SGI summaries, optionally filtered by SGI."""
    pid = _principal(user)
    return {
        "summary": user_db.portfolio_summary(pid, sgi=sgi),
        "positions": user_db.portfolio_with_prices(pid, sgi=sgi),
        "sgi_breakdown": user_db.portfolio_sgi_breakdown(pid),
        "dividends": user_db.portfolio_dividends_list(pid, sgi=sgi),
        "analytics": _safe_section(user_db.portfolio_analytics, pid, sgi=sgi),
    }


@router.get("/portfolio/history")
def portfolio_history_get(
    days: int = Query(90, ge=7, le=366),
    sgi: str | None = Query(default=None),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    return {
        "days": days,
        "points": user_db.portfolio_history(_principal(user), days, sgi=sgi),
    }


@router.post("/portfolio")
def portfolio_add(body: HoldingBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Record one buy lot (never overwrites previous purchases)."""
    result = user_db.portfolio_add(
        _principal(user), body.symbol, body.buy_price, body.buy_date, body.quantity, sgi=body.sgi
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


class DividendBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    amount: float = Field(gt=0)
    payment_date: str = Field(min_length=8, max_length=10)
    sgi: str | None = None


@router.post("/portfolio/dividends")
def portfolio_dividend_add(body: DividendBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Record one manually entered dividend payment."""
    result = user_db.portfolio_dividend_add(
        _principal(user), body.symbol, body.amount, body.payment_date, sgi=body.sgi
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


class DividendUpdateBody(BaseModel):
    symbol: str | None = Field(default=None, min_length=1, max_length=12)
    amount: float | None = Field(default=None, gt=0)
    payment_date: str | None = Field(default=None, min_length=8, max_length=10)
    sgi: str | None = None


@router.put("/portfolio/dividends/{dividend_id}")
def portfolio_dividend_update(dividend_id: int, body: DividendUpdateBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.portfolio_dividend_update(
        _principal(user), dividend_id,
        symbol=body.symbol, amount=body.amount, payment_date=body.payment_date, sgi=body.sgi,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.delete("/portfolio/dividends/{dividend_id}")
def portfolio_dividend_delete(dividend_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.portfolio_dividend_remove(_principal(user), dividend_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


class SgiImportConfirmBody(BaseModel):
    content_hash: str = Field(min_length=64, max_length=64)
    transactions: list[sgi_import.SgiTransaction]


def _import_http_error(exc: sgi_import.DocumentError) -> HTTPException:
    if exc.code == "document_too_large":
        status = 413
    elif exc.code == "extraction_failed":
        status = 503
    else:
        status = 422
    return HTTPException(status_code=status, detail=exc.message)


# --- SGI import: per-user daily cap + credit metering -------------------------
# Each parse fans out to several LLM calls (chunked extraction) — it is billed
# like any chat run when credits are enabled, and capped per user per day as a
# cost backstop (in-memory, per-process; resets on restart).

_IMPORT_WINDOW_SEC = 86400.0
_import_hits: dict[str, list[float]] = {}
_import_lock = threading.Lock()


def _import_rate_limited(key: str) -> bool:
    """True when `key` parsed more documents than SGI_IMPORT_DAILY_LIMIT today."""
    limit = config.SGI_IMPORT_DAILY_LIMIT
    if limit <= 0:
        return False
    now = time.monotonic()
    with _import_lock:
        hits = [t for t in _import_hits.get(key, []) if now - t < _IMPORT_WINDOW_SEC]
        if len(hits) >= limit:
            _import_hits[key] = hits
            return True
        hits.append(now)
        _import_hits[key] = hits
        if len(_import_hits) > 10_000:  # keep the dict bounded
            _import_hits.clear()
    return False


def _import_budget_gate(user: dict[str, Any]) -> None:
    """Imports run metered LLM work: same credit barrier as chat (HTTP 402).

    A metering-backend outage (state None) never blocks the feature.
    """
    if not pricing.credits_enabled() or user_key(user) in config.QUOTA_EXEMPT_IDS:
        return
    try:
        state = user_db.get_credit_state(_principal(user))
    except Exception:
        state = None
    if state is not None and (state.get("balance") or 0) <= 0:
        raise HTTPException(
            status_code=402,
            detail=(
                "Vos crédits IA sont épuisés pour cette période. Passez au "
                "forfait Standard ou Pro pour continuer, ou attendez leur "
                "renouvellement mensuel."
            ),
        )


def _meter_import(user: dict[str, Any], collector: UsageCollector, text_chars: int) -> None:
    """Debit the AI credits of one import parse. Best-effort, never raises."""
    if not pricing.credits_enabled():
        return
    key = user_key(user)
    if key in config.QUOTA_EXEMPT_IDS:
        return
    try:
        metered = pricing.meter_import(collector.snapshot(), text_chars)
        user_db.record_ai_usage(
            key,
            _principal(user),
            metered["tokens_in"],
            metered["tokens_out"],
            metered["credits"],
        )
    except Exception:
        logger.warning("import metering failed", exc_info=True)


@router.post("/portfolio/import/parse")
async def portfolio_import_parse(
    file: UploadFile = File(...),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    _import_budget_gate(user)
    if _import_rate_limited(user_key(user)):
        raise HTTPException(
            status_code=429,
            detail=f"Limite atteinte : {config.SGI_IMPORT_DAILY_LIMIT} imports de documents par jour. Réessayez demain.",
        )
    collector = UsageCollector()
    text_chars = 0
    try:
        content = await file.read(sgi_import.MAX_DOCUMENT_BYTES + 1)
        try:
            # Both steps block (parser CPU, then LLM calls): run them off the
            # event loop, with a hard wall-clock budget on the parse step.
            text, truncated = await asyncio.wait_for(
                asyncio.to_thread(
                    sgi_import.extract_document_text, file.filename or "", content
                ),
                timeout=sgi_import.PARSE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=422,
                detail="Document trop complexe à analyser (délai dépassé).",
            )
        text_chars = len(text)
        transactions, warnings = await asyncio.to_thread(
            sgi_import.extract_transactions, text, usage_collector=collector
        )
        if truncated:
            warnings.insert(0, "Le texte du document a été tronqué pour rester dans la limite de traitement.")
        return {
            "content_hash": hashlib.sha256(content).hexdigest(),
            "transactions": transactions,
            "warnings": warnings,
        }
    except sgi_import.DocumentError as exc:
        raise _import_http_error(exc) from exc
    finally:
        await file.close()
        _meter_import(user, collector, text_chars)


@router.post("/portfolio/import/confirm")
def portfolio_import_confirm(
    body: SgiImportConfirmBody,
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    try:
        transactions, _ = sgi_import.validate_transactions(
            [tx.model_dump() for tx in body.transactions],
            strict=True,
        )
    except sgi_import.DocumentError as exc:
        raise _import_http_error(exc) from exc
    if not transactions:
        raise HTTPException(status_code=422, detail="Aucune transaction à appliquer.")
    result = user_db.portfolio_apply_import(
        _principal(user), body.content_hash, transactions
    )
    if not result.get("ok"):
        if result.get("error") == "already_imported":
            raise HTTPException(
                status_code=409,
                detail="Ce document a déjà été importé dans votre portefeuille.",
            )
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


class LotBody(BaseModel):
    buy_price: float | None = Field(default=None, gt=0)
    buy_date: str | None = Field(default=None, min_length=8, max_length=10)
    quantity: float | None = Field(default=None, gt=0)
    sgi: str | None = None


@router.put("/portfolio/lots/{lot_id}")
def portfolio_lot_update(lot_id: int, body: LotBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.portfolio_lot_update(
        _principal(user), lot_id,
        buy_price=body.buy_price, buy_date=body.buy_date, quantity=body.quantity, sgi=body.sgi,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.delete("/portfolio/lots/{lot_id}")
def portfolio_lot_delete(lot_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.portfolio_lot_remove(_principal(user), lot_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.delete("/portfolio/{symbol}")
def portfolio_delete(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Remove ALL lots of a symbol."""
    result = user_db.portfolio_remove(_principal(user), symbol)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


# --- Watchlist ----------------------------------------------------------------

class SymbolBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)


@router.get("/watchlist")
def watchlist_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Enriched watchlist: symbol, current price (back-compat keys kept) plus
    company name, asset_type, variation %/FCFA, 1M sparkline and valuation label."""
    from app.services import valuation
    from app.services.market_data import sparklines_map
    from app.utils.brvm_bonds import get_bond_metadata

    pid = _principal(user)
    symbols = [r["symbol"] for r in user_db.tracking_list(pid)]
    if not symbols:
        return {"symbols": []}
    stocks = _safe_palmares()
    by_sym = {(s.get("symbol") or "").strip().upper(): s for s in stocks}
    bond_meta = get_bond_metadata()
    spark = sparklines_map(symbols)
    stock_syms = [s for s in symbols if s not in bond_meta]
    try:
        val_briefs = valuation.valuation_briefs_for_symbols(stock_syms)
    except Exception:
        val_briefs = {}

    out = []
    for sym in symbols:
        q = by_sym.get(sym) or {}
        p = q.get("cours_actuel") if q.get("cours_actuel") is not None else q.get("cours_veille")
        if p is None:
            p = user_db.current_price(sym)
        prev = q.get("cours_veille")
        chg = round(p - prev, 2) if (p is not None and prev is not None) else None
        is_bond = sym in bond_meta
        vb = val_briefs.get(sym) or {}
        out.append({
            "symbol": sym,
            "price": p,
            "name": q.get("name") or (bond_meta.get(sym) or {}).get("name"),
            "asset_type": "bond" if is_bond else "stock",
            "variation_pct": q.get("variation_pct"),
            "change_fcfa": chg,
            "history": spark.get(sym) or [],
            "upside_pct": vb.get("upside_pct"),
            "valuation_label": vb.get("label"),
        })
    return {"symbols": out}


@router.get("/watchlist/news")
def watchlist_news(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """News and official announcements related to the user's watchlist symbols."""
    from app.utils.brvm_companies import get_symbol_to_name

    pid = _principal(user)
    symbols = [r["symbol"].strip().upper() for r in user_db.tracking_list(pid)]
    stock_syms = [s for s in symbols if s in user_db.get_valid_symbols()]
    if not stock_syms:
        return {"items": [], "count": 0}
    names = get_symbol_to_name()
    generic = {"BANQUE", "BANK", "COTE", "IVOIRE", "SENEGAL", "TOGO", "MALI", "BENIN", "BURKINA", "GROUPE", "GROUP", "SOCIETE", "CI", "TRANSNATIONAL", "BOA"}
    matchers: list[tuple[str, re.Pattern, list[str]]] = []
    for sym in stock_syms:
        cname = (names.get(sym) or "").upper()
        words = [w for w in re.split(r"[^A-Z0-9]+", cname) if len(w) >= 5 and w not in generic]
        pats = [rf"\b{re.escape(sym)}\b"]
        for w in words[:2]:
            pats.append(rf"\b{re.escape(w)}")
        matchers.append((sym, re.compile("|".join(pats), re.I), [names.get(sym) or sym]))

    results: list[dict[str, Any]] = []
    news = _market_news_payload()
    for it in (news.get("items") or []):
        blob = f"{it.get('title') or ''} {it.get('snippet') or ''}"
        matched = sorted({sym for sym, pat, _ in matchers if pat.search(blob)})
        if matched:
            results.append({
                "date": it.get("date"), "title": it.get("title"), "url": it.get("url"),
                "snippet": it.get("snippet"), "kind": "news", "symbols": matched,
            })
    # Official announcements related to watchlist
    for it in _official_announcements_cached():
        blob = f"{it.get('company') or ''} {it.get('title') or ''}"
        matched = sorted({sym for sym, pat, _ in matchers if pat.search(blob)})
        if matched:
            results.append({
                "date": it.get("date"), "title": it.get("title"), "url": it.get("url") or it.get("pdf_url"),
                "snippet": it.get("company"), "kind": "announcement", "symbols": matched,
            })
    # Deduplicate by (title, date), newest ISO date first
    seen = set()
    dedup = []
    for r in results:
        key = (r.get("title"), r.get("date"))
        if key in seen:
            continue
        seen.add(key)
        dedup.append(r)
    dedup.sort(key=lambda r: (r.get("date") or ""), reverse=True)
    return {"items": dedup[:30], "count": len(dedup[:30])}


@router.post("/watchlist")
def watchlist_add(body: SymbolBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.tracking_add(_principal(user), body.symbol)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.delete("/watchlist/{symbol}")
def watchlist_delete(symbol: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.tracking_remove(_principal(user), symbol)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


# --- Price alerts -------------------------------------------------------------

_ALERT_TYPE_PATTERN = "^(price|change_pct|volume|rsi|sma|sma_cross|per|undervalued)$"


class AlertBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    target_price: float | None = None
    direction: str = Field(default="above", pattern="^(above|below)$")
    alert_type: str = Field(default="price", pattern=_ALERT_TYPE_PATTERN)
    frequency: str = Field(default="once", pattern="^(once|daily)$")
    note: str = Field(default="", max_length=100)
    indicator: str = Field(default="", max_length=20)


@router.get("/alerts")
def alerts_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    return {"alerts": user_db.target_list(_principal(user))}


@router.post("/alerts")
def alerts_add(body: AlertBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.target_add(
        _principal(user), body.symbol, body.target_price, body.direction,
        alert_type=body.alert_type, frequency=body.frequency, note=body.note, indicator=body.indicator,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


class AlertUpdateBody(BaseModel):
    target_price: float | None = None
    direction: str | None = Field(default=None, pattern="^(above|below)$")
    alert_type: str | None = Field(default=None, pattern=_ALERT_TYPE_PATTERN)
    frequency: str | None = Field(default=None, pattern="^(once|daily)$")
    note: str | None = Field(default=None, max_length=100)
    indicator: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _check_target(self):
        if self.target_price is not None and self.target_price <= 0 and self.alert_type != "change_pct":
            raise ValueError("Le seuil doit être positif (sauf variation journalière en %).")
        return self


@router.put("/alerts/{alert_id}")
def alerts_update(alert_id: int, body: AlertUpdateBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.target_update(
        _principal(user), alert_id,
        target_price=body.target_price, direction=body.direction,
        alert_type=body.alert_type, frequency=body.frequency, note=body.note, indicator=body.indicator,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.delete("/alerts/{alert_id}")
def alerts_delete(alert_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    result = user_db.target_remove_by_id(_principal(user), alert_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


# --- Digest subscription ------------------------------------------------------

class DigestBody(BaseModel):
    frequency: str = Field(pattern="^(daily|weekly)$")
    enabled: bool = True


@router.get("/digest")
def digest_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    row = user_db.digest_get(_principal(user))
    if row is None:
        return {"enabled": False, "frequency": "daily"}
    return {"enabled": bool(row["enabled"]), "frequency": row["frequency"]}


@router.put("/digest")
def digest_put(body: DigestBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    pid = _principal(user)
    if not body.enabled:
        user_db.digest_unsubscribe(pid)
        return {"ok": True, "enabled": False}
    result = user_db.digest_set(pid, body.frequency)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return {"ok": True, "enabled": True, "frequency": body.frequency}


# --- Quota ---------------------------------------------------------------------

def _billing_payload(user: dict[str, Any]) -> dict[str, Any]:
    """Tier + AI-credit state for API payloads (disabled in dev/Afrikia mode).

    get_credit_state lazily opens/renews the user's 30-day cycle; a DB outage
    yields None and the client just sees an unknown balance — never an error.
    """
    if not pricing.credits_enabled():
        return {"credits": {"enabled": False}}
    try:
        state = user_db.get_credit_state(_principal(user))
    except Exception:
        state = None
    return {
        "tier": (state or {}).get("tier", "free"),
        "credits": {
            "enabled": True,
            "balance": (state or {}).get("balance"),
            "monthly_credits": (state or {}).get("monthly_credits"),
            "reset_at": (state or {}).get("reset_at", ""),
        },
    }


@router.get("/quota")
def quota_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    key = user_key(user)
    return {
        "used": user_db.get_daily_usage(key),
        "limit": config.DAILY_FREE_QUOTA,
        "exempt": key in config.QUOTA_EXEMPT_IDS,
        **_billing_payload(user),
    }


def _me_payload(fresh: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(fresh["id"]),
        "email": fresh.get("email"),
        "phone": fresh.get("phone"),
        "display_name": fresh.get("display_name"),
        "has_photo": bool(fresh.get("has_photo")),
        "has_telegram": fresh.get("telegram_id") is not None,
        "has_password": bool(fresh.get("has_password")),
    }


@router.get("/me")
def me_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Fresh profile for the account screen."""
    from app.services import auth_service

    fresh = auth_service.get_app_user_by_id(user["id"]) or user
    return _me_payload(fresh)


class UpdateProfileBody(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    current_password: str | None = Field(default=None, max_length=200)
    otp_code: str | None = Field(default=None, max_length=12)


@router.put("/me")
def me_update(body: UpdateProfileBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Edit name/email/phone. Accounts with a password must confirm it."""
    fields = body.model_fields_set
    if ("email" in fields or "phone" in fields) and _password_attempt_throttled(user["id"]):
        raise HTTPException(status_code=429, detail="Trop de tentatives de mot de passe. Patientez une minute.")
    kwargs: dict[str, Any] = {"current_password": body.current_password, "otp_code": body.otp_code}
    if "display_name" in fields:
        kwargs["display_name"] = body.display_name
    if "email" in fields:
        kwargs["email"] = body.email
    if "phone" in fields:
        kwargs["phone"] = body.phone
    fresh, error = auth_service.update_profile(user["id"], **kwargs)
    if error == "wrong_password":
        raise HTTPException(status_code=401, detail="Mot de passe incorrect.")
    if error == "identifier_taken":
        raise HTTPException(status_code=409, detail="Un autre compte utilise déjà cet e-mail/numéro.")
    if error == "identifier_required":
        raise HTTPException(status_code=400, detail="Gardez au moins un e-mail ou un numéro de téléphone.")
    if error == "invalid_identifier":
        raise HTTPException(status_code=400, detail="Format invalide. Utilisez un e-mail ou un numéro (+225...).")
    if error == "otp_required":
        raise HTTPException(status_code=400, detail="Code de vérification requis pour modifier l'e-mail ou le numéro de ce compte sans mot de passe. Demandez un code puis saisissez-le.")
    if error == "otp_invalid":
        raise HTTPException(status_code=400, detail="Code de vérification invalide ou expiré.")
    if error or fresh is None:
        raise HTTPException(status_code=400, detail=error or "update_failed")
    return _me_payload(fresh)


@router.post("/me/photo")
async def me_photo_upload(
    file: UploadFile = File(...),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    """Upload the profile photo (JPEG/PNG/WebP, 2 MB max)."""
    try:
        content = await file.read(auth_service.MAX_AVATAR_BYTES + 1)
        error = auth_service.save_avatar(user["id"], content)
    finally:
        await file.close()
    if error == "too_large":
        raise HTTPException(status_code=413, detail="La photo dépasse la taille maximale de 2 Mo.")
    if error:
        raise HTTPException(status_code=400, detail="Image invalide : JPEG, PNG ou WebP uniquement.")
    return {"ok": True, "has_photo": True}


@router.get("/me/photo")
def me_photo_get(user: dict = Depends(require_app_user)) -> FileResponse:
    path = auth_service.avatar_file(user["id"])
    if path is None:
        raise HTTPException(status_code=404, detail="Aucune photo de profil.")
    return FileResponse(path)


@router.delete("/me/photo")
def me_photo_delete(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    auth_service.delete_avatar(user["id"])
    return {"ok": True, "has_photo": False}


class ChangePasswordBody(BaseModel):
    current_password: str | None = Field(default=None, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)
    otp_code: str | None = Field(default=None, max_length=12)


@router.post("/me/password")
def me_password_change(body: ChangePasswordBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    if _password_attempt_throttled(user["id"]):
        raise HTTPException(status_code=429, detail="Trop de tentatives de mot de passe. Patientez une minute.")
    error = auth_service.change_password(user["id"], body.current_password, body.new_password, otp_code=body.otp_code)
    if error == "wrong_password":
        raise HTTPException(status_code=401, detail="Mot de passe actuel incorrect.")
    if error == "weak_password":
        raise HTTPException(
            status_code=400,
            detail=f"Mot de passe trop court ({auth_service.PASSWORD_MIN_LENGTH} caractères minimum).",
        )
    if error == "otp_required":
        raise HTTPException(status_code=400, detail="Code de vérification requis pour définir un mot de passe sur ce compte. Demandez un code puis saisissez-le.")
    if error == "otp_invalid":
        raise HTTPException(status_code=400, detail="Code de vérification invalide ou expiré.")
    if error:
        raise HTTPException(status_code=404, detail=error)
    return {"ok": True}


class DeleteAccountBody(BaseModel):
    password: str | None = Field(default=None, max_length=200)
    otp_code: str | None = Field(default=None, max_length=12)


@router.delete("/me")
def me_delete(body: DeleteAccountBody | None = None, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Delete the account and all its data (Google Play requirement). Accounts
    with a password must confirm it; passwordless accounts outside mock mode
    confirm with a fresh OTP code."""
    if _password_attempt_throttled(user["id"]):
        raise HTTPException(status_code=429, detail="Trop de tentatives de mot de passe. Patientez une minute.")
    result = auth_service.delete_app_user(
        user,
        password=body.password if body else None,
        otp_code=body.otp_code if body else None,
    )
    if not result.get("ok"):
        if result.get("error") == "otp_required":
            raise HTTPException(status_code=400, detail="Code de vérification requis pour supprimer ce compte sans mot de passe. Demandez un code puis saisissez-le.")
        if result.get("error") == "otp_invalid":
            raise HTTPException(status_code=400, detail="Code de vérification invalide ou expiré.")
        raise HTTPException(status_code=401, detail="Mot de passe incorrect.")
    return {"ok": True}


def user_key(user: dict[str, Any]) -> str:
    """Channel-agnostic key for rate limits / daily quota."""
    return f"app:{user['id']}"


# --- AI chat -------------------------------------------------------------------

class MobileChatBody(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=120)


@router.post("/chat")
async def mobile_chat(body: MobileChatBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.api.chat import ChatRequest, run_chat

    thread_id = body.thread_id or f"app:{user['id']}"
    if not _owns_thread(user, thread_id):
        # Same rule as the conversations endpoints: the thread's checkpoint
        # holds the owner's history — never let it load (or be written) under
        # someone else's identity.
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    result = await run_chat(ChatRequest(
        query=body.query,
        thread_id=thread_id,
        telegram_user_id=_principal(user),  # agent tools (portfolio etc.) key on this
        user_id=user_key(user),             # rate limit / quota key
        keep_markdown=True,
    ))
    payload = result.model_dump()
    if not getattr(result, "error", None):
        payload["quota_remaining"] = max(0, config.DAILY_FREE_QUOTA - user_db.get_daily_usage(user_key(user)))
        payload.update(_billing_payload(user))
        payload["thread_id"] = thread_id
    return payload


@router.post("/chat/stream")
async def mobile_chat_stream(body: MobileChatBody, user: dict = Depends(require_app_user)) -> StreamingResponse:
    """SSE variant of /mobile/v1/chat: streams `status` (which agent is
    working), `thinking` (model reasoning, render collapsed) and `token`
    (answer) events, then a `final` event with the same payload as /chat
    (plus quota_remaining and thread_id), or an `error` event."""
    from app.api.chat import ChatRequest, _sse_format, _SSE_HEADERS, stream_chat_events

    thread_id = body.thread_id or f"app:{user['id']}"
    if not _owns_thread(user, thread_id):
        # See mobile_chat: a foreign thread must never load into the agent.
        raise HTTPException(status_code=404, detail="Conversation introuvable.")

    def add_mobile_extras(payload: dict) -> None:
        payload["quota_remaining"] = max(
            0, config.DAILY_FREE_QUOTA - user_db.get_daily_usage(user_key(user))
        )
        payload.update(_billing_payload(user))
        payload["thread_id"] = thread_id

    req = ChatRequest(
        query=body.query,
        thread_id=thread_id,
        telegram_user_id=_principal(user),  # agent tools (portfolio etc.) key on this
        user_id=user_key(user),             # rate limit / quota key
        keep_markdown=True,
    )

    async def gen():
        async for event in stream_chat_events(req, final_hook=add_mobile_extras):
            yield ": keepalive\n\n" if event is None else _sse_format(event)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


# --- Chat suggestions (fresh-conversation hints) --------------------------------

_DEFAULT_CHAT_SUGGESTIONS = [
    "Quel est le palmarès du jour ?",
    "Analyse-moi l'action SONATEL",
    "Quelles sont les perspectives du secteur bancaire ?",
]

# 30 min: suggestions follow the market snapshot/predictions, no need to
# rebuild them per request (they are identical for all users).
_CHAT_SUGGESTIONS_TTL = 1800.0
_chat_suggestions_cache: dict[str, Any] = {"at": 0.0, "items": None}


def _stock_label(symbol: str, name: Any = None) -> str:
    label = str(name or "").strip() or symbol
    return label


def _build_chat_suggestions() -> list[str]:
    """3 suggested questions derived from the latest market data: top mover of
    the day, most confident AI prediction, market overview. Missing data is
    backfilled from the generic defaults; the list always has 3 entries."""
    suggestions: list[str] = []
    try:
        from app.services.market_data import palmares_for_api

        def _variation(stock: dict[str, Any]) -> float:
            v = stock.get("variation_pct", stock.get("variation"))
            return float(v) if isinstance(v, (int, float)) else 0.0

        movers = sorted(palmares_for_api() or [], key=_variation, reverse=True)
        top = next(
            (s for s in movers if _variation(s) > 0 and s.get("symbol")),
            None,
        )
        if top is not None:
            label = _stock_label(str(top["symbol"]).strip().upper(), top.get("name"))
            suggestions.append(f"Analyse-moi l'action {label}")
    except Exception:
        pass
    try:
        rows = [r for r in user_db.get_latest_predictions() if r.get("symbol")]
        if rows:
            best = max(rows, key=lambda r: r.get("confidence_pct") or 0.0)
            sym = str(best["symbol"]).strip().upper()
            from app.utils.brvm_companies import get_symbol_to_name

            label = _stock_label(sym, get_symbol_to_name().get(sym))
            suggestions.append(f"Quelles sont les prévisions pour {label} ?")
    except Exception:
        pass
    suggestions.append("Quel est le palmarès du jour ?")
    for fallback in _DEFAULT_CHAT_SUGGESTIONS:
        if len(suggestions) >= 3:
            break
        if fallback not in suggestions:
            suggestions.append(fallback)
    return suggestions[:3]


@router.get("/chat/suggestions")
def chat_suggestions(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Contextual questions for the fresh chat screen (cached, all users share
    the same market data)."""
    import time

    now = time.monotonic()
    items = _chat_suggestions_cache["items"]
    if items is None or now - _chat_suggestions_cache["at"] >= _CHAT_SUGGESTIONS_TTL:
        items = _build_chat_suggestions()
        _chat_suggestions_cache["items"] = items
        _chat_suggestions_cache["at"] = now
    return {"suggestions": items}


# --- Conversations --------------------------------------------------------------

def _thread_prefix(user: dict[str, Any]) -> str:
    return f"app:{user['id']}"


def _owns_thread(user: dict[str, Any], thread_id: str) -> bool:
    prefix = _thread_prefix(user)
    return thread_id == prefix or thread_id.startswith(prefix + ":")


def _checkpoint_messages(thread_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Replay the conversation from the LangGraph checkpoint: alternating
    user/assistant messages (tool internals hidden), most recent last."""
    from app.api.chat import _get_checkpointer

    try:
        tuple_ = _get_checkpointer().get_tuple({"configurable": {"thread_id": thread_id}})
    except Exception:
        return []
    if tuple_ is None:
        return []
    checkpoint = tuple_.checkpoint or {}
    messages = (checkpoint.get("channel_values") or {}).get("messages") or []
    out = []
    for m in messages:
        role = getattr(m, "type", None)
        if role not in ("human", "ai"):
            continue
        content = getattr(m, "content", "")
        if isinstance(content, list):  # multimodal blocks → text parts only
            content = " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
        content = (content or "").strip()
        if not content:
            continue
        out.append({"role": "user" if role == "human" else "assistant", "text": content})
    return out[-limit:]


def _conversation_title(user: dict[str, Any], thread_id: str) -> str:
    """Title = first user message of the thread (truncated); fallback to the slug."""
    prefix = _thread_prefix(user)
    if thread_id == prefix:
        slug = ""
    else:
        slug = thread_id[len(prefix) + 1:]
    msgs = _checkpoint_messages(thread_id, limit=20)
    for m in msgs:
        if m["role"] == "user":
            title = m["text"].replace("\n", " ").strip()
            return title[:48] + ("…" if len(title) > 48 else "")
    return slug or "Discussion"


@router.get("/conversations")
def conversations_get(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from sqlalchemy import select

    from app.db import engine as db_engine
    from app.db import migrate as db_migrate
    from app.db import models as db_models

    db_migrate.ensure_schema()
    prefix = _thread_prefix(user)
    with db_engine.session_scope() as s:
        rows = s.execute(
            select(db_models.ThreadActivity.thread_id, db_models.ThreadActivity.last_seen)
            .where(
                (db_models.ThreadActivity.thread_id == prefix)
                | db_models.ThreadActivity.thread_id.like(prefix + ":%")
            )
            .order_by(db_models.ThreadActivity.last_seen.desc())
            .limit(50)
        ).mappings().all()
    return {"conversations": [
        {
            "thread_id": r["thread_id"],
            "title": _conversation_title(user, r["thread_id"]),
            "last_seen": r["last_seen"],
        }
        for r in rows
    ]}


@router.get("/conversations/{thread_id}/messages")
def conversations_messages(thread_id: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    """Message history of one of the user's conversations (for restoring the
    chat screen). The agent itself already reads the same checkpoint, so its
    answers take the full history into account."""
    if not _owns_thread(user, thread_id):
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return {"thread_id": thread_id, "messages": _checkpoint_messages(thread_id)}


@router.delete("/conversations/{thread_id}")
def conversations_delete(thread_id: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from sqlalchemy import delete

    from app.api.chat import _get_checkpointer
    from app.db import engine as db_engine
    from app.db import migrate as db_migrate
    from app.db import models as db_models

    if not _owns_thread(user, thread_id):
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    try:
        _get_checkpointer().delete_thread(thread_id)
    except Exception:
        pass  # checkpoint may not exist
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        s.execute(delete(db_models.ThreadActivity).where(db_models.ThreadActivity.thread_id == thread_id))
    return {"ok": True}


# --- Devices (push notifications) ----------------------------------------------

class DeviceBody(BaseModel):
    fcm_token: str = Field(min_length=10, max_length=512)
    platform: str = Field(pattern="^(android|ios)$")


@router.post("/devices")
def devices_register(body: DeviceBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    auth_service.register_device(user["id"], body.fcm_token, body.platform)
    return {"ok": True}


@router.delete("/devices/{fcm_token}")
def devices_delete(fcm_token: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    removed = auth_service.remove_device(fcm_token)
    return {"ok": True, "removed": removed}


# --- Investor suite: comparison, SGI ranking, education, portfolio pro, inbox ---

@router.get("/market/compare")
def market_compare_symbols(
    symbols: str = Query(..., min_length=3, max_length=60, description="2 to 3 comma-separated BRVM symbols"),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    from app.services import comparison_pro, valuation
    from app.utils.brvm_companies import get_symbol_to_name, resolve_to_symbol

    raw_parts = [p.strip() for p in (symbols or "").split(",") if p.strip()]
    resolved: list[str] = []
    valid = user_db.get_valid_symbols()
    for part in raw_parts:
        sym = resolve_to_symbol(part) or (part.upper() if part.upper() in valid else None)
        if sym not in valid:
            raise HTTPException(status_code=400, detail=f"Titre BRVM inconnu ou non action : {part}.")
        if sym not in resolved:
            resolved.append(sym)
    if not (2 <= len(resolved) <= 3):
        raise HTTPException(status_code=400, detail="Indiquez 2 ou 3 actions BRVM différentes à comparer.")

    names = get_symbol_to_name()
    items: list[dict[str, Any]] = []
    for sym in resolved:
        pack = valuation.valuation_for_symbol(sym)
        mult = pack.get("multiples") or {}
        hs = pack.get("health_summary") or {}
        sc = _safe_section(_latest_score, sym)
        q = next((r for r in _safe_palmares() if (r.get("symbol") or "").strip().upper() == sym), {})
        var_pct = pack.get("variation_pct") if pack.get("variation_pct") is not None else q.get("variation_pct")
        items.append({
            "symbol": sym,
            "name": pack.get("company_name") or names.get(sym) or sym,
            "sector": pack.get("sector"),
            "price": pack.get("price"),
            "variation_pct": var_pct,
            "fair_value": pack.get("fair_value"),
            "upside_pct": pack.get("upside_pct"),
            "per": mult.get("per"),
            "pbr": mult.get("pbr"),
            "peg": mult.get("peg"),
            "dividend_yield_pct": mult.get("dividend_yield_pct"),
            "payout_ratio_pct": mult.get("payout_ratio_pct"),
            "roe_pct": mult.get("roe_pct"),
            "net_margin_pct": mult.get("net_margin_pct"),
            "net_debt_to_equity_pct": mult.get("net_debt_to_equity_pct"),
            "eps_cagr_pct": _eps_cagr_for_compare(sym),
            "ca_cagr_pct": _ca_cagr_for_compare(sym),
            "health_score_pct": hs.get("score_pct"),
            "score": sc.get("score") if isinstance(sc, dict) else None,
            "signal": sc.get("signal") if isinstance(sc, dict) else None,
            "is_bank": bool(pack.get("is_bank")),
        })
    return comparison_pro.build_comparison(items)


def _eps_cagr_for_compare(sym: str) -> float | None:
    try:
        from app.services import valuation

        raw = (valuation.get_context().get("raw") or {}).get(sym) or {}
        g = raw.get("eps_cagr3")
        return round(float(g) * 100.0, 2) if g is not None else None
    except Exception:
        return None


def _ca_cagr_for_compare(sym: str) -> float | None:
    try:
        from app.services import valuation

        raw = (valuation.get_context().get("raw") or {}).get(sym) or {}
        g = raw.get("ca_cagr3")
        return round(float(g) * 100.0, 2) if g is not None else None
    except Exception:
        return None


@router.get("/market/sgi-ranking")
def market_sgi_ranking(
    country: str | None = Query(default=None, max_length=60),
    sort: str = Query(default="rating", pattern="^(rating|min_deposit)$"),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    from app.services import sgi_service

    _ensure_sgi_local_nonblocking()
    return sgi_service.broker_rankings(country=country, sort=sort)


@router.get("/market/learn")
def market_learn_list(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import learn

    return {"articles": learn.list_articles()}


@router.get("/market/learn/{slug}")
def market_learn_detail(slug: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import learn

    article = learn.get_article(slug)
    if article is None:
        raise HTTPException(status_code=404, detail="Article introuvable.")
    return {"article": article}


class AccountCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    is_virtual: bool = False


class AccountGoalBody(BaseModel):
    account: str = Field(default="Principal", min_length=1, max_length=60)
    goal_type: str = Field(default="capital", pattern="^(capital|dividend)$")
    target_amount: float | None = Field(default=None, gt=0, le=1_000_000_000_000)
    target_date: str | None = Field(default=None, max_length=10)
    expected_return_pct: float = Field(default=8.0, ge=-20.0, le=40.0)


class TransactionCreateBody(BaseModel):
    side: str = Field(pattern="^(buy|sell|dividend|deposit|withdrawal)$")
    symbol: str | None = Field(default=None, max_length=20)
    quantity: float = Field(default=0.0, ge=0, le=1_000_000_000)
    price: float = Field(default=0.0, ge=0, le=1_000_000_000)
    amount: float = Field(default=0.0, ge=0, le=1_000_000_000_000)
    fees: float = Field(default=0.0, ge=0, le=100_000_000_000)
    tx_date: str | None = Field(default=None, max_length=10)
    sgi: str | None = Field(default=None, max_length=80)
    portfolio_name: str | None = Field(default="Principal", max_length=60)
    note: str | None = Field(default="", max_length=200)


@router.get("/portfolio/pro")
def portfolio_pro_overview(
    account: str | None = Query(default=None, max_length=60),
    broker_fee_pct: float = Query(default=0.75, ge=0.0, le=5.0),
    dividends_are_gross: bool = Query(default=False),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    from app.services import portfolio_pro

    return portfolio_pro.build_portfolio_overview(
        _principal(user), account=account or None,
        broker_fee_pct=broker_fee_pct, dividends_are_gross=dividends_are_gross,
    )


@router.get("/portfolio/accounts")
def portfolio_accounts_list(user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    return {"accounts": portfolio_pro.list_accounts(_principal(user))}


@router.post("/portfolio/accounts")
def portfolio_accounts_create(body: AccountCreateBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    res = portfolio_pro.create_account(_principal(user), body.name, is_virtual=body.is_virtual)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error"))
    return res


@router.put("/portfolio/accounts/goal")
def portfolio_accounts_goal_put(body: AccountGoalBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    res = portfolio_pro.set_goal(
        _principal(user), body.account, body.goal_type, body.target_amount,
        target_date=body.target_date, expected_return_pct=body.expected_return_pct,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error"))
    return res


@router.delete("/portfolio/accounts/{name}")
def portfolio_accounts_delete(name: str, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    res = portfolio_pro.delete_account(_principal(user), name)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error"))
    return res


@router.get("/portfolio/transactions")
def portfolio_transactions_get(
    account: str | None = Query(default=None, max_length=60),
    side: str = Query(default="all", pattern="^(all|buy|sell|dividend|cash|deposit|withdrawal)$"),
    limit: int = Query(default=200, ge=1, le=500),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    from app.services import portfolio_pro

    return {"items": portfolio_pro.list_transactions(_principal(user), account=account or None, side=side, limit=limit)}


@router.post("/portfolio/transactions")
def portfolio_transactions_create(body: TransactionCreateBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    res = portfolio_pro.record_transaction(
        _principal(user), body.side, symbol=body.symbol, quantity=body.quantity, price=body.price,
        amount=body.amount, fees=body.fees, tx_date=body.tx_date, sgi=body.sgi,
        account=body.portfolio_name or "Principal", note=body.note or "",
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error"))
    return res


@router.delete("/portfolio/transactions/{tx_id}")
def portfolio_transactions_delete(tx_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import portfolio_pro

    res = portfolio_pro.delete_transaction(_principal(user), tx_id)
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("status") or 400), detail=res.get("error"))
    return res


class NotificationReadBody(BaseModel):
    ids: list[int] | None = Field(default=None, max_length=500)
    mark_all: bool = False


@router.get("/notifications")
def notifications_get(
    limit: int = Query(default=50, ge=1, le=200),
    unread_only: bool = Query(default=False),
    user: dict = Depends(require_app_user),
) -> dict[str, Any]:
    from app.services import notifications

    return notifications.list_notifications(_principal(user), limit=limit, unread_only=unread_only)


@router.post("/notifications/read")
def notifications_mark_read(body: NotificationReadBody, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import notifications

    return notifications.mark_read(_principal(user), ids=body.ids, mark_all=body.mark_all)


@router.delete("/notifications/{notification_id}")
def notifications_delete(notification_id: int, user: dict = Depends(require_app_user)) -> dict[str, Any]:
    from app.services import notifications

    ok = notifications.delete_notification(_principal(user), notification_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification introuvable.")
    return {"ok": True}
