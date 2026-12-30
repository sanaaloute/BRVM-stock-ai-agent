"""FastAPI chat endpoint. Bot calls this; API runs agents and returns sanitized response."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, select

import config
from app.agents import run_agent, run_agent_stream
from app.agents.graph import CHAT_MEMORY_DB
from app.utils.redact import redact_for_chat
from app.db import engine as db_engine
from app.db import migrate as db_migrate
from app.db import models as db_models
from app.models.llm import get_default_model
from app.services import pricing, tiers
from app.utils import user_db
from app.utils.user_db import decrement_daily_usage, increment_daily_usage

logger = logging.getLogger(__name__)

router = APIRouter()

# Conversation memory: per-user threads are kept until /clear-memory is called
# or they have been inactive for config.MEMORY_TTL_HOURS (0 = never auto-wipe).

# Message appended to substantive bot replies so users know the content is
# AI-generated. Greetings/chitchat (NLU intent "general") and clarification
# questions carry no generated financial content, so they get no footer.
SOURCE_FOOTER = "\n\n⚠️ Attention : ce texte est généré par IA. Vérifiez les informations avant toute décision ou action."


def _needs_footer(result: dict, clarification: bool) -> bool:
    """Decide whether the AI disclaimer footer applies to this turn.

    Skipped for clarifications (the bot only asks a question back) and for
    chitchat/educational answers (NLU intents "general"/"brvm_basics"), which
    carry no generated financial content. When the intent is unknown (no
    structured_data), keep the footer — safe default.
    """
    if clarification:
        return False
    data = result.get("structured_data")
    if isinstance(data, dict) and (data.get("intent") or "").strip().lower() in ("general", "brvm_basics"):
        return False
    return True


def _prod_like_unsecured() -> bool:
    """API exposed on a non-local bind with a production database but NO shared
    secret: the worst misconfiguration — /chat would serve anyone, with any
    identity. Fail closed instead of dev-open. Read live (tests rebind config).
    """
    if config.API_SECRET_KEY:
        return False
    bind = (config.API_BIND or "").strip().lower()
    non_local = bind not in ("127.0.0.1", "localhost", "::1")
    return non_local and bool(config.DATABASE_URL)


if not config.API_SECRET_KEY:
    if _prod_like_unsecured():
        logger.critical(
            "API_SECRET_KEY is empty on a non-local bind with DATABASE_URL set: "
            "/chat endpoints REFUSE all requests (fail-closed). Set API_SECRET_KEY in .env."
        )
    else:
        logger.warning(
            "API_SECRET_KEY is not set: /chat accepts UNAUTHENTICATED requests. "
            "Set API_SECRET_KEY in .env before exposing this API."
        )


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Require the shared secret when API_SECRET_KEY is configured (constant-time compare)."""
    secret = config.API_SECRET_KEY
    if not secret:
        if _prod_like_unsecured():
            raise HTTPException(
                status_code=503,
                detail="API_SECRET_KEY is required: the API refuses to serve unauthenticated requests on an exposed interface.",
            )
        return  # dev mode: no key configured
    if not x_api_key or not secrets.compare_digest(x_api_key.strip(), secret):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


# --- Coarse per-user rate limiting (in-memory, per-process) ---
_RATE_WINDOW_SEC = 60.0
_rate_hits: dict[str, list[float]] = {}
_rate_lock = threading.Lock()
_rate_last_cleanup = 0.0


def _rate_limited(key: str) -> bool:
    """True if `key` exceeded RATE_LIMIT_PER_MINUTE within the last 60 seconds."""
    limit = config.RATE_LIMIT_PER_MINUTE
    if limit <= 0:
        return False
    global _rate_last_cleanup
    now = time.monotonic()
    with _rate_lock:
        hits = [t for t in _rate_hits.get(key, []) if now - t < _RATE_WINDOW_SEC]
        if len(hits) >= limit:
            _rate_hits[key] = hits
            return True
        hits.append(now)
        _rate_hits[key] = hits
        if now - _rate_last_cleanup > 600:  # keep dict bounded
            _rate_last_cleanup = now
            for k in [k for k, v in _rate_hits.items() if not v or now - v[-1] >= _RATE_WINDOW_SEC]:
                _rate_hits.pop(k, None)
    return False


# One persistent checkpointer for the process: created once (not per request).
# PostgreSQL when DATABASE_URL is set, else a local SQLite file (WAL mode,
# check_same_thread=False so uvicorn's worker threads can share it).
_checkpointer = None
_checkpointer_lock = threading.Lock()


def _get_checkpointer():
    global _checkpointer
    if _checkpointer is None:
        with _checkpointer_lock:
            if _checkpointer is None:
                if config.DATABASE_URL:
                    import psycopg
                    from langgraph.checkpoint.postgres import PostgresSaver

                    # psycopg3 connections are thread-safe; checkpoint ops just
                    # serialize behind the connection lock (fine at our scale).
                    # autocommit=True is required: setup() migrations include
                    # CREATE INDEX CONCURRENTLY, which can't run inside the
                    # implicit transaction psycopg opens by default.
                    conn = psycopg.connect(config.DATABASE_URL, autocommit=True)
                    saver = PostgresSaver(conn)
                    saver.setup()  # creates checkpoint tables if missing
                    _checkpointer = saver
                else:
                    from langgraph.checkpoint.sqlite import SqliteSaver

                    CHAT_MEMORY_DB.parent.mkdir(parents=True, exist_ok=True)
                    conn = sqlite3.connect(
                        str(CHAT_MEMORY_DB), check_same_thread=False, timeout=30.0
                    )
                    try:
                        conn.execute("PRAGMA journal_mode=WAL")
                        conn.execute("PRAGMA busy_timeout=30000")
                    except sqlite3.Error as e:
                        logger.warning("SQLite pragmas skipped: %s", e)
                    _checkpointer = SqliteSaver(conn)
    return _checkpointer


# Cap concurrent agent runs so a burst of users can't melt the LLM backend.
_agent_semaphore = threading.Semaphore(max(1, config.MAX_CONCURRENT_AGENTS))

# Dedicated executor for agent runs: keeps /chat off Starlette's shared anyio
# threadpool, so queued requests (each holding a pool thread while it waits on
# the agent semaphore) can't stall unrelated endpoints like /health.
_chat_executor = ThreadPoolExecutor(
    max_workers=max(2, config.MAX_CONCURRENT_AGENTS + 2),
    thread_name_prefix="chat-agent",
)

# One agent run at a time per conversation thread: concurrent runs on the same
# thread_id would interleave checkpoint writes (lost history, duplicated effects).
_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_guard = threading.Lock()
_THREAD_LOCKS_MAX = 10_000


def _thread_lock(thread_id: str) -> threading.Lock:
    """Per-thread lock registry, bounded (locks are cheap to recreate)."""
    with _thread_locks_guard:
        if len(_thread_locks) > _THREAD_LOCKS_MAX:
            _thread_locks.clear()
        lock = _thread_locks.get(thread_id)
        if lock is None:
            lock = _thread_locks[thread_id] = threading.Lock()
        return lock


def _user_friendly_error(exc: Exception) -> str:
    type_name = type(exc).__name__.lower()
    err_str = str(exc).lower()
    if "authentication" in type_name or "401" in err_str or "permissiondenied" in type_name or "401" in type_name:
        logger.error("LLM provider authentication rejected (check provider API key configuration): %s", type(exc).__name__)
        return "Le service IA est momentanément indisponible (problème d'authentification du fournisseur IA). Notre équipe est alertée."
    if "recursion" in err_str:
        return "La question est trop complexe. Essayez une question plus simple."
    if "404" in err_str:
        return "Modèle IA introuvable. Vérifiez la configuration du modèle (LLM_MODEL)."
    if "503" in err_str:
        return "Le service IA est occupé ou charge encore le modèle. Attendez quelques secondes et réessayez."
    if "ssl" in err_str or "eof" in err_str or "connect" in err_str:
        return "Le service IA est temporairement indisponible. Réessayez dans un instant."
    if "timeout" in err_str:
        return "La requête a pris trop de temps. Réessayez."
    return "Une erreur s'est produite. Veuillez réessayer."


class ChatRequest(BaseModel):
    query: str
    thread_id: str = "default"
    # Mobile clients render MarkdownBody: keep bold/tables, strip only internals.
    keep_markdown: bool = False
    # Legacy field name: carries the caller's principal id (mobile app users
    # included — mobile.py stuffs the app principal id here). Agent tools
    # (portfolio etc.) key on it; the DB columns are named telegram_id.
    telegram_user_id: int | None = None
    # Channel-agnostic identity key (e.g. "app:3"). When set, it is the key
    # used for rate limiting and the daily quota.
    user_id: str | None = None


class ChatResponse(BaseModel):
    reply: str
    image_base64: str | None = None
    images_base64: list[str] | None = None
    """All charts of this run (image_base64 mirrors the first, for older clients)."""
    image_caption: str | None = None
    """Short (≤ 50 chars) chart caption; the full reply is sent as text."""
    clarification: bool = False


class ChatError(BaseModel):
    error: str


class ClearMemoryRequest(BaseModel):
    thread_id: str = "default"


def clear_all_chat_memory() -> None:
    """Erase all conversation checkpoints + thread activity. Safe if tables do not exist."""
    try:
        if config.DATABASE_URL:
            import psycopg

            with psycopg.connect(config.DATABASE_URL) as conn:
                for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                    try:
                        conn.execute(f"DELETE FROM {table}")
                    except psycopg.Error:
                        pass  # table may not exist yet
                conn.commit()
            logger.info("Chat memory wiped (all threads, PostgreSQL).")
        elif CHAT_MEMORY_DB.exists():
            with sqlite3.connect(str(CHAT_MEMORY_DB)) as conn:
                conn.execute("DELETE FROM writes")
                conn.execute("DELETE FROM checkpoints")
                conn.commit()
            logger.info("Chat memory wiped (all threads).")
        _clear_thread_activity()
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e).lower():
            logger.warning("Chat memory wipe failed (tables may not exist yet): %s", e)
    except Exception as e:
        logger.warning("Chat memory wipe failed: %s", e)


def _clear_thread_activity() -> None:
    """Wipe the thread_activity table (shared user DB) — best effort."""
    try:
        db_migrate.ensure_schema()
        with db_engine.session_scope() as s:
            s.execute(delete(db_models.ThreadActivity))
    except Exception as e:
        logger.warning("Thread activity wipe failed: %s", e)


# --- Per-thread activity tracking + TTL-based cleanup -----------------------
# thread_activity lives in the shared user DB (app/db): last activity per
# thread_id. cleanup_stale_threads() wipes threads inactive > MEMORY_TTL_HOURS.

def touch_thread_activity(thread_id: str | None) -> None:
    """Record activity for a conversation thread (best-effort, never raises)."""
    if not thread_id:
        return
    try:
        db_migrate.ensure_schema()
        t = db_models.ThreadActivity.__table__
        stmt = db_engine.dialect_insert(t).values(
            thread_id=thread_id, last_seen=time.time()
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["thread_id"],
            set_={"last_seen": stmt.excluded.last_seen},
        )
        with db_engine.session_scope() as s:
            s.execute(stmt)
    except Exception as e:
        logger.warning("touch_thread_activity failed: %s", e)


def cleanup_stale_threads() -> None:
    """Delete conversation threads inactive for more than MEMORY_TTL_HOURS.

    No-op when MEMORY_TTL_HOURS <= 0 (memory kept until manual /clear-memory).
    """
    ttl = config.MEMORY_TTL_HOURS
    if ttl <= 0:
        return
    cutoff = time.time() - ttl * 3600
    try:
        db_migrate.ensure_schema()
        with db_engine.session_scope() as s:
            stale = [
                r[0]
                for r in s.execute(
                    select(db_models.ThreadActivity.thread_id).where(
                        db_models.ThreadActivity.last_seen < cutoff
                    )
                )
            ]
            deleted: list[str] = []
            for tid in stale:
                try:
                    _get_checkpointer().delete_thread(tid)
                    deleted.append(tid)
                except Exception as e:
                    logger.warning("delete_thread(%s) failed: %s", tid, e)
            if deleted:
                # Only forget threads whose checkpoints were actually deleted;
                # failures stay in thread_activity so the next pass retries them.
                s.execute(
                    delete(db_models.ThreadActivity).where(
                        db_models.ThreadActivity.thread_id.in_(deleted)
                    )
                )
                logger.info(
                    "Cleaned up %d stale conversation(s) (TTL %.1fh).", len(deleted), ttl
                )
    except Exception as e:
        logger.warning("cleanup_stale_threads failed: %s", e)


def _quota_active(user_key: str) -> bool:
    return config.DAILY_FREE_QUOTA > 0 and user_key not in config.QUOTA_EXEMPT_IDS


def _credits_active(req: ChatRequest, user_key: str) -> bool:
    """True when this request is metered/billed in AI credits (OpenRouter prod).

    Only authenticated users (a principal id) carry a credit balance; thread-
    only callers are trusted API-key dev clients and stay on the legacy daily
    request quota. Exempt ids (owner/testers) are unmetered.
    """
    return (
        pricing.credits_enabled()
        and req.telegram_user_id is not None
        and user_key not in config.QUOTA_EXEMPT_IDS
    )


def _credits_reject(req: ChatRequest, user_key: str) -> ChatError | None:
    """AI-credit budget barrier, checked before any LLM work.

    Two stops: the shared daily token ceiling (anti-abuse backstop) and the
    monthly credit balance (the real commercial cap — there is deliberately
    no daily request-count limit in credits mode). A metering-backend outage
    (get_credit_state → None) never blocks the answer path.
    """
    if req.telegram_user_id is None:
        return None  # unmetered (only authenticated users carry a balance)
    try:
        state = user_db.get_credit_state(req.telegram_user_id)  # opens/renews the cycle
    except Exception:
        state = None
    if state is None:
        return None
    token_budget = tiers.get_tier(state.get("tier")).get("daily_token_budget", 0)
    if token_budget and user_db.get_today_token_usage(user_key) >= token_budget:
        logger.info("Daily token budget exhausted: %s (budget %d)", user_key, token_budget)
        return ChatError(
            error="⏳ Vous avez atteint la limite journalière d'utilisation. Réessayez demain."
        )
    if (state.get("balance") or 0) <= 0:
        logger.info("AI credits exhausted: %s (tier %s)", user_key, state.get("tier"))
        return ChatError(
            error=(
                "🔋 Vos crédits IA sont épuisés pour cette période. Passez au "
                "forfait Standard ou Pro pour continuer, ou attendez leur "
                "renouvellement mensuel."
            )
        )
    return None


def _meter_run(req: ChatRequest, user_key: str, result: dict) -> None:
    """Record one completed run's tokens and debit its AI credits.

    Best-effort: metering must never break the answer path.
    """
    if not _credits_active(req, user_key):
        return
    try:
        answer = result.get("_fresh_reply") or result.get("clarification") or ""
        metered = pricing.meter_run(result.get("_usage"), query=req.query, answer=answer)
        user_db.record_ai_usage(
            user_key,
            req.telegram_user_id,
            metered["tokens_in"],
            metered["tokens_out"],
            metered["credits"],
        )
    except Exception:
        logger.warning("credit metering failed", exc_info=True)


def _resolve_user_key(req: ChatRequest) -> str:
    if req.user_id:
        return req.user_id
    if req.telegram_user_id is not None:
        return str(req.telegram_user_id)
    return f"thread:{req.thread_id}"


def _quota_reject(user_key: str) -> ChatError | None:
    """Daily free quota: count the request once it has a worker slot, so
    rate-limited/"busy" rejections never consume quota. Atomic
    increment-then-check keeps concurrent requests from overshooting.
    Returns the rejection error, or None when the request may proceed."""
    if not _quota_active(user_key):
        return None
    used = increment_daily_usage(user_key)
    if used > config.DAILY_FREE_QUOTA:
        decrement_daily_usage(user_key)
        logger.info("Daily quota exhausted: %s (limit %d)", user_key, config.DAILY_FREE_QUOTA)
        return ChatError(
            error=(
                f"⏳ Vous avez atteint la limite de {config.DAILY_FREE_QUOTA} "
                "requêtes gratuites par jour. Revenez demain pour continuer !"
            )
        )
    return None


def _refund_quota(user_key: str) -> None:
    try:
        decrement_daily_usage(user_key)  # refund: failed requests are free
    except Exception:
        logger.warning("Quota refund failed for %s", user_key, exc_info=True)


def _build_response_from_result(result: dict, keep_markdown: bool = False) -> ChatResponse | ChatError:
    """Turn a run_agent result into the sanitized API response (reply, AI
    disclaimer footer, base64 charts). Shared by /chat and /chat/stream."""
    clarification = result.get("clarification")
    if clarification:
        reply = redact_for_chat(clarification, keep_markdown=keep_markdown)
        if _needs_footer(result, clarification=True):
            reply += SOURCE_FOOTER
        return ChatResponse(reply=reply, clarification=True)

    raw_reply = result.get("_fresh_reply")
    if raw_reply is None:
        # This run produced no fresh AI reply (e.g. all workers failed).
        # Never fall back to older checkpoint messages: that could serve a
        # stale previous-turn answer (or raw ToolMessage JSON) as the reply.
        logger.warning("No fresh reply produced (stream or sync run)")
        return ChatError(error="Une erreur s'est produite. Veuillez réessayer.")
    reply = redact_for_chat(raw_reply, keep_markdown=keep_markdown)
    if _needs_footer(result, clarification=False):
        reply = (reply + SOURCE_FOOTER) if reply else SOURCE_FOOTER.strip()

    image_paths = result.get("image_paths") or []
    if not image_paths and result.get("image_path"):
        image_paths = [result["image_path"]]
    images_base64: list[str] = []
    for image_path in image_paths:
        if not image_path or not Path(image_path).exists():
            continue
        try:
            with open(image_path, "rb") as f:
                images_base64.append(base64.b64encode(f.read()).decode("ascii"))
        finally:
            Path(image_path).unlink(missing_ok=True)

    return ChatResponse(
        reply=reply,
        image_base64=images_base64[0] if images_base64 else None,
        images_base64=images_base64 or None,
        image_caption=result.get("image_caption") if images_base64 else None,
    )


def _chat_impl(req: ChatRequest) -> ChatResponse | ChatError:
    """Sync chat pipeline: rate limit, quota, agent run, reply sanitization.

    Runs on _chat_executor (via run_chat) — never call from the event loop.
    """
    user_key = _resolve_user_key(req)
    if _rate_limited(user_key):
        logger.info("Rate limited: %s", user_key)
        return ChatError(error="Trop de requêtes. Patientez un instant et réessayez.")
    acquired = _agent_semaphore.acquire(timeout=config.AGENT_QUEUE_TIMEOUT)
    if not acquired:
        logger.warning("Agent pool saturated; rejecting request for thread %s", req.thread_id)
        return ChatError(
            error="L'assistant est très sollicité en ce moment. Réessayez dans un instant."
        )
    counted = False
    try:
        touch_thread_activity(req.thread_id)
        if _credits_active(req, user_key):
            # Credits mode (OpenRouter prod): the credit balance is the cap;
            # the legacy daily request quota does not apply.
            rejected = _credits_reject(req, user_key)
        else:
            rejected = _quota_reject(user_key)
            counted = _quota_active(user_key)
        if rejected is not None:
            return rejected
        # One run at a time per conversation thread, inside the semaphore-
        # protected section (concurrent runs would corrupt the checkpoint).
        with _thread_lock(req.thread_id):
            result = run_agent(
                query=req.query,
                model=get_default_model(),
                thread_id=req.thread_id,
                telegram_user_id=req.telegram_user_id,
                checkpointer=_get_checkpointer(),
            )
        resp = _build_response_from_result(result, keep_markdown=req.keep_markdown)
        if isinstance(resp, ChatError):
            if counted:
                _refund_quota(user_key)
                counted = False
        else:
            _meter_run(req, user_key, result)
        return resp
    except Exception as e:
        if counted:
            _refund_quota(user_key)
        logger.exception("Chat API error: %s", e)
        return ChatError(error=_user_friendly_error(e))
    finally:
        _agent_semaphore.release()


# --- Streaming (SSE) ----------------------------------------------------------

# No event for this long → send an SSE keepalive comment (tool calls such as
# web scrapes can pause token flow for many seconds).
_SSE_KEEPALIVE_SEC = 15.0


def _chat_stream_impl(
    req: ChatRequest,
    emit: Callable[[dict], None],
    cancel_event: threading.Event | None = None,
) -> None:
    """Sync streaming pipeline: rate limit, quota/credits, then SSE events.

    - Abandoned runs (client disconnect via cancel_event, model junk with no
      fresh reply, provider exception) refund the legacy daily quota and are
      not credit-metered as completed answers.
    - `cancel_event` lets SSE consumers stop a disconnected run promptly so the
      agent semaphore and LLM spend are not wasted into a closed socket.
    """
    user_key = _resolve_user_key(req)
    if _rate_limited(user_key):
        logger.info("Rate limited: %s", user_key)
        emit({"type": "error", "error": "Trop de requêtes. Patientez un instant et réessayez."})
        return
    acquired = _agent_semaphore.acquire(timeout=config.AGENT_QUEUE_TIMEOUT)
    if not acquired:
        logger.warning("Agent pool saturated; rejecting stream for thread %s", req.thread_id)
        emit({"type": "error", "error": "L'assistant est très sollicité en ce moment. Réessayez dans un instant."})
        return
    counted = False
    completed = False
    try:
        touch_thread_activity(req.thread_id)
        if _credits_active(req, user_key):
            rejected = _credits_reject(req, user_key)
        else:
            rejected = _quota_reject(user_key)
            counted = _quota_active(user_key)
        if rejected is not None:
            emit({"type": "error", "error": rejected.error})
            return
        with _thread_lock(req.thread_id):
            for event in run_agent_stream(
                query=req.query,
                model=get_default_model(),
                thread_id=req.thread_id,
                telegram_user_id=req.telegram_user_id,
                checkpointer=_get_checkpointer(),
            ):
                if cancel_event is not None and cancel_event.is_set():
                    logger.info("Stream cancelled by client disconnect (thread %s)", req.thread_id)
                    break
                kind = event.get("type")
                if kind == "final":
                    result = event.get("result") or {}
                    resp = _build_response_from_result(result, keep_markdown=req.keep_markdown)
                    if isinstance(resp, ChatError):
                        if counted:
                            _refund_quota(user_key)
                            counted = False
                        emit({"type": "error", "error": resp.error})
                    else:
                        completed = True
                        _meter_run(req, user_key, result)
                        emit({"type": "final", "payload": resp.model_dump()})
                elif kind == "error":
                    exc = event.get("exc")
                    if counted:
                        _refund_quota(user_key)
                        counted = False
                    if isinstance(exc, Exception):
                        logger.warning("Streamed run failed: %s", exc)
                        emit({"type": "error", "error": _user_friendly_error(exc)})
                    else:
                        emit({"type": "error", "error": "Une erreur s'est produite. Veuillez réessayer."})
                else:
                    emit(event)
    except Exception as e:
        logger.exception("Chat stream error: %s", e)
        emit({"type": "error", "error": _user_friendly_error(e)})
    finally:
        if not completed and counted:
            _refund_quota(user_key)
        _agent_semaphore.release()


async def stream_chat_events(
    req: ChatRequest,
    final_hook: Callable[[dict], None] | None = None,
):
    """Async generator bridging the sync streaming pipeline to SSE handlers.
    Yields event dicts; yields None when a keepalive should be sent.
    `final_hook` may amend the final payload (e.g. mobile quota/thread_id).
    On client disconnect (generator closed/cancelled), signals cancellation to
    the worker thread via cancel_event."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    sentinel = object()
    cancel_event = threading.Event()

    def emit(event: dict) -> None:
        if cancel_event.is_set():
            return
        try:
            loop.call_soon_threadsafe(_safe_put, queue, event)
        except RuntimeError:
            # Event loop closed after shutdown
            pass

    def produce() -> None:
        try:
            _chat_stream_impl(req, emit, cancel_event=cancel_event)
        finally:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, sentinel)
            except Exception:
                pass

    _chat_executor.submit(produce)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_SSE_KEEPALIVE_SEC)
            except asyncio.TimeoutError:
                yield None  # keepalive
                continue
            if event is sentinel:
                break
            if event.get("type") == "final" and final_hook is not None:
                try:
                    final_hook(event.get("payload") or {})
                except Exception as e:
                    logger.warning("final_hook failed: %s", e)
            yield event
    finally:
        cancel_event.set()


def _safe_put(q: asyncio.Queue, event: dict) -> None:
    """Bounded queue put for event-loop callback: drop oldest non-essential
    progress event if full so a slow consumer never blocks the agent thread."""
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass


def _sse_format(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    # Disable proxy buffering (nginx/Cloudflare) so tokens flush immediately.
    "X-Accel-Buffering": "no",
}


@router.post("/chat/stream", dependencies=[Depends(verify_api_key)])
async def chat_stream(req: ChatRequest) -> StreamingResponse:
    """SSE variant of /chat: streams agent status, thinking (reasoning) and
    answer tokens as `data:` events, then a `final` event carrying the same
    payload as /chat. Reasoning traces travel as separate `thinking` events so
    clients can render them collapsed — the answer itself is in `token`/`final`.
    """

    async def gen():
        async for event in stream_chat_events(req):
            yield ": keepalive\n\n" if event is None else _sse_format(event)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


async def run_chat(req: ChatRequest) -> ChatResponse | ChatError:
    """Run one chat request on the dedicated executor (awaitable from channels)."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_chat_executor, _chat_impl, req)


@router.post("/chat", dependencies=[Depends(verify_api_key)])
async def chat(req: ChatRequest) -> ChatResponse | ChatError:
    return await run_chat(req)


@router.post("/clear-memory", dependencies=[Depends(verify_api_key)])
def clear_memory(req: ClearMemoryRequest) -> dict:
    """Clear conversation checkpoint for the given thread_id."""
    try:
        # Works on both backends (SqliteSaver / PostgresSaver share this API).
        _get_checkpointer().delete_thread(req.thread_id)
        return {"ok": True, "message": "Mémoire de conversation effacée."}
    except Exception as e:
        logger.exception("Clear memory error: %s", e)
        return {"ok": False, "error": _user_friendly_error(e)}


@router.get("/health")
def health():
    return {"status": "ok"}


async def _memory_cleanup_loop() -> None:
    """Background task: periodically wipe threads inactive for > MEMORY_TTL_HOURS."""
    while True:
        await asyncio.sleep(max(60, config.MEMORY_CLEANUP_INTERVAL_SEC))
        try:
            await asyncio.to_thread(cleanup_stale_threads)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Memory cleanup loop error: %s", e)


from app.services.lifespan import api_lifespan  # noqa: E402


@asynccontextmanager
async def _lifespan(app: FastAPI):
    async with api_lifespan(app):
        yield


from app.api.app_factory import create_app  # noqa: E402

app = create_app()
