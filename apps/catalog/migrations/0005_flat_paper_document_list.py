"""Documents returned: every trip type lists all 18 lines of the paper sheet "Debrief: order of
documents returned", and none of them is mandatory."""

from django.db import migrations

PAPER_LIST = [
    "Latitude manifest",
    "Latitude RCN",
    "Loading weighbridge slip",
    "Offloading weighbridge slip",
    "Asycuda release order",
    "ASYCUDA World (CE20)",
    "Custom levy",
    "Carbon tax",
    "CVG",
    "EMA",
    "Zimbabwe toll",
    "Livingstone bridge fee",
    "Parking ZIM",
    "Ministry of Health (COVID-19)",
    "Ministry of Health (COVID-19) - Wilson Milanzi",
    "Truck park receipt",
    "Zambia council levy",
    "Tolls Zambia",
]
CODES = ["F", "L", "EO", "FL", "LV"]


def apply(apps, schema_editor):
    TripType = apps.get_model("catalog", "TripType")
    TripDocument = apps.get_model("catalog", "TripDocument")
    TripTypeDocument = apps.get_model("catalog", "TripTypeDocument")
    old = TripDocument.objects.filter(name="Vic Falls custom levy").first()
    if old is not None and not TripDocument.objects.filter(name="Custom levy").exists():
        old.name = "Custom levy"
        old.save()
    for code in CODES:
        trip_type = TripType.objects.filter(code=code).first()
        if trip_type is None:
            continue
        TripTypeDocument.objects.filter(trip_type=trip_type).delete()
        for order, name in enumerate(PAPER_LIST):
            document, _ = TripDocument.objects.get_or_create(
                name=name, defaults={"made_in_app": False}
            )
            TripTypeDocument.objects.create(
                trip_type=trip_type, document=document, required=False, sort_order=order
            )
    used = set(TripTypeDocument.objects.values_list("document_id", flat=True))
    TripDocument.objects.exclude(pk__in=used).delete()


class Migration(migrations.Migration):
    dependencies = [("catalog", "0004_paper_document_lists")]
    # Reverse is a no-op: an admin may have edited these rows since.
    operations = [migrations.RunPython(apply, migrations.RunPython.noop)]
