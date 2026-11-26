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


def test_manager_cannot_authorise_before_the_driver_signs(shortage, manager):
    with pytest.raises(SignOffRefused, match="driver must sign first"):
        engine.sign(shortage, "authorised", signer_user=manager, pin="1234")


def test_officer_cannot_authorise(shortage, png, officer):
    engine.sign(shortage, "driver", signature_png=png)
    with pytest.raises(SignOffRefused):
        engine.sign(shortage, "authorised", signer_user=officer, pin="1234")


def test_within_allowance_cannot_be_signed(shortage, png):
    shortage.offloaded_l = 38600
    shortage.save()
    with pytest.raises(SignOffRefused, match="allowance"):
        engine.sign(shortage, "driver", signature_png=png)


def test_unsigned_draft_can_be_discarded_but_not_a_signed_one(shortage, png):
    assert shortage.can_discard()
    engine.sign(shortage, "driver", signature_png=png)
    assert not shortage.can_discard()
