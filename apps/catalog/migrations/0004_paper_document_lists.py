"""Documents returned lists now follow Latitude's paper sheet "Debrief: order of documents
returned" (identical in the LT111, LT139 and LT056 packs), replacing the Myca-based lists."""

from django.db import migrations

CORE = [
    "Latitude manifest",
    "Latitude RCN",
    "Loading weighbridge slip",
    "Offloading weighbridge slip",
]
CUSTOMS = ["Asycuda release order", "ASYCUDA World (CE20)"]
EXTRAS = [
    "Vic Falls custom levy",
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
SHORTAGE = ["Declaration of shortage", "Shortage incident report", "Other"]
IN_APP = {"Declaration of shortage"}

# Cross-border and edible oil trips go through customs, so those two lines are required there.
REQUIRED = {
    "F": CORE + CUSTOMS,
    "EO": CORE + CUSTOMS,
    "L": list(CORE),
    "FL": list(CORE),
    "LV": list(CORE),
}


def apply(apps, schema_editor):
    TripType = apps.get_model("catalog", "TripType")
    TripDocument = apps.get_model("catalog", "TripDocument")
    TripTypeDocument = apps.get_model("catalog", "TripTypeDocument")
    for code, required in REQUIRED.items():
        trip_type = TripType.objects.filter(code=code).first()
        if trip_type is None:
            continue
        optional = [d for d in CUSTOMS if d not in required] + EXTRAS + SHORTAGE
        TripTypeDocument.objects.filter(trip_type=trip_type).delete()
        rows = [(d, True) for d in required] + [(d, False) for d in optional]
        for order, (name, is_required) in enumerate(rows):
            document, _ = TripDocument.objects.get_or_create(
                name=name, defaults={"made_in_app": name in IN_APP}
            )
            TripTypeDocument.objects.create(
                trip_type=trip_type,
                document=document,
                required=is_required,
                sort_order=order,
            )
    # The old Myca-only documents that no trip type uses any more.
    used = set(TripTypeDocument.objects.values_list("document_id", flat=True))
    TripDocument.objects.exclude(pk__in=used).delete()


class Migration(migrations.Migration):
    dependencies = [("catalog", "0003_seed_dar_zambia_and_products")]
    # Reverse is a no-op: an admin may have edited these rows since.
    operations = [migrations.RunPython(apply, migrations.RunPython.noop)]
