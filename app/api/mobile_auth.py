"""Mobile app auth endpoints: OTP request/verify, token refresh, logout.

Mounted under /mobile/v1. The Flutter app authenticates with JWT bearer
tokens; it never sees the shared API_SECRET_KEY used by trusted API clients.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import config
from app.services import auth_service

router = APIRouter(prefix="/mobile/v1/auth", tags=["mobile-auth"])

# --- Coarse brute-force protection on auth endpoints (in-memory, per-process) --
_AUTH_WINDOW_SEC = 60.0
_AUTH_LIMIT = 10  # attempts per identifier per minute
_auth_hits: dict[str, list[float]] = {}
_ip_hits: dict[str, list[float]] = {}
_auth_lock = threading.Lock()


def _bucket_hit(store: dict[str, list[float]], key: str, limit: int, now: float) -> bool:
    """Bounded sliding-window bucket. Prunes stale keys instead of clearing
    everything (so attackers cannot reset their own buckets via key flooding)."""
    if limit <= 0:
        return False
    hits = [t for t in store.get(key, []) if now - t < _AUTH_WINDOW_SEC]
    if len(hits) >= limit:
        store[key] = hits
        return True
    hits.append(now)
    store[key] = hits
    if len(store) > 5000:
        stale_keys = [k for k, v in store.items() if not v or now - v[-1] >= _AUTH_WINDOW_SEC]
        for k in stale_keys:
            store.pop(k, None)
        if len(store) > 10_000:
            # Hard cap on memory under spoofed-key floods: keep newest half.
            ordered = sorted(store.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)
            store.clear()
            store.update(ordered[len(ordered) // 2:])
    return False


def _auth_throttled(key: str) -> bool:
    now = time.monotonic()
    with _auth_lock:
        return _bucket_hit(_auth_hits, key, _AUTH_LIMIT, now)


def _ip_throttled(ip: str) -> bool:
    limit = int(getattr(config, "AUTH_IP_RATE_LIMIT_PER_MINUTE", 300) or 0)
    now = time.monotonic()
    with _auth_lock:
        return _bucket_hit(_ip_hits, f"ip:{ip}", limit, now)


def _client_ip(request: Request) -> str:
    """Client IP from Cloudflare edge header when present, else socket peer."""
    cf = (request.headers.get("cf-connecting-ip") or "").strip()
    if cf and len(cf) <= 45 and " " not in cf:
        return cf
    return request.client.host if request.client else "unknown"


def _mock_auth_exposed() -> bool:
    if (config.AUTH_PROVIDER or "").strip().lower() != "mock":
        return False
    bind = (config.API_BIND or "127.0.0.1").strip().lower()
    return bind not in ("127.0.0.1", "localhost", "::1")


def _require_auth_enabled() -> None:
    if not auth_service.auth_enabled():
        raise HTTPException(status_code=503, detail="Mobile auth is not enabled.")


class RequestCodeBody(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)


class VerifyCodeBody(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)
    code: str = Field(min_length=4, max_length=12)


class RefreshBody(BaseModel):
    refresh_token: str = Field(min_length=20)


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(user["id"]),
        "email": user.get("email"),
        "phone": user.get("phone"),
        "display_name": user.get("display_name"),
        "has_photo": bool(user.get("has_photo")),
        "has_telegram": user.get("telegram_id") is not None,
        "has_password": bool(user.get("has_password")),
    }


@router.post("/request-code")
def request_code(body: RequestCodeBody, request: Request) -> dict[str, Any]:
    _require_auth_enabled()
    client = _client_ip(request)
    if _ip_throttled(client) or _auth_throttled(f"{client}:{body.identifier}"):
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessayez plus tard.")
    if _mock_auth_exposed():
        raise HTTPException(status_code=503, detail="Mobile auth mock provider disabled on exposed bind.")
    result = auth_service.request_code(body.identifier)
    if not result.get("ok"):
        error = result.get("error", "error")
        if error == "retry_later":
            raise HTTPException(
                status_code=429,
                detail={"message": "Un code a déjà été envoyé. Patientez avant de réessayer.", "retry_after_seconds": result.get("retry_after_seconds", 60)},
            )
        if error == "delivery_failed":
            raise HTTPException(status_code=502, detail="L'envoi du code a échoué. Réessayez plus tard.")
        if error == "auth_disabled":
            raise HTTPException(status_code=503, detail="Mobile auth is not enabled.")
        raise HTTPException(status_code=400, detail=result.get("error"))
    response: dict[str, Any] = {"ok": True, "channel": result["channel"]}
    if "dev_code" in result:  # AUTH_PROVIDER=mock only
        response["dev_code"] = result["dev_code"]
    return response


@router.post("/verify-code")
def verify_code(body: VerifyCodeBody, request: Request) -> dict[str, Any]:
    _require_auth_enabled()
    client = _client_ip(request)
    if _ip_throttled(client) or _auth_throttled(f"{client}:{body.identifier}"):
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessayez plus tard.")
    result = auth_service.verify_code(body.identifier, body.code)
    if not result.get("ok"):
        raise HTTPException(status_code=401, detail="Code invalide ou expiré.")
    user = result["user"]
    tokens = auth_service.issue_tokens(user)
    return {"ok": True, "user": _public_user(user), **tokens}


@router.post("/refresh")
def refresh(body: RefreshBody) -> dict[str, Any]:
    _require_auth_enabled()
    result = auth_service.refresh_tokens(body.refresh_token)
    if result is None:
        raise HTTPException(status_code=401, detail="Session expirée. Reconnectez-vous.")
    # Le profil accompagne les nouveaux jetons : l'app le persiste à chaque
    # renouvellement, donc sans lui elle écraserait l'utilisateur stocké par
    # un profil vide (id perdu → toutes les conversations sur le thread
    # par défaut).
    return {"ok": True, "user": _public_user(result["user"]), **result["tokens"]}


@router.post("/logout")
def logout(body: RefreshBody) -> dict[str, Any]:
    auth_service.revoke_refresh_token(body.refresh_token)
    return {"ok": True}


class DevLoginBody(BaseModel):
    """Optional label so several demo devices don't share one account."""
    identifier: str | None = Field(default=None, max_length=120)


class PasswordAuthBody(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=128)


@router.post("/register")
def register(body: PasswordAuthBody, request: Request) -> dict[str, Any]:
    """Local account creation: email or phone + password. The account is
    unverified until an OTP is verified for the same identifier — that can be
    layered on later without changing this contract."""
    _require_auth_enabled()
    client = _client_ip(request)
    if _ip_throttled(client) or _auth_throttled(f"{client}:{body.identifier}"):
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessayez plus tard.")
    user, error = auth_service.register_user(body.identifier, body.password)
    if error == "exists":
        raise HTTPException(status_code=409, detail="Un compte existe déjà pour cet e-mail/numéro. Connectez-vous.")
    if error == "weak_password":
        raise HTTPException(
            status_code=400,
            detail=f"Mot de passe trop court ({auth_service.PASSWORD_MIN_LENGTH} caractères minimum).",
        )
    if error == "invalid_identifier" or user is None:
        raise HTTPException(status_code=400, detail="Format invalide. Utilisez un e-mail ou un numéro (+225...).")
    return {"ok": True, "user": _public_user(user), **auth_service.issue_tokens(user)}


@router.post("/login")
def login(body: PasswordAuthBody, request: Request) -> dict[str, Any]:
    _require_auth_enabled()
    client = _client_ip(request)
    norm_ident = (body.identifier or "").strip().lower()[:120]
    now = time.monotonic()
    with _auth_lock:
        # Per-account throttle independent of source IP: stops distributed
        # password-spraying against one victim account from many IPs.
        acct_limited = _bucket_hit(_auth_hits, f"acct:{norm_ident}", 20, now)
    if acct_limited or _ip_throttled(client) or _auth_throttled(f"{client}:{norm_ident}"):
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessayez plus tard.")
    user = auth_service.authenticate_user(body.identifier, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="E-mail/numéro ou mot de passe incorrect.")
    return {"ok": True, "user": _public_user(user), **auth_service.issue_tokens(user)}


@router.post("/dev-login")
def dev_login(body: DevLoginBody | None = None) -> dict[str, Any]:
    """DEV ONLY: obtain a session without OTP. Enabled exclusively when
    AUTH_PROVIDER=mock; any real provider (smtp/twilio) disables it (503),
    so it can never exist in production."""
    _require_auth_enabled()
    if config.AUTH_PROVIDER != "mock":
        raise HTTPException(status_code=403, detail="Dev login is only available in mock auth mode.")
    if _mock_auth_exposed():
        raise HTTPException(status_code=403, detail="Dev login is disabled on non-local binds.")
    identifier = (body.identifier if body else None) or "demo@brvm.app"
    classified = auth_service.classify_identifier(identifier)
    email = classified[1] if classified and classified[0] == "email" else None
    phone = classified[1] if classified and classified[0] == "phone" else None
    if not email and not phone:
        raise HTTPException(status_code=400, detail="Identifiant invalide.")
    user = auth_service.get_or_create_app_user(email=email, phone=phone)
    if user is None:
        raise HTTPException(status_code=500, detail="user_error")
    tokens = auth_service.issue_tokens(user)
    return {"ok": True, "user": _public_user(user), **tokens}


# --- Shared bearer-auth dependency (used by the mobile API router) ------------

def require_app_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency: resolve the Authorization bearer token to an app user."""
    _require_auth_enabled()
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    user = auth_service.authenticate_access_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="Token invalide ou expiré.")
    return user


AppUserDep = Depends(require_app_user)
