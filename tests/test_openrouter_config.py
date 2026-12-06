"""OpenRouter provider config-resolution tests (subprocess-isolated env)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_config(**overrides):
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(ROOT)}
    env.update(overrides)
    code = """
import json
import dotenv
dotenv.load_dotenv = lambda: None
import config
from app.services import pricing
print(json.dumps({
    "provider": config.LLM_PROVIDER,
    "or_key": config.OPENROUTER_API_KEY,
    "or_base": config.OPENROUTER_BASE_URL,
    "or_model": config.OPENROUTER_MODEL,
    "or_fallbacks": config.OPENROUTER_FALLBACK_MODELS,
    "synthesis": config.SYNTHESIS_MODEL,
    "router_model": config.ROUTER_MODEL,
    "fallback_models": (
        config.OPENROUTER_FALLBACK_MODELS
        if config.LLM_PROVIDER == "openrouter"
        else config.AFRIKIA_FALLBACK_MODELS
    ),
    "credits_enabled_cfg": config.CREDITS_ENABLED,
    "credits_enabled": pricing.credits_enabled(),
    "yengapay_key": config.YENGAPAY_API_KEY,
    "yengapay_env": config.YENGAPAY_ENVIRONMENT,
}))
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_openrouter_defaults():
    cfg = read_config(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-or-test")
    assert cfg["provider"] == "openrouter"
    assert cfg["or_key"] == "sk-or-test"
    assert cfg["or_base"] == "https://openrouter.ai/api/v1"
    assert cfg["or_model"] == "deepseek/deepseek-v4-flash"
    # Split: analysis agents get the strong model, routing keeps the primary.
    assert cfg["synthesis"] == "deepseek/deepseek-v4-pro"
    assert cfg["router_model"] is None
    assert cfg["fallback_models"] == "deepseek/deepseek-v4-pro"
    # Credits auto-ON on OpenRouter (per-token billing).
    assert cfg["credits_enabled_cfg"] is None
    assert cfg["credits_enabled"] is True


def test_openrouter_env_overrides():
    cfg = read_config(
        LLM_PROVIDER="openrouter",
        OPENROUTER_API_KEY=" sk-or-x ",
        OPENROUTER_BASE_URL="https://openrouter.example.com/api/v1/",
        OPENROUTER_MODEL="openai/gpt-5.2",
        OPENROUTER_FALLBACK_MODELS="deepseek/deepseek-v4-flash",
        SYNTHESIS_MODEL="openai/gpt-5.2",
        ROUTER_MODEL="openai/gpt-5-mini",
        CREDITS_ENABLED="false",
    )
    assert cfg["or_key"] == "sk-or-x"  # stripped
    assert cfg["or_base"] == "https://openrouter.example.com/api/v1"  # trailing slash stripped
    assert cfg["or_model"] == "openai/gpt-5.2"
    assert cfg["synthesis"] == "openai/gpt-5.2"
    assert cfg["router_model"] == "openai/gpt-5-mini"
    assert cfg["fallback_models"] == "deepseek/deepseek-v4-flash"
    assert cfg["credits_enabled"] is False  # forced OFF wins over the provider


def test_afrikia_dev_defaults_unchanged():
    cfg = read_config()
    assert cfg["provider"] == "afrikia"
    assert cfg["router_model"] == "gemma4-e4b"
    assert cfg["fallback_models"] == "gemma4-e4b"
    assert cfg["synthesis"] is None
    assert cfg["credits_enabled"] is False


def test_yengapay_legacy_env_names():
    cfg = read_config(
        LEGAL_AI_YENGAPAY_API_KEY="legacy-key",
        LEGAL_AI_YENGAPAY_ENVIRONMENT="sandbox",
    )
    assert cfg["yengapay_key"] == "legacy-key"
    assert cfg["yengapay_env"] == "sandbox"
