"""Configuration for scrapers, the chat API and the mobile backend."""

import os

from dotenv import load_dotenv



load_dotenv()



TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")

SLEEP_SECONDS = float(os.getenv("SCRAPER_SLEEP_SECONDS", "2"))



SIKAFINANCE_URL = "https://www.sikafinance.com/"

SIKAFINANCE_PALMARES_URL = "https://www.sikafinance.com/marches/palmares"

RICHBOURSE_URL = "https://www.richbourse.com/common/variation/index"

RICHBOURSE_NEWS_URL = "https://www.richbourse.com/common/news/index"

SIKAFINANCE_BOURSE_URL = "https://www.sikafinance.com/bourse/"

SIKAFINANCE_ACTUALITES_URL = "https://www.sikafinance.com/marches/actualites_bourse_brvm"

SIKAFINANCE_COMMUNIQUES_URL = "https://www.sikafinance.com/marches/communiques_brvm"

RICHBOURSE_PREDICTION_URL = "https://www.richbourse.com/common/prevision-boursiere/synthese"

RICHBOURSE_DIVIDENDE_URL = "https://www.richbourse.com/common/dividende/index"

BRVM_URL = "https://www.brvm.org/"

BRVM_ANNOUNCEMENTS_URL = "https://www.brvm.org/fr/emetteurs/type-annonces/convocations-assemblees-generales"



# Port the Chat API (uvicorn) listens on. Change when 8000 is taken by another service.

API_PORT = int(os.getenv("API_PORT", "8000").strip() or "8000")



# Host interface the API port is published on (docker compose). Default localhost:

# set API_BIND=0.0.0.0 only when an external client must reach the API

# directly — and then API_SECRET_KEY is mandatory.

API_BIND = os.getenv("API_BIND", "127.0.0.1").strip() or "127.0.0.1"



# Set BRVM_VERIFY_SSL=0 or false to skip SSL verification for brvm.org (e.g. certificate chain issues)

BRVM_VERIFY_SSL = os.getenv("BRVM_VERIFY_SSL", "true").strip().lower() not in ("0", "false", "no")



# Market data cache: palmarès page is scraped at most once per TTL (stale snapshot

# is served if a refresh fails). Default 300s = 5 minutes.

PALMARES_CACHE_TTL_SECONDS = float(os.getenv("PALMARES_CACHE_TTL_SECONDS", "300"))



# Chat API: cap concurrent agent runs; extra requests wait up to AGENT_QUEUE_TIMEOUT

# then get a friendly "busy" reply instead of melting the LLM backend.

MAX_CONCURRENT_AGENTS = int(os.getenv("MAX_CONCURRENT_AGENTS", "4"))

AGENT_QUEUE_TIMEOUT = float(os.getenv("AGENT_QUEUE_TIMEOUT", "60"))


# SGI statement import: parsed per user per day at most (each parse fans out to

# several LLM calls — cost backstop on top of AI-credit metering). 0 disables.

SGI_IMPORT_DAILY_LIMIT = int(os.getenv("SGI_IMPORT_DAILY_LIMIT", "10").strip() or "10")



# Security: shared secret sent as X-API-Key to call the Chat API.

# Empty = dev mode (no auth, warning logged). MUST be set in production.

API_SECRET_KEY = os.getenv("API_SECRET_KEY", "").strip()



# Coarse per-user rate limit on /chat (requests per minute). 0 = disabled.

RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))



# Free daily quota on /chat (requests per user per UTC day). 0 = unlimited.

# Failed requests are refunded; rate-limited/busy rejections never count.

DAILY_FREE_QUOTA = int(os.getenv("DAILY_FREE_QUOTA", "30"))

# Comma-separated user ids exempt from the daily quota (owner/testers).

# Accepts mobile user keys like "app:3" or numeric principal ids.

QUOTA_EXEMPT_IDS = {s.strip() for s in os.getenv("QUOTA_EXEMPT_IDS", "").split(",") if s.strip()}



# User database + chat checkpoints. Empty = local SQLite files in app/data/

# (zero config for dev). Set in production / docker compose to use PostgreSQL

# (format: postgresql://user:password@host:5432/dbname).

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()



_raw_symbols = os.getenv("TIMESERIES_SYMBOLS", "").strip()

if _raw_symbols:

    TIMESERIES_SYMBOLS: list[str] = [s.strip().upper() for s in _raw_symbols.split(",") if s.strip()]

else:

    # Default: use all symbols from app/data/BRVM_Companies.xlsx

    try:

        from app.utils.brvm_companies import get_valid_symbols

        TIMESERIES_SYMBOLS = sorted(get_valid_symbols())

    except Exception:

        TIMESERIES_SYMBOLS = []



# LLM provider: "afrikia" (self-hosted, flat infra cost — local dev) or
# "openrouter" (per-token billing — production). The provider decides which
# quota policy applies: OpenRouter turns on AI-credit metering/enforcement
# (app/services/pricing.py), Afrikia keeps the simple daily request quota.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "afrikia").strip().lower() or "afrikia"

# Afrikia (https://afrikia.neobytech.net/v1) — OpenAI-compatible API (dev).
AFRIKIA_API_KEY = os.getenv("AFRIKIA_API_KEY", "").strip() or None
AFRIKIA_BASE_URL = os.getenv("AFRIKIA_BASE_URL", "https://afrikia.neobytech.net/v1").strip().rstrip("/")
AFRIKIA_MODEL = os.getenv("AFRIKIA_MODEL", "nemotron-3-nano").strip() or "nemotron-3-nano"

# Fallback models tried in order (same provider, same key) when the primary
# model's upstream is down. gemma4-e4b measured fastest and most obedient to
# the routing format (qwen2.5-7b misclassified greetings into clarify loops).
AFRIKIA_FALLBACK_MODELS = os.getenv("AFRIKIA_FALLBACK_MODELS", "gemma4-e4b").strip()

# OpenRouter (https://openrouter.ai) — production provider, billed per token.
# Model ids are provider-prefixed (e.g. "deepseek/deepseek-v4-flash").
# NOTE: this account only has DeepSeek v4 enabled for now (OpenAI/Google/
# Anthropic models are restricted) — don't point default ids at them.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip() or None
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/")
# Primary model: cheap and reliable — routing, workers and short answers.
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-v4-flash").strip() or "deepseek/deepseek-v4-flash"
# Stronger model for the deep-analysis agents (advisor, portfolio, analytics,
# prediction, company_details): pricier per token, but AI credits price each
# model at its real cost. Empty = every agent runs on the primary model.
SYNTHESIS_MODEL = os.getenv("SYNTHESIS_MODEL", "").strip() or (
    "deepseek/deepseek-v4-pro" if LLM_PROVIDER == "openrouter" else ""
) or None
# Backup chain when the primary's upstream is down (same provider, same key).
OPENROUTER_FALLBACK_MODELS = os.getenv(
    "OPENROUTER_FALLBACK_MODELS", "deepseek/deepseek-v4-pro"
).strip()
# Optional attribution headers shown in the OpenRouter dashboard.
OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME", "BRVM AI").strip()
OPENROUTER_APP_URL = os.getenv("OPENROUTER_APP_URL", "").strip()

# Per-task model split: routing/classification (NLU + supervisor) is a strict-
# format task — gemma4-e4b follows it best and is the fastest (1.2s vs 8.5s+)
# on Afrikia; on OpenRouter the primary model routes fine. Empty/None =
# routing uses the primary model too.
ROUTER_MODEL = os.getenv(
    "ROUTER_MODEL", "gemma4-e4b" if LLM_PROVIDER == "afrikia" else ""
).strip() or None

# Optional: override the model for every agent (wins over AFRIKIA_MODEL).
LLM_MODEL = os.getenv("LLM_MODEL", "").strip() or None
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0").strip() or "0.0")
LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "120").strip() or "120")
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "1").strip() or "1")

# Reasoning ("thinking") mode for reasoning models like nemotron-3-nano: the
# hidden chain-of-thought multiplies every call's latency (~5x measured) and is
# not needed for routing/classification or short factual answers. This is the
# fallback default for agents without an explicit profile (see
# AGENT_LLM_PROFILES in app/models/llm.py); per-agent overrides:
# LLM_THINKING_<AGENT>=0/1 (e.g. LLM_THINKING_ADVISOR=1).
LLM_THINKING = os.getenv("LLM_THINKING", "0").strip().lower() in ("1", "true", "yes", "on")

# Default max_tokens for chat calls without an agent profile. Reasoning models
# think up to 1024 tokens (server-side cap) before answering, so the floor is
# kept well above 2000 to always leave room for the final answer. Per-agent
# overrides: LLM_MAX_TOKENS_<AGENT> (e.g. LLM_MAX_TOKENS_ADVISOR=8192).
LLM_MAX_TOKENS = max(2048, int(os.getenv("LLM_MAX_TOKENS", "4096").strip() or "4096"))

# Optional Ollama Cloud key — scraper web_fetch/web_search fallback ONLY
# (app/utils/ollama_web.py, used when Tavily fails). The chat LLM never uses Ollama.
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "").strip() or None



# Graph: max steps before stopping (prevents endless loops; weak models looping

# on a failing tool burn paid LLM calls at 100+)

RECURSION_LIMIT = int(os.getenv("RECURSION_LIMIT", "30").strip() or "30")



# Conversation memory: per-user chat history is kept per thread until the user

# runs /clearmemory, or until it has been inactive for MEMORY_TTL_HOURS

# (0 = never auto-wipe). The cleanup loop runs every MEMORY_CLEANUP_INTERVAL_SEC.

MEMORY_TTL_HOURS = float(os.getenv("MEMORY_TTL_HOURS", "24").strip() or "24")

MEMORY_CLEANUP_INTERVAL_SEC = int(os.getenv("MEMORY_CLEANUP_INTERVAL_SEC", "3600").strip() or "3600")



# Max condensed messages (user + final AI pairs) kept per conversation thread.

MEMORY_MAX_MESSAGES = int(os.getenv("MEMORY_MAX_MESSAGES", "20").strip() or "20")



# Company details cache: entrypoint.sh re-runs scripts/run_company_details_fetch.py when

# any file in $DATA_DIR/company_details/ is missing or older than this many days.

COMPANY_DETAILS_REFRESH_DAYS = int(os.getenv("COMPANY_DETAILS_REFRESH_DAYS", "7").strip() or "7")



# Scoring engine (app/services/scoring.py): block weights for the composite

# 0-100 score. Technicals = trend/momentum/RSI/risk/volume from OHLCV history;

# fundamentals = growth/PER-vs-median/dividend from the cached company fiches.

SCORING_TECHNICAL_WEIGHT = float(os.getenv("SCORING_TECHNICAL_WEIGHT", "0.6").strip() or "0.6")

SCORING_FUNDAMENTAL_WEIGHT = float(os.getenv("SCORING_FUNDAMENTAL_WEIGHT", "0.4").strip() or "0.4")



# Mobile digest: scheduled buy/sell summary pushed (FCM) to subscribers.

# Daily edition on weekdays, weekly on Friday, at DIGEST_HOUR_GMT (post-close).

DIGEST_ENABLED = os.getenv("DIGEST_ENABLED", "true").strip().lower() in ("1", "true", "yes")

DIGEST_HOUR_GMT = int(os.getenv("DIGEST_HOUR_GMT", "18").strip() or "18")



# AI predictions (app/services/predictions.py): daily post-close direction +

# confidence per symbol, served to the mobile app. The LLM only words the

# explanation (PREDICTIONS_LLM_ENABLED=false => deterministic fallback text).

PREDICTIONS_ENABLED = os.getenv("PREDICTIONS_ENABLED", "true").strip().lower() in ("1", "true", "yes")

PREDICTIONS_LLM_ENABLED = os.getenv("PREDICTIONS_LLM_ENABLED", "true").strip().lower() in ("1", "true", "yes")

PREDICTIONS_LLM_CONCURRENCY = int(os.getenv("PREDICTIONS_LLM_CONCURRENCY", "3").strip() or "3")



# --- Mobile app (Flutter) auth & notifications ---

# JWT signing key for mobile user tokens (access/refresh). Empty = mobile auth
# disabled (endpoints return 503). Generate: openssl rand -hex 32
JWT_SECRET = os.getenv("JWT_SECRET", "").strip()

JWT_ACCESS_TTL_SECONDS = int(os.getenv("JWT_ACCESS_TTL_SECONDS", "900").strip() or "900")

JWT_REFRESH_TTL_SECONDS = int(os.getenv("JWT_REFRESH_TTL_SECONDS", str(30 * 24 * 3600)).strip() or str(30 * 24 * 3600))

# OTP codes sent by email (SMTP) or SMS (provider). AUTH_PROVIDER=mock returns
# the code in the API response (dev/tests only, NEVER in production).

AUTH_PROVIDER = os.getenv("AUTH_PROVIDER", "smtp").strip().lower() or "smtp"

# Minimum password length for mobile accounts (email/phone + password).
# Any character mix is accepted (letters, digits, symbols — no case rules).
PASSWORD_MIN_LENGTH = int(os.getenv("PASSWORD_MIN_LENGTH", "6").strip() or "6")

OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", "600").strip() or "600")

OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5").strip() or "5")

OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "60").strip() or "60")

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()

SMTP_PORT = int(os.getenv("SMTP_PORT", "587").strip() or "587")

SMTP_USER = os.getenv("SMTP_USER", "").strip()

SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()

SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER).strip()

# SMS provider for phone OTP: twilio | none. Account creds below.

SMS_PROVIDER = os.getenv("SMS_PROVIDER", "").strip().lower()

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()

TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()

TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "").strip()

# FCM push notifications (Android + iOS). Service-account JSON: either the
# absolute path or the JSON document inline. Empty = push disabled.

FIREBASE_CREDENTIALS = os.getenv("FIREBASE_CREDENTIALS", "").strip()

# Mobile update prompt: latest version published on the stores, served by
# GET /mobile/v1/app-version. The app compares it with the installed version
# and shows an update dialog when the store version is newer. Empty = the
# app never prompts. Bump both values when a release goes live on the stores.
MOBILE_APP_LATEST_VERSION = os.getenv("MOBILE_APP_LATEST_VERSION", "").strip()
# Short changelog shown in the dialog; use \n for line breaks.
MOBILE_APP_WHATS_NEW = os.getenv("MOBILE_APP_WHATS_NEW", "").strip()



# Sika Finance tab enrichment: the weekly company-details refresh also fetches

# the COURS / ANALYSE / SECTEUR tabs (beta, technical signals, dividend history,

# sector peers) via Tavily (~150 extract credits/week). Set false to save quota.

SIKA_TABS_ENABLED = os.getenv("SIKA_TABS_ENABLED", "true").strip().lower() in ("1", "true", "yes")


# --- Admin dashboard (GET /admin) ---
# Lite ops dashboard (metrics + user management). Login uses these env
# credentials; sessions are short-lived tokens signed with JWT_SECRET, so both
# ADMIN_PASSWORD and JWT_SECRET must be set for the dashboard to be enabled
# (endpoints return 503 otherwise). Generate: openssl rand -hex 16
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin").strip() or "admin"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
ADMIN_TOKEN_TTL_SECONDS = int(os.getenv("ADMIN_TOKEN_TTL_SECONDS", str(12 * 3600)).strip() or str(12 * 3600))


# --- AI credits + subscriptions (app/services/pricing.py, tiers.py) ---
# Credit enforcement is automatic: ON when LLM_PROVIDER=openrouter (real
# per-token billing), OFF otherwise (Afrikia dev runs on flat infra costs).
# Force either way with CREDITS_ENABLED=true|false.
_raw_credits = os.getenv("CREDITS_ENABLED", "").strip().lower()
CREDITS_ENABLED: bool | None = (
    True if _raw_credits in ("1", "true", "yes", "on")
    else False if _raw_credits in ("0", "false", "no", "off")
    else None
)
# Optional JSON override of the tier catalog, e.g.
# TIER_CATALOG_JSON={"free": {"monthly_credits": 30}, "pro": {"price_xof": 5000}}
TIER_CATALOG_JSON = os.getenv("TIER_CATALOG_JSON", "").strip()

# YengaPay mobile-money aggregator (https://yengapay.com): Orange Money, Moov,
# Telecel, Coris, Wave… The LEGAL_AI_* names are accepted for back-compat with
# the project's existing merchant account env files.
def _yengapay_env(name: str, default: str = "") -> str:
    return (
        os.getenv(f"YENGAPAY_{name}")
        or os.getenv(f"LEGAL_AI_YENGAPAY_{name}")
        or default
    ).strip()

YENGAPAY_API_KEY = _yengapay_env("API_KEY")
YENGAPAY_GROUP_ID = _yengapay_env("GROUP_ID")
YENGAPAY_PROJECT_ID = _yengapay_env("PROJECT_ID")
YENGAPAY_ENVIRONMENT = _yengapay_env("ENVIRONMENT", "production").lower()
YENGAPAY_WEBHOOK_SECRET = _yengapay_env("WEBHOOK_SECRET")

# Payment intent creation throttle: max new checkout intents per user per hour
# (anti-spam on the provider + DB). 0 disables.
PAYMENT_INTENT_HOURLY_LIMIT = int(os.getenv("PAYMENT_INTENT_HOURLY_LIMIT", "10").strip() or "10")

# Abandoned checkout intents are cancelled after this many days pending
# (YengaPay checkout sessions expire well before that).
PAYMENT_PENDING_CANCEL_DAYS = int(os.getenv("PAYMENT_PENDING_CANCEL_DAYS", "7").strip() or "7")

# --- Valuation / fair-value engine (app/services/valuation.py) ---
# Cost of equity = risk-free UEMOA rate + beta * equity risk premium (bounded).
VALUATION_RISK_FREE_RATE = float(os.getenv("VALUATION_RISK_FREE_RATE", "0.065").strip() or "0.065")
VALUATION_EQUITY_RISK_PREMIUM = float(os.getenv("VALUATION_EQUITY_RISK_PREMIUM", "0.06").strip() or "0.06")
VALUATION_CACHE_TTL_SECONDS = float(os.getenv("VALUATION_CACHE_TTL_SECONDS", "300").strip() or "300")
# Fallback fair PER when neither sector nor market medians are available.
VALUATION_FALLBACK_PER = float(os.getenv("VALUATION_FALLBACK_PER", "11.0").strip() or "11.0")
# UEMOA dividend withholding tax reference rate (used only for indicative net-yield display).
DIVIDEND_WITHHOLDING_TAX_PCT = float(os.getenv("DIVIDEND_WITHHOLDING_TAX_PCT", "12.0").strip() or "12.0")

# Sika Finance Pro financial statements (/finance) & quantitative (/quantitative)
# enrichment — fetched via Tavily extract and cached weekly in app/data/financials/.
SIKA_FINANCIALS_ENABLED = os.getenv("SIKA_FINANCIALS_ENABLED", "true").strip().lower() in ("1", "true", "yes")
SIKA_FINANCIALS_INCLUDE_QUANT = os.getenv("SIKA_FINANCIALS_INCLUDE_QUANT", "true").strip().lower() in ("1", "true", "yes")
SIKA_FINANCIALS_REFRESH_DAYS = int(os.getenv("SIKA_FINANCIALS_REFRESH_DAYS", "7").strip() or "7")
# Minimum seconds between on-demand single-symbol background refreshes.
SIKA_FINANCIALS_ONDEMAND_COOLDOWN_SEC = int(os.getenv("SIKA_FINANCIALS_ONDEMAND_COOLDOWN_SEC", "3600").strip() or "3600")

# Public origin URL used for HTTPS redirects (avoids reflecting untrusted Host).
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
# Max OTP codes requested per identifier per rolling 24h (SMS/email toll-fraud cap).
OTP_DAILY_MAX_PER_IDENTIFIER = int(os.getenv("OTP_DAILY_MAX_PER_IDENTIFIER", "15").strip() or "15")
# Per-IP anti-flood ceiling on mobile auth endpoints (requests/min). Coarse
# backstop on top of per-identifier limits; never trusts unbounded dicts.
AUTH_IP_RATE_LIMIT_PER_MINUTE = int(os.getenv("AUTH_IP_RATE_LIMIT_PER_MINUTE", "300").strip() or "300")
