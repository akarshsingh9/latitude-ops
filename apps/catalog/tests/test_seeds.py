from decimal import Decimal

import pytest

from apps.catalog.models import Product, Route, TripType

pytestmark = pytest.mark.django_db


def _counts(code):
    trip_type = TripType.objects.get(code=code)
    docs = trip_type.type_documents.all()
    return docs.filter(required=True).count(), docs.filter(required=False).count()


@pytest.mark.parametrize(
    ("code", "required", "optional"),
    [("F", 0, 18), ("L", 0, 18), ("EO", 0, 18), ("FL", 0, 18), ("LV", 0, 18)],
)
def test_five_trip_types_follow_the_paper_sheet(code, required, optional):
    assert _counts(code) == (required, optional)


def test_exactly_five_trip_types_seeded():
    assert set(TripType.objects.values_list("code", flat=True)) == {"F", "L", "EO", "FL", "LV"}


def test_every_trip_type_lists_the_paper_sheet_in_order():
    for trip_type in TripType.objects.all():
        names = [td.document.name for td in trip_type.type_documents.all()]
        assert len(names) == 18
        assert names[:4] == [
            "Latitude manifest",
            "Latitude RCN",
            "Loading weighbridge slip",
            "Offloading weighbridge slip",
        ]
        assert "Custom levy" in names


def _totals(template):
    totals = {"USD": Decimal("0"), "ZMW": Decimal("0")}
    for line in template.lines.filter(on_by_default=True):
        totals[line.currency] += line.line_total
    return totals


def test_dar_zambia_voucher_totals_match_lt111_paper_voucher():
    # Acceptance test 1: USD 1,037.00 + ZMW 1,640.00, no fuel top-up, no health fee.
    template = Route.objects.get(name="DAR - ZAMBIA").current_template()
    assert _totals(template) == {"USD": Decimal("1037.00"), "ZMW": Decimal("1640.00")}
    optional = set(template.lines.filter(on_by_default=False).values_list("name", flat=True))
    assert optional == {"Fuel top-up to border", "Health fee", "C29 once-off payment"}


def test_products_start_with_default_loss_allowance():
    assert Product.objects.get(name="Diesel (LSD)").loss_allowance_pct == Decimal("0.300")
    assert Product.objects.get(name="Petrol").loss_allowance_pct == Decimal("0.300")
