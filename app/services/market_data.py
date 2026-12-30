"""Market data lifecycle: fetch once, store locally, refresh on a schedule.

Rationale: most BRVM data is statistical and only changes once per day after
market close (~15:00 GMT). Instead of scraping on every API request:

- `refresh_daily_snapshots()` — post-close snapshot of the full palmarès into
  `market_snapshots` (one row per symbol per day). Run by the scheduler every
  weekday after close, and triggered on demand when the snapshot is missing.
- `get_palmares()` — serve the latest snapshot from the DB (instant); fall
  back to a live scrape only when no snapshot exists yet.
- Slowly-varying data (company fiches, SGI brokers) is refreshed weekly by the
  existing entrypoint/job; this module only adds the daily layer.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select

import config
from app.db import engine as db_engine
from app.db import migrate as db_migrate
from app.db import models as db_models

logger = logging.getLogger(__name__)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


_snapshot_saved_at: dict[tuple[str, str], float] = {}


def save_daily_snapshot(stocks: list[dict[str, Any]], day: str | None = None, asset_type: str = "stock") -> int:
    """Persist one palmarès row per symbol for `day` (default today), replacing
    any existing rows for that (day, asset_type). Returns the number of symbols
    stored."""
    if not stocks:
        return 0
    day = day or _today()
    db_migrate.ensure_schema()
    rows = []
    for s in stocks:
        symbol = (s.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        rows.append({
            "symbol": symbol,
            "day": day,
            "asset_type": asset_type,
            "name": s.get("name"),
            "price": s.get("cours_actuel"),
            "prev_price": s.get("cours_veille"),
            "variation_pct": s.get("variation_pct"),
            "volume": s.get("volume"),
            "value_fcfa": s.get("value_fcfa"),
            "capitalisation": s.get("capitalisation"),
        })
    with db_engine.session_scope() as s:
        s.execute(
            delete(db_models.MarketSnapshot).where(
                db_models.MarketSnapshot.day == day,
                db_models.MarketSnapshot.asset_type == asset_type,
            )
        )
        if rows:
            s.execute(db_models.MarketSnapshot.__table__.insert(), rows)
    _snapshot_saved_at[(day, asset_type)] = time.time()
    return len(rows)


def refresh_daily_snapshots() -> int:
    """Scrape the palmarès and store today's snapshot (blocking; run off the
    event loop). Also refreshes the bond registry + obligations snapshot.
    Returns the number of stock symbols stored."""
    from app.utils._data import fetch_palmares

    stocks = fetch_palmares(period="veille", progression="tout", force_refresh=True)
    stored = save_daily_snapshot(stocks)
    try:
        from app.scrapers.richbourse_bonds import RICHBOURSE_BONDS_URL, fetch_bonds
        from app.utils.brvm_bonds import save_bonds

        bonds = fetch_bonds()
        if bonds:
            save_bonds(bonds, source_url=RICHBOURSE_BONDS_URL, source_name="Rich Bourse")
            save_daily_snapshot(bonds, asset_type="bond")
    except Exception as e:
        logger.warning("Bond snapshot refresh failed: %s", e)
    return stored


def get_snapshot(day: str | None = None, asset_type: str = "stock") -> list[dict[str, Any]]:
    """Snapshot rows for `day` (default: the most recent day with data for this
    asset type)."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        if day is None:
            day = s.execute(
                select(db_models.MarketSnapshot.day)
                .where(db_models.MarketSnapshot.asset_type == asset_type)
                .order_by(db_models.MarketSnapshot.day.desc())
            ).scalars().first()
        if day is None:
            return []
        rows = s.execute(
            select(db_models.MarketSnapshot).where(
                db_models.MarketSnapshot.day == day,
                db_models.MarketSnapshot.asset_type == asset_type,
            )
        ).scalars().all()
    out = []
    for r in rows:
        out.append({
            "symbol": r.symbol,
            "name": r.name,
            "asset_type": r.asset_type,
            "cours_actuel": r.price,
            "cours_veille": r.prev_price,
            "variation_pct": r.variation_pct,
            "volume": r.volume,
            "value_fcfa": r.value_fcfa,
            "capitalisation": r.capitalisation,
            "day": r.day,
        })
    return out


def latest_snapshot_day() -> str | None:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        return s.execute(
            select(db_models.MarketSnapshot.day).order_by(db_models.MarketSnapshot.day.desc())
        ).scalars().first()


def _with_names(stocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure every row carries the full company name (fall back to the
    companies registry when the scrape/snapshot lacks it) and sector label."""
    try:
        from app.utils.brvm_companies import get_symbol_to_name, get_symbol_to_sector

        names = get_symbol_to_name()
        sectors = get_symbol_to_sector()
        for s in stocks:
            sym = (s.get("symbol") or "").strip().upper()
            if sym and not s.get("name"):
                s["name"] = names.get(sym)
            if sym and not s.get("sector") and sectors.get(sym):
                s["sector"] = sectors.get(sym)
    except Exception:
        pass
    return stocks


_PALMARES_KEY = "veille|tout"
_bg_palmares_lock = threading.Lock()
_bg_palmares_running = False
_bg_palmares_last_start = 0.0


def _market_session_open_now(now_utc: datetime | None = None) -> bool:
    now = now_utc or datetime.now(timezone.utc)
    return now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) < (15, 30)


def _with_day(rows: list[dict[str, Any]], fallback_day: str) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        item = dict(r)
        item.setdefault("day", fallback_day)
        out.append(item)
    return out


def refresh_palmares_now(save_snapshot: bool = True) -> list[dict[str, Any]]:
    """Blocking live refresh (scheduler/background threads only — never call
    directly from an HTTP request handler)."""
    from app.utils._data import fetch_palmares

    fresh = fetch_palmares(period="veille", progression="tout", force_refresh=True)
    if fresh and save_snapshot and len(fresh) >= 10:
        try:
            save_daily_snapshot(fresh)
        except Exception as e:
            logger.warning("Could not persist palmarès snapshot: %s", e)
    return fresh or []


def trigger_background_palmares_refresh(min_interval_sec: float = 120.0) -> bool:
    """Single-flight stale-while-revalidate refresh in a daemon thread."""
    global _bg_palmares_running, _bg_palmares_last_start
    now = time.monotonic()
    with _bg_palmares_lock:
        if _bg_palmares_running or (now - _bg_palmares_last_start) < min_interval_sec:
            return False
        _bg_palmares_running = True
        _bg_palmares_last_start = now

    def _worker() -> None:
        global _bg_palmares_running
        try:
            refresh_palmares_now(save_snapshot=True)
        except Exception as e:
            logger.warning("Background palmarès refresh failed: %s", e)
        finally:
            with _bg_palmares_lock:
                _bg_palmares_running = False

    threading.Thread(target=_worker, name="palmares-swr", daemon=True).start()
    return True


def palmares_for_api() -> list[dict[str, Any]]:
    """Palmarès rows for user-facing endpoints — never blocks on a live scrape.

    Serves whichever is newest between the DB snapshot and the live TTL cache:
    - intraday background refreshes write only the TTL cache (every 5 min during
      trading hours), so the DB snapshot remains the official post-close table
      and `due_daily_refresh` is unaffected;
    - whichever entry was written more recently wins (with a fresh TTL cache
      preferred during market hours when snapshot recency is unknown);
    - a stale/missing snapshot triggers a single-flight background refresh while
      the current request is answered immediately.
    """
    from app.utils.cache import get_palmares_cache
    from app.utils.market_hours import expected_data_date

    expected_day = expected_data_date().isoformat()
    stocks = get_snapshot()
    snap_day = (stocks[0].get("day") or "") if stocks else ""
    cache = get_palmares_cache()
    cache_ts = cache.get_timestamp(_PALMARES_KEY) or 0.0
    cache_fresh = cache.get(_PALMARES_KEY) is not None
    snap_ts = _snapshot_saved_at.get((snap_day, "stock"), 0.0)

    intraday = _market_session_open_now()
    snap_is_fresh = bool(stocks) and snap_day >= expected_day
    snap_newer = bool(stocks) and (
        (snap_ts > 0 and snap_ts >= cache_ts)
        or (snap_ts == 0.0 and (not intraday or not cache_fresh))
    )

    if snap_newer:
        return _with_names(stocks)
    if cache_ts > 0:
        cached_rows = cache.get(_PALMARES_KEY) or cache.get_stale(_PALMARES_KEY)
        if cached_rows:
            if intraday and not cache_fresh:
                trigger_background_palmares_refresh()
            elif not intraday and not snap_is_fresh:
                trigger_background_palmares_refresh(min_interval_sec=600.0)
            return _with_names(_with_day(cached_rows, snap_day or expected_day))

    trigger_background_palmares_refresh()
    return _with_names(stocks)


def fetch_cached_palmares() -> list[dict[str, Any]]:
    from app.utils._data import fetch_palmares

    try:
        return fetch_palmares(period="veille", progression="tout", allow_live=False) or []
    except Exception:
        return []


def sparklines_map(symbols: list[Any]) -> dict[str, list[float]]:
    """Mini-evolutions (~1 month of closes) per symbol for the market cards.

    Reads only the local timeseries files (fetch_if_missing=False): the daily
    refresh job keeps them current, so this endpoint never triggers a live
    scrape per symbol. Symbols with fewer than 2 closes are omitted."""
    from datetime import date, timedelta

    from app.utils._data import load_series

    start = date.today() - timedelta(days=35)
    out: dict[str, list[float]] = {}
    for raw in symbols:
        sym = (raw or "").strip().upper()
        if not sym or sym in out:
            continue
        try:
            rows = load_series(sym, start_date=start, fetch_if_missing=False)
        except Exception:  # noqa: BLE001 - per-symbol graceful degradation
            continue
        closes = [r["price"] for r in rows if r.get("price")]
        if len(closes) >= 2:
            out[sym] = closes
    return out


# Live bond rescrape is expensive (two slow sources when down): after one
# attempt, serve registry/snapshot data for 30 min before retrying live.
_BONDS_LIVE_TTL = 1800.0
_bonds_live_state: dict[str, Any] = {"at": 0.0}


def bonds_for_api() -> list[dict[str, Any]]:
    """Obligations (bonds) rows for the mobile API: daily snapshot enriched
    with the registry metadata (coupon, maturity, issuer); live scrape fallback
    on first use, which also seeds the registry."""
    from app.utils.brvm_bonds import get_bond_metadata

    rows = get_snapshot(asset_type="bond")
    metadata = get_bond_metadata()
    if not rows:
        import time

        if time.monotonic() - _bonds_live_state["at"] >= _BONDS_LIVE_TTL:
            _bonds_live_state["at"] = time.monotonic()
            from app.scrapers.richbourse_bonds import RICHBOURSE_BONDS_URL, fetch_bonds
            from app.utils.brvm_bonds import save_bonds

            try:
                bonds = fetch_bonds()
                if bonds:
                    save_bonds(bonds, source_url=RICHBOURSE_BONDS_URL, source_name="Rich Bourse")
                    save_daily_snapshot(bonds, asset_type="bond")
                    rows = bonds
                    metadata = get_bond_metadata()
            except Exception as e:
                logger.warning("Could not refresh bonds live: %s", e)
    if not rows:
        # Registry fallback: known obligations without quotes (first use, or
        # the live source is down) — the tab still lists the registry.
        rows = [dict(meta) for meta in metadata.values()]
    out = []
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        meta = metadata.get(symbol) or {}
        out.append({
            "symbol": symbol,
            "name": row.get("name") or meta.get("name"),
            "issuer": meta.get("issuer") or row.get("issuer"),
            "category": meta.get("category") or row.get("category"),
            "coupon_rate": meta.get("coupon_rate") if meta.get("coupon_rate") is not None else row.get("coupon_rate"),
            "maturity": meta.get("maturity") or row.get("maturity"),
            "nominal": meta.get("nominal") if meta.get("nominal") is not None else row.get("nominal"),
            "cours_actuel": row.get("cours_actuel"),
            "cours_veille": row.get("cours_veille"),
            "variation_pct": row.get("variation_pct"),
            "day": row.get("day"),
        })
    return out


def bond_detail_for_api(symbol: str) -> dict[str, Any] | None:
    """One obligation: registry metadata + latest quote. None if unknown."""
    from app.utils.brvm_bonds import get_bond_metadata

    sym = (symbol or "").strip().upper()
    meta = (get_bond_metadata().get(sym) or {}).copy()
    quote = next(
        (row for row in bonds_for_api() if row.get("symbol") == sym),
        None,
    )
    if not meta and quote is None:
        return None
    if quote:
        meta.update({k: v for k, v in quote.items() if v is not None})
    meta.setdefault("symbol", sym)
    return meta


# --- Scheduler hook -----------------------------------------------------------

def due_daily_refresh(now_utc: datetime | None = None) -> bool:
    """True once per weekday after 16:30 GMT (market closes ~15:00 GMT)."""
    now_utc = now_utc or datetime.now(timezone.utc)
    if now_utc.weekday() >= 5:
        return False
    snap_day = latest_snapshot_day()
    if snap_day == now_utc.date().isoformat():
        return False
    return (now_utc.hour, now_utc.minute) >= (16, 30)


async def scheduled_refresh_loop() -> None:
    """Background task:
    - Warm the palmarès cache shortly after startup if it is cold.
    - During trading hours (weekdays 09:00–15:30 GMT): refresh live palmarès
      every 5 minutes so app quotes are intraday-fresh without request-time scrapes.
    - After close: persist the daily snapshot (stocks + bonds) and compute AI
      predictions when due.
    """
    import asyncio

    last_intraday_refresh = 0.0
    warmed_once = False
    while True:
        await asyncio.sleep(15 if not warmed_once else 60)
        try:
            from app.utils.cache import get_palmares_cache

            now = datetime.now(timezone.utc)
            now_mono = time.monotonic()
            if _market_session_open_now(now):
                if not warmed_once or (now_mono - last_intraday_refresh) >= 300.0:
                    last_intraday_refresh = now_mono
                    warmed_once = True
                    # Intraday refresh updates the TTL cache only; the DB
                    # snapshot table stays reserved for official post-close data.
                    await asyncio.to_thread(refresh_palmares_now, False)
            elif not warmed_once and not get_palmares_cache().get_stale(_PALMARES_KEY):
                warmed_once = True
                await asyncio.to_thread(refresh_palmares_now, True)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Intraday market refresh failed: %s", e)
        try:
            if due_daily_refresh():
                await asyncio.to_thread(refresh_daily_snapshots)
                logger.info("Daily market snapshot refreshed after close.")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Scheduled market refresh failed: %s", e)
        try:
            if config.PREDICTIONS_ENABLED:
                from app.services import predictions

                if predictions.predictions_due():
                    await asyncio.to_thread(predictions.run_daily_predictions)
                    logger.info("Daily AI predictions computed after close.")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Scheduled predictions run failed: %s", e)
