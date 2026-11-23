"""Seed the briefing checklist rows from SPEC.md section 3."""

from django.db import migrations

TRUCK = [
    "White book",
    "COF",
    "Third-party insurance",
    "Road tax",
    "Carriers licence",
    "Cross-border permit",
    "Toll card",
]
DRIVER = ["PSV licence", "Tanker medical", "Dangerous goods", "Passport"]


def seed(apps, schema_editor):
    DocumentType = apps.get_model("fleet", "DocumentType")
    for applies_to, names in (("truck", TRUCK), ("driver", DRIVER)):
        for order, name in enumerate(names):
            DocumentType.objects.get_or_create(
                applies_to=applies_to, name=name, defaults={"sort_order": order}
            )


class Migration(migrations.Migration):
    dependencies = [("fleet", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
