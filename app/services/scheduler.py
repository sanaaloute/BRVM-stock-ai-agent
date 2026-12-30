"""Background scheduled jobs, started from the API lifespan.

These jobs used to run inside the Telegram bot process; they are channel-
agnostic (delivery via FCM push through notify_user) and now live in the API
process:
- price-target alerts (every TARGET_CHECK_INTERVAL_SEC)
- market digest for subscribers (weekdays at DIGEST_HOUR_GMT; weekly edition on
  Friday too)
- daily timeseries CSV refresh
- daily post-close refresh of the per-symbol dividends/news/prediction store
"""
from __future__ import annotations

import asyncio
import datetime
import logging

import config

logger = logging.getLogger(__name__)

DAILY_INTERVAL_SEC = 24 * 3600
TARGET_CHECK_INTERVAL_SEC = 300


async def target_alerts_loop() -> None:
    """Every 5 minutes: check users' price targets and push alerts (FCM)."""
    from app.services.notify import notify_user
    from app.utils.user_db import check_targets_and_notify

    while True:
        await asyncio.sleep(TARGET_CHECK_INTERVAL_SEC)
        try:
            # Blocking (sleeps + HTTP with retries): keep it off the event loop.
            results = await asyncio.to_thread(check_targets_and_notify)
            for principal_id, text in results:
                try:
                    notify_user(principal_id, text, push_title="Kora Bourse — Alerte prix")
                    logger.info("Target alert dispatched to user %s", principal_id)
                except Exception as e:
                    logger.warning("Failed to dispatch target alert to %s: %s", principal_id, e)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception("Target check job failed: %s", e)


async def digest_loop() -> None:
    """Weekdays at DIGEST_HOUR_GMT (post-close; GMT == Abidjan): score the market,
    persist score snapshots and push the digest to subscribers. Friday adds the
    weekly edition."""
    from app.services.digest import run_digest
    from app.services.notify import notify_user

    last_sent: datetime.date | None = None
    while True:
        await asyncio.sleep(60)
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            # Same hour only: a process restart later in the day must not resend.
            if now.weekday() > 4 or now.hour != config.DIGEST_HOUR_GMT:
                continue
            if last_sent == now.date():
                continue
            last_sent = now.date()
            # Blocking (scores every symbol from the local caches + DB): off the loop.
            pairs = await asyncio.to_thread(run_digest, "daily")
            if now.weekday() == 4:
                pairs += await asyncio.to_thread(run_digest, "weekly")
            for principal_id, text in pairs:
                try:
                    notify_user(principal_id, text, push_title="Kora Bourse — Digest")
                    logger.info("Digest dispatched to user %s", principal_id)
                except Exception as e:
                    logger.warning("Failed to dispatch digest to %s: %s", principal_id, e)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception("Digest job failed: %s", e)


async def symbol_sections_loop() -> None:
    """Once per weekday after 16:30 GMT (post-close): refresh the cached
    dividends/news/prediction sections for all symbols so the mobile fiche
    reads a store instead of scraping richbourse.com on every request."""
    from app.services.symbol_sections import refresh_all

    last_run: datetime.date | None = None
    while True:
        await asyncio.sleep(60)
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            # Market closes ~15:00 GMT; same gate as the daily snapshot job.
            if now.weekday() > 4 or (now.hour, now.minute) < (16, 30):
                continue
            if last_run == now.date():
                continue
            last_run = now.date()
            # Blocking (one HTTP scrape per symbol per section): off the loop.
            stats = await asyncio.to_thread(refresh_all)
            logger.info("Symbol sections refreshed: %s", stats)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception("Symbol sections refresh failed: %s", e)


async def timeseries_loop() -> None:
    """Once at startup, then every 24h: update CSVs for all configured symbols."""
    from app.utils._data import run_daily_timeseries_update

    while True:
        try:
            logger.info("Daily timeseries update: %s", config.TIMESERIES_SYMBOLS)
            # Consume the generator inside the thread — iterating it on the event
            # loop would block it.
            results = await asyncio.to_thread(
                lambda: list(run_daily_timeseries_update(config.TIMESERIES_SYMBOLS))
            )
            for r in results:
                logger.info("Timeseries %s: %s", r.get("symbol"), r.get("action", r))
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception("Daily timeseries update failed: %s", e)
        await asyncio.sleep(DAILY_INTERVAL_SEC)


async def financials_refresh_loop() -> None:
    """Bootstrap then periodically refresh cached financial statements.

    Runs scripts.run_financials_fetch as a child process (non-blocking on the
    event loop, flock-guarded against the entrypoint bootstrap and other API
    workers). The script itself skips entries fresher than
    SIKA_FINANCIALS_REFRESH_DAYS, so frequent checks are cheap no-ops once warm.
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    last_attempt = 0.0
    while True:
        try:
            if not getattr(config, "SIKA_FINANCIALS_ENABLED", True):
                await asyncio.sleep(3600)
                continue
            now = asyncio.get_running_loop().time()
            from app.utils.brvm_companies import get_valid_symbols
            from app.scrapers.sikafinance_financials import financials_is_fresh, load_financials

            syms = sorted(get_valid_symbols())
            stale = sum(1 for s in syms if not financials_is_fresh(load_financials(s)))
            due_first = last_attempt == 0.0 and stale > 0
            due_periodic = (now - last_attempt) >= 20 * 3600 and stale > 0
            if due_first or due_periodic:
                last_attempt = now
                logger.info("Financials cache refresh starting (%d/%d symbols stale).", stale, len(syms))
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "scripts.run_financials_fetch",
                    cwd=str(root),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=1800)
                tail = (out or b"").decode("utf-8", errors="replace").strip().splitlines()[-3:]
                logger.info("Financials cache refresh done (rc=%s): %s", proc.returncode, tail)
        except asyncio.CancelledError:
            break
        except asyncio.TimeoutError:
            logger.warning("Financials refresh timed out after 30 min.")
        except Exception as e:
            logger.warning("Financials refresh loop error: %s", e)
        await asyncio.sleep(1800)


async def presentation_prewarm_loop() -> None:
    """Pre-generate LLM presentation rewrites ahead of user requests so the
    stock detail endpoint never has to call an LLM inline.

    Runs in a worker thread (never blocks the event loop), bounded batch size
    per pass, and sleeps longer when nothing is missing or all attempts fail.
    """
    from app.services import company_profile

    await asyncio.sleep(90)
    while True:
        try:
            done = await asyncio.to_thread(company_profile.prewarm_presentations, None, 12)
            if done:
                logger.info("Prewarmed %d company presentations.", done)
            await asyncio.sleep(600 if done else 1800)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Presentation prewarm loop error: %s", e)
            await asyncio.sleep(1800)


async def sections_startup_warm_task() -> None:
    """One-off warm of the per-symbol sections store after boot when the
    on-disk cache is cold (so fiche sections serve from store instead of
    triggering per-request scrapes)."""
    await asyncio.sleep(20)
    try:
        from app.services import symbol_sections

        stats = await asyncio.to_thread(symbol_sections.refresh_all)
        logger.info("Startup symbol sections warm complete: %s", stats)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.warning("Startup symbol sections warm failed: %s", e)


async def payment_cleanup_loop() -> None:
    """Once at startup, then every 24h: cancel abandoned pending purchases
    (checkout never completed — the YengaPay session expires long before)."""
    from app.utils.user_db import cancel_stale_pending_payments

    while True:
        try:
            cancelled = await asyncio.to_thread(
                cancel_stale_pending_payments, config.PAYMENT_PENDING_CANCEL_DAYS
            )
            if cancelled:
                logger.info("Cancelled %d abandoned pending payment(s).", cancelled)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Payment cleanup failed: %s", e)
        await asyncio.sleep(DAILY_INTERVAL_SEC)
