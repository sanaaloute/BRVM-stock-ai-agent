#!/usr/bin/env python3
"""Fetch and cache BRVM company financial statements (Sika Finance Pro).

Populates ``app/data/financials/{SYMBOL}.json`` for every listed stock. Used by
the container entrypoint (background bootstrap), the weekly scheduler job and
operators manually.

Usage:
    python -m scripts.run_financials_fetch
    python -m scripts.run_financials_fetch --symbol SNTS --force --no-quant
"""
from __future__ import annotations

import argparse
import fcntl
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from app.scrapers.sikafinance_financials import (  # noqa: E402
    DATA_DIR,
    fetch_financials,
    financials_is_fresh,
    load_financials,
    save_financials,
)
from app.utils.brvm_companies import get_country_code_for_symbol, get_valid_symbols  # noqa: E402


def fetch_stale_financials(
    symbols: list[str] | None = None,
    *,
    force: bool = False,
    include_quant: bool | None = None,
    max_age_days: int | None = None,
) -> dict[str, int]:
    """Fetch missing/stale financials for symbols; returns counts dict."""
    if include_quant is None:
        include_quant = bool(getattr(config, "SIKA_FINANCIALS_INCLUDE_QUANT", True))
    from concurrent.futures import ThreadPoolExecutor, as_completed

    syms = sorted({s.strip().upper() for s in (symbols or sorted(get_valid_symbols())) if s and s.strip()})
    stats = {"total": len(syms), "fetched": 0, "skipped_fresh": 0, "failed": 0}
    todo: list[str] = []
    for sym in syms:
        existing = load_financials(sym)
        if not force and financials_is_fresh(existing, max_age_days=max_age_days):
            stats["skipped_fresh"] += 1
        else:
            todo.append(sym)

    def _one(sym: str) -> bool:
        data = fetch_financials(sym, get_country_code_for_symbol(sym), include_quant=include_quant)
        return bool(data and not data.get("error") and save_financials(sym, data))

    if todo:
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="fin-fetch") as ex:
            futures = {ex.submit(_one, s): s for s in todo}
            for fut in as_completed(futures):
                sym = futures[fut]
                try:
                    if fut.result():
                        stats["fetched"] += 1
                    else:
                        stats["failed"] += 1
                except Exception as e:  # noqa: BLE001 - one symbol never stops the batch
                    print(f"[financials] {sym} error: {e}", file=sys.stderr, flush=True)
                    stats["failed"] += 1
                if stats["fetched"] % 5 == 0:
                    print(f"[financials] progress: {stats}", file=sys.stderr, flush=True)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch BRVM financial statements into local JSON cache.")
    parser.add_argument("--symbol", help="Fetch a single symbol only.")
    parser.add_argument("--force", action="store_true", help="Refetch even fresh cache entries.")
    parser.add_argument("--no-quant", action="store_true", help="Skip the /quantitative page.")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = DATA_DIR / ".financials_fetch.lock"
    with open(lock_path, "w") as lock_f:
        try:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another financials fetch is already running; exiting.", flush=True)
            return
        t0 = time.time()
        symbols = [args.symbol] if args.symbol else None
        stats = fetch_stale_financials(
            symbols,
            force=args.force,
            include_quant=False if args.no_quant else None,
        )
        stats["elapsed_sec"] = round(time.time() - t0, 1)
        print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
