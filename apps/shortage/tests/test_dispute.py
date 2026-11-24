from decimal import Decimal

import pytest

from apps.shortage.models import Shortage
from apps.signoffs import engine
from apps.signoffs.engine import SignOffRefused

pytestmark = pytest.mark.django_db


@pytest.fixture
def shortage(paid_trip):
    trip = paid_trip("F26795")
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    return shortage


def test_declaration_and_deduction(shortage):
    # Acceptance test 4, through the form
    assert shortage.chargeable == 69
    assert shortage.deduction == Decimal("2295.63")
    text = shortage.declaration_text()
    assert "accept the shortage of 69 litres" in text
    assert "ZMW 2,295.63 will be deducted from my pay" in text
    assert shortage.trip.manifest_no in text


def test_driver_accepts_then_manager_authorises(shortage, png, manager):
    engine.sign(shortage, "driver", signature_png=png)
    assert [s.pk for s in Shortage.awaiting_manager()] == [shortage.pk]
    engine.sign(shortage, "authorised", signer_user=manager, pin="1234")
    assert shortage.is_authorised
    assert Shortage.awaiting_manager() == []


def test_dispute_goes_to_manager_with_no_deduction(shortage, png):
    # Acceptance test 5
    shortage.dispute("Pump was reading wrong")
    assert [s.pk for s in Shortage.awaiting_manager()] == [shortage.pk]
    assert shortage.deduction is None
    with pytest.raises(SignOffRefused):
        engine.sign(shortage, "driver", signature_png=png)


def test_upheld_dispute_keeps_deduction_without_driver_signature(shortage, manager):
    shortage.dispute("Disagree")
    shortage.resolve(manager, "upheld", "", "1234")
    shortage.refresh_from_db()
    assert shortage.deduction == Decimal("2295.63")
    assert shortage.is_authorised
    assert not engine.active_signoffs(shortage).filter(step="driver").exists()


def test_waived_dispute_deducts_nothing(shortage, manager):
    shortage.dispute("Disagree")
    shortage.resolve(manager, "waived", "Meter fault confirmed", "1234")
    assert shortage.deduction == Decimal("0.00")
    assert shortage.status == "Waived"


def test_waive_needs_a_reason(shortage, manager):
    shortage.dispute("Disagree")
    with pytest.raises(SignOffRefused, match="reason"):
        shortage.resolve(manager, "waived", "  ", "1234")
    assert not shortage.is_authorised


def test_officer_cannot_decide_a_dispute(shortage, officer):
    shortage.dispute("Disagree")
    with pytest.raises(SignOffRefused):
        shortage.resolve(officer, "upheld", "", "1234")


def test_wrong_pin_leaves_dispute_unresolved(shortage, manager):
    shortage.dispute("Disagree")
    with pytest.raises(SignOffRefused, match="Wrong PIN"):
        shortage.resolve(manager, "upheld", "", "0000")
    shortage.refresh_from_db()
    assert shortage.resolution == ""
    assert shortage.deduction is None


def test_within_allowance_cannot_be_signed(shortage, png):
    shortage.offloaded_l = 38600
    shortage.save()
    with pytest.raises(SignOffRefused, match="allowance"):
        engine.sign(shortage, "driver", signature_png=png)


def test_unsigned_draft_can_be_discarded_but_not_a_disputed_one(shortage):
    assert shortage.can_discard()
    shortage.dispute("Disagree")
    assert not shortage.can_discard()
