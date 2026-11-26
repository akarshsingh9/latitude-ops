from decimal import Decimal

import pytest

from apps.docsreturn.models import DocsReturn
from apps.pettycash.models import Voucher
from apps.shortage.models import Shortage
from apps.signoffs import engine
from apps.trips import record

pytestmark = pytest.mark.django_db


def forms_by_slug(trip):
    return {f["slug"]: f for f in record.trip_forms(trip)}


def test_filenames(paid_trip):
    trip = paid_trip("F26795")
    forms = forms_by_slug(trip)
    assert forms["briefing"]["filename"] == "F26795-briefing.pdf"
    number = trip.voucher.number
    assert forms["petty-cash"]["filename"] == f"F26795-petty-cash-{number}.pdf"
    assert forms["shortage"]["filename"] == "F26795-shortage.pdf"
    assert forms["documents-returned"]["filename"] == "F26795-documents-returned.pdf"


def test_new_trip_has_nothing_signed(make_trip):
    forms = forms_by_slug(make_trip("F26795"))
    assert not forms["briefing"]["signed"]
    assert forms["petty-cash"]["form"] is None and not forms["petty-cash"]["signed"]


def test_voucher_waiting_for_approval_is_not_signed(make_trip, officer, png):
    from apps.pettycash.tests.conftest import sign_briefing
    from apps.signoffs import engine

    trip = make_trip("F26795")
    sign_briefing(trip, officer, png)
    voucher = Voucher.start(trip)
    voucher.rate = Decimal("19.60")
    voucher.save()
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    assert not record.is_fully_signed(voucher)


def test_paid_trip_has_signed_briefing_and_voucher(paid_trip):
    forms = forms_by_slug(paid_trip("F26795"))
    assert forms["briefing"]["signed"] and forms["petty-cash"]["signed"]
    assert not forms["shortage"]["signed"] and not forms["documents-returned"]["signed"]


def test_authorised_shortage_counts_as_signed(paid_trip, manager, png):
    trip = paid_trip("F26795")
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    engine.sign(shortage, "driver", signature_png=png)
    assert not record.is_fully_signed(shortage)
    engine.sign(shortage, "authorised", signer_user=manager, pin="1234")
    assert record.is_fully_signed(shortage)


def test_signoff_rows_are_oldest_first_and_have_no_fingerprint(paid_trip):
    rows = record.signoff_rows(paid_trip("F26795"))
    assert [r["step_label"] for r in rows] == [
        "Ops sign-off",
        "Driver",
        "Prepared",
        "Approved",
        "Received",
        "Paid out",
    ]
    assert [r["time"] for r in rows] == sorted(r["time"] for r in rows)
    assert all(r["status"] == "valid" for r in rows)
    assert rows[0]["method"] == "PIN" and rows[1]["method"] == "Drawn signature"
    for row in rows:
        assert not any("sha" in key or "fingerprint" in key for key in row)


def test_editing_a_signed_voucher_shows_the_cancelled_rows(paid_trip):
    # Acceptance test 7, as the log shows it
    trip = paid_trip("F26795")
    voucher = Voucher.objects.get(trip=trip)
    line = voucher.lines.filter(included=True).first()
    line.amount += Decimal("10")
    line.save()
    voucher.save()
    rows = record.signoff_rows(trip)
    cancelled = [r for r in rows if r["status"] == "cancelled"]
    assert len(cancelled) == 4
    assert all(r["cancel_reason"].startswith("Edited") for r in cancelled)
    assert any(r["step_label"] == "Prepared (v1)" for r in cancelled)


def test_summary_figures(paid_trip):
    trip = paid_trip("F26795")
    summary = record.summary(trip)
    assert summary["advance"] == {"USD": Decimal("1037.00"), "ZMW": Decimal("1640.00")}
    assert summary["paid_out"].notes == Decimal("1000.00")
    assert summary["paid_out"].kwacha_paid == Decimal("2365")
    assert summary["shortage"] is None
    DocsReturn.start(trip)
    trip = type(trip).objects.get(pk=trip.pk)
    assert record.summary(trip)["docs"] == (0, 18)
