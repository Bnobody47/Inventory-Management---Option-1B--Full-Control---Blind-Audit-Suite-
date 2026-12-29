import csv
from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import User
from core.notifications import get_client_ip, write_audit_log
from core.permissions import MANAGER_ROLES, OPERATIONAL_ROLES, IsManagerOrAbove, IsNotAuditor, require_roles

from . import services
from .models import (
    CycleCountLine,
    CycleCountSession,
    GoodsReceipt,
    Item,
    ItemUOMConversion,
    StockBalance,
    StockHandoff,
    StockLedger,
    Warehouse,
)
from .pdf import generate_gin_pdf, generate_grn_pdf
from .serializers import (
    BlindCycleCountSessionSerializer,
    CancelHandoffSerializer,
    ConfirmHandoffSerializer,
    CycleCountApproveSerializer,
    CycleCountCreateSerializer,
    CycleCountSubmitSerializer,
    DisputeHandoffSerializer,
    GoodsReceiptCreateSerializer,
    GoodsReceiptReadSerializer,
    ItemSerializer,
    ItemUOMConversionSerializer,
    ManagerCycleCountSessionSerializer,
    ResolveDisputeSerializer,
    ReverseLedgerSerializer,
    StockBalanceSerializer,
    StockHandoffCreateSerializer,
    StockHandoffSerializer,
    StockLedgerSerializer,
    UOMPreviewSerializer,
    WarehouseSerializer,
)


def _get_cycle_count_serializer_class(session: CycleCountSession, user: User):
    if session.status == CycleCountSession.Status.OPEN:
        return BlindCycleCountSessionSerializer
    if user.role == User.Role.AUDITOR and not user.is_superuser:
        if session.status != CycleCountSession.Status.REVIEWED:
            return BlindCycleCountSessionSerializer
    return ManagerCycleCountSessionSerializer


class WarehouseViewSet(viewsets.ModelViewSet):
    queryset = Warehouse.objects.all().order_by("code")
    serializer_class = WarehouseSerializer
    filterset_fields = ["is_active", "code"]
    search_fields = ["code", "name", "location"]

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated()]
        return [IsManagerOrAbove()]

    def perform_create(self, serializer):
        wh = serializer.save()
        write_audit_log(
            user=self.request.user,
            action="WAREHOUSE_CREATED",
            model_name="Warehouse",
            object_id=wh.id,
            payload={"code": wh.code, "name": wh.name},
            ip_address=get_client_ip(self.request),
        )

    def perform_update(self, serializer):
        wh = serializer.save()
        write_audit_log(
            user=self.request.user,
            action="WAREHOUSE_UPDATED",
            model_name="Warehouse",
            object_id=wh.id,
            payload={"code": wh.code, "name": wh.name, "is_active": wh.is_active},
            ip_address=get_client_ip(self.request),
        )


class ItemViewSet(viewsets.ModelViewSet):
    queryset = Item.objects.prefetch_related("uom_conversions").all().order_by("sku")
    serializer_class = ItemSerializer
    filterset_fields = ["category", "is_high_value", "is_active"]
    search_fields = ["sku", "name", "category"]

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated()]
        return [require_roles(User.Role.ADMIN, User.Role.INVENTORY_MANAGER, User.Role.DIRECTOR)()]

    def perform_create(self, serializer):
        item = serializer.save()
        write_audit_log(
            user=self.request.user,
            action="ITEM_CREATED",
            model_name="Item",
            object_id=item.id,
            payload={"sku": item.sku, "name": item.name, "base_uom": item.base_uom},
            ip_address=get_client_ip(self.request),
        )

    def perform_update(self, serializer):
        item = serializer.save()
        write_audit_log(
            user=self.request.user,
            action="ITEM_UPDATED",
            model_name="Item",
            object_id=item.id,
            payload={"sku": item.sku, "name": item.name, "is_active": item.is_active},
            ip_address=get_client_ip(self.request),
        )


class ItemUOMConversionViewSet(viewsets.ModelViewSet):
    queryset = ItemUOMConversion.objects.select_related("item").all().order_by("item__sku", "from_uom")
    serializer_class = ItemUOMConversionSerializer
    filterset_fields = ["item"]

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated()]
        return [require_roles(User.Role.ADMIN, User.Role.INVENTORY_MANAGER, User.Role.DIRECTOR)()]


class UOMPreviewView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UOMPreviewSerializer

    @extend_schema(request=UOMPreviewSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        serializer = UOMPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(Item, pk=serializer.validated_data["item_id"])
        base_qty = services.convert_to_base_uom(
            item=item,
            qty=serializer.validated_data["qty"],
            uom=serializer.validated_data["uom"],
        )
        return Response(
            {
                "item_id": item.id,
                "sku": item.sku,
                "entered_qty": str(serializer.validated_data["qty"]),
                "entered_uom": serializer.validated_data["uom"].strip().lower(),
                "base_qty": str(base_qty),
                "base_uom": item.base_uom,
            }
        )


class StockBalanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockBalanceSerializer
    permission_classes = [IsAuthenticated, IsNotAuditor]
    filterset_fields = ["warehouse", "item", "item__category"]
    search_fields = ["item__sku", "item__name", "warehouse__code", "warehouse__name"]

    def get_queryset(self):
        qs = StockBalance.objects.select_related("warehouse", "item").all().order_by(
            "warehouse__code", "item__sku"
        )
        low_stock = self.request.query_params.get("low_stock")
        if low_stock and low_stock.lower() in ("1", "true", "yes"):
            qs = qs.filter(on_hand_qty__lte=F("reserved_qty") + F("item__reorder_level"))
        return qs


class DashboardView(APIView):
    permission_classes = [IsAuthenticated, IsNotAuditor]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        balances = StockBalance.objects.select_related("warehouse", "item").filter(
            warehouse__is_active=True
        )
        total_value = Decimal("0.00")
        low_stock_count = 0
        warehouse_totals: dict[str, dict] = {}

        for bal in balances:
            val = (bal.on_hand_qty * bal.moving_avg_cost).quantize(Decimal("0.01"))
            total_value += val
            if bal.available_qty <= bal.item.reorder_level:
                low_stock_count += 1
            wh_entry = warehouse_totals.setdefault(
                bal.warehouse.code,
                {
                    "warehouse_id": bal.warehouse_id,
                    "warehouse_code": bal.warehouse.code,
                    "warehouse_name": bal.warehouse.name,
                    "stock_value": Decimal("0.00"),
                    "sku_count": 0,
                    "low_stock_count": 0,
                },
            )
            wh_entry["stock_value"] += val
            if bal.on_hand_qty > 0:
                wh_entry["sku_count"] += 1
            if bal.available_qty <= bal.item.reorder_level:
                wh_entry["low_stock_count"] += 1

        for wh_entry in warehouse_totals.values():
            wh_entry["stock_value"] = str(wh_entry["stock_value"].quantize(Decimal("0.01")))

        cutoff = timezone.now() - timedelta(hours=24)
        pending_qs = StockHandoff.objects.filter(status=StockHandoff.Status.PENDING_HANDOFF)
        pending_count = pending_qs.count()
        stale_count = pending_qs.filter(created_at__lt=cutoff).count()
        disputed_count = StockHandoff.objects.filter(status=StockHandoff.Status.DISPUTED).count()

        pending_audit_variances = CycleCountLine.objects.filter(
            session__status=CycleCountSession.Status.SUBMITTED,
            exceeds_tolerance=True,
        ).count()
        submitted_sessions = CycleCountSession.objects.filter(
            status=CycleCountSession.Status.SUBMITTED
        ).count()
        open_sessions = CycleCountSession.objects.filter(
            status=CycleCountSession.Status.OPEN
        ).count()

        recent_ledger = StockLedger.objects.select_related(
            "warehouse", "item", "created_by", "confirmed_by"
        ).order_by("-created_at")[:10]

        return Response(
            {
                "total_stock_value": str(total_value.quantize(Decimal("0.01"))),
                "low_stock_count": low_stock_count,
                "pending_handoffs_count": pending_count,
                "stale_handoffs_count": stale_count,
                "disputed_handoffs_count": disputed_count,
                "pending_blind_audit_variances_count": pending_audit_variances,
                "submitted_cycle_counts_count": submitted_sessions,
                "open_cycle_counts_count": open_sessions,
                "active_items_count": Item.objects.filter(is_active=True).count(),
                "warehouses_summary": list(warehouse_totals.values()),
                "recent_movements": StockLedgerSerializer(recent_ledger, many=True).data,
            }
        )


class GoodsReceiptViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = GoodsReceipt.objects.select_related("warehouse", "received_by").prefetch_related(
        "items__item"
    )
    filterset_fields = ["warehouse"]
    search_fields = ["grn_number", "supplier_name", "delivery_note_ref"]

    def get_permissions(self):
        if self.action == "create":
            return [require_roles(*OPERATIONAL_ROLES)()]
        return [require_roles(*(OPERATIONAL_ROLES))()]

    def get_serializer_class(self):
        if self.action == "create":
            return GoodsReceiptCreateSerializer
        return GoodsReceiptReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = GoodsReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse_id"])
        receipt = services.record_goods_receipt(
            user=request.user,
            warehouse=warehouse,
            supplier_name=data["supplier_name"],
            delivery_note_ref=data["delivery_note_ref"],
            items_payload=data["items"],
            notes=data.get("notes", ""),
            ip_address=get_client_ip(request),
        )
        out = GoodsReceiptReadSerializer(receipt, context={"request": request})
        return Response(out.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request, pk=None):
        receipt = self.get_object()
        pdf_bytes = generate_grn_pdf(receipt)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{receipt.grn_number}.pdf"'
        return resp


class StockHandoffViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = StockHandoff.objects.none()
    serializer_class = StockHandoffSerializer
    filterset_fields = ["status", "warehouse", "receiver", "storekeeper"]
    search_fields = ["gin_number", "item__sku", "item__name", "project_code", "boq_line_code"]

    def get_permissions(self):
        if self.action == "create":
            return [require_roles(*OPERATIONAL_ROLES)()]
        if self.action in ("confirm", "dispute"):
            return [require_roles(User.Role.SITE_ENGINEER, User.Role.ADMIN)()]
        if self.action == "cancel":
            return [require_roles(*OPERATIONAL_ROLES)()]
        if self.action == "resolve":
            return [IsManagerOrAbove()]
        return [IsAuthenticated(), IsNotAuditor()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockHandoff.objects.none()
        user = self.request.user
        qs = StockHandoff.objects.select_related(
            "warehouse", "item", "storekeeper", "receiver", "resolved_by"
        )
        if user.role == User.Role.SITE_ENGINEER and not user.is_superuser:
            qs = qs.filter(receiver=user)
        if self.request.query_params.get("mine") in ("1", "true", "yes"):
            qs = qs.filter(Q(receiver=user) | Q(storekeeper=user))
        if self.request.query_params.get("stale") in ("1", "true", "yes"):
            cutoff = timezone.now() - timedelta(hours=24)
            qs = qs.filter(status=StockHandoff.Status.PENDING_HANDOFF, created_at__lt=cutoff)
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return StockHandoffCreateSerializer
        return StockHandoffSerializer

    def create(self, request, *args, **kwargs):
        serializer = StockHandoffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        warehouse = get_object_or_404(Warehouse, pk=data["warehouse_id"])
        item = get_object_or_404(Item, pk=data["item_id"])
        receiver = get_object_or_404(User, pk=data["receiver_id"])

        handoff = services.create_handoff(
            storekeeper=request.user,
            receiver=receiver,
            warehouse=warehouse,
            item=item,
            qty=data["qty"],
            uom=data["uom"],
            project_code=data.get("project_code", ""),
            boq_line_code=data.get("boq_line_code", ""),
            ip_address=get_client_ip(request),
        )
        out = StockHandoffSerializer(handoff, context={"request": request})
        return Response(out.data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ConfirmHandoffSerializer, responses=StockHandoffSerializer)
    @action(detail=True, methods=["post"], url_path="confirm")
    def confirm(self, request, pk=None):
        serializer = ConfirmHandoffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        handoff = services.confirm_handoff(
            handoff_id=pk,
            confirming_user=request.user,
            verification_token=serializer.validated_data.get("verification_token") or None,
            ip_address=get_client_ip(request),
        )
        return Response(StockHandoffSerializer(handoff, context={"request": request}).data)

    @extend_schema(request=DisputeHandoffSerializer, responses=StockHandoffSerializer)
    @action(detail=True, methods=["post"], url_path="dispute")
    def dispute(self, request, pk=None):
        serializer = DisputeHandoffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        handoff = services.dispute_handoff(
            handoff_id=pk,
            confirming_user=request.user,
            actual_received_qty=serializer.validated_data["actual_received_qty"],
            notes=serializer.validated_data["notes"],
            ip_address=get_client_ip(request),
        )
        return Response(StockHandoffSerializer(handoff, context={"request": request}).data)

    @extend_schema(request=CancelHandoffSerializer, responses=StockHandoffSerializer)
    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        serializer = CancelHandoffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        handoff = services.cancel_handoff(
            handoff_id=pk,
            actor=request.user,
            reason=serializer.validated_data["reason"],
            ip_address=get_client_ip(request),
        )
        return Response(StockHandoffSerializer(handoff, context={"request": request}).data)

    @extend_schema(request=ResolveDisputeSerializer, responses=StockHandoffSerializer)
    @action(detail=True, methods=["post"], url_path="resolve")
    def resolve(self, request, pk=None):
        serializer = ResolveDisputeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        handoff = services.resolve_disputed_handoff(
            handoff_id=pk,
            manager=request.user,
            resolution_action=serializer.validated_data["resolution_action"],
            notes=serializer.validated_data["notes"],
            verified_base_qty=serializer.validated_data.get("verified_base_qty"),
            ip_address=get_client_ip(request),
        )
        return Response(StockHandoffSerializer(handoff, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request, pk=None):
        handoff = self.get_object()
        pdf_bytes = generate_gin_pdf(handoff)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{handoff.gin_number}.pdf"'
        return resp


class CycleCountSessionViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = CycleCountSession.objects.none()
    filterset_fields = ["status", "warehouse", "assigned_auditor"]
    search_fields = ["session_code", "warehouse__code", "warehouse__name"]

    def get_permissions(self):
        if self.action in ("create", "approve_adjustments"):
            return [IsManagerOrAbove()]
        if self.action == "submit":
            return [require_roles(User.Role.AUDITOR, User.Role.ADMIN)()]
        return [require_roles(*(MANAGER_ROLES | {User.Role.AUDITOR}))()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CycleCountSession.objects.none()
        user = self.request.user
        qs = CycleCountSession.objects.select_related(
            "warehouse", "assigned_auditor", "reviewed_by"
        ).prefetch_related("lines__item")
        if user.role == User.Role.AUDITOR and not user.is_superuser:
            qs = qs.filter(assigned_auditor=user)
        return qs

    def get_serializer_class(self):
        if getattr(self, "swagger_fake_view", False) or not self.request or not self.request.user.is_authenticated:
            return BlindCycleCountSessionSerializer
        if self.action == "create":
            return CycleCountCreateSerializer
        if self.request.user.role == User.Role.AUDITOR and not self.request.user.is_superuser:
            return BlindCycleCountSessionSerializer
        return ManagerCycleCountSessionSerializer

    def _serialize_session(self, session: CycleCountSession) -> dict:
        ser_cls = _get_cycle_count_serializer_class(session, self.request.user)
        return ser_cls(session, context={"request": self.request}).data

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            data = [self._serialize_session(session) for session in page]
            return self.get_paginated_response(data)
        return Response([self._serialize_session(session) for session in queryset])

    def retrieve(self, request, *args, **kwargs):
        session = self.get_object()
        return Response(self._serialize_session(session))

    def create(self, request, *args, **kwargs):
        serializer = CycleCountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse_id"])
        auditor = get_object_or_404(User, pk=data["auditor_id"])
        session = services.create_blind_cycle_count(
            warehouse=warehouse,
            auditor=auditor,
            max_items=data.get("max_items", 12),
            tolerance_pct=data.get("tolerance_pct", Decimal("1.00")),
            actor=request.user,
            ip_address=get_client_ip(request),
        )
        return Response(self._serialize_session(session), status=status.HTTP_201_CREATED)

    @extend_schema(request=CycleCountSubmitSerializer, responses=BlindCycleCountSessionSerializer)
    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        serializer = CycleCountSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.submit_blind_cycle_count(
            session_id=pk,
            auditor=request.user,
            counts_payload=serializer.validated_data["counts"],
            ip_address=get_client_ip(request),
        )
        return Response(self._serialize_session(session))

    @extend_schema(request=CycleCountApproveSerializer, responses=ManagerCycleCountSessionSerializer)
    @action(detail=True, methods=["post"], url_path="approve-adjustments")
    def approve_adjustments(self, request, pk=None):
        serializer = CycleCountApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.approve_cycle_count_adjustments(
            session_id=pk,
            manager=request.user,
            notes=serializer.validated_data.get("notes", ""),
            approved_line_ids=serializer.validated_data.get("approved_line_ids"),
            ip_address=get_client_ip(request),
        )
        return Response(self._serialize_session(session))


class StockLedgerViewSet(viewsets.ReadOnlyModelViewSet):
    """Immutable append-only StockLedger API (read, CSV export, and manager reversal only)."""

    serializer_class = StockLedgerSerializer
    permission_classes = [IsAuthenticated, IsNotAuditor]
    filterset_fields = [
        "warehouse",
        "item",
        "movement_type",
        "reference_type",
        "project_code",
        "boq_line_code",
    ]
    search_fields = ["document_number", "item__sku", "item__name", "project_code", "boq_line_code", "notes"]

    def get_queryset(self):
        qs = StockLedger.objects.select_related(
            "warehouse", "item", "created_by", "confirmed_by"
        ).all()
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            parsed = parse_date(date_from)
            if parsed:
                qs = qs.filter(created_at__date__gte=parsed)
        if date_to:
            parsed = parse_date(date_to)
            if parsed:
                qs = qs.filter(created_at__date__lte=parsed)
        return qs

    @action(detail=False, methods=["get"], url_path="export")
    def export_csv(self, request):
        qs = self.filter_queryset(self.get_queryset())
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="stock_ledger.csv"'
        writer = csv.writer(response)
        writer.writerow(
            [
                "Timestamp (UTC)",
                "Document Number",
                "Warehouse",
                "SKU",
                "Item Name",
                "Movement Type",
                "Entered Qty",
                "Entered UOM",
                "Base Qty",
                "Base UOM",
                "Unit Cost",
                "Total Cost",
                "Balance After",
                "Project Code",
                "BOQ Line Code",
                "Reference Type",
                "Reason Code",
                "Created By",
                "Confirmed By",
                "Notes",
            ]
        )
        for row in qs.iterator(chunk_size=500):
            writer.writerow(
                [
                    row.created_at.isoformat(),
                    row.document_number,
                    row.warehouse.code,
                    row.item.sku,
                    row.item.name,
                    row.movement_type,
                    row.entered_qty,
                    row.entered_uom,
                    row.base_qty,
                    row.item.base_uom,
                    row.unit_cost,
                    row.total_cost,
                    row.balance_after,
                    row.project_code or "",
                    row.boq_line_code or "",
                    row.reference_type,
                    row.reason_code,
                    row.created_by.username,
                    row.confirmed_by.username if row.confirmed_by else "",
                    row.notes,
                ]
            )
        return response

    @extend_schema(request=ReverseLedgerSerializer, responses=StockLedgerSerializer)
    @action(
        detail=True,
        methods=["post"],
        url_path="reverse",
        permission_classes=[IsManagerOrAbove],
    )
    def reverse(self, request, pk=None):
        serializer = ReverseLedgerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reversal = services.reverse_ledger_entry(
            ledger_id=pk,
            actor=request.user,
            reason_code=serializer.validated_data["reason_code"],
            notes=serializer.validated_data["notes"],
            ip_address=get_client_ip(request),
        )
        return Response(StockLedgerSerializer(reversal).data, status=status.HTTP_201_CREATED)
