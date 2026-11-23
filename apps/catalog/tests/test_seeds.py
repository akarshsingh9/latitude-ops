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
    [("F", 14, 17), ("L", 6, 4), ("EO", 12, 8), ("FL", 7, 5), ("LV", 5, 6)],
)
def test_five_trip_types_with_spec_document_counts(code, required, optional):
    assert _counts(code) == (required, optional)


def test_exactly_five_trip_types_seeded():
    assert set(TripType.objects.values_list("code", flat=True)) == {"F", "L", "EO", "FL", "LV"}


def test_app_made_forms_are_marked():
    f = TripType.objects.get(code="F")
    ticked = set(
        f.type_documents.filter(document__made_in_app=True).values_list("document__name", flat=True)
    )
    assert ticked == {
        "Briefing/debriefing form",
        "Petty cash voucher",
        "Document return checklist",
        "Declaration of shortage",
    }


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
