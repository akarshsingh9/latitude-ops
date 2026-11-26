from decimal import Decimal

import pytest

from apps.docsreturn.models import DocsReturn
from apps.shortage.models import Shortage
from apps.signoffs import engine
from apps.signoffs.engine import SignOffRefused

pytestmark = pytest.mark.django_db


@pytest.fixture
def docs(paid_trip):
    return DocsReturn.start(paid_trip("F26795"))


def close(docs, officer):
    engine.sign(docs, "officer", signer_user=officer, pin="1234")


def test_every_paper_line_is_listed_and_none_is_ticked(docs):
    names = [i["name"] for i in docs.items]
    assert len(names) == 18
    assert names[0] == "Latitude manifest" and names[-1] == "Tolls Zambia"
    assert "Custom levy" in names and "Vic Falls custom levy" not in names
    assert docs.received_count() == (0, 18)


def test_a_tick_means_received(docs):
    doc = docs.items[3]["doc"]
    assert docs.set_received(doc, True)
    assert docs.received_count() == (1, 18)
    assert docs.set_received(doc, False)
    assert docs.received_count() == (0, 18)
    assert docs.set_received(999999, True) is False


def test_trip_closes_with_nothing_ticked(docs, officer):
    close(docs, officer)
    docs.trip.refresh_from_db()
    assert docs.trip.stage == "closed"


def test_no_driver_signature_is_needed(docs, officer):
    close(docs, officer)
    assert docs.is_signed


def test_open_shortage_blocks_close(docs, officer):
    shortage = Shortage.start(docs.trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    with pytest.raises(SignOffRefused, match="shortage"):
        close(docs, officer)


def test_trip_closes_once_the_shortage_is_authorised(docs, officer, manager, png):
    shortage = Shortage.start(docs.trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    engine.sign(shortage, "driver", signature_png=png)
    engine.sign(shortage, "authorised", signer_user=manager, pin="1234")
    close(docs, officer)
    assert docs.is_signed
