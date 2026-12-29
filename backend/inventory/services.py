import secrets
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Iterable

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from core.models import NotificationLog, User
from core.notifications import write_audit_log
from core.permissions import MANAGER_ROLES, OPERATIONAL_ROLES

from .models import (
    CycleCountLine,
    CycleCountSession,
    DocumentSequence,
    GoodsReceipt,
    GoodsReceiptItem,
    Item,
    ItemUOMConversion,
    StockBalance,
    StockHandoff,
    StockLedger,
    Warehouse,
)
from .tasks import send_notification_alert

QTY_QUANT = Decimal("0.0001")
PCT_QUANT = Decimal("0.0001")


def _quantize_qty(val: Decimal) -> Decimal:
    return val.quantize(QTY_QUANT, rounding=ROUND_HALF_UP)


def _to_decimal(value, field_name: str = "value") -> Decimal:
    if isinstance(value, Decimal):
        dec = value
    elif value is None or isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a valid decimal number.")
    else:
        try:
            dec = Decimal(str(value).strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError(f"Invalid decimal for {field_name}: '{value}'.") from exc
    if not dec.is_finite():
        raise ValidationError(f"{field_name} must be finite.")
    return dec


def _queue_notification(**kwargs) -> None:
    """Queue notification task safely after commit (or immediately in eager test mode)."""
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        send_notification_alert.delay(**kwargs)
    else:
        transaction.on_commit(lambda: send_notification_alert.delay(**kwargs))


def _require_role(user: User, allowed: set[str], action_label: str) -> None:
    if not user or not user.is_authenticated:
        raise PermissionDenied("Authentication required.")
    if user.is_superuser or user.role == User.Role.ADMIN:
        return
    if user.role not in allowed:
        raise PermissionDenied(f"Role '{user.role}' is not permitted to {action_label}.")


def generate_document_number(prefix: str) -> str:
    """Generate a unique sequential document number under an atomic row lock."""
    year = timezone.now().year
    prefix_clean = prefix.strip().upper()
    try:
        seq = DocumentSequence.objects.select_for_update().get(prefix=prefix_clean, year=year)
    except DocumentSequence.DoesNotExist:
        try:
            with transaction.atomic():
                DocumentSequence.objects.create(prefix=prefix_clean, year=year, last_number=0)
        except IntegrityError:
            pass
        seq = DocumentSequence.objects.select_for_update().get(prefix=prefix_clean, year=year)

    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"{prefix_clean}-{year}-{seq.last_number:04d}"


def _get_locked_stock_balance(warehouse: Warehouse, item: Item) -> StockBalance:
    """Acquire a FOR UPDATE lock on StockBalance, creating it safely if absent."""
    try:
        return StockBalance.objects.select_for_update().get(warehouse=warehouse, item=item)
    except StockBalance.DoesNotExist:
        try:
            with transaction.atomic():
                StockBalance.objects.create(warehouse=warehouse, item=item)
        except IntegrityError:
            pass
        return StockBalance.objects.select_for_update().get(warehouse=warehouse, item=item)


def convert_to_base_uom(item: Item, qty, uom: str) -> Decimal:
    """
    Deterministically convert qty in `uom` into `item.base_uom`.
    Raises ValidationError if qty <= 0 or uom is not base_uom / ItemUOMConversion.
    """
    dec_qty = _to_decimal(qty, "qty")
    if dec_qty <= 0:
        raise ValidationError("Quantity must be greater than zero.")

    uom_norm = (uom or "").strip().lower()
    if not uom_norm:
        raise ValidationError("UOM is required.")

    if uom_norm == item.base_uom.strip().lower():
        return _quantize_qty(dec_qty)

    conversion = ItemUOMConversion.objects.filter(item=item, from_uom=uom_norm).first()
    if conversion is None:
        raise ValidationError(
            f"UOM '{uom}' is not valid for SKU {item.sku}. "
            f"Allowed UOM is '{item.base_uom}' or a registered conversion."
        )
    return _quantize_qty(dec_qty * conversion.multiplier_to_base)


def _check_and_alert_low_stock(balance: StockBalance) -> None:
    available = balance.on_hand_qty - balance.reserved_qty
    if available <= balance.item.reorder_level:
        _queue_notification(
            title=f"Low Stock Alert: {balance.item.sku} @ {balance.warehouse.code}",
            message=(
                f"{balance.item.name} ({balance.item.sku}) in {balance.warehouse.name} "
                f"is at {available} {balance.item.base_uom} available "
                f"(reorder level: {balance.item.reorder_level} {balance.item.base_uom})."
            ),
            severity=NotificationLog.Severity.WARNING,
            recipient_role=f"{User.Role.INVENTORY_MANAGER},{User.Role.DIRECTOR}",
            metadata={
                "warehouse_code": balance.warehouse.code,
                "sku": balance.item.sku,
                "available_qty": str(available),
                "reorder_level": str(balance.item.reorder_level),
            },
        )


@transaction.atomic
def record_goods_receipt(
    user: User,
    warehouse: Warehouse,
    supplier_name: str,
    delivery_note_ref: str,
    items_payload: list[dict],
    notes: str = "",
    ip_address: str | None = None,
) -> GoodsReceipt:
    """
    Record an incoming Goods Receipt Note (GRN), convert quantities to base UOM,
    recalculate moving average cost under row lock, increment StockBalance.on_hand_qty,
    and append StockLedger (IN) entries.
    """
    _require_role(user, OPERATIONAL_ROLES, "record goods receipts")

    if not warehouse.is_active:
        raise ValidationError("Cannot receive stock into an inactive warehouse.")
    if not supplier_name or not supplier_name.strip():
        raise ValidationError("Supplier name is required.")
    if not delivery_note_ref or not delivery_note_ref.strip():
        raise ValidationError("Delivery note reference is required.")
    if not items_payload:
        raise ValidationError("At least one item line is required for a GRN.")

    # Resolve items up-front and sort item IDs to guarantee deadlock-free row locking
    resolved_lines = []
    item_ids = set()
    for idx, raw_line in enumerate(items_payload):
        item_obj = raw_line.get("item")
        if item_obj is None:
            item_id = raw_line.get("item_id")
            item_obj = Item.objects.filter(pk=item_id).first()
        if item_obj is None:
            raise ValidationError(f"Line {idx + 1}: Item not found.")
        if not item_obj.is_active:
            raise ValidationError(f"Line {idx + 1}: Item {item_obj.sku} is inactive.")

        entered_qty = _to_decimal(raw_line.get("entered_qty", raw_line.get("qty")), "entered_qty")
        entered_uom = (raw_line.get("entered_uom") or raw_line.get("uom") or "").strip().lower()
        base_qty = convert_to_base_uom(item_obj, entered_qty, entered_uom)

        unit_cost = _to_decimal(
            raw_line.get("unit_cost_excl_vat", raw_line.get("unit_cost")),
            "unit_cost_excl_vat",
        )
        if unit_cost < 0:
            raise ValidationError("unit_cost_excl_vat cannot be negative.")

        vat_rate = _to_decimal(raw_line.get("vat_rate", Decimal("0.1500")), "vat_rate")
        if vat_rate < 0:
            raise ValidationError("vat_rate cannot be negative.")

        resolved_lines.append(
            {
                "item": item_obj,
                "entered_qty": _quantize_qty(entered_qty),
                "entered_uom": entered_uom,
                "base_qty": base_qty,
                "unit_cost_excl_vat": _quantize_qty(unit_cost),
                "vat_rate": vat_rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
            }
        )
        item_ids.add(item_obj.id)

    # Lock all affected StockBalance rows in deterministic item_id order
    locked_balances: dict[int, StockBalance] = {}
    for item_id in sorted(item_ids):
        item_ref = next(line["item"] for line in resolved_lines if line["item"].id == item_id)
        locked_balances[item_id] = _get_locked_stock_balance(warehouse, item_ref)

    grn_number = generate_document_number("GRN")
    receipt = GoodsReceipt.objects.create(
        grn_number=grn_number,
        warehouse=warehouse,
        supplier_name=supplier_name.strip(),
        delivery_note_ref=delivery_note_ref.strip(),
        received_by=user,
        notes=(notes or "").strip(),
    )

    line_summaries = []
    for line in resolved_lines:
        item_obj = line["item"]
        base_qty = line["base_qty"]
        new_unit_cost = line["unit_cost_excl_vat"]

        GoodsReceiptItem.objects.create(
            receipt=receipt,
            item=item_obj,
            entered_qty=line["entered_qty"],
            entered_uom=line["entered_uom"],
            base_qty=base_qty,
            unit_cost_excl_vat=new_unit_cost,
            vat_rate=line["vat_rate"],
        )

        balance = locked_balances[item_obj.id]
        old_qty = balance.on_hand_qty
        old_cost = balance.moving_avg_cost
        total_new_qty = old_qty + base_qty

        if total_new_qty > 0:
            new_avg = ((old_qty * old_cost) + (base_qty * new_unit_cost)) / total_new_qty
            balance.moving_avg_cost = _quantize_qty(new_avg)
        balance.on_hand_qty = _quantize_qty(total_new_qty)
        balance.save(update_fields=["on_hand_qty", "moving_avg_cost", "updated_at"])

        total_cost = _quantize_qty(base_qty * new_unit_cost)
        StockLedger.objects.create(
            document_number=grn_number,
            warehouse=warehouse,
            item=item_obj,
            movement_type=StockLedger.MovementType.IN,
            entered_qty=line["entered_qty"],
            entered_uom=line["entered_uom"],
            base_qty=base_qty,
            unit_cost=new_unit_cost,
            total_cost=total_cost,
            balance_after=balance.on_hand_qty,
            reference_type=StockLedger.ReferenceType.GRN,
            reference_id=str(receipt.id),
            reason_code="GRN_RECEIPT",
            notes=receipt.notes or f"Supplier: {receipt.supplier_name} | Ref: {receipt.delivery_note_ref}",
            created_by=user,
        )
        line_summaries.append(
            {
                "sku": item_obj.sku,
                "base_qty": str(base_qty),
                "unit_cost": str(new_unit_cost),
                "moving_avg_cost_after": str(balance.moving_avg_cost),
            }
        )

    write_audit_log(
        user=user,
        action="GOODS_RECEIPT_RECORDED",
        model_name="GoodsReceipt",
        object_id=str(receipt.id),
        payload={
            "grn_number": grn_number,
            "warehouse": warehouse.code,
            "supplier_name": receipt.supplier_name,
            "delivery_note_ref": receipt.delivery_note_ref,
            "lines": line_summaries,
        },
        ip_address=ip_address,
    )
    return receipt


@transaction.atomic
def create_handoff(
    storekeeper: User,
    receiver: User,
    warehouse: Warehouse,
    item: Item,
    qty,
    uom: str,
    project_code: str = "",
    boq_line_code: str = "",
    ip_address: str | None = None,
) -> StockHandoff:
    """
    Step 1 of Two-Party Handoff: Reserve available stock and generate GIN + QR token.
    Does NOT deduct on_hand_qty until receiver confirms.
    """
    _require_role(storekeeper, OPERATIONAL_ROLES, "issue stock handoffs")

    if not receiver or not receiver.is_active or receiver.role != User.Role.SITE_ENGINEER:
        raise ValidationError("Receiving user must be an active Site Engineer.")
    if not warehouse.is_active:
        raise ValidationError("Cannot issue stock from an inactive warehouse.")
    if not item.is_active:
        raise ValidationError(f"Item {item.sku} is inactive.")

    entered_qty = _quantize_qty(_to_decimal(qty, "qty"))
    entered_uom = (uom or "").strip().lower()
    base_qty = convert_to_base_uom(item, entered_qty, entered_uom)

    balance = _get_locked_stock_balance(warehouse, item)
    available = balance.on_hand_qty - balance.reserved_qty
    if base_qty > available:
        raise ValidationError(
            f"Insufficient available stock for {item.sku} in {warehouse.code}: "
            f"requested {base_qty} {item.base_uom}, available {available} {item.base_uom}."
        )

    balance.reserved_qty = _quantize_qty(balance.reserved_qty + base_qty)
    balance.save(update_fields=["reserved_qty", "updated_at"])

    gin_number = generate_document_number("GIN")
    token = secrets.token_urlsafe(32)
    proj = (project_code or "").strip() or None
    boq = (boq_line_code or "").strip() or None

    handoff = StockHandoff.objects.create(
        gin_number=gin_number,
        verification_token=token,
        warehouse=warehouse,
        item=item,
        entered_qty=entered_qty,
        entered_uom=entered_uom,
        issued_base_qty=base_qty,
        project_code=proj,
        boq_line_code=boq,
        storekeeper=storekeeper,
        receiver=receiver,
        status=StockHandoff.Status.PENDING_HANDOFF,
    )

    write_audit_log(
        user=storekeeper,
        action="HANDOFF_CREATED",
        model_name="StockHandoff",
        object_id=str(handoff.id),
        payload={
            "gin_number": gin_number,
            "warehouse": warehouse.code,
            "sku": item.sku,
            "issued_base_qty": str(base_qty),
            "receiver": receiver.username,
            "project_code": proj,
            "boq_line_code": boq,
        },
        ip_address=ip_address,
    )

    _queue_notification(
        title=f"Pending Handoff {gin_number}: {item.sku}",
        message=(
            f"{storekeeper.username} issued {base_qty} {item.base_uom} of {item.name} ({item.sku}) "
            f"from {warehouse.name}. Please confirm or dispute physical receipt."
        ),
        severity=NotificationLog.Severity.INFO,
        recipient_id=receiver.id,
        metadata={"handoff_id": str(handoff.id), "gin_number": gin_number},
    )
    return handoff


@transaction.atomic
def confirm_handoff(
    handoff_id,
    confirming_user: User,
    verification_token: str | None = None,
    ip_address: str | None = None,
) -> StockHandoff:
    """
    Step 2A of Two-Party Handoff: Assigned Site Engineer confirms exact receipt.
    Deducts reserved_qty and on_hand_qty, writes StockLedger (OUT), and checks reorder threshold.
    """
    try:
        handoff = (
            StockHandoff.objects.select_for_update()
            .select_related("warehouse", "item", "storekeeper", "receiver")
            .get(pk=handoff_id)
        )
    except StockHandoff.DoesNotExist as exc:
        raise ValidationError("StockHandoff not found.") from exc

    if handoff.status != StockHandoff.Status.PENDING_HANDOFF:
        raise ValidationError(f"Handoff {handoff.gin_number} cannot be confirmed in status '{handoff.status}'.")

    if not confirming_user or confirming_user.id != handoff.receiver_id:
        raise PermissionDenied("Only the designated receiving Site Engineer can confirm this handoff.")

    if verification_token is not None and verification_token.strip() != "":
        if not secrets.compare_digest(verification_token.strip(), handoff.verification_token):
            raise ValidationError("QR verification token does not match this handoff.")

    balance = _get_locked_stock_balance(handoff.warehouse, handoff.item)
    if balance.reserved_qty < handoff.issued_base_qty or balance.on_hand_qty < handoff.issued_base_qty:
        raise ValidationError("Stock balance state inconsistent with handoff reservation.")

    balance.reserved_qty = _quantize_qty(balance.reserved_qty - handoff.issued_base_qty)
    balance.on_hand_qty = _quantize_qty(balance.on_hand_qty - handoff.issued_base_qty)
    balance.save(update_fields=["reserved_qty", "on_hand_qty", "updated_at"])

    unit_cost = balance.moving_avg_cost
    total_cost = _quantize_qty(handoff.issued_base_qty * unit_cost)

    StockLedger.objects.create(
        document_number=handoff.gin_number,
        warehouse=handoff.warehouse,
        item=handoff.item,
        movement_type=StockLedger.MovementType.OUT,
        entered_qty=handoff.entered_qty,
        entered_uom=handoff.entered_uom,
        base_qty=-handoff.issued_base_qty,
        unit_cost=unit_cost,
        total_cost=total_cost,
        balance_after=balance.on_hand_qty,
        project_code=handoff.project_code,
        boq_line_code=handoff.boq_line_code,
        reference_type=StockLedger.ReferenceType.HANDOFF,
        reference_id=str(handoff.id),
        reason_code="HANDOFF_CONFIRMED",
        notes=f"Confirmed by {confirming_user.username}",
        created_by=handoff.storekeeper,
        confirmed_by=confirming_user,
    )

    handoff.status = StockHandoff.Status.CONFIRMED
    handoff.confirmed_base_qty = handoff.issued_base_qty
    handoff.resolved_by = confirming_user
    handoff.resolved_at = timezone.now()
    handoff.save(
        update_fields=["status", "confirmed_base_qty", "resolved_by", "resolved_at"]
    )

    write_audit_log(
        user=confirming_user,
        action="HANDOFF_CONFIRMED",
        model_name="StockHandoff",
        object_id=str(handoff.id),
        payload={
            "gin_number": handoff.gin_number,
            "confirmed_base_qty": str(handoff.confirmed_base_qty),
            "qr_verified": bool(verification_token),
            "balance_after": str(balance.on_hand_qty),
        },
        ip_address=ip_address,
    )

    _check_and_alert_low_stock(balance)
    return handoff


@transaction.atomic
def dispute_handoff(
    handoff_id,
    confirming_user: User,
    actual_received_qty,
    notes: str,
    ip_address: str | None = None,
) -> StockHandoff:
    """
    Step 2B of Two-Party Handoff: Receiving Site Engineer flags discrepancy.
    Reservation remains frozen until an Inventory Manager resolves the dispute.
    """
    try:
        handoff = (
            StockHandoff.objects.select_for_update()
            .select_related("warehouse", "item", "storekeeper", "receiver")
            .get(pk=handoff_id)
        )
    except StockHandoff.DoesNotExist as exc:
        raise ValidationError("StockHandoff not found.") from exc

    if handoff.status != StockHandoff.Status.PENDING_HANDOFF:
        raise ValidationError(f"Handoff {handoff.gin_number} cannot be disputed in status '{handoff.status}'.")

    if not confirming_user or confirming_user.id != handoff.receiver_id:
        raise PermissionDenied("Only the designated receiving Site Engineer can dispute this handoff.")

    actual_qty = _quantize_qty(_to_decimal(actual_received_qty, "actual_received_qty"))
    if actual_qty < 0:
        raise ValidationError("actual_received_qty cannot be negative.")
    clean_notes = (notes or "").strip()
    if not clean_notes:
        raise ValidationError("Dispute notes explaining the discrepancy are required.")

    handoff.status = StockHandoff.Status.DISPUTED
    handoff.confirmed_base_qty = actual_qty
    handoff.dispute_notes = clean_notes
    handoff.save(update_fields=["status", "confirmed_base_qty", "dispute_notes"])

    write_audit_log(
        user=confirming_user,
        action="HANDOFF_DISPUTED",
        model_name="StockHandoff",
        object_id=str(handoff.id),
        payload={
            "gin_number": handoff.gin_number,
            "issued_base_qty": str(handoff.issued_base_qty),
            "actual_received_qty": str(actual_qty),
            "dispute_notes": clean_notes,
        },
        ip_address=ip_address,
    )

    _queue_notification(
        title=f"URGENT Handoff Dispute: {handoff.gin_number}",
        message=(
            f"Site Engineer {confirming_user.username} disputed {handoff.gin_number} "
            f"({handoff.item.sku} @ {handoff.warehouse.code}). "
            f"Issued: {handoff.issued_base_qty} {handoff.item.base_uom}, "
            f"Reported Actual: {actual_qty} {handoff.item.base_uom}. Reason: {clean_notes}"
        ),
        severity=NotificationLog.Severity.URGENT,
        recipient_role=f"{User.Role.INVENTORY_MANAGER},{User.Role.DIRECTOR}",
        metadata={"handoff_id": str(handoff.id), "gin_number": handoff.gin_number},
    )
    return handoff


@transaction.atomic
def cancel_handoff(
    handoff_id,
    actor: User,
    reason: str,
    ip_address: str | None = None,
) -> StockHandoff:
    """Cancel a PENDING_HANDOFF and release its reserved stock cleanly."""
    try:
        handoff = (
            StockHandoff.objects.select_for_update()
            .select_related("warehouse", "item", "storekeeper", "receiver")
            .get(pk=handoff_id)
        )
    except StockHandoff.DoesNotExist as exc:
        raise ValidationError("StockHandoff not found.") from exc

    if handoff.status != StockHandoff.Status.PENDING_HANDOFF:
        raise ValidationError(f"Only PENDING_HANDOFF records can be cancelled (current: {handoff.status}).")

    is_allowed = (
        actor.is_superuser
        or actor.role in MANAGER_ROLES
        or actor.id == handoff.storekeeper_id
    )
    if not is_allowed:
        raise PermissionDenied("Only the issuing storekeeper or a manager can cancel this handoff.")

    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValidationError("Cancellation reason is required.")

    balance = _get_locked_stock_balance(handoff.warehouse, handoff.item)
    balance.reserved_qty = _quantize_qty(max(Decimal("0.0000"), balance.reserved_qty - handoff.issued_base_qty))
    balance.save(update_fields=["reserved_qty", "updated_at"])

    handoff.status = StockHandoff.Status.CANCELLED
    handoff.resolution_notes = clean_reason
    handoff.resolved_by = actor
    handoff.resolved_at = timezone.now()
    handoff.save(update_fields=["status", "resolution_notes", "resolved_by", "resolved_at"])

    write_audit_log(
        user=actor,
        action="HANDOFF_CANCELLED",
        model_name="StockHandoff",
        object_id=str(handoff.id),
        payload={"gin_number": handoff.gin_number, "reason": clean_reason},
        ip_address=ip_address,
    )
    return handoff


@transaction.atomic
def resolve_disputed_handoff(
    handoff_id,
    manager: User,
    resolution_action: str,
    notes: str,
    verified_base_qty=None,
    ip_address: str | None = None,
) -> StockHandoff:
    """
    Resolve a DISPUTED handoff as an Inventory Manager / Director / Admin.
    resolution_action: CANCEL | COMMIT_CONFIRMED | COMMIT_ISSUED | COMMIT_CUSTOM
    """
    _require_role(manager, MANAGER_ROLES, "resolve disputed handoffs")

    try:
        handoff = (
            StockHandoff.objects.select_for_update()
            .select_related("warehouse", "item", "storekeeper", "receiver")
            .get(pk=handoff_id)
        )
    except StockHandoff.DoesNotExist as exc:
        raise ValidationError("StockHandoff not found.") from exc

    if handoff.status != StockHandoff.Status.DISPUTED:
        raise ValidationError(f"Handoff {handoff.gin_number} is not in DISPUTED status.")

    clean_notes = (notes or "").strip()
    if not clean_notes:
        raise ValidationError("Resolution notes are required.")

    action_norm = (resolution_action or "").strip().upper()
    balance = _get_locked_stock_balance(handoff.warehouse, handoff.item)

    if action_norm == "CANCEL":
        balance.reserved_qty = _quantize_qty(max(Decimal("0.0000"), balance.reserved_qty - handoff.issued_base_qty))
        balance.save(update_fields=["reserved_qty", "updated_at"])
        handoff.status = StockHandoff.Status.CANCELLED
        handoff.confirmed_base_qty = Decimal("0.0000")
    else:
        if action_norm == "COMMIT_CONFIRMED":
            commit_qty = handoff.confirmed_base_qty if handoff.confirmed_base_qty is not None else Decimal("0.0000")
        elif action_norm == "COMMIT_ISSUED":
            commit_qty = handoff.issued_base_qty
        elif action_norm == "COMMIT_CUSTOM":
            if verified_base_qty is None:
                raise ValidationError("verified_base_qty is required for COMMIT_CUSTOM.")
            commit_qty = _quantize_qty(_to_decimal(verified_base_qty, "verified_base_qty"))
        else:
            raise ValidationError(
                "Invalid resolution_action. Must be CANCEL, COMMIT_CONFIRMED, COMMIT_ISSUED, or COMMIT_CUSTOM."
            )

        if commit_qty <= 0:
            raise ValidationError("Committed quantity must be positive; use CANCEL to void the handoff.")

        # Release the original reservation and verify remaining available balance covers commit_qty
        new_reserved = max(Decimal("0.0000"), balance.reserved_qty - handoff.issued_base_qty)
        if commit_qty > balance.on_hand_qty - new_reserved:
            raise ValidationError(
                f"Cannot commit {commit_qty} {handoff.item.base_uom}: exceeds unreserved on-hand stock."
            )

        balance.reserved_qty = _quantize_qty(new_reserved)
        balance.on_hand_qty = _quantize_qty(balance.on_hand_qty - commit_qty)
        balance.save(update_fields=["reserved_qty", "on_hand_qty", "updated_at"])

        unit_cost = balance.moving_avg_cost
        StockLedger.objects.create(
            document_number=handoff.gin_number,
            warehouse=handoff.warehouse,
            item=handoff.item,
            movement_type=StockLedger.MovementType.OUT,
            entered_qty=commit_qty,
            entered_uom=handoff.item.base_uom,
            base_qty=-commit_qty,
            unit_cost=unit_cost,
            total_cost=_quantize_qty(commit_qty * unit_cost),
            balance_after=balance.on_hand_qty,
            project_code=handoff.project_code,
            boq_line_code=handoff.boq_line_code,
            reference_type=StockLedger.ReferenceType.HANDOFF,
            reference_id=str(handoff.id),
            reason_code="DISPUTE_RESOLUTION",
            notes=f"[{action_norm}] {clean_notes}",
            created_by=handoff.storekeeper,
            confirmed_by=manager,
        )
        handoff.status = StockHandoff.Status.CONFIRMED
        handoff.confirmed_base_qty = commit_qty
        _check_and_alert_low_stock(balance)

    handoff.resolution_notes = clean_notes
    handoff.resolved_by = manager
    handoff.resolved_at = timezone.now()
    handoff.save(
        update_fields=[
            "status",
            "confirmed_base_qty",
            "resolution_notes",
            "resolved_by",
            "resolved_at",
        ]
    )

    write_audit_log(
        user=manager,
        action="HANDOFF_DISPUTE_RESOLVED",
        model_name="StockHandoff",
        object_id=str(handoff.id),
        payload={
            "gin_number": handoff.gin_number,
            "resolution_action": action_norm,
            "confirmed_base_qty": str(handoff.confirmed_base_qty),
            "notes": clean_notes,
        },
        ip_address=ip_address,
    )
    return handoff


@transaction.atomic
def create_blind_cycle_count(
    warehouse: Warehouse,
    auditor: User,
    max_items: int = 12,
    tolerance_pct: Decimal = Decimal("1.00"),
    actor: User | None = None,
    item_ids: Iterable[int] | None = None,
    ip_address: str | None = None,
) -> CycleCountSession:
    """
    Create an OPEN blind cycle count session prioritizing high-value and recently moved SKUs.
    expected_base_qty is NOT populated or exposed while OPEN.
    """
    if not warehouse.is_active:
        raise ValidationError("Cannot create cycle count for an inactive warehouse.")
    if not auditor or not auditor.is_active or auditor.role != User.Role.AUDITOR:
        raise ValidationError("Assigned auditor must be an active user with role AUDITOR.")
    if actor is not None:
        _require_role(actor, MANAGER_ROLES, "create blind cycle counts")

    tol = _to_decimal(tolerance_pct, "tolerance_pct")
    if tol < 0:
        raise ValidationError("tolerance_pct cannot be negative.")

    if item_ids:
        selected_items = list(Item.objects.filter(id__in=list(item_ids), is_active=True).order_by("sku"))
    else:
        limit = max(1, int(max_items))
        stocked_ids = StockBalance.objects.filter(
            warehouse=warehouse, on_hand_qty__gt=0
        ).values_list("item_id", flat=True)
        moved_ids = StockLedger.objects.filter(warehouse=warehouse).values_list("item_id", flat=True)
        candidate_qs = (
            Item.objects.filter(is_active=True)
            .filter(Q(id__in=stocked_ids) | Q(id__in=moved_ids))
            .annotate(
                last_moved_at=Max(
                    "ledger_entries__created_at",
                    filter=Q(ledger_entries__warehouse=warehouse),
                )
            )
            .order_by("-is_high_value", F("last_moved_at").desc(nulls_last=True), "sku")
        )
        selected_items = list(candidate_qs[:limit])
        if len(selected_items) < limit:
            existing_ids = {i.id for i in selected_items}
            extra = list(
                Item.objects.filter(is_active=True)
                .exclude(id__in=existing_ids)
                .order_by("-is_high_value", "sku")[: limit - len(selected_items)]
            )
            selected_items.extend(extra)

    if not selected_items:
        raise ValidationError("No active items available to include in blind cycle count.")

    session_code = generate_document_number("CC")
    session = CycleCountSession.objects.create(
        session_code=session_code,
        warehouse=warehouse,
        assigned_auditor=auditor,
        status=CycleCountSession.Status.OPEN,
        tolerance_pct=tol.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
    )

    CycleCountLine.objects.bulk_create(
        [CycleCountLine(session=session, item=itm, expected_base_qty=None) for itm in selected_items]
    )

    write_audit_log(
        user=actor,
        action="CYCLE_COUNT_CREATED",
        model_name="CycleCountSession",
        object_id=str(session.id),
        payload={
            "session_code": session_code,
            "warehouse": warehouse.code,
            "assigned_auditor": auditor.username,
            "item_count": len(selected_items),
        },
        ip_address=ip_address,
    )

    _queue_notification(
        title=f"Blind Cycle Count Assigned: {session_code}",
        message=(
            f"You have been assigned blind cycle count {session_code} at {warehouse.name} "
            f"({len(selected_items)} items)."
        ),
        severity=NotificationLog.Severity.INFO,
        recipient_id=auditor.id,
        metadata={"session_id": str(session.id), "session_code": session_code},
    )
    return session


@transaction.atomic
def submit_blind_cycle_count(
    session_id,
    auditor: User,
    counts_payload,
    ip_address: str | None = None,
) -> CycleCountSession:
    """
    Submit physical counts for an OPEN blind cycle count session.
    Snapshots current on_hand_qty into expected_base_qty at submission time, calculates
    deterministic variance and tolerance flags, and alerts management if exceeded.
    """
    try:
        session = (
            CycleCountSession.objects.select_for_update()
            .select_related("warehouse", "assigned_auditor")
            .get(pk=session_id)
        )
    except CycleCountSession.DoesNotExist as exc:
        raise ValidationError("CycleCountSession not found.") from exc

    if session.status != CycleCountSession.Status.OPEN:
        raise ValidationError(f"CycleCountSession {session.session_code} is already '{session.status}'.")

    if not auditor or (
        auditor.id != session.assigned_auditor_id
        and not auditor.is_superuser
        and auditor.role != User.Role.ADMIN
    ):
        raise PermissionDenied("Only the assigned auditor can submit this blind cycle count.")

    lines = list(session.lines.select_related("item").order_by("item_id"))
    if not lines:
        raise ValidationError("Cycle count session has no lines.")

    # Normalize counts_payload (supports list of dicts or dict mapping line_id/item_id/sku -> count)
    count_map: dict[str, tuple[Decimal, str]] = {}
    if isinstance(counts_payload, dict):
        for key, val in counts_payload.items():
            if isinstance(val, dict):
                qty = _quantize_qty(_to_decimal(val.get("counted_base_qty", val.get("qty")), "counted_base_qty"))
                note = (val.get("auditor_notes") or val.get("notes") or "").strip()
            else:
                qty = _quantize_qty(_to_decimal(val, "counted_base_qty"))
                note = ""
            count_map[str(key)] = (qty, note)
    elif isinstance(counts_payload, list):
        for entry in counts_payload:
            key = entry.get("line_id") or entry.get("item_id") or entry.get("item") or entry.get("sku")
            if key is None:
                raise ValidationError("Each count entry must identify line_id, item_id, or sku.")
            qty = _quantize_qty(_to_decimal(entry.get("counted_base_qty", entry.get("qty")), "counted_base_qty"))
            note = (entry.get("auditor_notes") or entry.get("notes") or "").strip()
            count_map[str(key)] = (qty, note)
    else:
        raise ValidationError("counts_payload must be a list or mapping.")

    # Lock StockBalances in item_id order before snapshotting
    locked_balances: dict[int, StockBalance] = {}
    for line in lines:
        locked_balances[line.item_id] = _get_locked_stock_balance(session.warehouse, line.item)

    exceeded_skus = []
    for line in lines:
        match = (
            count_map.get(str(line.id))
            or count_map.get(str(line.item_id))
            or count_map.get(line.item.sku)
        )
        if match is None:
            raise ValidationError(f"Missing physical count for item {line.item.sku}.")
        counted_qty, auditor_notes = match
        if counted_qty < 0:
            raise ValidationError(f"Counted quantity for {line.item.sku} cannot be negative.")

        expected_qty = locked_balances[line.item_id].on_hand_qty
        variance_qty = _quantize_qty(counted_qty - expected_qty)

        if expected_qty == 0:
            if counted_qty == 0:
                variance_pct = Decimal("0.0000")
                exceeds = False
            else:
                variance_pct = Decimal("100.0000")
                exceeds = True
        else:
            variance_pct = ((variance_qty / expected_qty) * Decimal("100")).quantize(
                PCT_QUANT, rounding=ROUND_HALF_UP
            )
            exceeds = abs(variance_pct) > session.tolerance_pct

        line.expected_base_qty = expected_qty
        line.counted_base_qty = counted_qty
        line.variance_qty = variance_qty
        line.variance_pct = variance_pct
        line.exceeds_tolerance = exceeds
        line.auditor_notes = auditor_notes
        line.save(
            update_fields=[
                "expected_base_qty",
                "counted_base_qty",
                "variance_qty",
                "variance_pct",
                "exceeds_tolerance",
                "auditor_notes",
            ]
        )
        if exceeds:
            exceeded_skus.append(f"{line.item.sku} ({variance_qty:+} {line.item.base_uom}, {variance_pct}%)")

    session.status = CycleCountSession.Status.SUBMITTED
    session.submitted_at = timezone.now()
    session.save(update_fields=["status", "submitted_at"])

    write_audit_log(
        user=auditor,
        action="CYCLE_COUNT_SUBMITTED",
        model_name="CycleCountSession",
        object_id=str(session.id),
        payload={
            "session_code": session.session_code,
            "warehouse": session.warehouse.code,
            "exceeded_count": len(exceeded_skus),
        },
        ip_address=ip_address,
    )

    if exceeded_skus:
        _queue_notification(
            title=f"Cycle Count Variance Alert: {session.session_code}",
            message=(
                f"Blind count {session.session_code} at {session.warehouse.name} submitted by "
                f"{auditor.username} has variances exceeding {session.tolerance_pct}%:\n"
                + "\n".join(f"- {s}" for s in exceeded_skus)
            ),
            severity=NotificationLog.Severity.URGENT,
            recipient_role=f"{User.Role.INVENTORY_MANAGER},{User.Role.DIRECTOR}",
            metadata={"session_id": str(session.id), "session_code": session.session_code},
        )
    return session


@transaction.atomic
def approve_cycle_count_adjustments(
    session_id,
    manager: User,
    notes: str = "",
    approved_line_ids: Iterable[str] | None = None,
    ip_address: str | None = None,
) -> CycleCountSession:
    """
    Review a SUBMITTED cycle count session, post immutable ADJUSTMENT_IN / ADJUSTMENT_OUT
    StockLedger entries for variance lines, update StockBalance.on_hand_qty, and close session.
    """
    _require_role(manager, MANAGER_ROLES, "approve cycle count adjustments")

    try:
        session = (
            CycleCountSession.objects.select_for_update()
            .select_related("warehouse", "assigned_auditor")
            .get(pk=session_id)
        )
    except CycleCountSession.DoesNotExist as exc:
        raise ValidationError("CycleCountSession not found.") from exc

    if session.status != CycleCountSession.Status.SUBMITTED:
        raise ValidationError(
            f"CycleCountSession {session.session_code} must be SUBMITTED before approval (current: {session.status})."
        )

    lines = list(session.lines.select_related("item").order_by("item_id"))
    approved_set = {str(lid) for lid in approved_line_ids} if approved_line_ids is not None else None

    target_lines = [
        line
        for line in lines
        if not line.adjustment_applied
        and line.variance_qty is not None
        and line.variance_qty != 0
        and (approved_set is None or str(line.id) in approved_set)
    ]

    locked_balances: dict[int, StockBalance] = {}
    for line in target_lines:
        locked_balances[line.item_id] = _get_locked_stock_balance(session.warehouse, line.item)

    clean_notes = (notes or "").strip() or "Approved blind cycle count adjustment"
    adjusted_summary = []

    for line in target_lines:
        balance = locked_balances[line.item_id]
        variance = line.variance_qty

        new_on_hand = balance.on_hand_qty + variance
        if new_on_hand < balance.reserved_qty:
            raise ValidationError(
                f"Cannot post negative adjustment for {line.item.sku}: new on-hand ({new_on_hand}) "
                f"would fall below reserved quantity ({balance.reserved_qty}). Resolve pending handoffs first."
            )

        movement_type = (
            StockLedger.MovementType.ADJUSTMENT_IN
            if variance > 0
            else StockLedger.MovementType.ADJUSTMENT_OUT
        )

        balance.on_hand_qty = _quantize_qty(new_on_hand)
        balance.save(update_fields=["on_hand_qty", "updated_at"])

        abs_qty = _quantize_qty(abs(variance))
        unit_cost = balance.moving_avg_cost
        StockLedger.objects.create(
            document_number=session.session_code,
            warehouse=session.warehouse,
            item=line.item,
            movement_type=movement_type,
            entered_qty=abs_qty,
            entered_uom=line.item.base_uom,
            base_qty=variance,
            unit_cost=unit_cost,
            total_cost=_quantize_qty(abs_qty * unit_cost),
            balance_after=balance.on_hand_qty,
            reference_type=StockLedger.ReferenceType.CYCLE_COUNT,
            reference_id=str(session.id),
            reason_code="CYCLE_COUNT_VARIANCE",
            notes=clean_notes,
            created_by=session.assigned_auditor,
            confirmed_by=manager,
        )

        line.adjustment_applied = True
        line.save(update_fields=["adjustment_applied"])
        adjusted_summary.append({"sku": line.item.sku, "variance_qty": str(variance)})
        _check_and_alert_low_stock(balance)

    session.status = CycleCountSession.Status.REVIEWED
    session.reviewed_by = manager
    session.reviewed_at = timezone.now()
    session.review_notes = clean_notes
    session.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes"])

    write_audit_log(
        user=manager,
        action="CYCLE_COUNT_REVIEWED",
        model_name="CycleCountSession",
        object_id=str(session.id),
        payload={
            "session_code": session.session_code,
            "adjustments_posted": adjusted_summary,
            "notes": clean_notes,
        },
        ip_address=ip_address,
    )
    return session


@transaction.atomic
def reverse_ledger_entry(
    ledger_id,
    actor: User,
    reason_code: str,
    notes: str,
    ip_address: str | None = None,
) -> StockLedger:
    """
    Create an append-only reversing StockLedger entry (never mutating or deleting the original row).
    Requires mandatory reason_code and notes.
    """
    _require_role(actor, MANAGER_ROLES, "reverse stock ledger entries")

    clean_reason = (reason_code or "").strip()
    clean_notes = (notes or "").strip()
    if not clean_reason:
        raise ValidationError("reason_code is mandatory for ledger reversals.")
    if not clean_notes:
        raise ValidationError("notes are mandatory for ledger reversals.")

    try:
        original = StockLedger.objects.select_related("warehouse", "item").get(pk=ledger_id)
    except StockLedger.DoesNotExist as exc:
        raise ValidationError("StockLedger entry not found.") from exc

    if StockLedger.objects.filter(
        reference_type=StockLedger.ReferenceType.REVERSAL,
        reference_id=str(original.id),
    ).exists():
        raise ValidationError(f"Ledger entry {original.document_number} has already been reversed.")

    balance = _get_locked_stock_balance(original.warehouse, original.item)
    reversal_base_qty = -original.base_qty
    new_on_hand = balance.on_hand_qty + reversal_base_qty

    if new_on_hand < 0:
        raise ValidationError("Reversal would result in negative on-hand stock.")
    if new_on_hand < balance.reserved_qty:
        raise ValidationError(
            f"Reversal would drop on-hand ({new_on_hand}) below reserved ({balance.reserved_qty})."
        )

    # If reversing an IN movement, adjust moving_avg_cost deterministically when possible
    if original.movement_type == StockLedger.MovementType.IN and reversal_base_qty < 0:
        if new_on_hand == 0:
            balance.moving_avg_cost = Decimal("0.0000")
        else:
            remaining_val = (balance.on_hand_qty * balance.moving_avg_cost) - original.total_cost
            if remaining_val >= 0:
                balance.moving_avg_cost = _quantize_qty(remaining_val / new_on_hand)

    balance.on_hand_qty = _quantize_qty(new_on_hand)
    balance.save(update_fields=["on_hand_qty", "moving_avg_cost", "updated_at"])

    rev_number = generate_document_number("REV")
    movement_type = (
        StockLedger.MovementType.ADJUSTMENT_OUT
        if reversal_base_qty < 0
        else StockLedger.MovementType.ADJUSTMENT_IN
    )
    abs_qty = _quantize_qty(abs(reversal_base_qty))

    reversal = StockLedger.objects.create(
        document_number=rev_number,
        warehouse=original.warehouse,
        item=original.item,
        movement_type=movement_type,
        entered_qty=abs_qty,
        entered_uom=original.item.base_uom,
        base_qty=reversal_base_qty,
        unit_cost=original.unit_cost,
        total_cost=_quantize_qty(abs_qty * original.unit_cost),
        balance_after=balance.on_hand_qty,
        project_code=original.project_code,
        boq_line_code=original.boq_line_code,
        reference_type=StockLedger.ReferenceType.REVERSAL,
        reference_id=str(original.id),
        reason_code=clean_reason,
        notes=f"Reversal of {original.document_number}: {clean_notes}",
        created_by=actor,
        confirmed_by=actor,
    )

    write_audit_log(
        user=actor,
        action="LEDGER_ENTRY_REVERSED",
        model_name="StockLedger",
        object_id=str(reversal.id),
        payload={
            "reversal_document": rev_number,
            "reversed_ledger_id": str(original.id),
            "reversed_document": original.document_number,
            "reason_code": clean_reason,
            "notes": clean_notes,
        },
        ip_address=ip_address,
    )
    return reversal
