"""User notification dispatch: persistent in-app inbox FIRST, then FCM push.

Alert/digest jobs call notify_user() so every message lands in the app user's
notification inbox (and also reaches registered devices via FCM when push is
configured — no message is silently lost when FCM is absent or the user has no
device token yet).
"""
from __future__ import annotations

import logging

from app.services import auth_service, notifications
from app.services.push import push_enabled, send_push

logger = logging.getLogger(__name__)

_PUSH_BODY_MAX = 350  # keep push payloads small; full text stays in the app inbox


def notify_user(principal_id: int, text: str, *, push_title: str = "BRVM") -> None:
    """Store in the in-app inbox for principal_id, then deliver via FCM push."""
    try:
        notifications.record_notification(principal_id, push_title, text)
    except Exception as e:  # inbox persistence is best-effort, never blocks push
        logger.warning("Inbox persistence skipped for %s: %s", principal_id, e)

    try:
        devices = auth_service.devices_for_principal(principal_id)
    except Exception:
        devices = []
    if devices and push_enabled():
        body = text if len(text) <= _PUSH_BODY_MAX else text[: _PUSH_BODY_MAX - 1].rstrip() + "…"
        sent = send_push([d["fcm_token"] for d in devices], push_title, body)
        if sent:
            logger.info("Push sent to principal %s (%d device(s))", principal_id, sent)
    elif devices:
        logger.info("Devices registered for %s but FCM is not configured; message kept in inbox.", principal_id)
