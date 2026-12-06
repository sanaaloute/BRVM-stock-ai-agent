"""Mobile app auth: OTP codes (email/SMS), JWT access/refresh tokens, and
app-user identity. The mobile API (app.api.mobile*) builds on this module.

Identity model: an AppUser owns a ``principal_id`` integer that doubles as the
``telegram_id`` key across the legacy user tables (see app.db.models.AppUser).
App-only users get a synthetic negative principal id (the column name predates
the mobile app; kept for back-compat with existing databases).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from sqlalchemy import delete, select, update

import config
from app.db import engine as db_engine
from app.db import models
from app.db import migrate as db_migrate

logger = logging.getLogger(__name__)

_ALGO = "HS256"
_PURPOSE_LOGIN = "login"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def auth_enabled() -> bool:
    """Mobile auth requires a configured JWT secret."""
    return bool(config.JWT_SECRET)


def _hash(secret_material: str) -> str:
    """HMAC-SHA256 with the server secret — codes/tokens are stored hashed."""
    return hmac.new(
        config.JWT_SECRET.encode(), secret_material.encode(), hashlib.sha256
    ).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# --- Identifier handling -----------------------------------------------------

def classify_identifier(identifier: str) -> tuple[str, str] | None:
    """Normalize an email or E.164 phone. Returns (channel, normalized) or None."""
    ident = (identifier or "").strip()
    if EMAIL_RE.match(ident):
        return "email", ident.lower()
    digits = re.sub(r"[\s().-]", "", ident)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if re.match(r"^\+[1-9]\d{7,14}$", digits):
        return "phone", digits
    return None


# --- OTP codes ---------------------------------------------------------------

def _latest_otp(identifier: str) -> models.OtpCode | None:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        return s.execute(
            select(models.OtpCode)
            .where(models.OtpCode.identifier == identifier)
            .order_by(models.OtpCode.id.desc())
            .limit(1)
        ).scalars().first()


def request_code(identifier: str) -> dict[str, Any]:
    """Issue a login code for an email/phone. Returns {ok, channel, dev_code?}."""
    if not auth_enabled():
        return {"ok": False, "error": "auth_disabled"}
    classified = classify_identifier(identifier)
    if not classified:
        return {"ok": False, "error": "Format invalide. Utilisez un email ou un numéro (+225...)."}
    channel, ident = classified

    latest = _latest_otp(ident)
    if latest is not None:
        age = (_utcnow() - _as_utc(latest.created_at)).total_seconds()
        if (
            latest.consumed_at is None
            and age < config.OTP_RESEND_COOLDOWN_SECONDS
            and _as_utc(latest.expires_at) > _utcnow()
        ):
            return {"ok": False, "error": "retry_later", "retry_after_seconds": int(config.OTP_RESEND_COOLDOWN_SECONDS - age)}

    code = f"{secrets.randbelow(1_000_000):06d}"
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        s.add(models.OtpCode(
            identifier=ident,
            channel=channel,
            code_hash=_hash(code),
            purpose=_PURPOSE_LOGIN,
            expires_at=_utcnow() + timedelta(seconds=config.OTP_TTL_SECONDS),
        ))
    sent = _deliver_code(channel, ident, code)
    if not sent:
        return {"ok": False, "error": "delivery_failed"}
    logger.info("audit otp.request channel=%s identifier=%s", channel, ident)
    result: dict[str, Any] = {"ok": True, "channel": channel}
    if config.AUTH_PROVIDER == "mock":
        result["dev_code"] = code  # dev/tests only; never set AUTH_PROVIDER=mock in prod
    return result


def _deliver_code(channel: str, ident: str, code: str) -> bool:
    from app.services.otp_delivery import deliver_otp

    try:
        return deliver_otp(channel, ident, code)
    except Exception:
        logger.exception("OTP delivery failed (%s)", channel)
        return False


def verify_code(identifier: str, code: str) -> dict[str, Any]:
    """Validate a login code; on success return {ok, user} and consume the code."""
    if not auth_enabled():
        return {"ok": False, "error": "auth_disabled"}
    classified = classify_identifier(identifier)
    if not classified:
        return {"ok": False, "error": "code_invalid"}
    _, ident = classified

    row = _latest_otp(ident)
    now = _utcnow()
    if (
        row is None
        or row.purpose != _PURPOSE_LOGIN
        or row.consumed_at is not None
        or _as_utc(row.expires_at) <= now
        or row.attempts >= config.OTP_MAX_ATTEMPTS
    ):
        return {"ok": False, "error": "code_invalid"}

    if not hmac.compare_digest(row.code_hash, _hash(code.strip())):
        with db_engine.session_scope() as s:
            s.execute(
                update(models.OtpCode)
                .where(models.OtpCode.id == row.id)
                .values(attempts=models.OtpCode.attempts + 1)
            )
        logger.info("audit otp.verify_failed identifier=%s attempts=%d", ident, row.attempts + 1)
        return {"ok": False, "error": "code_invalid"}

    with db_engine.session_scope() as s:
        s.execute(
            update(models.OtpCode)
            .where(models.OtpCode.id == row.id)
            .values(consumed_at=now)
        )
    user = get_or_create_app_user(**{row.channel: ident})
    if user is None:
        return {"ok": False, "error": "user_error"}
    logger.info("audit otp.verify channel=%s identifier=%s", row.channel, ident)
    return {"ok": True, "user": user}


# --- App users ---------------------------------------------------------------

def _new_principal_id() -> int:
    """Synthetic negative id; Telegram ids are always positive so no collision."""
    db_migrate.ensure_schema()
    for _ in range(20):
        candidate = -(10**12) - secrets.randbelow(9 * 10**12)
        with db_engine.session_scope() as s:
            clash = s.execute(
                select(models.AppUser.principal_id).where(
                    models.AppUser.principal_id == candidate
                )
            ).first()
            clash_legacy = s.execute(
                select(models.User.telegram_id).where(models.User.telegram_id == candidate)
            ).first()
        if clash is None and clash_legacy is None:
            return candidate
    raise RuntimeError("Could not allocate a principal id")


def _fetch_app_user(email: str | None = None, phone: str | None = None) -> dict[str, Any] | None:
    db_migrate.ensure_schema()
    stmt = select(models.AppUser).where(
        models.AppUser.is_active == 1,
        models.AppUser.email == email if email else models.AppUser.phone == phone,
    )
    with db_engine.session_scope() as s:
        row = s.execute(stmt).scalars().first()
        return _user_dict(row) if row else None


def _user_dict(row: models.AppUser) -> dict[str, Any]:
    return {
        "id": row.id,
        "principal_id": row.principal_id,
        "email": row.email,
        "phone": row.phone,
        "telegram_id": row.telegram_id,
        "display_name": row.display_name,
        "has_photo": row.photo_path is not None,
        # Boolean only — the hash itself must never leave this module.
        "has_password": row.password_hash is not None,
    }


def get_or_create_app_user(email: str | None = None, phone: str | None = None) -> dict[str, Any] | None:
    """Find (or create) the app user for an email/phone.

    Account merging (linking an app account to an existing Telegram identity by
    phone/email) is a post-v1 flow; app users today always get a fresh synthetic
    principal id, so bot and app data stay separate until linked.
    """
    existing = _fetch_app_user(email=email, phone=phone)
    if existing:
        return existing

    db_migrate.ensure_schema()
    user = models.AppUser(
        id=uuid.uuid4(),
        principal_id=_new_principal_id(),
        email=email,
        phone=phone,
        telegram_id=None,
    )
    with db_engine.session_scope() as s:
        s.add(user)
        try:
            s.commit()
        except Exception:
            s.rollback()
            # Lost a create race: re-fetch the winner.
            return _fetch_app_user(email=email, phone=phone)
    return _user_dict(user)


def get_app_user_by_id(user_id: uuid.UUID) -> dict[str, Any] | None:
    """Active app user by id (deactivated accounts resolve to None, so their
    access/refresh tokens stop authenticating immediately)."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        row = s.execute(
            select(models.AppUser).where(
                models.AppUser.id == user_id,
                models.AppUser.is_active == 1,
            )
        ).scalars().first()
        return _user_dict(row) if row else None


def delete_app_user(user: dict[str, Any], password: str | None = None, *, skip_password_check: bool = False) -> dict[str, Any]:
    """Delete an app account and every row it owns, in one transaction.

    Accounts with a password must confirm it (``wrong_password`` otherwise);
    passwordless accounts (demo/mock) delete without one. Admin deletion
    (dashboard) passes ``skip_password_check=True``. LangGraph
    checkpoints live outside this DB and are purged best-effort afterwards —
    their failure never rolls the account deletion back. DB purge errors may
    propagate.
    """
    db_migrate.ensure_schema()
    thread_ids: list[str] = []
    with db_engine.session_scope() as s:
        row = s.execute(
            select(models.AppUser).where(models.AppUser.id == user["id"])
        ).scalars().first()
        if row is None:
            return {"ok": True}  # already gone: deletion is idempotent
        if not skip_password_check and row.password_hash is not None and (
            not password or not verify_password(password, row.password_hash)
        ):
            return {"ok": False, "error": "wrong_password"}

        user_id = row.id
        principal_id = row.principal_id
        identifiers = [v for v in (row.email, row.phone) if v]
        prefix = f"app:{user_id}"
        thread_match = (models.ThreadActivity.thread_id == prefix) | (
            models.ThreadActivity.thread_id.like(prefix + ":%")
        )
        thread_ids = list(
            s.execute(
                select(models.ThreadActivity.thread_id).where(thread_match)
            ).scalars().all()
        )
        # FK-referenced children first, the app_users row last. Every table
        # referencing users.telegram_id must be purged BEFORE the users row —
        # portfolio_imports/portfolio_dividends too (dividends also reference
        # the import): missing one makes Postgres reject the whole deletion
        # (SQLite never enforced it, so this only failed in production).
        s.execute(delete(models.RefreshToken).where(models.RefreshToken.user_id == user_id))
        s.execute(delete(models.Device).where(models.Device.user_id == user_id))
        s.execute(delete(models.PortfolioDividend).where(models.PortfolioDividend.telegram_id == principal_id))
        s.execute(delete(models.PortfolioImport).where(models.PortfolioImport.telegram_id == principal_id))
        s.execute(delete(models.Payment).where(models.Payment.principal_id == principal_id))
        for model in (
            models.Portfolio,
            models.Tracking,
            models.TargetAlert,
            models.DigestSubscription,
            models.User,
        ):
            s.execute(delete(model).where(model.telegram_id == principal_id))
        s.execute(delete(models.UsageDaily).where(models.UsageDaily.user_id == prefix))
        s.execute(delete(models.ThreadActivity).where(thread_match))
        if identifiers:
            s.execute(delete(models.OtpCode).where(models.OtpCode.identifier.in_(identifiers)))
        s.execute(delete(models.AppUser).where(models.AppUser.id == user_id))

    if thread_ids:
        try:
            from app.api.chat import _get_checkpointer  # lazy: avoid circulars

            checkpointer = _get_checkpointer()
            for tid in thread_ids:
                try:
                    checkpointer.delete_thread(tid)
                except Exception:
                    logger.warning("checkpoint purge failed for thread %s", tid, exc_info=True)
        except Exception:
            logger.warning("checkpointer unavailable during account deletion", exc_info=True)
    return {"ok": True}


# --- JWT access/refresh tokens ------------------------------------------------

def _encode_token(claims: dict[str, Any], ttl: int) -> str:
    now = _utcnow()
    payload = {**claims, "iat": int(now.timestamp()), "exp": int((now + timedelta(seconds=ttl)).timestamp()), "jti": secrets.token_hex(16)}
    return jwt.encode(payload, config.JWT_SECRET, algorithm=_ALGO)


def _decode_token(token: str, expected_type: str) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[_ALGO])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != expected_type:
        return None
    return payload


def issue_tokens(user: dict[str, Any]) -> dict[str, Any]:
    """Fresh access+refresh token pair for an app user (refresh is persisted,
    hashed, so it can be revoked by rotating/replacing it)."""
    access = _encode_token(
        {"sub": str(user["id"]), "pid": user["principal_id"], "typ": "access"},
        config.JWT_ACCESS_TTL_SECONDS,
    )
    refresh_plain = secrets.token_urlsafe(48)
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        s.add(models.RefreshToken(
            user_id=user["id"],
            token_hash=_hash(refresh_plain),
            expires_at=_utcnow() + timedelta(seconds=config.JWT_REFRESH_TTL_SECONDS),
        ))
        # Housekeeping: drop expired/revoked tokens for this user.
        s.execute(
            delete(models.RefreshToken).where(
                models.RefreshToken.user_id == user["id"],
                (models.RefreshToken.revoked == 1)
                | (models.RefreshToken.expires_at <= _utcnow()),
            )
        )
    return {
        "access_token": access,
        "access_expires_in": config.JWT_ACCESS_TTL_SECONDS,
        "refresh_token": refresh_plain,
        "refresh_expires_in": config.JWT_REFRESH_TTL_SECONDS,
        "token_type": "bearer",
    }


def refresh_tokens(refresh_token: str) -> dict[str, Any] | None:
    """Validate a refresh token, rotate it, and return {"user", "tokens"}
    (or None). The user travels with the new pair: without it the client would
    persist a profile with an empty id and lose its conversation threading."""
    if not auth_enabled():
        return None
    token_hash = _hash(refresh_token.strip())
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        row = s.execute(
            select(models.RefreshToken).where(
                models.RefreshToken.token_hash == token_hash
            )
        ).scalars().first()
        if (
            row is None
            or row.revoked
            or _as_utc(row.expires_at) <= _utcnow()
        ):
            return None
        s.execute(
            update(models.RefreshToken)
            .where(models.RefreshToken.id == row.id)
            .values(revoked=1)
        )
    user = get_app_user_by_id(row.user_id)
    if user is None or not user.get("principal_id"):
        return None
    return {"user": user, "tokens": issue_tokens(user)}


def revoke_refresh_token(refresh_token: str) -> None:
    token_hash = _hash(refresh_token.strip())
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        s.execute(
            update(models.RefreshToken)
            .where(models.RefreshToken.token_hash == token_hash)
            .values(revoked=1)
        )


def authenticate_access_token(token: str) -> dict[str, Any] | None:
    """Resolve a bearer access token to an app user (None when invalid)."""
    payload = _decode_token(token.strip(), "access")
    if payload is None:
        return None
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        return None
    user = get_app_user_by_id(user_id)
    if user is None or user.get("principal_id") != payload.get("pid"):
        return None
    return user


# --- Password auth (scrypt, stdlib) -------------------------------------------

PASSWORD_MIN_LENGTH = config.PASSWORD_MIN_LENGTH

_SCRYPT_N = 2 ** 14


def hash_password(password: str) -> str:
    """scrypt salted hash, stored as 'salt$hash'."""
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=_SCRYPT_N, r=8, p=1
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    try:
        candidate = hashlib.scrypt(
            password.encode(), salt=salt.encode(), n=_SCRYPT_N, r=8, p=1
        ).hex()
    except Exception:
        return False
    return hmac.compare_digest(candidate, digest)


def set_user_password(user_id: uuid.UUID, password: str) -> None:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        s.execute(
            update(models.AppUser)
            .where(models.AppUser.id == user_id)
            .values(password_hash=hash_password(password))
        )


def find_user_by_identifier(identifier: str) -> dict[str, Any] | None:
    """Look up an app user by email or phone (normalized)."""
    classified = classify_identifier(identifier)
    if not classified:
        return None
    channel, ident = classified
    return _fetch_app_user(email=ident if channel == "email" else None,
                           phone=ident if channel == "phone" else None)


def register_user(identifier: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
    """Create a local account (email or phone + password). Returns (user, None)
    or (None, error_code) with 'exists' | 'invalid_identifier' | 'weak_password'."""
    if len(password or "") < PASSWORD_MIN_LENGTH:
        return None, "weak_password"
    existing = find_user_by_identifier(identifier)
    if existing is not None:
        return None, "exists"
    classified = classify_identifier(identifier)
    if not classified:
        return None, "invalid_identifier"
    channel, ident = classified
    user = get_or_create_app_user(email=ident if channel == "email" else None,
                                  phone=ident if channel == "phone" else None)
    if user is None:
        return None, "invalid_identifier"
    set_user_password(user["id"], password)
    # The dict above was built before the password was set; keep it accurate.
    user["has_password"] = True
    return user, None


def authenticate_user(identifier: str, password: str) -> dict[str, Any] | None:
    """Login: find the user, check the password (constant-time)."""
    user = find_user_by_identifier(identifier)
    if user is None:
        # Burn comparable time against the scrypt cost to blunt user probing.
        hashlib.scrypt(password.encode(), salt=b"0" * 32, n=_SCRYPT_N, r=8, p=1)
        return None
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        stored = s.execute(
            select(models.AppUser.password_hash).where(models.AppUser.id == user["id"])
        ).scalar()
    if not verify_password(password, stored):
        return None
    return user


# --- Profil utilisateur (nom, coordonnées, photo, mot de passe) ----------------

_UNSET: Any = object()  # sentinelle « argument non fourni »

AVATAR_DIR = Path(__file__).resolve().parents[1] / "data" / "avatars"
MAX_AVATAR_BYTES = 2 * 1024 * 1024
DISPLAY_NAME_MAX_LENGTH = 60


def _check_current_password(row: models.AppUser, current_password: str | None) -> str | None:
    """'wrong_password' when the account has a password and the confirmation
    is missing/wrong; None otherwise (passwordless demo accounts are exempt,
    like in delete_app_user)."""
    if row.password_hash is not None and (
        not current_password or not verify_password(current_password, row.password_hash)
    ):
        return "wrong_password"
    return None


def update_profile(user_id: uuid.UUID, *, display_name: Any = _UNSET, email: Any = _UNSET, phone: Any = _UNSET, current_password: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """Edit display name / email / phone. Returns (user, None) or (None, error)
    with 'not_found' | 'wrong_password' | 'invalid_identifier' |
    'identifier_taken' | 'identifier_required'."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        row = s.execute(
            select(models.AppUser).where(models.AppUser.id == user_id)
        ).scalars().first()
        if row is None:
            return None, "not_found"
        error = _check_current_password(row, current_password)
        if error:
            return None, error

        values: dict[str, Any] = {}
        if display_name is not _UNSET:
            name = str(display_name or "").strip()[:DISPLAY_NAME_MAX_LENGTH]
            values["display_name"] = name or None
        new_email, new_phone = row.email, row.phone
        if email is not _UNSET:
            ident = str(email or "").strip()
            if not ident:
                new_email = None
            else:
                classified = classify_identifier(ident)
                if not classified or classified[0] != "email":
                    return None, "invalid_identifier"
                new_email = classified[1]
        if phone is not _UNSET:
            ident = str(phone or "").strip()
            if not ident:
                new_phone = None
            else:
                classified = classify_identifier(ident)
                if not classified or classified[0] != "phone":
                    return None, "invalid_identifier"
                new_phone = classified[1]
        # Le compte doit garder au moins un identifiant de connexion.
        if new_email is None and new_phone is None:
            return None, "identifier_required"
        for column, value in (
            (models.AppUser.email, new_email),
            (models.AppUser.phone, new_phone),
        ):
            if value is None:
                continue
            clash = s.execute(
                select(models.AppUser.id).where(
                    column == value, models.AppUser.id != user_id
                )
            ).first()
            if clash is not None:
                return None, "identifier_taken"
        if email is not _UNSET:
            values["email"] = new_email
        if phone is not _UNSET:
            values["phone"] = new_phone
        if values:
            s.execute(
                update(models.AppUser)
                .where(models.AppUser.id == user_id)
                .values(**values)
            )
        refreshed = s.execute(
            select(models.AppUser).where(models.AppUser.id == user_id)
        ).scalars().first()
        return _user_dict(refreshed), None


def change_password(user_id: uuid.UUID, current_password: str | None, new_password: str) -> str | None:
    """Returns None on success, else 'not_found' | 'wrong_password' | 'weak_password'."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        row = s.execute(
            select(models.AppUser).where(models.AppUser.id == user_id)
        ).scalars().first()
        if row is None:
            return "not_found"
        error = _check_current_password(row, current_password)
        if error:
            return error
        if len(new_password or "") < PASSWORD_MIN_LENGTH:
            return "weak_password"
        row.password_hash = hash_password(new_password)
    return None


def _sniff_image(data: bytes) -> str | None:
    """File extension for JPEG/PNG/WebP from magic bytes (None otherwise)."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"\x89PNG":
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def save_avatar(user_id: uuid.UUID, data: bytes) -> str | None:
    """Store the profile photo. Returns None or 'too_large' | 'invalid_image'
    | 'not_found'."""
    if len(data) > MAX_AVATAR_BYTES:
        return "too_large"
    ext = _sniff_image(data)
    if ext is None:
        return "invalid_image"
    db_migrate.ensure_schema()
    filename = f"{user_id}{ext}"
    with db_engine.session_scope() as s:
        old = s.execute(
            select(models.AppUser.photo_path).where(models.AppUser.id == user_id)
        ).scalar_one_or_none()
        res = s.execute(
            update(models.AppUser)
            .where(models.AppUser.id == user_id)
            .values(photo_path=filename)
        )
        if not res.rowcount:
            return "not_found"
    if old and old != filename:
        (AVATAR_DIR / old).unlink(missing_ok=True)
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    (AVATAR_DIR / filename).write_bytes(data)
    return None


def delete_avatar(user_id: uuid.UUID) -> None:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        old = s.execute(
            select(models.AppUser.photo_path).where(models.AppUser.id == user_id)
        ).scalar_one_or_none()
        s.execute(
            update(models.AppUser)
            .where(models.AppUser.id == user_id)
            .values(photo_path=None)
        )
    if old:
        (AVATAR_DIR / old).unlink(missing_ok=True)


def avatar_file(user_id: uuid.UUID) -> Path | None:
    """Stored photo path for the user (None when absent/missing on disk)."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        name = s.execute(
            select(models.AppUser.photo_path).where(models.AppUser.id == user_id)
        ).scalar_one_or_none()
    if not name:
        return None
    path = AVATAR_DIR / name
    return path if path.is_file() else None


# --- Devices (FCM push tokens) -------------------------------------------------

def register_device(user_id: uuid.UUID, fcm_token: str, platform: str) -> None:
    """Upsert a device token; a token is reassigned when it moves between users."""
    db_migrate.ensure_schema()
    platform = platform if platform in ("android", "ios") else "android"
    with db_engine.session_scope() as s:
        existing = s.execute(
            select(models.Device).where(models.Device.fcm_token == fcm_token)
        ).scalars().first()
        if existing is not None:
            existing.user_id = user_id
            existing.platform = platform
            existing.updated_at = _utcnow()
            return
        s.add(models.Device(user_id=user_id, fcm_token=fcm_token, platform=platform))


def remove_device(fcm_token: str) -> bool:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        res = s.execute(delete(models.Device).where(models.Device.fcm_token == fcm_token))
        return bool(res.rowcount)


def devices_for_principal(principal_id: int) -> list[dict[str, Any]]:
    """FCM tokens of every app user linked to this principal id (usually one)."""
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        rows = s.execute(
            select(models.Device.fcm_token, models.Device.platform)
            .join(models.AppUser, models.AppUser.id == models.Device.user_id)
            .where(models.AppUser.principal_id == principal_id)
        ).mappings().all()
        return [dict(r) for r in rows]
