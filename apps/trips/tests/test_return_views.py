"""Tablet and dashboard screens for the return forms (shortage, documents returned)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.docsreturn.models import DocsReturn
from apps.shortage.models import Shortage
from apps.signoffs import engine

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager_client(client, manager):
    client.force_login(manager)
    return client


def open_shortage(trip, offloaded=38484):
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, offloaded, Decimal("33.27")
    shortage.save()
    return shortage


def test_return_pages_need_a_tablet(client, paid_trip):
    trip = paid_trip()
    for name in ("shortage", "documents"):
        assert client.get(reverse(name, args=[trip.pk])).status_code == 302


def test_shortage_is_recorded_on_request_and_calculates(tablet_client, paid_trip):
    trip = paid_trip()
    assert (
        "No shortage recorded"
        in tablet_client.get(reverse("shortage", args=[trip.pk])).content.decode()
    )
    tablet_client.post(reverse("shortage-start", args=[trip.pk]))
    response = tablet_client.post(
        reverse("shortage-fields", args=[trip.pk]),
        {"loaded_l": "38669", "offloaded_l": "38484", "fuel_rate": "33.27"},
    )
    assert response.status_code == 200
    assert "2,295.63" in response.content.decode()
    assert Shortage.objects.get(trip=trip).chargeable == 69


def test_driver_disputes_from_the_tablet(tablet_client, paid_trip):
    trip = paid_trip()
    shortage = open_shortage(trip)
    refused = tablet_client.post(reverse("shortage-dispute", args=[trip.pk]), {"reason": ""})
    assert "Give the driver" in refused.content.decode()
    tablet_client.post(reverse("shortage-dispute", args=[trip.pk]), {"reason": "Wrong meter"})
    shortage.refresh_from_db()
    assert shortage.disputed and shortage.deduction is None


def test_disputed_shortage_reaches_the_dashboard_queue(
    manager_client, tablet_client, paid_trip, manager
):
    # Acceptance test 5, through the screens
    trip = paid_trip("F26795")
    shortage = open_shortage(trip)
    tablet_client.post(reverse("shortage-dispute", args=[trip.pk]), {"reason": "Wrong meter"})
    page = manager_client.get(reverse("dashboard:approvals")).content.decode()
    assert "Shortage dispute" in page and "Wrong meter" in page
    assert ">1</span>" in manager_client.get(reverse("dashboard:approvals_badge")).content.decode()
    detail = manager_client.get(reverse("dashboard:shortage", args=[shortage.pk]))
    assert "Uphold" in detail.content.decode()

    wrong = manager_client.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]),
        {"action": "upheld", "pin": "0000"},
    )
    assert wrong.status_code == 400
    shortage.refresh_from_db()
    assert shortage.resolution == ""

    manager_client.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]),
        {"action": "upheld", "pin": "1234"},
    )
    shortage.refresh_from_db()
    assert shortage.is_authorised and shortage.deduction == Decimal("2295.63")


def test_officer_cannot_decide_on_the_dashboard(client, officer, paid_trip):
    trip = paid_trip()
    shortage = open_shortage(trip)
    shortage.dispute("x")
    client.force_login(officer)
    response = client.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]),
        {"action": "upheld", "pin": "1234"},
    )
    assert response.status_code == 403
    shortage.refresh_from_db()
    assert not shortage.is_authorised


def test_documents_page_lists_every_paper_line(tablet_client, paid_trip):
    trip = paid_trip()
    page = tablet_client.get(reverse("documents", args=[trip.pk])).content.decode()
    for name in ("Latitude manifest", "Custom levy", "Tolls Zambia", "0 of 18 received"):
        assert name in page
    assert "Optional" not in page and "waive" not in page.lower()


def test_ticks_are_saved_quietly_and_in_any_order(tablet_client, paid_trip):
    trip = paid_trip()
    tablet_client.get(reverse("documents", args=[trip.pk]))
    docs = DocsReturn.objects.get(trip=trip)
    todo = [i["doc"] for i in docs.items]
    for doc in todo:
        response = tablet_client.post(
            reverse("documents-tick", args=[trip.pk]), {"doc": doc, "received": "1"}
        )
        assert response.status_code == 204
    docs.refresh_from_db()
    assert docs.received_count() == (18, 18)
    tablet_client.post(reverse("documents-tick", args=[trip.pk]), {"doc": todo[0]})
    docs.refresh_from_db()
    assert docs.received_count() == (17, 18)


def test_officer_signs_to_close_the_trip(tablet_client, paid_trip, officer):
    trip = paid_trip()
    tablet_client.get(reverse("documents", args=[trip.pk]))
    docs = DocsReturn.objects.get(trip=trip)
    engine.sign(docs, "officer", signer_user=officer, pin="1234")
    trip.refresh_from_db()
    assert trip.stage == "closed"
    # a closed trip refuses further ticks
    tablet_client.post(reverse("documents-tick", args=[trip.pk]), {"doc": docs.items[0]["doc"]})
    docs.refresh_from_db()
    assert docs.received_count() == (0, 18)


def test_documents_need_a_paid_voucher(tablet_client, make_trip):
    trip = make_trip()
    response = tablet_client.get(reverse("documents", args=[trip.pk]))
    assert response.status_code == 302 and response.url == reverse("petty-cash", args=[trip.pk])


def test_home_edit_link_opens_documents_once_paid(tablet_client, paid_trip):
    trip = paid_trip()
    page = tablet_client.get(reverse("tablet-home")).content.decode()
    assert reverse("documents", args=[trip.pk]) in page
