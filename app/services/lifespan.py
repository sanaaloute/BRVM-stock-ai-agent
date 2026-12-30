"""Single FastAPI lifespan for the whole backend.

Both ``app.main:app`` and ``app.api.chat:app`` (and any uvicorn target) use this
exact lifespan so background jobs never diverge by entry point.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

import config

logger = logging.getLogger(__name__)


@asynccontextmanager
async def api_lifespan(app: FastAPI):
    async def memory_cleanup_loop() -> None:
        from app.api.chat import cleanup_stale_threads

        while True:
            await asyncio.sleep(max(60, config.MEMORY_CLEANUP_INTERVAL_SEC))
            try:
                await asyncio.to_thread(cleanup_stale_threads)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("Memory cleanup loop error: %s", e)

    from app.services import scheduler
    from app.services.market_data import scheduled_refresh_loop

    tasks: list[asyncio.Task] = []
    if config.MEMORY_TTL_HOURS > 0:
        tasks.append(asyncio.create_task(memory_cleanup_loop()))
    tasks.append(asyncio.create_task(scheduled_refresh_loop()))
    tasks.append(asyncio.create_task(scheduler.target_alerts_loop()))
    if config.DIGEST_ENABLED:
        tasks.append(asyncio.create_task(scheduler.digest_loop()))
    tasks.append(asyncio.create_task(scheduler.timeseries_loop()))
    tasks.append(asyncio.create_task(scheduler.symbol_sections_loop()))
    tasks.append(asyncio.create_task(scheduler.sections_startup_warm_task()))
    tasks.append(asyncio.create_task(scheduler.payment_cleanup_loop()))
    tasks.append(asyncio.create_task(scheduler.financials_refresh_loop()))
    tasks.append(asyncio.create_task(scheduler.presentation_prewarm_loop()))
    yield
    for task in tasks:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug("Lifespan task shutdown note: %s", e)
