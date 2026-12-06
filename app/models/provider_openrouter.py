"""OpenRouter LLM provider — OpenAI-compatible API (https://openrouter.ai/api/v1).

Production provider: per-token billing, so every client is created with
stream_usage=True (token usage lands on the final stream chunk, which the
AI-credit metering reads). Reasoning is opt-in per call via
extra_body={"reasoning": {"enabled": True}} (app.models.llm adds it for the
deep-analysis agent profiles); models without reasoning support ignore it.
"""
from __future__ import annotations

from typing import Any

import config


def create_openrouter_llm(model: str | None = None, temperature: float = 0, **kwargs: Any):
    model_name = model or config.LLM_MODEL or config.OPENROUTER_MODEL
    api_key = config.OPENROUTER_API_KEY
    if not api_key:
        raise ValueError(
            "OPENROUTER_API_KEY is required for the OpenRouter provider. "
            "Set it in .env."
        )

    from langchain_openai import ChatOpenAI

    headers: dict[str, str] = {}
    if config.OPENROUTER_APP_URL:
        headers["HTTP-Referer"] = config.OPENROUTER_APP_URL
    if config.OPENROUTER_APP_NAME:
        headers["X-Title"] = config.OPENROUTER_APP_NAME

    return ChatOpenAI(
        model=model_name,
        temperature=temperature,
        api_key=api_key,
        base_url=config.OPENROUTER_BASE_URL,
        timeout=config.LLM_REQUEST_TIMEOUT,
        max_retries=config.LLM_MAX_RETRIES,
        default_headers=headers or None,
        # Bill accurately: without this, streamed calls return no token usage.
        stream_usage=True,
        **kwargs,
    )
