# TODO / known issues

## Security hardening follow-ups (from the 2026-12-06 review)

- [x] Done: chat thread ownership, import metering/cap, zip-bomb guards, payment throttle + stale cleanup, admin cookie Secure, fail-closed API key, audit log lines.
- [ ] Rate limiters (chat, auth OTP, admin login, SGI imports, payment intents) are **in-memory per-process** — they reset on restart and don't share state. Fine for the single-uvicorn deployment; move to DB/Redis-backed counters if the API ever scales to >1 process.
- [ ] Residual upload risk: the zip metadata check stops declared-size bombs, but a crafted archive could lie about uncompressed sizes (bounded by the 10-import/day cap + 60 s parse timeout returning early — the parse thread itself may linger). If abuse ever appears, move extraction to a killable subprocess.

## Payments & credits rollout (from 2026-12-06 session)

- [ ] **OpenRouter account restriction** (temporary): only DeepSeek v4 models are enabled on the account. When the restriction lifts, re-point `SYNTHESIS_MODEL` (and optionally `OPENROUTER_MODEL`) to stronger models — Claude pricing is still in `app/services/pricing.py` for that day. No code change needed, env-only.
- [ ] Test the full credits UX in the app: set `CREDITS_ENABLED=true` (or `LLM_PROVIDER=openrouter` + `OPENROUTER_API_KEY`) and restart the API — the Compte card then shows tier + credit gauge.
- [ ] YengaPay: `.env` currently has `LEGAL_AI_YENGAPAY_ENVIRONMENT=production` — test checkouts charge real money. Use `YENGAPAY_ENVIRONMENT=sandbox` for dry runs.
- [ ] Configure the YengaPay project webhook URL → `https://<domain>/mobile/v1/payments/webhook` (HMAC secret already in `.env`).
- [ ] Live smoke test with real credentials: one OpenRouter chat call (verify `result._usage` tokens land in `usage_daily`), one sandbox YengaPay checkout → webhook → tier granted.
- [ ] Watch real model burn rates for a week; if usage skews to Claude, tune allotments via `TIER_CATALOG_JSON` (see AI_CREDITS.md §8).

## Mobile build environment

- [ ] Gradle builds hang when Android Studio's long-lived Gradle daemon is wedged — fix: `cd mobile/brvm_mobile/android && JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home" ./gradlew --stop`, then rerun `flutter run`.
- [ ] Dependency fetches from Google Maven crawl at ~85 KB/s on this link — first build after cache misses takes ~10 min; don't kill it, it's downloading.
- [ ] Pre-existing warnings to clean up someday: plugins applying KGP (`file_picker`, `package_info_plus`) break on future Flutter; "SDK XML version 4" warning (Android Studio vs cmdline-tools version skew).
