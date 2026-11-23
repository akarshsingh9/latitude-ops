"""Seed the DAR - ZAMBIA cost template (Latitude's paper voucher, wireframe W7) and the two products."""

from decimal import Decimal

from django.db import migrations

# name, currency, amount, unit, default_quantity, note, on_by_default
DAR_ZAMBIA_LINES = [
    ("Road tolls", "USD", "240.00", "trip", "1", "", True),
    ("Satellite fee", "USD", "50.00", "trip", "1", "", True),
    ("Income tax", "USD", "62.00", "trip", "1", "", True),
    ("Driver bonus", "USD", "600.00", "trip", "1", "", True),
    ("Seal", "USD", "30.00", "trip", "1", "", True),
    ("Runner", "USD", "10.00", "trip", "1", "", True),
    ("Facilitation (loading & documentation)", "USD", "45.00", "trip", "1", "", True),
    ("Fuel top-up to border", "USD", "70.00", "trip", "1", "Only when needed", False),
    ("C29 once-off payment", "USD", "300.00", "truck", "1", "", False),
    ("Border levy", "ZMW", "250.00", "trip", "1", "Nakonde", True),
    ("Health fee", "ZMW", "300.00", "trip", "1", "Only when charged", False),
    ("Bridge fee", "ZMW", "500.00", "trip", "1", "TZS 50,000", True),
    ("Council levy", "ZMW", "150.00", "trip", "1", "TZS 15,000", True),
    ("Parking", "ZMW", "150.00", "day", "4", "", True),
    ("Port inspection fee", "ZMW", "140.00", "trip", "1", "", True),
]


def seed(apps, schema_editor):
    Route = apps.get_model("catalog", "Route")
    CostTemplate = apps.get_model("catalog", "CostTemplate")
    CostLine = apps.get_model("catalog", "CostLine")
    Product = apps.get_model("catalog", "Product")

    route, created = Route.objects.get_or_create(name="DAR - ZAMBIA", defaults={"source": "paper"})
    if created:
        template = CostTemplate.objects.create(route=route, version=1)
        for order, (name, currency, amount, unit, qty, note, on) in enumerate(DAR_ZAMBIA_LINES):
            CostLine.objects.create(
                template=template,
                name=name,
                currency=currency,
                amount=Decimal(amount),
                unit=unit,
                default_quantity=Decimal(qty),
                note=note,
                on_by_default=on,
                sort_order=order,
            )

    for name in ("Diesel (LSD)", "Petrol"):
        Product.objects.get_or_create(name=name, defaults={"loss_allowance_pct": Decimal("0.300")})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0002_seed_trip_types")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
