"""A signed briefing is locked once the preparer has signed the petty cash voucher.

It can be edited again only when that signature is cancelled: the Ops Head sends the voucher back,
or the preparer edits the voucher. This stops a voucher waiting for approval on a briefing that
has since been changed."""

import pytest
from django.urls import reverse

from apps.briefing.models import BriefingOverride
from apps.pettycash import services
from apps.pettycash.models import Voucher
from apps.signoffs import engine

pytestmark = pytest.mark.django_db


def prepare(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")


def reload(briefing):
    briefing.refresh_from_db()
    return briefing


def try_every_edit(client, trip):
    """Everything the tablet can do to a briefing: reopen it, change a mark, phones, request an
    override, edit the trip details."""
    doc = trip.briefing.items[0]["doc"]
    client.post(reverse("briefing-unlock", args=[trip.pk]))
    client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    client.post(reverse("briefing-details", args=[trip.pk]), {"phone_zambia": "0977000000"})
    client.post(reverse("briefing-override", args=[trip.pk, doc]), {"reason": "x"})
    return client.get(reverse("edit-trip", args=[trip.pk]))


def assert_untouched(briefing):
    briefing = reload(briefing)
    assert briefing.version == 1 and not briefing.unlocked
    assert briefing.items[0]["mark"] == "valid"
    assert briefing.phone_zambia != "0977000000"
    assert not BriefingOverride.objects.exists()
    assert briefing.is_signed and briefing.is_locked


# --- the rule ----------------------------------------------------------------------------------


def test_briefing_stays_editable_while_the_voucher_is_not_signed(tablet_client, voucher):
    trip = voucher.trip
    tablet_client.post(reverse("briefing-unlock", args=[trip.pk]))
    assert not reload(trip.briefing).is_locked
    doc = trip.briefing.items[0]["doc"]
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    assert reload(trip.briefing).version == 2


def test_briefing_locks_when_the_preparer_signs(tablet_client, voucher, officer):
    trip = voucher.trip
    assert not trip.briefing.petty_cash_submitted
    prepare(voucher, officer)
    assert trip.briefing.petty_cash_submitted
    response = try_every_edit(tablet_client, trip)
    assert response.status_code == 302 and response["Location"].endswith("/briefing/")
    assert_untouched(trip.briefing)


def test_unlocking_first_does_not_get_around_it(tablet_client, voucher, officer):
    # Unlocked but unchanged is still fully signed, so the voucher can be prepared. From then on
    # the briefing is locked whatever the unlocked flag says.
    trip = voucher.trip
    trip.briefing.unlock()
    assert not trip.briefing.is_locked
    prepare(voucher, officer)
    briefing = reload(trip.briefing)
    assert briefing.unlocked and briefing.is_locked
    doc = briefing.items[0]["doc"]
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    assert reload(trip.briefing).version == 1


def test_it_stays_locked_when_approved_and_when_paid(tablet_client, voucher, officer, manager, png):
    trip = voucher.trip
    prepare(voucher, officer)
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    try_every_edit(tablet_client, trip)
    assert_untouched(trip.briefing)
    engine.sign(voucher, "paid_driver", signature_png=png)
    engine.sign(voucher, "paid_officer", signer_user=officer, pin="1234")
    try_every_edit(tablet_client, trip)
    assert_untouched(trip.briefing)


# --- the ways back -----------------------------------------------------------------------------


def test_ops_head_sending_the_voucher_back_lets_the_briefing_be_edited(
    tablet_client, voucher, officer, manager
):
    trip = voucher.trip
    prepare(voucher, officer)
    voucher.send_back(manager, "Check the rate")
    assert not trip.briefing.petty_cash_submitted
    tablet_client.post(reverse("briefing-unlock", args=[trip.pk]))
    doc = trip.briefing.items[0]["doc"]
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    briefing = reload(trip.briefing)
    assert briefing.version == 2 and not engine.active_signoffs(briefing).exists()
    # Nothing is left waiting for the Ops Head, and the voucher can't be signed until the
    # briefing is signed again
    assert Voucher.awaiting_approval() == []
    assert voucher.signing_blocked("prepared") == "Sign the briefing first."


def test_editing_the_voucher_withdraws_it_and_lets_the_briefing_be_edited(
    tablet_client, voucher, officer
):
    trip = voucher.trip
    prepare(voucher, officer)
    assert Voucher.awaiting_approval() == [voucher]
    services.update_line(voucher, voucher.lines.first().pk, included=False)  # cancels the signature
    assert Voucher.awaiting_approval() == []
    assert not trip.briefing.petty_cash_submitted
    tablet_client.post(reverse("briefing-unlock", args=[trip.pk]))
    assert not reload(trip.briefing).is_locked


# --- what the tablet shows ---------------------------------------------------------------------


def test_briefing_page_offers_edit_only_when_it_will_work(tablet_client, voucher, officer):
    trip = voucher.trip
    unlock = reverse("briefing-unlock", args=[trip.pk])
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Signed · locked" in page and unlock in page  # voucher not signed yet: Edit is offered

    prepare(voucher, officer)
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Signed · locked" in page and unlock not in page
    assert "Ops Head must send it back" in page


def test_edit_trip_details_link_is_hidden_while_the_briefing_is_locked(
    tablet_client, voucher, officer
):
    trip = voucher.trip
    prepare(voucher, officer)
    page = tablet_client.get(reverse("petty-cash", args=[trip.pk])).content.decode()
    assert "Edit trip details" not in page
