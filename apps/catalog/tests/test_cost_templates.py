from decimal import Decimal

import pytest

from apps.catalog import services
from apps.catalog.models import Route

pytestmark = pytest.mark.django_db


@pytest.fixture
def dar():
    return Route.objects.get(name="DAR - ZAMBIA")


def _as_dicts(template):
    return [{f: getattr(line, f) for f in services.LINE_FIELDS} for line in template.lines.all()]


def test_parking_is_rate_times_days(dar):
    parking = dar.current_template().lines.get(name="Parking")
    assert parking.line_total == Decimal("600.00")


def test_saving_changes_makes_version_2_and_leaves_version_1_alone(dar, manager):
    v1 = dar.current_template()
    lines = _as_dicts(v1)
    lines[0]["amount"] = Decimal("250.00")  # Road tolls
    v2 = services.save_new_version(dar, lines, manager)
    assert v2.version == 2 and v2.created_by == manager
    assert dar.current_template() == v2
    assert v1.lines.get(name="Road tolls").amount == Decimal("240.00")
    assert v2.lines.get(name="Road tolls").amount == Decimal("250.00")
    assert v1.lines.count() == v2.lines.count() == 15


def test_saving_identical_lines_makes_no_new_version(dar, manager):
    assert services.save_new_version(dar, _as_dicts(dar.current_template()), manager) is None
    assert dar.templates.count() == 1


def test_first_version_for_a_new_route(manager):
    route = Route.objects.create(name="LUSAKA - BEIRA", source="myca")
    assert route.current_template() is None
    line = {
        "name": "Seal",
        "currency": "USD",
        "amount": Decimal("30.00"),
        "unit": "trip",
        "default_quantity": Decimal("1"),
        "note": "",
        "on_by_default": True,
    }
    assert services.save_new_version(route, [line], manager).version == 1
