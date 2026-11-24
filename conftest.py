import base64
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts import devices, pins, specimens
from apps.accounts.models import Role

# 1x1 transparent PNG: enough to stand in for a drawn signature.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


@pytest.fixture
def png():
    return PNG


@pytest.fixture
def make_user(db):
    def make(username, role=Role.OPS_OFFICER, pin="1234", specimen=True):
        user = get_user_model().objects.create_user(
            username, first_name=username.title(), last_name="Test", role=role
        )
        if pin:
            pins.set_pin(user, pin)
        if specimen:
            specimens.set_specimen(user, PNG)
        return user

    return make


@pytest.fixture
def officer(make_user):
    return make_user("lucky", Role.OPS_OFFICER)


@pytest.fixture
def manager(make_user):
    return make_user("mwansa", Role.OPS_MANAGER)


@pytest.fixture
def tablet(db):
    tablet, code = devices.create_tablet("TAB-01", "Ops desk tablet")
    tablet, token = devices.enrol(code)
    tablet.token = token
    return tablet


@pytest.fixture
def tablet_client(tablet):
    client = Client()
    client.cookies[devices.COOKIE] = tablet.token
    return client


@pytest.fixture
def voucher(db):
    from tests.signable.models import DemoVoucher

    return DemoVoucher.objects.create(usd_total=Decimal("1037.00"))


@pytest.fixture
def dashboard_user(make_user):
    # Any signed-in user may use Fleet and Settings, so this one has no role at all.
    return make_user("clerk", role="", pin=None, specimen=False)


@pytest.fixture
def dashboard_client(client, dashboard_user):
    client.force_login(dashboard_user)
    return client


@pytest.fixture
def make_trip(db):
    from apps.catalog.models import Customer, LoadingTerminal, OffloadPoint, Product, Route
    from apps.fleet.models import Driver, Trailer, Truck
    from apps.trips.forms import TripForm

    counter = {"n": 0}

    def make(manifest="F26795", **overrides):
        counter["n"] += 1
        n = counter["n"]
        truck = Truck.objects.create(fleet_no=f"LT{100 + n}", registration=f"CAM{2000 + n}ZM")
        tanker = Trailer.objects.create(fleet_no=f"LTF{n:03}", registration=f"CAM{3000 + n}ZM")
        driver = Driver.objects.create(name=f"Driver {n}", phones=["+260966063505"])
        data = {
            "manifest_no": manifest,
            "truck": truck.pk,
            "trailer_choice": f"trailer:{tanker.pk}",
            "driver": driver.pk,
            "route": Route.objects.get(name="DAR - ZAMBIA").pk,
            "loading_terminal": LoadingTerminal.objects.get_or_create(name="Mount Meru")[0].pk,
            "customer": Customer.objects.get_or_create(name="Uno Energies")[0].pk,
            "offload_point": OffloadPoint.objects.get_or_create(name="Ashrami depot")[0].pk,
            "product": Product.objects.filter(name__icontains="diesel").first().pk,
            "litres_ordered": 39000,
            **overrides,
        }
        form = TripForm(data)
        assert form.is_valid(), form.errors
        return form.save()

    return make


@pytest.fixture
def paid_trip(make_trip, officer, manager, png):
    """A trip with the briefing signed and the petty cash voucher paid out (stage on_trip)."""
    from apps.pettycash.models import Voucher
    from apps.signoffs import engine

    def make(manifest="F26795"):
        trip = make_trip(manifest)
        briefing = trip.briefing
        for item in briefing.items:
            briefing.set_mark(item["doc"], "valid")
        briefing.sop_explained = True
        briefing.save()
        engine.sign(briefing, "officer", signer_user=officer, pin="1234")
        engine.sign(briefing, "driver", signature_png=png)
        voucher = Voucher.start(trip)
        voucher.rate = Decimal("19.60")
        voucher.save()
        engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
        engine.sign(voucher, "approved", signer_user=manager, pin="1234")
        engine.sign(voucher, "paid_driver", signature_png=png)
        engine.sign(voucher, "paid_officer", signer_user=officer, pin="1234")
        trip.refresh_from_db()
        return trip

    return make
