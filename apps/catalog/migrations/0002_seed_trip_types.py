"""Seed the five trip types from SPEC.md section 3 (from Myca) with their documents."""

from django.db import migrations

COMMON = [
    "Briefing/debriefing form",
    "Petty cash voucher",
    "Road manifest",
    "Road consignment note",
    "Document return checklist",
]
IN_APP = {
    "Briefing/debriefing form",
    "Petty cash voucher",
    "Document return checklist",
    "Declaration of shortage",
}
SHORTAGE = ["Declaration of shortage", "Shortage incident report", "Other"]

# code: (name, required, optional)
TRIP_TYPES = {
    "F": (
        "Cross-Border Fuel",
        COMMON
        + [
            "Commercial invoice",
            "Loading/delivery voucher",
            "Tanker inspection report",
            "Customs exit note",
            "Customs release order",
            "Customs declaration",
            "Certificate of marking",
            "Marked petroleum certificate",
            "Fuel received voucher",
        ],
        [
            "Customs payment receipt",
            "Transit declaration",
            "Transit authorization",
            "Temporary import permit",
            "TRA EFT",
            "Tanzania road tax",
            "Tanzania income tax",
            "Tanzania health certificate",
            "Toll road fee receipt",
            "Road tax receipt",
            "Fuel purchase receipt",
            "Parking receipt",
            "Weighbridge ticket",
            "Fuel delivery note",
        ]
        + SHORTAGE,
    ),
    "L": (
        "Local Parrogate",
        COMMON + ["Weighbridge ticket"],
        ["Toll road fee receipt"] + SHORTAGE,
    ),
    "EO": (
        "Edible Oil",
        COMMON
        + [
            "Clearance certificate",
            "Commercial invoice",
            "Customs release order",
            "Customs declaration",
            "Customs exit note",
            "Loading weighbridge ticket",
            "Delivery weighbridge ticket",
        ],
        [
            "Toll road fee receipt",
            "Road tax receipt",
            "Tanzania road tax",
            "Tanzania income tax",
            "Fuel purchase receipt",
        ]
        + SHORTAGE,
    ),
    "FL": (
        "Fuel Local",
        COMMON + ["Fuel received voucher", "Gate pass"],
        ["Toll road fee receipt", "Fuel purchase receipt"] + SHORTAGE,
    ),
    # The Myca screenshot was cut off after "document return checklist"; check for more.
    "LV": (
        "Local Vamara",
        list(COMMON),
        ["Gate pass", "Weighbridge ticket", "Toll road fee receipt"] + SHORTAGE,
    ),
}


def seed(apps, schema_editor):
    TripType = apps.get_model("catalog", "TripType")
    TripDocument = apps.get_model("catalog", "TripDocument")
    TripTypeDocument = apps.get_model("catalog", "TripTypeDocument")
    for code, (name, required, optional) in TRIP_TYPES.items():
        trip_type, _ = TripType.objects.get_or_create(code=code, defaults={"name": name})
        rows = [(d, True) for d in required] + [(d, False) for d in optional]
        for order, (doc_name, is_required) in enumerate(rows):
            document, _ = TripDocument.objects.get_or_create(
                name=doc_name, defaults={"made_in_app": doc_name in IN_APP}
            )
            TripTypeDocument.objects.get_or_create(
                trip_type=trip_type,
                document=document,
                defaults={"required": is_required, "sort_order": order},
            )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]
    # Reverse is a no-op: an admin may have edited these rows since.
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
