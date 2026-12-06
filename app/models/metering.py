"""Per-request LLM token metering via a LangChain callback.

One UsageCollector instance is attached to a single graph run through
``config["callbacks"]`` — LangChain propagates it to every nested LLM call
(NLU, supervisor, worker ReAct subgraphs), and per-request instances never
mix counters across concurrent runs (unlike counters on the shared, cached
chat clients). The run functions in app.agents.graph expose the result as
``result["_usage"]`` for the API's credit metering (app.services.pricing).
"""
from __future__ import annotations

import threading
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler


class UsageCollector(BaseCallbackHandler):
    """Accumulates token usage of every LLM call within one graph run."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self.totals: dict[str, int] = {"tokens_in": 0, "tokens_out": 0}
        self.by_model: dict[str, dict[str, int]] = {}

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        llm_output = getattr(response, "llm_output", None) or {}
        usage = llm_output.get("token_usage") or {}
        tokens_in = usage.get("prompt_tokens") or 0
        tokens_out = usage.get("completion_tokens") or 0
        model = str(llm_output.get("model_name") or "")
        if not tokens_in and not tokens_out:
            # Fallback: some providers report usage only on the message.
            for gens in getattr(response, "generations", None) or []:
                for gen in gens:
                    message = getattr(gen, "message", None)
                    usage_meta = getattr(message, "usage_metadata", None) or {}
                    tokens_in += usage_meta.get("input_tokens") or 0
                    tokens_out += usage_meta.get("output_tokens") or 0
                    if not model:
                        meta = getattr(message, "response_metadata", None) or {}
                        model = str(meta.get("model_name") or meta.get("model") or "")
        if not tokens_in and not tokens_out:
            return
        # Unknown model id -> billed at the frontier default (never under-charge).
        with self._lock:
            self.totals["tokens_in"] += tokens_in
            self.totals["tokens_out"] += tokens_out
            bucket = self.by_model.setdefault(model, {"tokens_in": 0, "tokens_out": 0})
            bucket["tokens_in"] += tokens_in
            bucket["tokens_out"] += tokens_out

    def snapshot(self) -> dict[str, Any]:
        """Immutable copy of the counters (attached to run results)."""
        with self._lock:
            return {
                "totals": dict(self.totals),
                "by_model": {m: dict(b) for m, b in self.by_model.items()},
            }
