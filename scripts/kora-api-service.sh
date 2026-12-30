#!/usr/bin/env bash
# Foreground wrapper for the Kora Bourse mobile API, kept alive by launchd
# (net.neobytech.kbourse.api). Native local API configuration for the MiniMac.
#
# SECURITY: never hardcode a JWT secret or AUTH_PROVIDER=mock here. Secrets come
# from the process environment or .env; mock auth is refused on non-loopback
# binds (mobile_auth.py also fails closed at request time). Default bind is
# 127.0.0.1 — override API_BIND explicitly in the launchd plist / .env if needed.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=.venv/bin/python
[[ -x "$PYTHON" ]] || PYTHON=python3

_env_val() {
  local key="$1"
  grep -s "^${key}=" .env | head -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"
}

TAVILY="${TAVILY_API_KEY:-$(_env_val TAVILY_API_KEY)}"
JWT_SECRET_VAL="${JWT_SECRET:-$(_env_val JWT_SECRET)}"
AUTH_PROVIDER_VAL="${AUTH_PROVIDER:-$(_env_val AUTH_PROVIDER)}"
API_BIND_VAL="${API_BIND:-127.0.0.1}"
DATABASE_URL_VAL="${DATABASE_URL-$(_env_val DATABASE_URL)}"
API_PORT_VAL="${API_PORT:-$(_env_val API_PORT)}"
API_PORT_VAL="${API_PORT_VAL:-8002}"

if [[ -z "$JWT_SECRET_VAL" ]]; then
  echo "ERROR: JWT_SECRET is not set in environment or .env. Refusing to start with a known/default secret." >&2
  exit 1
fi

if [[ "$API_BIND_VAL" != "127.0.0.1" && "$API_BIND_VAL" != "localhost" && "$API_BIND_VAL" != "::1" ]]; then
  if [[ "$AUTH_PROVIDER_VAL" == "mock" ]]; then
    echo "ERROR: AUTH_PROVIDER=mock is forbidden on non-local bind ($API_BIND_VAL)." >&2
    exit 1
  fi
fi

args=(
  env
  "DATABASE_URL=$DATABASE_URL_VAL"
  "JWT_SECRET=$JWT_SECRET_VAL"
  "API_PORT=$API_PORT_VAL"
  "API_BIND=$API_BIND_VAL"
)
[[ -n "$TAVILY" ]] && args+=("TAVILY_API_KEY=$TAVILY")
[[ -n "$AUTH_PROVIDER_VAL" ]] && args+=("AUTH_PROVIDER=$AUTH_PROVIDER_VAL")

exec "${args[@]}" "$PYTHON" -m scripts.run_api
