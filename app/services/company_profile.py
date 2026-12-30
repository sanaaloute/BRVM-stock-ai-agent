"""Mobile company profile (fiche société) preparation.

The raw fiche (app/data/company_details/{SYMBOL}.json, scraped from Sika
Finance) is cleaned before it reaches the mobile app:

- internal/contact fields are dropped (source_url, phone, fax, address),
- scraping metadata (fetched_at) and the sector peer list are dropped,
- the scraped `presentation` paragraph is never served verbatim: it is an
  external copyrighted text, so it is replaced by an LLM rewrite
  (`presentation_ai`, cached in the fiche JSON, keyed on a hash of the source
  text so a weekly re-fetch triggers a re-rewrite only when the text changed).
  When no rewrite is available (LLM down/not configured), the presentation is
  omitted from the payload rather than served as-is.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# Top-level fiche fields that never belong in the app UI.
_DROP_KEYS = frozenset({"source_url", "phone", "fax", "address"})

# Enrichment blocks that carry a scraping timestamp (and peers for sector).
_TAB_BLOCKS = ("market", "technical_analysis", "sector")

_REWRITE_SYSTEM_PROMPT = (
    "Tu réécris la présentation officielle d'une société cotée à la BRVM pour "
    "la fiche investisseur d'une application mobile. Reformule entièrement avec "
    "tes propres mots : ne recopie aucune phrase du texte source. Ton neutre et "
    "professionnel, 4 à 6 phrases en français. Conserve les faits (dates, "
    "chiffres, noms propres), n'invente rien, n'ajoute ni titre ni commentaire."
)


def _source_hash(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:16]


def sanitize_fiche(fiche: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the fiche without internal/contact/scraping fields.
    Unknown keys pass through untouched (the endpoint degrades sections to
    arbitrary dicts like {"error": ...})."""
    clean = {k: v for k, v in (fiche or {}).items() if k not in _DROP_KEYS}
    clean.pop("presentation_ai", None)  # internal cache artifact, see below
    for block_name in _TAB_BLOCKS:
        block = clean.get(block_name)
        if isinstance(block, dict):
            block = dict(block)
            block.pop("fetched_at", None)
            if block_name == "sector":
                block.pop("peers", None)
            clean[block_name] = block
    return clean


_REWRITE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="profile-rewrite")
_REWRITE_PENDING: set[str] = set()
_REWRITE_PENDING_LOCK = threading.Lock()


def _rewrite_with_llm(raw: str) -> str | None:
    """One LLM rewrite attempt with a bounded per-call timeout; None on failure."""
    try:
        from app.models.llm import get_llm

        llm = get_llm(thinking=False, max_tokens=1024)
        source = raw.removeprefix("La société :").strip()
        msgs = [
            ("system", _REWRITE_SYSTEM_PROMPT),
            ("human", f"Texte source à réécrire :\n\n{source}"),
        ]
        try:
            resp = llm.invoke(msgs, timeout=25)
        except TypeError:
            resp = llm.invoke(msgs)
        text = (getattr(resp, "content", "") or "").strip()
        return text or None
    except Exception as e:  # noqa: BLE001 - the fiche must still be served
        logger.warning("Presentation rewrite failed: %s", e)
        return None


def _persist_rewrite(symbol: str, presentation_ai: dict[str, Any]) -> None:
    """Write the rewrite back into the cached fiche JSON (re-read first so a
    concurrent scraper refresh is not clobbered)."""
    from app.scrapers.sikafinance_company import load_company_details, save_company_details

    try:
        on_disk = load_company_details(symbol)
        if not isinstance(on_disk, dict):
            return
        on_disk["presentation_ai"] = presentation_ai
        save_company_details(symbol, on_disk)
    except Exception as e:  # noqa: BLE001 - cache miss is not fatal
        logger.warning("Could not persist presentation rewrite for %s: %s", symbol, e)


def _store_rewrite(symbol: str, text: str, src_hash: str) -> None:
    _persist_rewrite(
        symbol,
        {
            "text": text,
            "src_hash": src_hash,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def _schedule_background_rewrite(symbol: str, raw: str, src_hash: str) -> None:
    key = f"{symbol}:{src_hash}"
    with _REWRITE_PENDING_LOCK:
        if key in _REWRITE_PENDING:
            return
        _REWRITE_PENDING.add(key)

    def _job() -> None:
        try:
            text = _rewrite_with_llm(raw)
            if text:
                _store_rewrite(symbol, text, src_hash)
        finally:
            with _REWRITE_PENDING_LOCK:
                _REWRITE_PENDING.discard(key)

    try:
        _REWRITE_EXECUTOR.submit(_job)
    except Exception:
        with _REWRITE_PENDING_LOCK:
            _REWRITE_PENDING.discard(key)


def rewritten_presentation(symbol: str, fiche: dict[str, Any], *, background_on_miss: bool = False) -> str | None:
    """Rewrite of the fiche's presentation, from cache when the source text is
    unchanged, otherwise generated (and persisted) on the fly.

    background_on_miss=True (HTTP request path): a cache miss schedules the
    rewrite in a background pool and returns None immediately instead of
    making the user wait on an LLM call."""
    raw = str(fiche.get("presentation") or "").strip()
    if not raw:
        return None
    src_hash = _source_hash(raw)
    cached = fiche.get("presentation_ai")
    if isinstance(cached, dict):
        text = str(cached.get("text") or "").strip()
        if text and cached.get("src_hash") == src_hash:
            return text
    if background_on_miss:
        _schedule_background_rewrite(symbol, raw, src_hash)
        return None
    text = _rewrite_with_llm(raw)
    if not text:
        return None
    _store_rewrite(symbol, text, src_hash)
    return text


def mobile_company_profile(symbol: str, fiche: dict[str, Any], *, background_on_miss: bool = False) -> dict[str, Any]:
    """Profile payload for the mobile symbol-detail endpoint: sanitized fiche
    whose `presentation` is the LLM rewrite (key dropped when unavailable)."""
    profile = sanitize_fiche(fiche)
    profile.pop("presentation", None)
    rewrite = rewritten_presentation(symbol, fiche or {}, background_on_miss=background_on_miss)
    if rewrite:
        profile["presentation"] = rewrite
    return profile


def prewarm_presentations(symbols: list[str] | None = None, limit: int = 15) -> int:
    """Batch pre-warm (background job): rewrite up to `limit` missing/stale
    presentations synchronously off the HTTP request path. Returns count done."""
    from app.scrapers.sikafinance_company import load_company_details
    from app.utils.brvm_companies import get_valid_symbols

    syms = sorted(symbols or get_valid_symbols())
    done = 0
    for sym in syms:
        if done >= limit:
            break
        try:
            fiche = load_company_details(sym)
        except Exception:
            fiche = None
        if not fiche or not fiche.get("presentation"):
            continue
        raw = str(fiche["presentation"]).strip()
        cached = fiche.get("presentation_ai")
        if isinstance(cached, dict) and cached.get("src_hash") == _source_hash(raw) and cached.get("text"):
            continue
        try:
            if rewritten_presentation(sym, fiche, background_on_miss=False):
                done += 1
        except Exception as e:
            logger.debug("Presentation prewarm failed for %s: %s", sym, e)
    return done
