import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from core.models import NotificationLog, User
from core.notifications import dispatch_notification

logger = logging.getLogger("inventory.tasks")


@shared_task(name="inventory.tasks.send_notification_alert")
def send_notification_alert(
    *,
    title: str,
    message: str,
    severity: str = NotificationLog.Severity.INFO,
    recipient_id: int | None = None,
    recipient_role: str = "",
    metadata: dict | None = None,
) -> int:
    """Async notification dispatcher (Telegram when configured, structured console/DB fallback)."""
    logs = dispatch_notification(
        title=title,
        message=message,
        severity=severity,
        recipient_id=recipient_id,
        recipient_role=recipient_role,
        metadata=metadata or {},
    )
    return len(logs)


@shared_task(name="inventory.tasks.check_stale_handoffs")
def check_stale_handoffs() -> int:
    """Hourly job finding PENDING_HANDOFF records older than 24h and alerting INVENTORY_MANAGER."""
    from .models import StockHandoff

    cutoff = timezone.now() - timedelta(hours=24)
    stale = list(
        StockHandoff.objects.select_related("warehouse", "item", "receiver")
        .filter(status=StockHandoff.Status.PENDING_HANDOFF, created_at__lt=cutoff)
        .order_by("created_at")
    )
    if not stale:
        logger.info("check_stale_handoffs: 0 stale handoffs found.")
        return 0

    lines = [
        f"- {h.gin_number} | {h.warehouse.code} | {h.item.sku} ({h.issued_base_qty} {h.item.base_uom}) -> {h.receiver.username}"
        for h in stale[:20]
    ]
    dispatch_notification(
        title=f"Stale Handoffs Alert ({len(stale)} pending > 24h)",
        message="Pending handoffs awaiting Site Engineer confirmation for >24 hours:\n" + "\n".join(lines),
        severity=NotificationLog.Severity.WARNING,
        recipient_role=User.Role.INVENTORY_MANAGER,
        metadata={"stale_count": len(stale), "gin_numbers": [h.gin_number for h in stale]},
    )
    return len(stale)


@shared_task(name="inventory.tasks.generate_weekly_blind_counts")
def generate_weekly_blind_counts() -> int:
    """Weekly Monday 08:00 job auto-creating blind cycle count sessions for active warehouses."""
    from .models import CycleCountSession, Warehouse
    from .services import create_blind_cycle_count

    auditor = User.objects.filter(role=User.Role.AUDITOR, is_active=True).order_by("id").first()
    if not auditor:
        logger.warning("generate_weekly_blind_counts: No active AUDITOR user found; skipping.")
        return 0

    created_count = 0
    for warehouse in Warehouse.objects.filter(is_active=True):
        has_open = CycleCountSession.objects.filter(
            warehouse=warehouse, status=CycleCountSession.Status.OPEN
        ).exists()
        if has_open:
            continue
        session = create_blind_cycle_count(warehouse=warehouse, auditor=auditor, max_items=12)
        if session.lines.exists():
            created_count += 1
    logger.info("generate_weekly_blind_counts: Created %d blind cycle count sessions.", created_count)
    return created_count
