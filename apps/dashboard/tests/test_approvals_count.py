"""The Approvals queue and badge are worked out in SQL, so their cost doesn't grow with history."""

from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.pettycash.models import Voucher
from apps.shortage.models import Shortage
from apps.signoffs import engine

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager_client(client, manager):
    client.force_login(manager)
    return client


@pytest.fixture
def prepared_voucher(make_trip, officer, png):
    """Returns a function that makes a trip whose voucher is prepared, waiting for the manager."""

    def make(manifest):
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
        return voucher

    return make


def shortage_for(trip, png, *, driver_signs=True):
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    if driver_signs:
        engine.sign(shortage, "driver", signature_png=png)
    return shortage


@pytest.fixture
def history(paid_trip, manager, png):
    """Returns a function that adds finished trips: voucher paid out, shortage authorised."""
    made = {"n": 0}

    def add(count):
        for _ in range(count):
            made["n"] += 1
            trip = paid_trip(f"F{30000 + made['n']}")
            shortage = shortage_for(trip, png)
            engine.sign(shortage, "authorised", signer_user=manager, pin="1234")

    return add


def badge_html(client):
    return client.get(reverse("dashboard:approvals_badge")).content.decode()


def test_queues_list_exactly_what_waits_for_the_manager(
    prepared_voucher, paid_trip, history, manager, png
):
    history(1)
    waiting = prepared_voucher("F20001")
    sent_back = prepared_voucher("F20002")
    sent_back.send_back(manager, "Wrong rate")
    edited = prepared_voucher("F20003")
    edited.rate = Decimal("20.00")
    edited.save()  # an edit cancels the preparer's sign-off

    signed = shortage_for(paid_trip("F20004"), png)
    shortage_for(paid_trip("F20005"), png, driver_signs=False)  # driver hasn't signed yet

    assert Voucher.awaiting_approval() == [waiting]
    assert Voucher.awaiting_approval_count() == 1
    assert [s.pk for s in Shortage.awaiting_manager()] == [signed.pk]
    assert Shortage.awaiting_manager_count() == 1


def test_vouchers_wait_oldest_prepared_first(prepared_voucher):
    first = prepared_voucher("F20001")
    second = prepared_voucher("F20002")
    assert Voucher.awaiting_approval() == [first, second]


def test_badge_counts_vouchers_and_shortages(manager_client, prepared_voucher, paid_trip, png):
    prepared_voucher("F20001")
    shortage_for(paid_trip("F20002"), png)
    assert ">2</span>" in badge_html(manager_client)


@pytest.mark.parametrize(
    "url",
    [
        reverse("dashboard:approvals_badge"),
        reverse("dashboard:approvals"),
    ],
)
def test_query_count_does_not_grow_with_history(manager_client, history, url):
    history(1)
    manager_client.get(url)  # warm up (session, content types)
    with CaptureQueriesContext(connection) as before:
        manager_client.get(url)
    history(3)
    with CaptureQueriesContext(connection) as after:
        manager_client.get(url)
    assert len(after) == len(before)


def test_htmx_partial_skips_the_badge_count(manager_client, prepared_voucher):
    """The Trips table partial has no nav, so it must not work out the Approvals count."""
    prepared_voucher("F20001")
    with CaptureQueriesContext(connection) as partial:
        manager_client.get(reverse("dashboard:trips"), headers={"HX-Request": "true"})
    sql = " ".join(q["sql"] for q in partial)
    assert "briefing_briefingoverride" not in sql
