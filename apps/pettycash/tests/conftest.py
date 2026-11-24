from decimal import Decimal

import pytest

from apps.pettycash.models import Voucher
from apps.signoffs import engine


def sign_briefing(trip, officer, png):
    briefing = trip.briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.sop_explained = True
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)


@pytest.fixture
def signed_trip(make_trip, officer, png):
    trip = make_trip()
    sign_briefing(trip, officer, png)
    return trip


@pytest.fixture
def voucher(signed_trip):
    """A DAR - ZAMBIA voucher from the seeded template, with the rate set."""
    voucher = Voucher.start(signed_trip)
    voucher.rate = Decimal("19.60")
    voucher.save()
    return voucher
