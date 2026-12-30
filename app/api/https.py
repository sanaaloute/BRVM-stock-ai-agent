"""HTTPS enforcement and baseline security headers.

HTTPS: requests arriving through the TLS-terminating ingress (the Cloudflare
tunnel) carry X-Forwarded-Proto. When it says "http", bounce to https:// (308,
method preserved) and answer https traffic with HSTS. Redirect target uses
PUBLIC_BASE_URL when configured, otherwise a strictly validated Host header
(no open redirect via crafted Host values).

Security headers: X-Content-Type-Options, X-Frame-Options, Referrer-Policy,
Permissions-Policy on every response; Cache-Control: no-store on authenticated
and admin paths (never overriding an explicit Cache-Control such as SSE).
"""
from __future__ import annotations

import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

import config

_HSTS_VALUE = "max-age=31536000"
_VALID_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?(?::\d{1,5})?$")

_NO_STORE_PREFIXES = (
    "/mobile/v1/auth",
    "/mobile/v1/me",
    "/mobile/v1/payments",
    "/mobile/v1/portfolio",
    "/mobile/v1/quota",
    "/admin",
)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def _enforce_https(request: Request, call_next):
        proto = request.headers.get("x-forwarded-proto", "").strip().lower()
        if proto == "http":
            path_q = request.url.path
            if request.url.query:
                path_q += "?" + request.url.query
            base = (getattr(config, "PUBLIC_BASE_URL", "") or "").strip().rstrip("/")
            if base:
                target = f"{base}{path_q}"
            else:
                host = request.headers.get("host", "").strip()
                if not host or not _VALID_HOST_RE.match(host):
                    return JSONResponse(
                        status_code=400,
                        content={"detail": "Invalid Host header."},
                    )
                target = f"https://{host}{path_q}"
            return RedirectResponse(target, status_code=308)

        response = await call_next(request)
        if proto == "https":
            response.headers.setdefault("Strict-Transport-Security", _HSTS_VALUE)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        path = request.url.path or ""
        if any(path.startswith(p) for p in _NO_STORE_PREFIXES):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
