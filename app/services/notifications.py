"""Persistent in-app notification inbox for mobile users.

Every notification sent through `app.services.notify.notify_user` (price/rich
alerts, market digests, system notices) is stored here FIRST, so users always
have a reliable notification history inside the app even when FCM push is not
configured on the server or the user has no push-capable device registered.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select, update

from app.db import engine as db_engine
from app.db import migrate as db_migrate
from app.db import models

logger = logging.getLogger(__name__)

_MAX_ROWS_PER_USER = 500


def _kind_from_title(push_title: str | None) -> str:
    t = (push_title or "").lower()
    if "alerte" in t:
        return "alert"
    if "digest" in t or "bilan" in t or "revue" in t:
        return "digest"
    return "system"


def _extract_symbol(text: str) -> str | None:
    try:
        from app.utils.brvm_companies import get_valid_symbols

        valid = get_valid_symbols() or set()
    except Exception:
        return None
    for tok in re.findall(r"\b[A-Z0-9]{2,8}(?:\.[A-Z0-9]+)?\b", (text or "").upper()):
        if tok in valid:
            return tok
    return None


def record_notification(principal_id: int, title: str, body: str, *, kind: str | None = None, symbol: str | None = None) -> None:
    """Best-effort insert of one notification into the user's inbox. Never raises."""
    try:
        db_migrate.ensure_schema()
        sym = symbol or _extract_symbol(body)
        row = models.Notification(
            telegram_id=int(principal_id),
            kind=(kind or _kind_from_title(title))[:20],
            title=(title or "Kora Bourse")[:160],
            body=str(body or "")[:4000],
            symbol=sym,
            is_read=0,
        )
        with db_engine.session_scope() as s:
            s.add(row)
            # Bound storage per user: prune oldest rows beyond _MAX_ROWS_PER_USER.
            count = int(s.execute(
                select(func.count()).select_from(models.Notification).where(
                    models.Notification.telegram_id == int(principal_id)
                )
            ).scalar_one() or 0)
            if count > _MAX_ROWS_PER_USER:
                keep_ids = s.execute(
                    select(models.Notification.id)
                    .where(models.Notification.telegram_id == int(principal_id))
                    .order_by(models.Notification.id.desc())
                    .limit(_MAX_ROWS_PER_USER)
                ).scalars().all()
                s.execute(
                    delete(models.Notification).where(
                        models.Notification.telegram_id == int(principal_id),
                        models.Notification.id.not_in(keep_ids),
                    )
                )
    except Exception as e:
        logger.warning("Failed to record inbox notification for principal %s: %s", principal_id, e)


def _row_to_dict(r: models.Notification) -> dict[str, Any]:
    created = r.created_at.isoformat() if getattr(r, "created_at", None) is not None else ""
    return {
        "id": r.id,
        "kind": r.kind or "alert",
        "title": r.title or "",
        "body": r.body or "",
        "symbol": r.symbol,
        "is_read": bool(r.is_read),
        "created_at": created,
    }


def list_notifications(principal_id: int, limit: int = 50, unread_only: bool = False) -> dict[str, Any]:
    db_migrate.ensure_schema()
    limit = max(1, min(200, int(limit)))
    with db_engine.session_scope() as s:
        stmt = select(models.Notification).where(models.Notification.telegram_id == principal_id)
        if unread_only:
            stmt = stmt.where(models.Notification.is_read == 0)
        rows = s.execute(stmt.order_by(models.Notification.id.desc()).limit(limit)).scalars().all()
        unread = int(s.execute(
            select(func.count()).select_from(models.Notification).where(
                models.Notification.telegram_id == principal_id,
                models.Notification.is_read == 0,
            )
        ).scalar_one() or 0)
    return {"items": [_row_to_dict(r) for r in rows], "unread_count": unread}


def mark_read(principal_id: int, ids: list[int] | None = None, mark_all: bool = True) -> dict[str, Any]:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        if mark_all or not ids:
            s.execute(
                update(models.Notification)
                .where(models.Notification.telegram_id == principal_id, models.Notification.is_read == 0)
                .values(is_read=1)
            )
        else:
            s.execute(
                update(models.Notification)
                .where(
                    models.Notification.telegram_id == principal_id,
                    models.Notification.id.in_([int(i) for i in ids[:500]]),
                )
                .values(is_read=1)
            )
        unread = int(s.execute(
            select(func.count()).select_from(models.Notification).where(
                models.Notification.telegram_id == principal_id,
                models.Notification.is_read == 0,
            )
        ).scalar_one() or 0)
    return {"unread_count": unread}


def delete_notification(principal_id: int, notification_id: int) -> bool:
    db_migrate.ensure_schema()
    with db_engine.session_scope() as s:
        res = s.execute(
            delete(models.Notification).where(
                models.Notification.id == int(notification_id),
                models.Notification.telegram_id == principal_id,
            )
        )
        return bool(res.rowcount)
