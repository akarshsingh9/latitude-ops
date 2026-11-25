import csv
import io
from decimal import Decimal

import pytest

from apps.shortage.models import Shortage
from apps.trips import export
from apps.trips.models import Trip

pytestmark = pytest.mark.django_db


def rows_for(*trips):
    stream = io.BytesIO()
    export.write_csv(trips, stream)
    raw = stream.getvalue()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM for Excel
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def test_header_matches_columns(make_trip):
    stream = io.BytesIO()
    export.write_csv([], stream)
    assert stream.getvalue().decode("utf-8-sig").strip().split(",") == export.COLUMNS


def test_paid_trip_row_matches_the_lt111_pack(paid_trip):
    # Acceptance tests 1 and 2
    (row,) = rows_for(paid_trip("F26795"))
    assert row["manifest"] == "F26795" and row["trip_type"] == "F"
    assert row["usd_total"] == "1037.00" and row["zmw_total"] == "1640.00"
    assert row["usd_notes"] == "1000.00" and row["rate"] == "19.60"
    assert row["kwacha_for_balance"] == "725" and row["kwacha_paid"] == "2365"
    assert row["cash_collected_by"] and row["paid_out"] and row["briefing_signed"]
    assert row["shortage_status"] == "" and row["docs_received"] == ""


def test_shortage_figures(paid_trip):
    # Acceptance test 4
    trip = paid_trip("F26795")
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    (row,) = rows_for(Trip.objects.get(pk=trip.pk))
    assert row["shortage_loss_l"] == "185" and row["shortage_allowance_l"] == "116"
    assert row["shortage_chargeable_l"] == "69"
    assert row["shortage_deduction_zmw"] == "2295.63"


def test_trip_without_forms_has_blank_money(make_trip):
    (row,) = rows_for(make_trip("FL26506"))
    assert row["trip_type"] == "FL" and row["voucher_no"] == "" and row["usd_total"] == ""
