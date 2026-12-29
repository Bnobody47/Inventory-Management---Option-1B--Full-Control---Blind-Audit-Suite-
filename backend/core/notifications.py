import logging
from typing import Any

import requests
from django.conf import settings

from .models import AuditLog, NotificationLog, User

logger = logging.getLogger("inventory.notifications")


def get_client_ip(request) -> str | None:
    if not request:
        return None
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def write_audit_log(
    *,
    user: User | None,
    action: str,
    model_name: str,
    object_id: Any,
    payload: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Append an immutable AuditLog entry."""
    return AuditLog.objects.create(
        user=user,
        action=action,
        model_name=model_name,
        object_id=str(object_id),
        payload_json=payload or {},
        ip_address=ip_address,
    )


def send_telegram_alert(chat_id: str, text: str) -> bool:
    """Send a Telegram message when TELEGRAM_BOT_TOKEN is configured; returns True on HTTP 200."""
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
        if resp.status_code == 200:
            return True
        logger.warning(
            "Telegram API returned non-200 status=%s body=%s",
            resp.status_code,
            resp.text[:300],
        )
        return False
    except requests.RequestException as exc:
        logger.warning("Telegram delivery failed, falling back to log: %s", exc)
        return False


def dispatch_notification(
    *,
    title: str,
    message: str,
    severity: str = NotificationLog.Severity.INFO,
    recipient_id: int | None = None,
    recipient_role: str = "",
    metadata: dict[str, Any] | None = None,
) -> list[NotificationLog]:
    """
    Dispatch notification via Telegram if configured and chat_id is present,
    gracefully falling back to structured console and database NotificationLog records.
    """
    meta = metadata or {}
    targets: list[User] = []

    if recipient_id:
        user = User.objects.filter(pk=recipient_id, is_active=True).first()
        if user:
            targets = [user]
    elif recipient_role:
        roles = [r.strip() for r in recipient_role.split(",") if r.strip()]
        targets = list(User.objects.filter(role__in=roles, is_active=True))

    logs: list[NotificationLog] = []
    token_configured = bool(getattr(settings, "TELEGRAM_BOT_TOKEN", ""))
    default_chat_id = getattr(settings, "TELEGRAM_DEFAULT_CHAT_ID", "")

    if not targets:
        text = f"[{severity}] {title}\n{message}"
        delivered = send_telegram_alert(default_chat_id, text) if token_configured and default_chat_id else False
        channel = NotificationLog.Channel.TELEGRAM if delivered else NotificationLog.Channel.LOG
        logger.info("NOTIFICATION [%s] role=%s title=%s | %s", channel, recipient_role, title, message)
        logs.append(
            NotificationLog.objects.create(
                recipient=None,
                recipient_role=recipient_role,
                channel=channel,
                severity=severity,
                title=title,
                message=message,
                metadata=meta,
                delivered=delivered,
            )
        )
        return logs

    for user in targets:
        chat_id = user.telegram_chat_id or default_chat_id
        text = f"[{severity}] {title}\n{message}"
        delivered = send_telegram_alert(chat_id, text) if token_configured and chat_id else False
        channel = NotificationLog.Channel.TELEGRAM if delivered else NotificationLog.Channel.LOG
        logger.info(
            "NOTIFICATION [%s] to=%s (%s) title=%s | %s",
            channel,
            user.username,
            user.role,
            title,
            message,
        )
        logs.append(
            NotificationLog.objects.create(
                recipient=user,
                recipient_role=recipient_role or user.role,
                channel=channel,
                severity=severity,
                title=title,
                message=message,
                metadata=meta,
                delivered=delivered,
            )
        )
    return logs
