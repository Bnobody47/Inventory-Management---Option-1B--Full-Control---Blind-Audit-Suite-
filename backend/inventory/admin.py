from django.contrib import admin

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


class ItemUOMConversionInline(admin.TabularInline):
    model = ItemUOMConversion
    extra = 1


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "base_uom", "reorder_level", "is_high_value", "is_active")
    list_filter = ("category", "is_high_value", "is_active")
    search_fields = ("sku", "name")
    inlines = [ItemUOMConversionInline]


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "location", "is_active")
    list_filter = ("is_active",)


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ("warehouse", "item", "on_hand_qty", "reserved_qty", "moving_avg_cost", "updated_at")
    list_filter = ("warehouse",)
    search_fields = ("item__sku", "item__name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockLedger)
class StockLedgerAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "document_number",
        "warehouse",
        "item",
        "movement_type",
        "base_qty",
        "unit_cost",
        "balance_after",
        "reference_type",
    )
    list_filter = ("movement_type", "reference_type", "warehouse")
    search_fields = ("document_number", "item__sku", "project_code", "boq_line_code")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class GoodsReceiptItemInline(admin.TabularInline):
    model = GoodsReceiptItem
    extra = 0
    readonly_fields = ("item", "entered_qty", "entered_uom", "base_qty", "unit_cost_excl_vat", "vat_rate")


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(admin.ModelAdmin):
    list_display = ("grn_number", "warehouse", "supplier_name", "delivery_note_ref", "received_by", "received_at")
    inlines = [GoodsReceiptItemInline]


@admin.register(StockHandoff)
class StockHandoffAdmin(admin.ModelAdmin):
    list_display = ("gin_number", "warehouse", "item", "issued_base_qty", "status", "storekeeper", "receiver", "created_at")
    list_filter = ("status", "warehouse")
    search_fields = ("gin_number", "item__sku", "project_code")


class CycleCountLineInline(admin.TabularInline):
    model = CycleCountLine
    extra = 0


@admin.register(CycleCountSession)
class CycleCountSessionAdmin(admin.ModelAdmin):
    list_display = ("session_code", "warehouse", "assigned_auditor", "status", "tolerance_pct", "created_at")
    list_filter = ("status", "warehouse")
    inlines = [CycleCountLineInline]


@admin.register(DocumentSequence)
class DocumentSequenceAdmin(admin.ModelAdmin):
    list_display = ("prefix", "year", "last_number")
