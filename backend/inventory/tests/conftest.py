from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from core.models import User
from inventory.models import Item, ItemUOMConversion, Warehouse


@pytest.fixture(autouse=True)
def _eager_celery(settings):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True


@pytest.fixture
def users(db):
    def _make(username, role, is_super=False):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@test.local",
            password="TestPassword123!",
            role=role,
            is_staff=is_super,
            is_superuser=is_super,
        )
        return user

    return {
        "admin": _make("admin_u", User.Role.ADMIN, is_super=True),
        "director": _make("director_u", User.Role.DIRECTOR),
        "manager": _make("manager_u", User.Role.INVENTORY_MANAGER),
        "storekeeper": _make("storekeeper_u", User.Role.STOREKEEPER),
        "engineer": _make("engineer_u", User.Role.SITE_ENGINEER),
        "engineer2": _make("engineer2_u", User.Role.SITE_ENGINEER),
        "auditor": _make("auditor_u", User.Role.AUDITOR),
    }


@pytest.fixture
def warehouses(db):
    main = Warehouse.objects.create(code="WH-MAIN", name="Main Central Store", location="Kaliti")
    bole = Warehouse.objects.create(code="WH-BOLE", name="Bole Site Store", location="Bole")
    return {"main": main, "bole": bole}


@pytest.fixture
def items(db):
    cement = Item.objects.create(
        sku="cem-opc-50",
        name="OPC Cement 50kg",
        category=Item.Category.CEMENT,
        base_uom="bag",
        reorder_level=Decimal("20.0000"),
        is_high_value=False,
    )
    ItemUOMConversion.objects.create(item=cement, from_uom="quintal", multiplier_to_base=Decimal("2"))
    ItemUOMConversion.objects.create(item=cement, from_uom="ton", multiplier_to_base=Decimal("20"))

    rebar = Item.objects.create(
        sku="REB-12MM",
        name="Rebar 12mm",
        category=Item.Category.STEEL,
        base_uom="bar",
        reorder_level=Decimal("50.0000"),
        is_high_value=True,
    )
    ItemUOMConversion.objects.create(item=rebar, from_uom="ton", multiplier_to_base=Decimal("94"))
    ItemUOMConversion.objects.create(item=rebar, from_uom="bundle", multiplier_to_base=Decimal("10"))

    return {"cement": cement, "rebar": rebar}


@pytest.fixture
def api_client():
    return APIClient()
