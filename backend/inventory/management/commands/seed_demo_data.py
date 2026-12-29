from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import User
from inventory import services
from inventory.models import (
    CycleCountSession,
    Item,
    ItemUOMConversion,
    StockHandoff,
    StockLedger,
    Warehouse,
)


class Command(BaseCommand):
    help = "Seed realistic construction inventory demo users, warehouses, SKUs, GRNs, handoffs, and blind cycle count."

    def handle(self, *args, **options):
        users_spec = [
            ("admin", User.Role.ADMIN, "Abebe", "Kebede", "+251911000001", True),
            ("director", User.Role.DIRECTOR, "Tigist", "Tadesse", "+251911000002", False),
            ("manager", User.Role.INVENTORY_MANAGER, "Dawit", "Mekonnen", "+251911000003", False),
            ("storekeeper", User.Role.STOREKEEPER, "Yonas", "Alemu", "+251911000004", False),
            ("engineer", User.Role.SITE_ENGINEER, "Hanna", "Girma", "+251911000005", False),
            ("auditor", User.Role.AUDITOR, "Samuel", "Bekele", "+251911000006", False),
        ]

        users: dict[str, User] = {}
        with transaction.atomic():
            for username, role, first, last, phone, is_super in users_spec:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        "email": f"{username}@buildstore.local",
                        "first_name": first,
                        "last_name": last,
                        "role": role,
                        "phone_number": phone,
                        "is_staff": is_super,
                        "is_superuser": is_super,
                    },
                )
                if created:
                    user.set_password("DemoPass123!")
                    user.save()
                users[username] = user

            wh_main, _ = Warehouse.objects.get_or_create(
                code="WH-MAIN",
                defaults={
                    "name": "Main Central Store",
                    "location": "Kaliti Industrial Yard, Addis Ababa",
                },
            )
            wh_bole, _ = Warehouse.objects.get_or_create(
                code="WH-BOLE",
                defaults={
                    "name": "Bole Site Store",
                    "location": "Bole Tower Project Site B, Addis Ababa",
                },
            )

            items_spec = [
                (
                    "CEM-OPC-50",
                    "Ordinary Portland Cement 42.5R (50kg)",
                    Item.Category.CEMENT,
                    "bag",
                    Decimal("120"),
                    5,
                    False,
                    [("quintal", Decimal("2")), ("ton", Decimal("20"))],
                ),
                (
                    "REB-12MM",
                    "Deformed Rebar 12mm (12m Bar)",
                    Item.Category.STEEL,
                    "bar",
                    Decimal("150"),
                    10,
                    True,
                    [("ton", Decimal("94")), ("bundle", Decimal("10"))],
                ),
                (
                    "REB-16MM",
                    "Deformed Rebar 16mm (12m Bar)",
                    Item.Category.STEEL,
                    "bar",
                    Decimal("100"),
                    10,
                    True,
                    [("ton", Decimal("53")), ("bundle", Decimal("5"))],
                ),
                (
                    "SAND-WASHED",
                    "Washed River Sand",
                    Item.Category.AGGREGATE,
                    "m3",
                    Decimal("20"),
                    3,
                    False,
                    [("truck_16m3", Decimal("16")), ("dump_10m3", Decimal("10"))],
                ),
                (
                    "AGG-02",
                    "Crushed Basalt Aggregate 02 (19mm)",
                    Item.Category.AGGREGATE,
                    "m3",
                    Decimal("25"),
                    3,
                    False,
                    [("truck_16m3", Decimal("16"))],
                ),
                (
                    "HCB-20CM",
                    "Hollow Concrete Block 20x20x40cm",
                    Item.Category.OTHER,
                    "piece",
                    Decimal("600"),
                    5,
                    False,
                    [("pallet_100", Decimal("100"))],
                ),
                (
                    "PLYWOOD-18MM",
                    "Phenolic Formwork Plywood 18mm (1.22x2.44m)",
                    Item.Category.TIMBER,
                    "sheet",
                    Decimal("40"),
                    7,
                    True,
                    [("pack_10", Decimal("10"))],
                ),
                (
                    "BINDING-WIRE",
                    "Annealed Steel Binding Wire 1.6mm",
                    Item.Category.HARDWARE,
                    "kg",
                    Decimal("75"),
                    5,
                    False,
                    [("roll", Decimal("25"))],
                ),
                (
                    "NAIL-10CM",
                    "Common Steel Wire Nails 10cm",
                    Item.Category.HARDWARE,
                    "kg",
                    Decimal("60"),
                    5,
                    False,
                    [("carton_20kg", Decimal("20"))],
                ),
                (
                    "PAINT-WHITE-20L",
                    "Weather-Shield Exterior White Emulsion Paint",
                    Item.Category.FINISHING,
                    "liter",
                    Decimal("80"),
                    7,
                    True,
                    [("pail_20l", Decimal("20"))],
                ),
            ]

            items: dict[str, Item] = {}
            for sku, name, cat, base_uom, reorder, lead_days, high_val, conversions in items_spec:
                item, _ = Item.objects.get_or_create(
                    sku=sku,
                    defaults={
                        "name": name,
                        "category": cat,
                        "base_uom": base_uom,
                        "reorder_level": reorder,
                        "lead_time_days": lead_days,
                        "is_high_value": high_val,
                    },
                )
                for from_uom, mult in conversions:
                    ItemUOMConversion.objects.get_or_create(
                        item=item,
                        from_uom=from_uom,
                        defaults={"multiplier_to_base": mult},
                    )
                items[sku] = item

        if StockLedger.objects.exists():
            self.stdout.write(
                self.style.WARNING(
                    "StockLedger already has entries; ensured users/warehouses/SKUs exist and skipped transaction seeding."
                )
            )
            return

        storekeeper = users["storekeeper"]
        engineer = users["engineer"]
        auditor = users["auditor"]
        manager = users["manager"]

        # Opening Stock GRN 1 -> Main Central Store
        services.record_goods_receipt(
            user=storekeeper,
            warehouse=wh_main,
            supplier_name="Mugher Cement & Steel Trading PLC",
            delivery_note_ref="DN-2026-8801",
            items_payload=[
                {
                    "item": items["CEM-OPC-50"],
                    "entered_qty": Decimal("200"),
                    "entered_uom": "quintal",
                    "unit_cost_excl_vat": Decimal("1150.00"),
                },
                {
                    "item": items["REB-12MM"],
                    "entered_qty": Decimal("5"),
                    "entered_uom": "ton",
                    "unit_cost_excl_vat": Decimal("920.00"),
                },
                {
                    "item": items["REB-16MM"],
                    "entered_qty": Decimal("4"),
                    "entered_uom": "ton",
                    "unit_cost_excl_vat": Decimal("1640.00"),
                },
                {
                    "item": items["PLYWOOD-18MM"],
                    "entered_qty": Decimal("12"),
                    "entered_uom": "pack_10",
                    "unit_cost_excl_vat": Decimal("2850.00"),
                },
                {
                    "item": items["BINDING-WIRE"],
                    "entered_qty": Decimal("10"),
                    "entered_uom": "roll",
                    "unit_cost_excl_vat": Decimal("185.00"),
                },
                {
                    "item": items["NAIL-10CM"],
                    "entered_qty": Decimal("8"),
                    "entered_uom": "carton_20kg",
                    "unit_cost_excl_vat": Decimal("170.00"),
                },
                {
                    "item": items["PAINT-WHITE-20L"],
                    "entered_qty": Decimal("15"),
                    "entered_uom": "pail_20l",
                    "unit_cost_excl_vat": Decimal("390.00"),
                },
            ],
            notes="Opening physical inventory baseline for Main Central Store",
        )

        # Opening Stock GRN 2 -> Bole Site Store
        services.record_goods_receipt(
            user=storekeeper,
            warehouse=wh_bole,
            supplier_name="Rift Valley Aggregates & Masonry",
            delivery_note_ref="DN-2026-8809",
            items_payload=[
                {
                    "item": items["CEM-OPC-50"],
                    "entered_qty": Decimal("90"),
                    "entered_uom": "bag",
                    "unit_cost_excl_vat": Decimal("1180.00"),
                },
                {
                    "item": items["SAND-WASHED"],
                    "entered_qty": Decimal("4"),
                    "entered_uom": "truck_16m3",
                    "unit_cost_excl_vat": Decimal("2400.00"),
                },
                {
                    "item": items["AGG-02"],
                    "entered_qty": Decimal("3"),
                    "entered_uom": "truck_16m3",
                    "unit_cost_excl_vat": Decimal("2650.00"),
                },
                {
                    "item": items["HCB-20CM"],
                    "entered_qty": Decimal("24"),
                    "entered_uom": "pallet_100",
                    "unit_cost_excl_vat": Decimal("58.00"),
                },
            ],
            notes="Opening aggregate & masonry stock for Bole Tower Site B",
        )

        # 2 Confirmed Handoffs
        h1 = services.create_handoff(
            storekeeper=storekeeper,
            receiver=engineer,
            warehouse=wh_main,
            item=items["CEM-OPC-50"],
            qty=Decimal("25"),
            uom="quintal",
            project_code="PRJ-BOLE-TWR",
            boq_line_code="BOQ-STR-014",
        )
        services.confirm_handoff(
            handoff_id=h1.id,
            confirming_user=engineer,
            verification_token=h1.verification_token,
        )

        h2 = services.create_handoff(
            storekeeper=storekeeper,
            receiver=engineer,
            warehouse=wh_main,
            item=items["REB-12MM"],
            qty=Decimal("6"),
            uom="bundle",
            project_code="PRJ-BOLE-TWR",
            boq_line_code="BOQ-STR-021",
        )
        services.confirm_handoff(
            handoff_id=h2.id,
            confirming_user=engineer,
            verification_token=h2.verification_token,
        )

        # 1 Pending Handoff ready for Engineer QR scan / confirmation / dispute testing
        services.create_handoff(
            storekeeper=storekeeper,
            receiver=engineer,
            warehouse=wh_bole,
            item=items["HCB-20CM"],
            qty=Decimal("5"),
            uom="pallet_100",
            project_code="PRJ-BOLE-TWR",
            boq_line_code="BOQ-MAS-008",
        )

        # 1 Open Blind Cycle Count Session for Auditor
        if not CycleCountSession.objects.filter(status=CycleCountSession.Status.OPEN).exists():
            services.create_blind_cycle_count(
                warehouse=wh_main,
                auditor=auditor,
                max_items=6,
                tolerance_pct=Decimal("1.00"),
                actor=manager,
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded demo users (password: DemoPass123!), 2 warehouses, 10 SKUs, "
                "opening GRNs, 2 confirmed handoffs, 1 pending handoff, and 1 open blind cycle count."
            )
        )
