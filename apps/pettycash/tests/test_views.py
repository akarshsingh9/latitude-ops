import base64
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.signoffs import engine
from apps.signoffs.models import SignOff

pytestmark = pytest.mark.django_db


def test_voucher_page_needs_a_signed_briefing(tablet_client, make_trip):
    trip = make_trip()
    response = tablet_client.get(reverse("petty-cash", args=[trip.pk]))
    assert response.status_code == 302 and response.url == reverse("briefing", args=[trip.pk])


def test_voucher_page_shows_the_template_lines_and_payout(tablet_client, signed_trip):
    page = tablet_client.get(reverse("petty-cash", args=[signed_trip.pk])).content.decode()
    assert "Road tolls" in page and "1,037.00" in page and "1,640.00" in page
    assert "PCV-d-" in page
    assert signed_trip.voucher.lines.count() == 15


def test_editing_a_line_and_the_rate_updates_the_payout(tablet_client, signed_trip):
    tablet_client.get(reverse("petty-cash", args=[signed_trip.pk]))
    voucher = signed_trip.voucher
    parking = voucher.lines.get(name="Parking")
    response = tablet_client.post(
        reverse("petty-cash-line", args=[signed_trip.pk, parking.pk]),
        {"field": "quantity", "value": "5"},
    )
    assert response.status_code == 200
    parking.refresh_from_db()
    assert parking.amount == D("750.00")
    tablet_client.post(
        reverse("petty-cash-plan", args=[signed_trip.pk]), {"notes": "1100", "rate": "19.60"}
    )
    voucher.refresh_from_db()
    assert voucher.rate == D("19.6000")
    assert voucher.usd_notes == D("1100.00")  # typed notes are kept, even when too high
    assert voucher.breakdown() is None and "more than" in voucher.payout_problem()


def test_a_notes_value_equal_to_the_default_is_not_pinned(tablet_client, signed_trip):
    tablet_client.get(reverse("petty-cash", args=[signed_trip.pk]))
    voucher = signed_trip.voucher
    tablet_client.post(
        reverse("petty-cash-plan", args=[signed_trip.pk]), {"notes": "1000", "rate": "19.60"}
    )
    voucher.refresh_from_db()
    assert voucher.usd_notes is None  # still the default, so it keeps following the lines
    assert voucher.breakdown().kwacha_paid == D("2365")


def test_a_bad_number_is_refused_with_a_message(tablet_client, signed_trip):
    tablet_client.get(reverse("petty-cash", args=[signed_trip.pk]))
    line = signed_trip.voucher.lines.get(name="Road tolls")
    response = tablet_client.post(
        reverse("petty-cash-line", args=[signed_trip.pk, line.pk]),
        {"field": "amount", "value": "abc"},
    )
    assert response.status_code == 409 and "must be a number" in response.content.decode()


def test_custom_lines_can_be_added_and_removed_template_lines_cannot(tablet_client, signed_trip):
    tablet_client.get(reverse("petty-cash", args=[signed_trip.pk]))
    voucher = signed_trip.voucher
    tablet_client.post(
        reverse("petty-cash-add", args=[signed_trip.pk]),
        {"name": "Tyre repair", "currency": "ZMW", "amount": "80"},
    )
    custom = voucher.lines.get(name="Tyre repair")
    assert voucher.totals()["ZMW"] == D("1720.00")
    tablet_client.post(reverse("petty-cash-line-delete", args=[signed_trip.pk, custom.pk]))
    assert not voucher.lines.filter(name="Tyre repair").exists()
    template_line = voucher.lines.get(name="Road tolls")
    response = tablet_client.post(
        reverse("petty-cash-line-delete", args=[signed_trip.pk, template_line.pk])
    )
    assert response.status_code == 409 and voucher.lines.filter(name="Road tolls").exists()


def test_preparing_through_the_pin_modal(tablet_client, signed_trip, officer):
    tablet_client.get(reverse("petty-cash", args=[signed_trip.pk]))
    voucher = signed_trip.voucher
    tablet_client.post(
        reverse("petty-cash-plan", args=[signed_trip.pk]), {"notes": "", "rate": "19.6"}
    )
    response = tablet_client.post(
        reverse("signoff-modal", args=["pettycash", voucher.pk, "prepared"]),
        {"signer": officer.pk, "pin": "1234"},
    )
    assert response["HX-Trigger"] == "signoff-done"
    assert engine.next_step(voucher).name == "approved"


def test_payout_page_waits_for_approval_then_driver_and_officer_sign(
    tablet_client, voucher, officer, manager, png
):
    trip = voucher.trip
    url = reverse("pay-out", args=[trip.pk])
    assert tablet_client.get(url).status_code == 302  # nothing prepared yet
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    assert tablet_client.get(url).status_code == 302  # prepared, not approved: no payout
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    page = tablet_client.get(url).content.decode()
    assert "Cash received" in page and "USD 1,000.00" in page and "ZMW 2,365" in page
    assert trip.driver.name in page

    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    response = tablet_client.post(reverse("pay-out-sign", args=[trip.pk]), {"signature": data_url})
    assert response["HX-Trigger"] == "driver-signed"
    assert SignOff.objects.filter(step="paid_driver").exists()
    modal = tablet_client.post(
        reverse("signoff-modal", args=["pettycash", voucher.pk, "paid_officer"]),
        {"signer": officer.pk, "pin": "1234"},
    )
    assert modal["HX-Trigger"] == "signoff-done"
    voucher.refresh_from_db()
    assert voucher.is_paid


def test_payout_signature_is_required(tablet_client, voucher, officer, manager):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    response = tablet_client.post(
        reverse("pay-out-sign", args=[voucher.trip.pk]), {"signature": ""}
    )
    assert "signature is missing" in response.content.decode()
    assert not SignOff.objects.filter(step="paid_driver").exists()


def test_a_paid_voucher_cannot_be_edited(tablet_client, voucher, officer, manager, png):
    for step, kwargs in (
        ("prepared", {"signer_user": officer, "pin": "1234"}),
        ("approved", {"signer_user": manager, "pin": "1234"}),
        ("paid_driver", {"signature_png": png}),
        ("paid_officer", {"signer_user": officer, "pin": "1234"}),
    ):
        engine.sign(voucher, step, **kwargs)
    line = voucher.lines.get(name="Road tolls")
    response = tablet_client.post(
        reverse("petty-cash-line", args=[voucher.trip.pk, line.pk]),
        {"field": "amount", "value": "1"},
    )
    assert response.status_code == 409 and "paid out" in response.content.decode()
    line.refresh_from_db()
    assert line.amount == D("240.00")


def test_tablet_home_counts_trips_waiting_for_approval(tablet_client, voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    page = tablet_client.get(reverse("tablet-home")).content.decode()
    assert "Waiting for approval" in page and "Waiting approval" in page


def test_all_trips_flags_a_voucher_the_manager_sent_back(tablet_client, voucher, officer, manager):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    assert "Sent back" not in tablet_client.get(reverse("tablet-home")).content.decode()
    voucher.send_back(manager, "parking should be 3 days")
    page = tablet_client.get(reverse("tablet-home")).content.decode()
    assert "Sent back" in page and "parking should be 3 days" in page
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")  # fixed, prepared again
    assert "Sent back" in tablet_client.get(reverse("tablet-home")).content.decode()  # not yet OK'd
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    voucher.refresh_from_db()
    assert voucher.sent_back_reason == ""
    assert "Sent back" not in tablet_client.get(reverse("tablet-home")).content.decode()


def test_edit_opens_the_screen_where_the_trip_is(
    tablet_client, voucher, officer, manager, make_trip
):
    trip = voucher.trip
    home = lambda: tablet_client.get(reverse("tablet-home")).content.decode()  # noqa: E731
    assert reverse("petty-cash", args=[trip.pk]) in home()
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    page = home()
    assert reverse("pay-out", args=[trip.pk]) in page and ">Edit</a>" in page
    assert "Edit signed" not in page and "askEdit" not in page
    assert (
        reverse("briefing", args=[make_trip(manifest="F90001").pk]) in home()
    )  # a new trip: still the briefing


def test_edit_opens_the_briefing_until_the_override_is_approved(
    tablet_client, make_trip, officer, manager, png
):
    from apps.briefing.models import BriefingOverride

    trip = make_trip()
    briefing = trip.briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.sop_explained = True
    briefing.save()
    override = BriefingOverride.objects.create(
        briefing=briefing, doc_id=briefing.items[0]["doc"], doc_name="x", reason="r"
    )
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    home = lambda: tablet_client.get(reverse("tablet-home")).content.decode()  # noqa: E731
    assert f'href="{reverse("briefing", args=[trip.pk])}" class="btn btn-secondary">Edit' in home()

    override.status, override.decided_by = BriefingOverride.Status.REFUSED, manager
    override.decision_note = "bring the disc first"
    override.save()
    assert "Sent back" in home() and "bring the disc first" in home()

    BriefingOverride.objects.create(
        briefing=briefing,
        doc_id=briefing.items[0]["doc"],
        doc_name="x",
        reason="disc here",
        status=BriefingOverride.Status.APPROVED,
        decided_by=manager,
    )
    page = home()
    assert "Sent back" not in page  # resolved and approved
    assert f'href="{reverse("petty-cash", args=[trip.pk])}" class="btn btn-secondary">Edit' in page


def test_waiting_screens_refresh_themselves_and_briefing_links_on(
    tablet_client, voucher, officer, manager
):
    trip = voucher.trip
    briefing_page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert reverse("petty-cash", args=[trip.pk]) in briefing_page  # signed, nothing pending: a link
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    waiting = tablet_client.get(reverse("petty-cash", args=[trip.pk])).content.decode()
    assert 'hx-trigger="every 8s' in waiting  # picks up the manager's approval
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    body = tablet_client.get(reverse("petty-cash-body", args=[trip.pk])).content.decode()
    assert "every 8s" not in body and reverse("pay-out", args=[trip.pk]) in body
