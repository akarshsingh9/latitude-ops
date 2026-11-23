import pytest

from apps.catalog import services
from apps.catalog.models import Customer, OffloadPoint, Product
from apps.fleet.models import Truck

pytestmark = pytest.mark.django_db


def test_add_provisional_marks_entry_and_tablet(tablet):
    customer, created = services.add_provisional(Customer, tablet, name="  Oryx Energies ")
    assert created and customer.is_provisional and customer.name == "Oryx Energies"
    assert customer.created_on_tablet == tablet


def test_add_provisional_reuses_existing_entry_ignoring_case(tablet):
    first, _ = services.add_provisional(Customer, tablet, name="Oryx")
    again, created = services.add_provisional(Customer, tablet, name="ORYX")
    assert not created and again == first
    assert Customer.objects.count() == 1


def test_provisional_truck_is_keyed_on_fleet_no_and_registration_is_cleaned(tablet):
    truck, created = services.add_provisional(
        Truck, tablet, fleet_no="lt200", registration="CAN 1619"
    )
    assert created and truck.fleet_no == "LT200" and truck.registration == "CAN1619ZM"
    assert truck.data_issue == ""
    again, created = services.add_provisional(Truck, tablet, fleet_no="LT200", registration="x")
    assert not created and again == truck


def test_bad_truck_registration_is_flagged(tablet):
    truck, _ = services.add_provisional(Truck, tablet, fleet_no="LT201", registration="???")
    assert truck.data_issue


def test_confirm_clears_provisional(tablet, manager):
    point, _ = services.add_provisional(OffloadPoint, tablet, name="Kitwe depot")
    services.confirm(point, manager)
    point.refresh_from_db()
    assert not point.is_provisional and point.confirmed_by == manager and point.confirmed_at
    assert OffloadPoint.objects.to_confirm().count() == 0


def test_merge_retires_source_and_follows_chain(tablet, manager):
    real = Customer.objects.create(name="Uno Energies")
    dup, _ = services.add_provisional(Customer, tablet, name="Uno Energy")
    services.merge(dup, real, manager)
    dup.refresh_from_db()
    assert dup.merged_into == real and not dup.is_provisional
    assert list(Customer.objects.live()) == [real]
    # Someone adds the retired spelling again: they get the real entry back.
    again, created = services.add_provisional(Customer, tablet, name="uno energy")
    assert not created and again == real


def test_merge_repoints_entries_already_merged_into_the_source(tablet, manager):
    real = Truck.objects.create(fleet_no="LT111", registration="CAM2465ZM")
    dup, _ = services.add_provisional(Truck, tablet, fleet_no="LT111A", registration="CAM2465")
    older = Truck.objects.create(fleet_no="LT999", merged_into=dup)
    services.merge(dup, real, manager)
    older.refresh_from_db()
    assert older.merged_into == real


def test_merge_rejects_wrong_kind_self_and_retired_target(manager):
    a = Customer.objects.create(name="A")
    b = Customer.objects.create(name="B", merged_into=a)
    product = Product.objects.create(name="Jet A1")
    with pytest.raises(ValueError):
        services.merge(a, product, manager)
    with pytest.raises(ValueError):
        services.merge(a, a, manager)
    with pytest.raises(ValueError):
        services.merge(Customer.objects.create(name="C"), b, manager)
