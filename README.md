# BRVM Stock AI Agent

BRVM Stock AI Agent provides market data, portfolio tools, and an AI assistant
for investors in the West African Regional Stock Exchange (BRVM). It includes a
Python backend/API and the Kora Bourse Flutter app for Android and iOS.

## Backend

### Run locally

Requirements: Python 3.11+, an Afrikia API key for the LLM (no local LLM
installation is needed), and the configuration appropriate to the features you
want to use.

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set `JWT_SECRET` in `.env` to enable mobile authentication. Configure the
selected LLM and any integrations in the same file, then start the API:

```bash
python -m scripts.run_api
```

The API listens on `http://localhost:8000` by default. Public OpenAPI docs
are disabled; interactive API docs live inside the admin dashboard
(`/admin/dashboard`, docs tab, admin login required). `python main.py` and
`python -m scripts.run_api` serve the same route surface (including
`/mobile/v1/payments/*`) and the same background jobs.

### Deploy or update with Docker Compose

On the server, create and configure `.env` from `.env.example`. Set a unique,
stable `JWT_SECRET` (for example, generate one with `openssl rand -hex 32`) to
enable mobile login. For email one-time codes, configure SMTP; do not use
`AUTH_PROVIDER=mock` in production.

Deploy the stack the first time:

```bash
./scripts/deploy.sh
```

After pulling code changes or editing `.env`:

```bash
./scripts/update.sh
```

The API supports two LLM providers (`LLM_PROVIDER` in `.env`):

- **`afrikia` (default, dev)** — the hosted Afrikia provider
  (`https://afrikia.neobytech.net/v1`, OpenAI-compatible); no local LLM
  installation is needed. Set `AFRIKIA_API_KEY` in `.env` (required — compose
  fails fast without it). The model defaults to `nemotron-3-nano`; override it with
  `AFRIKIA_MODEL` in `.env`, and list backups tried when the primary model is
  unavailable in `AFRIKIA_FALLBACK_MODELS` (comma-separated).
- **`openrouter` (production)** — per-token billing via OpenRouter. Set
  `OPENROUTER_API_KEY`; the primary model defaults to
  `deepseek/deepseek-v4-flash` (`OPENROUTER_MODEL`) and the deep-analysis
  agents run on `SYNTHESIS_MODEL` (default `deepseek/deepseek-v4-pro`).
  This mode turns on AI-credit metering and the free/standard/pro
  subscription tiers (YengaPay Mobile Money payments) — see `AI_CREDITS.md`.

Check connectivity from the API container with:

```bash
docker compose exec api python -c "import os, urllib.request; r=urllib.request.Request(os.environ.get('AFRIKIA_BASE_URL', 'https://afrikia.neobytech.net/v1') + '/models', headers={'Authorization': 'Bearer ' + os.environ['AFRIKIA_API_KEY']}); print(urllib.request.urlopen(r, timeout=5).status)"
```

`LLM_REQUEST_TIMEOUT` controls the request timeout, but increasing it will not
fix an unreachable LLM endpoint.

The API is published on localhost by default. For the mobile app, public
ingress goes through the bundled Cloudflare Tunnel: set `CLOUDFLARE_TUNNEL_TOKEN`
in `.env` and start with `docker compose --profile tunnel up -d` (the tunnel
reaches the API over the compose network, so no host port needs exposing).
Compose persists PostgreSQL and application data in named volumes.

### Transfer existing local accounts and portfolios

The MiniMac's `app/data/brvm_bot.db` is SQLite; it cannot be copied directly into
the server's PostgreSQL database. The one-time importer below transfers accounts
(including password hashes), portfolios, watchlists, alerts, dividends, and
digest settings. It does not transfer chat history, market caches, OTP codes, or
active login sessions. Users will log in again on the server.

1. Stop the local API and other processes that write to the SQLite database.
   From the repository on the MiniMac, create a consistent SQLite backup:

   ```bash
   mkdir -p "$HOME/brvm-transfer"
   sqlite3 app/data/brvm_bot.db ".backup '$HOME/brvm-transfer/brvm_bot.sqlite3'"
   ```

2. Copy the backup to the server (replace the login and host):

   ```bash
   scp "$HOME/brvm-transfer/brvm_bot.sqlite3" user@server:~/brvm-transfer/
   ```

3. On the server, from the repository directory, back up PostgreSQL and stop
   services that could write user data:

   ```bash
   mkdir -p backups
   docker compose exec -T db pg_dump -U brvm -d brvm \
     > "backups/brvm-before-import-$(date +%Y%m%d-%H%M%S).sql"
   docker compose stop api
   ```

4. Run the importer in dry-run mode first. Review the table counts; if it reports
   a conflict or an error, stop and resolve it before applying:

   ```bash
   docker compose run --rm --no-deps \
     --entrypoint python \
     -v "$HOME/brvm-transfer:/transfer:ro" \
     api -m scripts.migrate_sqlite_to_postgres \
     --source /transfer/brvm_bot.sqlite3
   ```

5. If the dry run succeeds and the counts are expected, repeat with `--apply`,
   then restart the API:

   ```bash
   docker compose run --rm --no-deps \
     --entrypoint python \
     -v "$HOME/brvm-transfer:/transfer:ro" \
     api -m scripts.migrate_sqlite_to_postgres \
     --source /transfer/brvm_bot.sqlite3 --apply
   docker compose up -d
   ```

The importer preserves source IDs, skips rows that already match exactly, and
rolls back rather than overwriting conflicting target rows. It also creates
missing legacy `users` identity rows for imported app accounts and referenced
portfolio records when needed by foreign keys. Keep both backups until you have
verified that users can log in and their portfolios are present.

### Investor intelligence & fair-value engine

In addition to quotes and AI chat, the backend computes deterministic investor
analytics from cached fundamentals and OHLCV series (no LLM calls inside the
calculation engines, so results are reproducible and auditable):

- **Fair value ("juste valeur") & over/undervaluation** (`app/services/valuation.py`):
  blends up to three methods weighted by data availability — (1) dividend anchor
  (50% Gordon DDM `D1/(ke-g)` + 50% capitalization at target sector yield),
  (2) earnings multiple (`EPS × justified PER` anchored on own history, sector and
  market medians and capped by earnings growth realism), (3) justified PBR
  (Gordon `(ROE - g)/(ke - g)` blended with sector median PBR). Cost of equity
  `ke = rf + beta × ERP` uses `VALUATION_RISK_FREE_RATE` (default 6.5%) and
  `VALUATION_EQUITY_RISK_PREMIUM` (default 6%), bounded to 9.5–20%. Per-share
  values and share counts are normalized across stock splits (e.g. `NI / EPS`
  share count); special dividends above 15% current yield or older fiscal-year
  payouts are never extrapolated as recurring DPS. Outputs include fair value
  range, upside %, margin of safety, individual method estimates/weights,
  confidence level (`élevée`/`moyenne`/`limitée`), multiples (PER/PBR/PEG/EV-EBITDA),
  **Face au secteur** peer medians & ranks, 20 traffic-light key indicators with
  French tooltips, dividend history & projected next payout, and a market-wide
  screener. Fair value is an indicative model estimate, never a guaranteed target.
- **Financial statements cache** (`app/scrapers/sikafinance_financials.py`):
  fetches 5-year income statement, balance sheet, ratios (plus bank-specific
  ratios) and sector peer comparison from public Sika Finance Pro pages via
  Tavily extract, plus beta/volatility/alpha/correlation from `/quantitative`.
  Stored atomically in `app/data/financials/{SYMBOL}.json` (gitignored). Refresh
  runs via the container `entrypoint.sh` background bootstrap, the API's
  `financials_refresh_loop` scheduler job (flock-guarded so they never overlap),
  or manually with `python -m scripts.run_financials_fetch [--force]`.
  `SIKA_FINANCIALS_ENABLED` / `SIKA_FINANCIALS_REFRESH_DAYS` (default 7 days)
  control the job.
- **Technical indicators** (`app/services/technicals.py`): 15 moving averages
  (SMA/EMA 10–200, VWMA 20, Hull 9, Ichimoku base), 12 oscillators (RSI, Stoch,
  CCI, ADX/DMI, Awesome, Momentum, MACD, Stoch RSI, Williams %R, Bull/Bear Power,
  Ultimate, ROC), ATR volatility, 52-week high/low and 20-day average volume, and
  three 5-zone gauges (Résumé, Moyennes mobiles, Oscillateurs) computed purely
  from local CSVs.
- **Rich alerts** (migration `0013`): eight types (`price`, `change_pct`,
  `volume`, `rsi`, `sma`, `sma_cross`, `per`, `undervalued`), `once` or `daily`
  frequency (recurring alerts capped to one push per day), a personal `note`
  (100 chars) echoed in the French push notification, deduplication of identical
  active alerts, and 100-active-alerts per-user cap. Available in REST API and
  via the assistant's `target_add` tool.
- **AI assistant**: four new tools (`get_stock_valuation`,
  `get_valuation_screen`, `get_financial_statements`,
  `get_technical_indicators`) wired into `advisor`, `company_details` and
  `analytics` agents, with routing intents `valuation` and `financials`.
  Mobile chat keeps Markdown (bold, tables) while still stripping internal
  paths/tool names; parallel multi-worker answers are merged into one complete
  reply (never interleaved token gibberish or dropped half), sequential
  multi-worker runs preserve `structured_data`/identity, disconnected SSE
  clients cancel background runs, and unfinished/failed runs refund daily quota
  without being credit-metered. General/education answers also propagate the
  metering callback config.

Mobile endpoints added/enriched (all JWT-authenticated under `/mobile/v1`):
`GET /market/overview`, `GET /market/valuations` (`sort`, `filter`, `sector`),
`GET /market/valuations/{symbol}`, `GET /market/dividends`,
`GET /market/symbols/{symbol}/history` (supports `1S`, `1M`, `3M`, `6M`, `YTD`,
`1Y`/`1A`, `ALL`/`MAX`), enriched `GET /market/symbols/{symbol}` (adds
`valuation`, `financials`, `technicals_detail`, `quote_stats`, `events`, and
score `reasons`), enriched `GET /watchlist` and `GET /watchlist/news`, and
`analytics` + daily P&L fields on `/portfolio`. Dividend calendar rows expose
net-of-IRVM per-share amounts reconciled to the current split basis (guards
against pre-split nominal DPS cells such as SNTS `1 740` vs `174`), clean
numeric `dividend_per_share`/`dividend_yield_pct`, `status`/`status_label`
(`upcoming`, `provisional`, `paid`) sorted upcoming-first, source `meta`
(exercise/payment years, net-of-tax flag) and non-payer / not-yet-announced
company lists.

### Security hardening notes

- HTTPS 308 redirect uses `PUBLIC_BASE_URL` when set and otherwise validates
  the `Host` header (no open redirect); global `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and `no-store`
  caching on auth/account/admin routes.
- Atomic single-use OTP consumption and attempts increment, OTP daily request
  cap per identifier, atomic refresh-token rotation and atomic registration
  (no password overwrite on race); password changes revoke active refresh
  tokens; password-confirmation endpoints have per-user brute-force throttles.
  Auth throttle tables prune stale keys (never `.clear()` on flood).
- `AUTH_PROVIDER=mock` fails closed (refuses `dev-login` and never returns
  `dev_code`) on non-loopback binds. `scripts/kora-api-service.sh` no longer
  hardcodes a JWT secret or `mock` auth and defaults to `127.0.0.1`.
- URL fetchers that accept dynamic URLs (`article.py`, `fetch_sgi_url`) pass a
  host allow-list to `http_get(allowed_hosts=...)` which validates scheme, IP
  literals and every redirect hop (blocks redirects to metadata/internal IPs).
- Payment webhook/status transitions use conditional `UPDATE` (paid transition
  happens exactly once under concurrent deliveries), `paid` is terminal, and
  renewing an already-active same tier extends remaining days without wiping
  unused credits.

### Admin dashboard

The API serves an admin dashboard at `/admin/dashboard` (e.g.
`https://kbourse.neobytech.net/admin/dashboard` in production). Access requires
an administrator login.

## Mobile app

The Flutter application is in [`mobile/`](mobile/README.md). It uses
`https://kbourse.neobytech.net` by default. From the mobile project directory:

```bash
cd mobile/brvm_mobile
flutter pub get
flutter run
```

For local development, override the API address with
`--dart-define=API_BASE_URL=http://<backend-host>:8000`. Build release packages
with `flutter build apk --release` or `flutter build appbundle --release`.

## Tests

Run the backend tests with `pytest`. Run Flutter tests from
`mobile/brvm_mobile` with `flutter test`.
