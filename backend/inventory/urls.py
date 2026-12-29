from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CycleCountSessionViewSet,
    DashboardView,
    GoodsReceiptViewSet,
    ItemUOMConversionViewSet,
    ItemViewSet,
    StockBalanceViewSet,
    StockHandoffViewSet,
    StockLedgerViewSet,
    UOMPreviewView,
    WarehouseViewSet,
)

router = DefaultRouter()
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("items", ItemViewSet, basename="item")
router.register("uom-conversions", ItemUOMConversionViewSet, basename="uom-conversion")
router.register("stock-balances", StockBalanceViewSet, basename="stock-balance")
router.register("grns", GoodsReceiptViewSet, basename="grn")
router.register("handoffs", StockHandoffViewSet, basename="handoff")
router.register("cycle-counts", CycleCountSessionViewSet, basename="cycle-count")
router.register("ledger", StockLedgerViewSet, basename="stock-ledger")

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="inventory-dashboard"),
    path("uom-preview/", UOMPreviewView.as_view(), name="uom-preview"),
    path("", include(router.urls)),
]
