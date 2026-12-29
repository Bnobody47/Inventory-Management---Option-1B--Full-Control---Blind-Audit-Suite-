from decimal import Decimal

from rest_framework import serializers

from core.models import User

from .models import (
    CycleCountLine,
    CycleCountSession,
    GoodsReceipt,
    GoodsReceiptItem,
    Item,
    ItemUOMConversion,
    StockBalance,
    StockHandoff,
    StockLedger,
    Warehouse,
)
from .pdf import build_handoff_qr_payload


class WarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = ("id", "code", "name", "location", "is_active", "created_at")
        read_only_fields = ("id", "created_at")


class ItemUOMConversionSerializer(serializers.ModelSerializer):
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    item_base_uom = serializers.CharField(source="item.base_uom", read_only=True)

    class Meta:
        model = ItemUOMConversion
        fields = ("id", "item", "item_sku", "item_base_uom", "from_uom", "multiplier_to_base")
        read_only_fields = ("id", "item_sku", "item_base_uom")


class ItemSerializer(serializers.ModelSerializer):
    uom_conversions = ItemUOMConversionSerializer(many=True, read_only=True)

    class Meta:
        model = Item
        fields = (
            "id",
            "sku",
            "name",
            "category",
            "base_uom",
            "reorder_level",
            "lead_time_days",
            "is_high_value",
            "is_active",
            "uom_conversions",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class UOMPreviewSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    qty = serializers.DecimalField(max_digits=16, decimal_places=4)
    uom = serializers.CharField(max_length=32)


class StockBalanceSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    category = serializers.CharField(source="item.category", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)
    reorder_level = serializers.DecimalField(
        source="item.reorder_level", max_digits=16, decimal_places=4, read_only=True
    )
    available_qty = serializers.DecimalField(max_digits=16, decimal_places=4, read_only=True)
    total_value = serializers.SerializerMethodField()
    is_low_stock = serializers.SerializerMethodField()

    class Meta:
        model = StockBalance
        fields = (
            "id",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "item",
            "sku",
            "item_name",
            "category",
            "base_uom",
            "reorder_level",
            "on_hand_qty",
            "reserved_qty",
            "available_qty",
            "moving_avg_cost",
            "total_value",
            "is_low_stock",
            "updated_at",
        )
        read_only_fields = fields

    def get_total_value(self, obj: StockBalance) -> str:
        val = (obj.on_hand_qty * obj.moving_avg_cost).quantize(Decimal("0.01"))
        return str(val)

    def get_is_low_stock(self, obj: StockBalance) -> bool:
        return obj.available_qty <= obj.item.reorder_level


class GoodsReceiptItemReadSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)

    class Meta:
        model = GoodsReceiptItem
        fields = (
            "id",
            "item",
            "sku",
            "item_name",
            "base_uom",
            "entered_qty",
            "entered_uom",
            "base_qty",
            "unit_cost_excl_vat",
            "vat_rate",
        )
        read_only_fields = fields


class GoodsReceiptReadSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    received_by_username = serializers.CharField(source="received_by.username", read_only=True)
    items = GoodsReceiptItemReadSerializer(many=True, read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = (
            "id",
            "grn_number",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "supplier_name",
            "delivery_note_ref",
            "received_by",
            "received_by_username",
            "received_at",
            "notes",
            "items",
        )
        read_only_fields = fields


class GoodsReceiptItemInputSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    entered_qty = serializers.DecimalField(max_digits=16, decimal_places=4)
    entered_uom = serializers.CharField(max_length=32)
    unit_cost_excl_vat = serializers.DecimalField(max_digits=16, decimal_places=4)
    vat_rate = serializers.DecimalField(
        max_digits=5, decimal_places=4, required=False, default=Decimal("0.1500")
    )


class GoodsReceiptCreateSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    supplier_name = serializers.CharField(max_length=200)
    delivery_note_ref = serializers.CharField(max_length=120)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = GoodsReceiptItemInputSerializer(many=True, min_length=1)


class StockHandoffSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)
    storekeeper_username = serializers.CharField(source="storekeeper.username", read_only=True)
    receiver_username = serializers.CharField(source="receiver.username", read_only=True)
    receiver_full_name = serializers.SerializerMethodField()
    qr_payload = serializers.SerializerMethodField()

    class Meta:
        model = StockHandoff
        fields = (
            "id",
            "gin_number",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "item",
            "sku",
            "item_name",
            "base_uom",
            "entered_qty",
            "entered_uom",
            "issued_base_qty",
            "confirmed_base_qty",
            "project_code",
            "boq_line_code",
            "storekeeper",
            "storekeeper_username",
            "receiver",
            "receiver_username",
            "receiver_full_name",
            "status",
            "dispute_notes",
            "resolution_notes",
            "resolved_by",
            "created_at",
            "resolved_at",
            "qr_payload",
        )
        read_only_fields = fields

    def get_receiver_full_name(self, obj: StockHandoff) -> str:
        full = f"{obj.receiver.first_name} {obj.receiver.last_name}".strip()
        return full or obj.receiver.username

    def get_qr_payload(self, obj: StockHandoff) -> str | None:
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        user = request.user
        # Only issuing storekeeper and management receive the QR generation payload;
        # the receiving Site Engineer obtains it by scanning the Storekeeper's screen or Gate Pass PDF.
        if (
            user.is_superuser
            or user.role in (User.Role.ADMIN, User.Role.DIRECTOR, User.Role.INVENTORY_MANAGER, User.Role.STOREKEEPER)
        ):
            return build_handoff_qr_payload(obj)
        return None


class StockHandoffCreateSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    item_id = serializers.IntegerField()
    receiver_id = serializers.IntegerField()
    qty = serializers.DecimalField(max_digits=16, decimal_places=4)
    uom = serializers.CharField(max_length=32)
    project_code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    boq_line_code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")


class ConfirmHandoffSerializer(serializers.Serializer):
    verification_token = serializers.CharField(required=False, allow_blank=True, default="")


class DisputeHandoffSerializer(serializers.Serializer):
    actual_received_qty = serializers.DecimalField(max_digits=16, decimal_places=4)
    notes = serializers.CharField()


class CancelHandoffSerializer(serializers.Serializer):
    reason = serializers.CharField()


class ResolveDisputeSerializer(serializers.Serializer):
    resolution_action = serializers.ChoiceField(
        choices=["CANCEL", "COMMIT_CONFIRMED", "COMMIT_ISSUED", "COMMIT_CUSTOM"]
    )
    notes = serializers.CharField()
    verified_base_qty = serializers.DecimalField(
        max_digits=16, decimal_places=4, required=False, allow_null=True
    )


class BlindCycleCountLineSerializer(serializers.ModelSerializer):
    """
    STRICT BLIND AUDIT SERIALIZER:
    Never includes expected_base_qty, variance_qty, variance_pct, exceeds_tolerance, or unit_cost.
    """

    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)

    class Meta:
        model = CycleCountLine
        fields = (
            "id",
            "item",
            "sku",
            "item_name",
            "base_uom",
            "counted_base_qty",
            "adjustment_applied",
            "auditor_notes",
        )
        read_only_fields = fields


class BlindCycleCountSessionSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    assigned_auditor_username = serializers.CharField(source="assigned_auditor.username", read_only=True)
    lines = BlindCycleCountLineSerializer(many=True, read_only=True)

    class Meta:
        model = CycleCountSession
        fields = (
            "id",
            "session_code",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "assigned_auditor",
            "assigned_auditor_username",
            "status",
            "tolerance_pct",
            "created_at",
            "submitted_at",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "lines",
        )
        read_only_fields = fields


class ManagerCycleCountLineSerializer(serializers.ModelSerializer):
    """Full reconciliation serializer exposed ONLY to management after submission (or when closed)."""

    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)
    unit_cost = serializers.SerializerMethodField()

    class Meta:
        model = CycleCountLine
        fields = (
            "id",
            "item",
            "sku",
            "item_name",
            "base_uom",
            "expected_base_qty",
            "counted_base_qty",
            "variance_qty",
            "variance_pct",
            "exceeds_tolerance",
            "adjustment_applied",
            "unit_cost",
            "auditor_notes",
        )
        read_only_fields = fields

    def get_unit_cost(self, obj: CycleCountLine) -> str | None:
        bal = StockBalance.objects.filter(warehouse=obj.session.warehouse, item=obj.item).first()
        return str(bal.moving_avg_cost) if bal else "0.0000"


class ManagerCycleCountSessionSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    assigned_auditor_username = serializers.CharField(source="assigned_auditor.username", read_only=True)
    reviewed_by_username = serializers.CharField(
        source="reviewed_by.username", read_only=True, default=None
    )
    lines = ManagerCycleCountLineSerializer(many=True, read_only=True)

    class Meta:
        model = CycleCountSession
        fields = (
            "id",
            "session_code",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "assigned_auditor",
            "assigned_auditor_username",
            "status",
            "tolerance_pct",
            "created_at",
            "submitted_at",
            "reviewed_by",
            "reviewed_by_username",
            "reviewed_at",
            "review_notes",
            "lines",
        )
        read_only_fields = fields


class CycleCountCreateSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    auditor_id = serializers.IntegerField()
    max_items = serializers.IntegerField(required=False, default=12, min_value=1, max_value=100)
    tolerance_pct = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, default=Decimal("1.00")
    )


class CycleCountLineSubmitSerializer(serializers.Serializer):
    line_id = serializers.UUIDField(required=False)
    item_id = serializers.IntegerField(required=False)
    counted_base_qty = serializers.DecimalField(max_digits=16, decimal_places=4, min_value=Decimal("0"))
    auditor_notes = serializers.CharField(required=False, allow_blank=True, default="")


class CycleCountSubmitSerializer(serializers.Serializer):
    counts = CycleCountLineSubmitSerializer(many=True, min_length=1)


class CycleCountApproveSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    approved_line_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=True
    )


class StockLedgerSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    sku = serializers.CharField(source="item.sku", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    base_uom = serializers.CharField(source="item.base_uom", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    confirmed_by_username = serializers.CharField(
        source="confirmed_by.username", read_only=True, default=None
    )

    class Meta:
        model = StockLedger
        fields = (
            "id",
            "document_number",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "item",
            "sku",
            "item_name",
            "base_uom",
            "movement_type",
            "entered_qty",
            "entered_uom",
            "base_qty",
            "unit_cost",
            "total_cost",
            "balance_after",
            "project_code",
            "boq_line_code",
            "reference_type",
            "reference_id",
            "reason_code",
            "notes",
            "created_by",
            "created_by_username",
            "confirmed_by",
            "confirmed_by_username",
            "created_at",
        )
        read_only_fields = fields


class ReverseLedgerSerializer(serializers.Serializer):
    reason_code = serializers.CharField(max_length=64)
    notes = serializers.CharField()
