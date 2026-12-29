import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from core.models import ImmutableManager


class DocumentSequence(models.Model):
    """Row-locked annual sequential counter for unique GRN, GIN, CC, and REV numbers."""

    prefix = models.CharField(max_length=16)
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["prefix", "year"],
                name="uniq_document_sequence_prefix_year",
            )
        ]

    def __str__(self) -> str:
        return f"{self.prefix}-{self.year}-{self.last_number:04d}"


class Warehouse(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    location = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class Item(models.Model):
    """Locked SKU Master with deterministic base UOM and cycle-count priority metadata."""

    class Category(models.TextChoices):
        CEMENT = "CEMENT", "Cement & Binders"
        STEEL = "STEEL", "Reinforcement & Steel"
        AGGREGATE = "AGGREGATE", "Sand & Aggregates"
        FINISHING = "FINISHING", "Finishing & Paint"
        ELECTRICAL = "ELECTRICAL", "Electrical"
        PLUMBING = "PLUMBING", "Plumbing"
        TIMBER = "TIMBER", "Timber & Formwork"
        HARDWARE = "HARDWARE", "Hardware & Fasteners"
        OTHER = "OTHER", "Other"

    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=32, choices=Category.choices, default=Category.OTHER)
    base_uom = models.CharField(max_length=32)
    reorder_level = models.DecimalField(max_digits=16, decimal_places=4, default=Decimal("0.0000"))
    lead_time_days = models.PositiveIntegerField(default=7)
    is_high_value = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sku"]
        constraints = [
            models.CheckConstraint(
                condition=Q(reorder_level__gte=0),
                name="chk_item_reorder_level_non_negative",
            )
        ]

    def clean(self):
        self.sku = self.sku.strip().upper()
        self.base_uom = self.base_uom.strip().lower()
        if not self.sku:
            raise ValidationError("SKU cannot be empty.")
        if not self.base_uom:
            raise ValidationError("Base UOM cannot be empty.")

    def save(self, *args, **kwargs):
        self.sku = self.sku.strip().upper()
        self.base_uom = self.base_uom.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.sku} ({self.name})"


class ItemUOMConversion(models.Model):
    """Deterministic unit-of-measure conversion multiplier into an item's base UOM."""

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="uom_conversions")
    from_uom = models.CharField(max_length=32)
    multiplier_to_base = models.DecimalField(max_digits=16, decimal_places=6)

    class Meta:
        ordering = ["item__sku", "from_uom"]
        constraints = [
            models.UniqueConstraint(fields=["item", "from_uom"], name="uniq_item_from_uom"),
            models.CheckConstraint(
                condition=Q(multiplier_to_base__gt=0),
                name="chk_uom_multiplier_positive",
            ),
        ]

    def clean(self):
        self.from_uom = self.from_uom.strip().lower()
        if not self.from_uom:
            raise ValidationError("from_uom cannot be empty.")
        if self.item_id and self.from_uom == self.item.base_uom.strip().lower():
            raise ValidationError("from_uom cannot duplicate the item's base_uom.")
        if self.multiplier_to_base is None or self.multiplier_to_base <= 0:
            raise ValidationError("multiplier_to_base must be strictly positive.")

    def save(self, *args, **kwargs):
        self.from_uom = self.from_uom.strip().lower()
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.item.sku}: 1 {self.from_uom} = {self.multiplier_to_base} {self.item.base_uom}"


class StockBalance(models.Model):
    """Materialized live stock state per warehouse and item (updated strictly via inventory.services)."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_balances")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="stock_balances")
    on_hand_qty = models.DecimalField(max_digits=16, decimal_places=4, default=Decimal("0.0000"))
    reserved_qty = models.DecimalField(max_digits=16, decimal_places=4, default=Decimal("0.0000"))
    moving_avg_cost = models.DecimalField(max_digits=16, decimal_places=4, default=Decimal("0.0000"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["warehouse__code", "item__sku"]
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "item"], name="uniq_warehouse_item_balance"),
            models.CheckConstraint(
                condition=Q(on_hand_qty__gte=0),
                name="chk_stock_balance_on_hand_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(reserved_qty__gte=0),
                name="chk_stock_balance_reserved_non_negative",
            ),
        ]

    @property
    def available_qty(self) -> Decimal:
        return self.on_hand_qty - self.reserved_qty

    def __str__(self) -> str:
        return f"{self.warehouse.code} | {self.item.sku}: on_hand={self.on_hand_qty}, reserved={self.reserved_qty}"


class StockLedger(models.Model):
    """Immutable append-only stock movement ledger. Updates and deletions are forbidden."""

    class MovementType(models.TextChoices):
        IN = "IN", "Stock In (GRN)"
        OUT = "OUT", "Stock Out (Handoff)"
        RETURN = "RETURN", "Return"
        ADJUSTMENT_IN = "ADJUSTMENT_IN", "Adjustment In"
        ADJUSTMENT_OUT = "ADJUSTMENT_OUT", "Adjustment Out"

    class ReferenceType(models.TextChoices):
        GRN = "GRN", "Goods Receipt Note"
        HANDOFF = "HANDOFF", "Stock Handoff (GIN)"
        CYCLE_COUNT = "CYCLE_COUNT", "Blind Cycle Count"
        REVERSAL = "REVERSAL", "Ledger Reversal"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_number = models.CharField(max_length=64, db_index=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="ledger_entries")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="ledger_entries")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices, db_index=True)
    entered_qty = models.DecimalField(max_digits=16, decimal_places=4)
    entered_uom = models.CharField(max_length=32)
    base_qty = models.DecimalField(max_digits=16, decimal_places=4)
    unit_cost = models.DecimalField(max_digits=16, decimal_places=4)
    total_cost = models.DecimalField(max_digits=18, decimal_places=4)
    balance_after = models.DecimalField(max_digits=16, decimal_places=4)
    project_code = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    boq_line_code = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    reference_type = models.CharField(max_length=20, choices=ReferenceType.choices, db_index=True)
    reference_id = models.CharField(max_length=64, db_index=True)
    reason_code = models.CharField(max_length=64, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_ledger_entries",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="confirmed_ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableManager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["warehouse", "item", "created_at"]),
            models.Index(fields=["project_code", "boq_line_code"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("StockLedger records are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("StockLedger records are immutable and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.document_number} | {self.movement_type} | {self.item.sku} ({self.base_qty})"


class GoodsReceipt(models.Model):
    """Persisted Goods Receiving Note (GRN) header."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grn_number = models.CharField(max_length=64, unique=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="goods_receipts")
    supplier_name = models.CharField(max_length=200)
    delivery_note_ref = models.CharField(max_length=120)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="goods_receipts",
    )
    received_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-received_at"]

    def __str__(self) -> str:
        return f"{self.grn_number} ({self.supplier_name})"


class GoodsReceiptItem(models.Model):
    """Line item inside a persisted Goods Receipt Note."""

    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="receipt_items")
    entered_qty = models.DecimalField(max_digits=16, decimal_places=4)
    entered_uom = models.CharField(max_length=32)
    base_qty = models.DecimalField(max_digits=16, decimal_places=4)
    unit_cost_excl_vat = models.DecimalField(max_digits=16, decimal_places=4)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal("0.1500"))

    def __str__(self) -> str:
        return f"{self.receipt.grn_number} | {self.item.sku} x {self.entered_qty} {self.entered_uom}"


class StockHandoff(models.Model):
    """Two-party Goods Issue Note (GIN) state machine: Reserve -> Confirm / Dispute / Cancel."""

    class Status(models.TextChoices):
        PENDING_HANDOFF = "PENDING_HANDOFF", "Pending Handoff"
        CONFIRMED = "CONFIRMED", "Confirmed"
        DISPUTED = "DISPUTED", "Disputed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gin_number = models.CharField(max_length=64, unique=True)
    verification_token = models.CharField(max_length=128, unique=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="handoffs")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="handoffs")
    entered_qty = models.DecimalField(max_digits=16, decimal_places=4)
    entered_uom = models.CharField(max_length=32)
    issued_base_qty = models.DecimalField(max_digits=16, decimal_places=4)
    confirmed_base_qty = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    project_code = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    boq_line_code = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    storekeeper = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_handoffs",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_handoffs",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING_HANDOFF,
        db_index=True,
    )
    dispute_notes = models.TextField(blank=True, default="")
    resolution_notes = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resolved_handoffs",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["receiver", "status"]),
            models.Index(fields=["project_code", "boq_line_code"]),
        ]

    def __str__(self) -> str:
        return f"{self.gin_number} ({self.status}) - {self.item.sku}"


class CycleCountSession(models.Model):
    """Blind physical inventory count session assigned to an auditor."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        SUBMITTED = "SUBMITTED", "Submitted"
        REVIEWED = "REVIEWED", "Reviewed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_code = models.CharField(max_length=64, unique=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="cycle_count_sessions")
    assigned_auditor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="assigned_cycle_counts",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    tolerance_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("1.00"))
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_cycle_counts",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.session_code} | {self.warehouse.code} ({self.status})"


class CycleCountLine(models.Model):
    """Item line within a CycleCountSession. expected_base_qty is snapshotted only at submission."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(CycleCountSession, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="cycle_count_lines")
    expected_base_qty = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    counted_base_qty = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    variance_qty = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    variance_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    exceeds_tolerance = models.BooleanField(default=False)
    adjustment_applied = models.BooleanField(default=False)
    auditor_notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["item__sku"]
        constraints = [
            models.UniqueConstraint(fields=["session", "item"], name="uniq_cycle_count_session_item"),
        ]

    def __str__(self) -> str:
        return f"{self.session.session_code} | {self.item.sku}"
