from decimal import Decimal

import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_full_http_e2e_role_workflow_and_openapi_docs(users, warehouses, items):
    client = APIClient()

    # 1. Health & OpenAPI schema/docs
    assert client.get("/api/health/").status_code == 200
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200

    # 2. JWT Login as Storekeeper
    login_resp = client.post(
        "/api/auth/login/",
        {"username": "storekeeper_u", "password": "TestPassword123!"},
        format="json",
    )
    assert login_resp.status_code == 200
    sk_access = login_resp.json()["access"]
    sk_refresh = login_resp.json()["refresh"]
    assert login_resp.json()["user"]["role"] == "STOREKEEPER"

    # Refresh token flow
    refresh_resp = client.post("/api/auth/refresh/", {"refresh": sk_refresh}, format="json")
    assert refresh_resp.status_code == 200
    assert "access" in refresh_resp.json()

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {sk_access}")

    # 3. Storekeeper records GRN via HTTP API
    wh = warehouses["main"]
    cement = items["cement"]
    grn_resp = client.post(
        "/api/inventory/grns/",
        {
            "warehouse_id": wh.id,
            "supplier_name": "E2E Cement Supplier",
            "delivery_note_ref": "DN-E2E-1",
            "items": [
                {
                    "item_id": cement.id,
                    "entered_qty": "25.0000",
                    "entered_uom": "quintal",
                    "unit_cost_excl_vat": "1150.00",
                }
            ],
        },
        format="json",
    )
    assert grn_resp.status_code == 201
    assert grn_resp.json()["items"][0]["base_qty"] == "50.0000"

    # 4. Storekeeper creates Handoff via HTTP API
    eng = users["engineer"]
    handoff_resp = client.post(
        "/api/inventory/handoffs/",
        {
            "warehouse_id": wh.id,
            "item_id": cement.id,
            "receiver_id": eng.id,
            "qty": "10",
            "uom": "quintal",
            "project_code": "PRJ-E2E",
            "boq_line_code": "BOQ-E2E-01",
        },
        format="json",
    )
    assert handoff_resp.status_code == 201
    handoff_data = handoff_resp.json()
    assert handoff_data["status"] == "PENDING_HANDOFF"
    assert handoff_data["issued_base_qty"] == "20.0000"
    assert handoff_data["qr_payload"] is not None

    # 5. Wrong engineer gets 403 on confirm
    client.force_authenticate(user=users["engineer2"])
    wrong_confirm = client.post(f"/api/inventory/handoffs/{handoff_data['id']}/confirm/", {}, format="json")
    assert wrong_confirm.status_code == 403

    # 6. Assigned engineer sees pending handoff (without qr_payload leak) & confirms
    client.force_authenticate(user=eng)
    list_resp = client.get("/api/inventory/handoffs/?status=PENDING_HANDOFF")
    assert list_resp.status_code == 200
    assert list_resp.json()["results"][0]["qr_payload"] is None

    confirm_resp = client.post(f"/api/inventory/handoffs/{handoff_data['id']}/confirm/", {}, format="json")
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["status"] == "CONFIRMED"

    # 7. Manager checks Dashboard KPIs & CSV Ledger Export
    client.force_authenticate(user=users["manager"])
    dash_resp = client.get("/api/inventory/dashboard/")
    assert dash_resp.status_code == 200
    assert Decimal(dash_resp.json()["total_stock_value"]) == Decimal("34500.00")

    csv_resp = client.get("/api/inventory/ledger/export/")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp["Content-Type"]
    csv_text = csv_resp.content.decode("utf-8")
    assert "CEM-OPC-50" in csv_text
    assert "PRJ-E2E" in csv_text
