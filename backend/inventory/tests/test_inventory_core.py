from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.utils import timezone

from core.models import AuditLog, NotificationLog
from inventory import services
from inventory.models import (
    CycleCountSession,
    GoodsReceipt,
    Item,
    ItemUOMConversion,
    StockBalance,
    StockHandoff,
    StockLedger,
    Warehouse,
)
from inventory.pdf import render_gin_html
from inventory.tasks import check_stale_handoffs, generate_weekly_blind_counts


@pytest.mark.django_db
def test_uom_conversions_and_invalid_uom_rejection(items):
    cement = items["cement"]
    rebar = items["rebar"]

    assert cement.sku == "CEM-OPC-50"
    assert services.convert_to_base_uom(cement, 5, "bag") == Decimal("5.0000")
    assert services.convert_to_base_uom(cement, "3.5", "QUINTAL") == Decimal("7.0000")
    assert services.convert_to_base_uom(rebar, 2, "ton") == Decimal("188.0000")

    with pytest.raises(ValidationError):
        services.convert_to_base_uom(cement, 5, "pallet")

    with pytest.raises(ValidationError):
        services.convert_to_base_uom(cement, 0, "bag")

    with pytest.raises(ValidationError):
        services.convert_to_base_uom(cement, -2, "bag")

    with pytest.raises(ValidationError):
        ItemUOMConversion.objects.create(item=cement, from_uom="bag", multiplier_to_base=Decimal("1"))


@pytest.mark.django_db
def test_moving_average_cost_across_multiple_grns(users, warehouses, items):
    storekeeper = users["storekeeper"]
    wh = warehouses["main"]
    cement = items["cement"]

    # GRN 1: 10 quintals = 20 bags @ 1000.00 per bag
    grn1 = services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier A",
        delivery_note_ref="DN-001",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("10"),
                "entered_uom": "quintal",
                "unit_cost_excl_vat": Decimal("1000.00"),
            }
        ],
    )
    assert grn1.grn_number.startswith("GRN-")
    bal = StockBalance.objects.get(warehouse=wh, item=cement)
    assert bal.on_hand_qty == Decimal("20.0000")
    assert bal.moving_avg_cost == Decimal("1000.0000")

    # GRN 2: 30 bags @ 1200.00 per bag
    # Expected MAC = ((20 * 1000) + (30 * 1200)) / 50 = (20000 + 36000) / 50 = 1120.0000
    grn2 = services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier B",
        delivery_note_ref="DN-002",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("30"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1200.00"),
            }
        ],
    )
    assert grn2.grn_number != grn1.grn_number
    bal.refresh_from_db()
    assert bal.on_hand_qty == Decimal("50.0000")
    assert bal.moving_avg_cost == Decimal("1120.0000")

    ledger_rows = StockLedger.objects.filter(warehouse=wh, item=cement).order_by("created_at")
    assert ledger_rows.count() == 2
    assert ledger_rows[0].movement_type == StockLedger.MovementType.IN
    assert ledger_rows[1].balance_after == Decimal("50.0000")
    assert AuditLog.objects.filter(action="GOODS_RECEIPT_RECORDED").count() == 2


@pytest.mark.django_db
def test_prevent_over_issue_beyond_available_qty(users, warehouses, items):
    storekeeper = users["storekeeper"]
    engineer = users["engineer"]
    wh = warehouses["main"]
    cement = items["cement"]

    services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier A",
        delivery_note_ref="DN-100",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("50"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1100.00"),
            }
        ],
    )

    # Reserve 35 bags via first pending handoff
    services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("35"),
        uom="bag",
        project_code="PRJ-01",
    )

    bal = StockBalance.objects.get(warehouse=wh, item=cement)
    assert bal.on_hand_qty == Decimal("50.0000")
    assert bal.reserved_qty == Decimal("35.0000")
    assert bal.available_qty == Decimal("15.0000")

    # Attempt to issue 8 quintals = 16 bags (> 15 available) -> must fail
    with pytest.raises(ValidationError, match="Insufficient available stock"):
        services.create_handoff(
            storekeeper=storekeeper,
            receiver=engineer,
            warehouse=wh,
            item=cement,
            qty=Decimal("8"),
            uom="quintal",
        )

    bal.refresh_from_db()
    assert bal.reserved_qty == Decimal("35.0000")


@pytest.mark.django_db
def test_two_party_handoff_confirm_wrong_user_and_dispute_lifecycle(users, warehouses, items):
    storekeeper = users["storekeeper"]
    engineer = users["engineer"]
    engineer2 = users["engineer2"]
    manager = users["manager"]
    wh = warehouses["main"]
    cement = items["cement"]

    services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier A",
        delivery_note_ref="DN-200",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("40"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1000.00"),
            }
        ],
    )

    # 1. Reserve -> Wrong user cannot confirm -> Valid user confirms (low-stock triggers since 40-25=15 <= 20)
    h1 = services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("25"),
        uom="bag",
        project_code="PRJ-TWR",
        boq_line_code="BOQ-001",
    )
    assert h1.status == StockHandoff.Status.PENDING_HANDOFF

    with pytest.raises(PermissionDenied):
        services.confirm_handoff(h1.id, engineer2, verification_token=h1.verification_token)

    with pytest.raises(ValidationError, match="QR verification token"):
        services.confirm_handoff(h1.id, engineer, verification_token="bad-token")

    confirmed = services.confirm_handoff(h1.id, engineer, verification_token=h1.verification_token)
    assert confirmed.status == StockHandoff.Status.CONFIRMED
    assert confirmed.confirmed_base_qty == Decimal("25.0000")

    bal = StockBalance.objects.get(warehouse=wh, item=cement)
    assert bal.on_hand_qty == Decimal("15.0000")
    assert bal.reserved_qty == Decimal("0.0000")

    out_entry = StockLedger.objects.get(reference_id=str(h1.id))
    assert out_entry.movement_type == StockLedger.MovementType.OUT
    assert out_entry.base_qty == Decimal("-25.0000")
    assert out_entry.project_code == "PRJ-TWR"
    assert out_entry.boq_line_code == "BOQ-001"
    assert NotificationLog.objects.filter(title__startswith="Low Stock Alert").exists()

    # 2. Reserve -> Dispute -> Manager resolves with COMMIT_CONFIRMED
    h2 = services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("10"),
        uom="bag",
    )
    disputed = services.dispute_handoff(
        h2.id, engineer, actual_received_qty=Decimal("8"), notes="2 bags torn on delivery"
    )
    assert disputed.status == StockHandoff.Status.DISPUTED
    bal.refresh_from_db()
    assert bal.reserved_qty == Decimal("10.0000")  # reservation frozen
    assert bal.on_hand_qty == Decimal("15.0000")
    assert NotificationLog.objects.filter(severity=NotificationLog.Severity.URGENT).exists()

    resolved = services.resolve_disputed_handoff(
        h2.id, manager, resolution_action="COMMIT_CONFIRMED", notes="Verified 8 intact bags"
    )
    assert resolved.status == StockHandoff.Status.CONFIRMED
    assert resolved.confirmed_base_qty == Decimal("8.0000")
    bal.refresh_from_db()
    assert bal.reserved_qty == Decimal("0.0000")
    assert bal.on_hand_qty == Decimal("7.0000")

    # 3. Cancel pending handoff cleanly releases reservation
    h3 = services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("5"),
        uom="bag",
    )
    cancelled = services.cancel_handoff(h3.id, storekeeper, reason="Truck breakdown")
    assert cancelled.status == StockHandoff.Status.CANCELLED
    bal.refresh_from_db()
    assert bal.reserved_qty == Decimal("0.0000")
    assert bal.on_hand_qty == Decimal("7.0000")


@pytest.mark.django_db
def test_stock_ledger_and_audit_log_immutability_and_reversal(users, warehouses, items, api_client):
    storekeeper = users["storekeeper"]
    manager = users["manager"]
    wh = warehouses["main"]
    cement = items["cement"]

    services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier A",
        delivery_note_ref="DN-300",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("20"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1000.00"),
            }
        ],
    )
    entry = StockLedger.objects.first()

    # Model-level immutability
    entry.notes = "Silent tamper"
    with pytest.raises(ValidationError, match="immutable"):
        entry.save()

    with pytest.raises(ValidationError, match="immutable"):
        entry.delete()

    with pytest.raises(ValidationError, match="immutable"):
        StockLedger.objects.filter(pk=entry.pk).update(base_qty=Decimal("9999"))

    with pytest.raises(ValidationError, match="immutable"):
        StockLedger.objects.filter(pk=entry.pk).delete()

    audit = AuditLog.objects.first()
    with pytest.raises(ValidationError, match="immutable"):
        audit.delete()

    # API-level immutability (PATCH/DELETE rejected)
    api_client.force_authenticate(user=manager)
    patch_resp = api_client.patch(f"/api/inventory/ledger/{entry.id}/", {"notes": "tamper"})
    assert patch_resp.status_code == 405
    del_resp = api_client.delete(f"/api/inventory/ledger/{entry.id}/")
    assert del_resp.status_code == 405

    # Reversal requires reason_code and notes
    with pytest.raises(ValidationError):
        services.reverse_ledger_entry(entry.id, manager, reason_code="", notes="oops")

    rev = services.reverse_ledger_entry(
        entry.id, manager, reason_code="DUPLICATE_GRN", notes="Duplicate receipt entry"
    )
    assert rev.reference_type == StockLedger.ReferenceType.REVERSAL
    assert rev.base_qty == Decimal("-20.0000")
    assert StockBalance.objects.get(warehouse=wh, item=cement).on_hand_qty == Decimal("0.0000")


@pytest.mark.django_db
def test_blind_cycle_count_security_and_reconciliation(users, warehouses, items, api_client):
    storekeeper = users["storekeeper"]
    auditor = users["auditor"]
    manager = users["manager"]
    wh = warehouses["main"]
    cement = items["cement"]
    rebar = items["rebar"]

    services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier A",
        delivery_note_ref="DN-400",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("100"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1000.00"),
            },
            {
                "item": rebar,
                "entered_qty": Decimal("50"),
                "entered_uom": "bar",
                "unit_cost_excl_vat": Decimal("900.00"),
            },
        ],
    )

    session = services.create_blind_cycle_count(
        warehouse=wh,
        auditor=auditor,
        max_items=10,
        tolerance_pct=Decimal("1.00"),
        actor=manager,
    )
    assert session.status == CycleCountSession.Status.OPEN
    assert all(line.expected_base_qty is None for line in session.lines.all())

    # Blind audit API security: Auditor cannot query stock-balances or ledger
    api_client.force_authenticate(user=auditor)
    assert api_client.get("/api/inventory/stock-balances/").status_code == 403
    assert api_client.get("/api/inventory/ledger/").status_code == 403

    # Blind audit API security: Auditor GET cycle count must NEVER expose expected/variance/unit_cost
    resp = api_client.get(f"/api/inventory/cycle-counts/{session.id}/")
    assert resp.status_code == 200
    payload = resp.json()
    assert len(payload["lines"]) == 2
    for line in payload["lines"]:
        assert "expected_base_qty" not in line
        assert "expected_qty" not in line
        assert "variance_qty" not in line
        assert "variance_pct" not in line
        assert "exceeds_tolerance" not in line
        assert "unit_cost" not in line

    # Auditor submits physical counts via API (rebar has -5 bar shrinkage = -10% > 1% tolerance)
    submit_payload = {
        "counts": [
            {"item_id": cement.id, "counted_base_qty": "100.0000", "auditor_notes": "Exact stack"},
            {"item_id": rebar.id, "counted_base_qty": "45.0000", "auditor_notes": "5 bars missing"},
        ]
    }
    submit_resp = api_client.post(
        f"/api/inventory/cycle-counts/{session.id}/submit/",
        submit_payload,
        format="json",
    )
    assert submit_resp.status_code == 200
    # Still SUBMITTED (not yet reviewed/closed) -> Auditor response must still hide expected_base_qty/unit_cost
    for line in submit_resp.json()["lines"]:
        assert "expected_base_qty" not in line
        assert "unit_cost" not in line

    # Manager inspects SUBMITTED session and sees exact variance & unit_cost
    api_client.force_authenticate(user=manager)
    mgr_resp = api_client.get(f"/api/inventory/cycle-counts/{session.id}/")
    assert mgr_resp.status_code == 200
    mgr_lines = {l["sku"]: l for l in mgr_resp.json()["lines"]}
    assert mgr_lines["CEM-OPC-50"]["variance_qty"] == "0.0000"
    assert mgr_lines["CEM-OPC-50"]["exceeds_tolerance"] is False
    assert mgr_lines["REB-12MM"]["expected_base_qty"] == "50.0000"
    assert mgr_lines["REB-12MM"]["counted_base_qty"] == "45.0000"
    assert mgr_lines["REB-12MM"]["variance_qty"] == "-5.0000"
    assert mgr_lines["REB-12MM"]["variance_pct"] == "-10.0000"
    assert mgr_lines["REB-12MM"]["exceeds_tolerance"] is True
    assert mgr_lines["REB-12MM"]["unit_cost"] == "900.0000"

    # Manager approves adjustments -> posts ADJUSTMENT_OUT for REB-12MM
    approve_resp = api_client.post(
        f"/api/inventory/cycle-counts/{session.id}/approve-adjustments/",
        {"notes": "Verified shortage with security log"},
        format="json",
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "REVIEWED"

    rebar_bal = StockBalance.objects.get(warehouse=wh, item=rebar)
    assert rebar_bal.on_hand_qty == Decimal("45.0000")
    adj_entry = StockLedger.objects.get(
        reference_type=StockLedger.ReferenceType.CYCLE_COUNT,
        reference_id=str(session.id),
    )
    assert adj_entry.movement_type == StockLedger.MovementType.ADJUSTMENT_OUT
    assert adj_entry.base_qty == Decimal("-5.0000")

    # Once REVIEWED (closed), Auditor can view closed summary if needed
    api_client.force_authenticate(user=auditor)
    closed_resp = api_client.get(f"/api/inventory/cycle-counts/{session.id}/")
    assert closed_resp.status_code == 200
    assert closed_resp.json()["status"] == "REVIEWED"


@pytest.mark.django_db
def test_pdf_gate_pass_and_grn_endpoints(users, warehouses, items, api_client):
    storekeeper = users["storekeeper"]
    engineer = users["engineer"]
    wh = warehouses["main"]
    cement = items["cement"]

    grn = services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Mugher Cement",
        delivery_note_ref="DN-PDF-1",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("10"),
                "entered_uom": "quintal",
                "unit_cost_excl_vat": Decimal("1100.00"),
            }
        ],
    )
    handoff = services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("5"),
        uom="bag",
        project_code="PRJ-PDF",
    )

    html = render_gin_html(handoff)
    assert handoff.gin_number in html
    assert "data:image/png;base64," in html

    api_client.force_authenticate(user=storekeeper)
    gin_pdf_resp = api_client.get(f"/api/inventory/handoffs/{handoff.id}/pdf/")
    assert gin_pdf_resp.status_code == 200
    assert gin_pdf_resp["Content-Type"] == "application/pdf"
    assert gin_pdf_resp.content.startswith(b"%PDF-")
    assert len(gin_pdf_resp.content) > 500

    grn_pdf_resp = api_client.get(f"/api/inventory/grns/{grn.id}/pdf/")
    assert grn_pdf_resp.status_code == 200
    assert grn_pdf_resp["Content-Type"] == "application/pdf"
    assert grn_pdf_resp.content.startswith(b"%PDF-")
    assert len(grn_pdf_resp.content) > 500


@pytest.mark.django_db
def test_celery_jobs_and_seed_demo_data(users, warehouses, items):
    storekeeper = users["storekeeper"]
    engineer = users["engineer"]
    wh = warehouses["main"]
    cement = items["cement"]

    services.record_goods_receipt(
        user=storekeeper,
        warehouse=wh,
        supplier_name="Supplier X",
        delivery_note_ref="DN-TASK-1",
        items_payload=[
            {
                "item": cement,
                "entered_qty": Decimal("30"),
                "entered_uom": "bag",
                "unit_cost_excl_vat": Decimal("1000.00"),
            }
        ],
    )
    h = services.create_handoff(
        storekeeper=storekeeper,
        receiver=engineer,
        warehouse=wh,
        item=cement,
        qty=Decimal("5"),
        uom="bag",
    )
    # Backdate created_at beyond 24h
    StockHandoff.objects.filter(pk=h.pk).update(created_at=timezone.now() - timedelta(hours=30))

    stale_count = check_stale_handoffs()
    assert stale_count == 1
    assert NotificationLog.objects.filter(title__startswith="Stale Handoffs Alert").exists()

    created_sessions = generate_weekly_blind_counts()
    assert created_sessions >= 1
    assert CycleCountSession.objects.filter(status=CycleCountSession.Status.OPEN).exists()


@pytest.mark.django_db
def test_seed_demo_data_command():
    call_command("seed_demo_data")
    assert Warehouse.objects.count() == 2
    assert Item.objects.count() == 10
    assert GoodsReceipt.objects.count() == 2
    assert StockHandoff.objects.filter(status=StockHandoff.Status.CONFIRMED).count() == 2
    assert StockHandoff.objects.filter(status=StockHandoff.Status.PENDING_HANDOFF).count() == 1
    assert CycleCountSession.objects.filter(status=CycleCountSession.Status.OPEN).count() == 1
    # Verify idempotency on second run
    call_command("seed_demo_data")
    assert Item.objects.count() == 10
