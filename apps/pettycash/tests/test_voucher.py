from decimal import Decimal as D

import pytest

from apps.briefing.models import BriefingOverride
from apps.pettycash.models import Voucher
from apps.signoffs import engine
from apps.trips.models import Trip

from .conftest import sign_briefing

pytestmark = pytest.mark.django_db


def test_lt111_voucher_totals_from_the_dar_zambia_template(voucher):  # acceptance test 1
    totals = voucher.totals()
    assert totals == {"USD": D("1037.00"), "ZMW": D("1640.00")}
    off = {line.name for line in voucher.lines.filter(included=False)}
    assert off == {"Fuel top-up to border", "C29 once-off payment", "Health fee"}
    assert voucher.template.version == 1


def test_parking_is_a_rate_times_quantity_line(voucher):
    parking = voucher.lines.get(name="Parking")
    assert (parking.unit_rate, parking.quantity, parking.amount) == (D("150"), D("4"), D("600"))
    assert parking.display_note == "4 days × 150"
    parking.quantity = D("5")
    parking.recalculate()
    assert parking.amount == D("750")


def test_payout_plan_for_the_voucher(voucher):  # acceptance test 2, through the model
    b = voucher.breakdown()
    assert (b.notes, b.usd_balance, b.kwacha_for_balance, b.kwacha_paid) == (
        D("1000"),
        D("37.00"),
        D("725"),
        D("2365.00"),
    )


def test_numbers_count_up_from_pcv_d_00001(make_trip, officer, png):
    first = Voucher.start(make_trip("F10001"))
    second = Voucher.start(make_trip("F10002"))
    assert first.number.startswith("PCV-d-") and len(first.number) == len("PCV-d-00001")
    assert int(second.number[-5:]) == int(first.number[-5:]) + 1


def test_cannot_prepare_before_the_briefing_is_signed(make_trip, officer):
    voucher = Voucher.start(make_trip())
    voucher.rate = D("19.60")
    voucher.save()
    with pytest.raises(engine.SignOffRefused, match="briefing"):
        engine.sign(voucher, "prepared", signer_user=officer, pin="1234")


def test_cannot_prepare_without_a_rate(signed_trip, officer):
    voucher = Voucher.start(signed_trip)
    with pytest.raises(engine.SignOffRefused, match="Rate"):
        engine.sign(voucher, "prepared", signer_user=officer, pin="1234")


def test_expired_document_blocks_until_the_manager_approves_an_override(
    make_trip, officer, manager, png
):
    trip = make_trip()
    briefing = trip.briefing
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    sign_briefing(trip, officer, png)  # marks everything valid again: re-expire after signing
    briefing.refresh_from_db()
    # An expired item (override asked, not yet approved) still blocks petty cash.
    briefing.unlocked = True
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.save()
    override = BriefingOverride.objects.create(
        briefing=briefing,
        doc_id=briefing.items[0]["doc"],
        doc_name="x",
        reason="needs to leave",
    )  # asked for, so the briefing can be signed
    for step, kwargs in (
        ("officer", {"signer_user": officer, "pin": "1234"}),
        ("driver", {"signature_png": png}),
    ):
        engine.sign(briefing, step, **kwargs)
    voucher = Voucher.start(trip)
    voucher.rate = D("19.60")
    voucher.save()
    with pytest.raises(engine.SignOffRefused, match="override"):
        engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    override.status = BriefingOverride.Status.APPROVED
    override.decided_by = manager
    override.save()
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")


def test_trip_stage_follows_the_voucher(voucher, officer, manager, png):
    trip = voucher.trip
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.PETTY_CASH
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.APPROVAL
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.PAY_OUT
    engine.sign(voucher, "paid_driver", signature_png=png)
    engine.sign(voucher, "paid_officer", signer_user=officer, pin="1234")
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.ON_TRIP
    assert voucher.is_locked


def test_awaiting_approval_lists_only_prepared_vouchers(voucher, officer):
    assert Voucher.awaiting_approval() == []
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    assert Voucher.awaiting_approval() == [voucher]


def test_briefing_cannot_be_signed_before_an_override_is_requested(make_trip, officer, png):
    briefing = make_trip().briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.sop_explained = True
    briefing.save()
    with pytest.raises(engine.SignOffRefused, match="Request an override"):
        engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    BriefingOverride.objects.create(
        briefing=briefing, doc_id=briefing.items[0]["doc"], doc_name="x", reason="needs to leave"
    )
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)  # the driver is held to the same rule


def test_a_refused_override_must_be_asked_for_again(make_trip, officer, manager):
    briefing = make_trip().briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.sop_explained = True
    briefing.save()
    BriefingOverride.objects.create(
        briefing=briefing,
        doc_id=briefing.items[0]["doc"],
        doc_name="x",
        reason="r",
        status=BriefingOverride.Status.REFUSED,
        decided_by=manager,
    )
    with pytest.raises(engine.SignOffRefused, match="Request an override"):
        engine.sign(briefing, "officer", signer_user=officer, pin="1234")
