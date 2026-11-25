"""Replay of the three real paper trip packs, end to end through the screens (Stage 7).

Every figure asserted against SPEC.md section 14 comes from the paper packs. Anything the SPEC
does not give (people, terminals, LT139's litres and fuel rate) is a placeholder, marked as such;
the test only checks that those values flow through, not what they are.
"""

import base64
import csv
import io
import zipfile
from decimal import Decimal as D

import pytest
from django.test import Client
from django.urls import reverse

from apps.catalog.models import Customer, LoadingTerminal, OffloadPoint, Product, Route
from apps.docsreturn.models import DocsReturn
from apps.fleet.models import Driver, Trailer, Truck
from apps.shortage.models import Shortage
from apps.trips.models import Trip

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager_client(manager):
    client = Client()
    client.force_login(manager)
    return client


@pytest.fixture
def replay(tablet_client, manager_client, officer, manager, png):
    return Replay(tablet_client, manager_client, officer, png)


class Replay:
    def __init__(self, tablet, dashboard, officer, png):
        self.tablet, self.dashboard, self.officer = tablet, dashboard, officer
        self.signature = "data:image/png;base64," + base64.b64encode(png).decode()

    # --- helpers --------------------------------------------------------------------------------

    def pin(self, form_type, form_id, step):
        response = self.tablet.post(
            reverse("signoff-modal", args=[form_type, form_id, step]),
            {"signer": self.officer.pk, "pin": "1234"},
        )
        assert response.get("HX-Trigger") == "signoff-done", response.content.decode()[400:1400]

    def driver_signs(self, form_type, form_id, step):
        response = self.tablet.post(
            reverse("signature-modal", args=[form_type, form_id, step]),
            {"signature": self.signature},
        )
        assert response.get("HX-Trigger") == "signoff-done", response.content.decode()[400:1400]

    # --- the trip, screen by screen -------------------------------------------------------------

    def start(self, manifest, fleet_no, registration, tanker):
        truck = Truck.objects.get_or_create(fleet_no=fleet_no, registration=registration)[0]
        trailer = Trailer.objects.get_or_create(fleet_no=tanker, registration="CAM9999ZM")[0]
        driver = Driver.objects.create(name=f"Driver {fleet_no}", phones=["+260966000000"])
        data = {
            "manifest_no": manifest,
            "truck": truck.pk,
            "trailer_choice": f"trailer:{trailer.pk}",
            "driver": driver.pk,
            "route": Route.objects.get(name="DAR - ZAMBIA").pk,
            # placeholders: terminal, customer, offload point, litres ordered
            "loading_terminal": LoadingTerminal.objects.get_or_create(name="Placeholder terminal")[
                0
            ].pk,
            "customer": Customer.objects.get_or_create(name="Placeholder customer")[0].pk,
            "offload_point": OffloadPoint.objects.get_or_create(name="Placeholder depot")[0].pk,
            "product": Product.objects.get(name="Diesel (LSD)").pk,
            "litres_ordered": 39000,
        }
        response = self.tablet.post(reverse("start-trip"), data)
        trip = Trip.objects.get(manifest_no=manifest)
        assert response.status_code == 302 and response["Location"] == reverse(
            "briefing", args=[trip.pk]
        )
        return trip

    def brief(self, trip):
        self.tablet.get(reverse("briefing", args=[trip.pk]))
        briefing = trip.briefing
        for item in briefing.items:
            response = self.tablet.post(
                reverse("briefing-mark", args=[trip.pk]), {"doc": item["doc"], "mark": "valid"}
            )
            assert response.status_code == 200
        self.tablet.post(
            reverse("briefing-details", args=[trip.pk]),
            {
                "phone_zambia": "+260966000000",
                "phone_other": "",
                "sop_changed": "1",
                "sop_explained": "on",
            },
        )
        self.pin("briefing", briefing.pk, "officer")
        self.driver_signs("briefing", briefing.pk, "driver")

    def voucher(self, trip, rate, tick=()):
        assert self.tablet.get(reverse("petty-cash", args=[trip.pk])).status_code == 200
        voucher = Trip.objects.get(pk=trip.pk).voucher
        for name in tick:
            line = voucher.lines.get(name=name)
            self.tablet.post(
                reverse("petty-cash-line", args=[trip.pk, line.pk]),
                {"field": "included", "value": "1"},
            )
        self.tablet.post(reverse("petty-cash-plan", args=[trip.pk]), {"notes": "", "rate": rate})
        self.pin("pettycash", voucher.pk, "prepared")
        voucher.refresh_from_db()
        return voucher

    def approve(self, voucher):
        # Payout before approval is refused (acceptance test 6)
        assert self.tablet.get(reverse("pay-out", args=[voucher.trip.pk])).status_code == 302
        response = self.dashboard.post(
            reverse("dashboard:voucher_decide", args=[voucher.pk]), {"pin": "1234"}
        )
        assert response.status_code == 302

    def pay_out(self, voucher):
        trip = voucher.trip
        page = self.tablet.get(reverse("pay-out", args=[trip.pk]))
        assert page.status_code == 200
        response = self.tablet.post(
            reverse("pay-out-sign", args=[trip.pk]), {"signature": self.signature}
        )
        assert response["HX-Trigger"] == "driver-signed"
        self.pin("pettycash", voucher.pk, "paid_officer")
        voucher.refresh_from_db()
        assert voucher.is_paid
        return page.content.decode()

    def record_shortage(self, trip, loaded, offloaded, rate):
        self.tablet.post(reverse("shortage-start", args=[trip.pk]))
        response = self.tablet.post(
            reverse("shortage-fields", args=[trip.pk]),
            {"loaded_l": loaded, "offloaded_l": offloaded, "fuel_rate": rate},
        )
        assert response.status_code == 200
        return Shortage.objects.get(trip=trip), response.content.decode()

    def documents(self, trip, received):
        self.tablet.get(reverse("documents", args=[trip.pk]))
        docs = DocsReturn.objects.get(trip=trip)
        for item in docs.items[:received]:
            self.tablet.post(
                reverse("documents-tick", args=[trip.pk]), {"doc": item["doc"], "received": "1"}
            )
        return docs

    def close(self, docs):
        self.pin("docsreturn", docs.pk, "officer")
        assert Trip.objects.get(pk=docs.trip_id).stage == "closed"

    def close_refused(self, docs):
        response = self.tablet.post(
            reverse("signoff-modal", args=["docsreturn", docs.pk, "officer"]),
            {"signer": self.officer.pk, "pin": "1234"},
        )
        assert "HX-Trigger" not in response
        assert Trip.objects.get(pk=docs.trip_id).stage != "closed"

    def outputs(self, trip, expect_pdfs):
        manifest = trip.manifest_no
        record = self.dashboard.get(reverse("dashboard:trip_record", args=[manifest]))
        assert record.status_code == 200
        for slug in expect_pdfs:
            pdf = self.dashboard.get(reverse("dashboard:trip_pdf", args=[manifest, slug]))
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF"), slug
        pack = self.dashboard.get(reverse("dashboard:trip_pack", args=[manifest]))
        names = zipfile.ZipFile(io.BytesIO(pack.content)).namelist()
        assert len(names) == len(expect_pdfs)
        export = self.dashboard.get(reverse("dashboard:trips_export"), {"q": manifest})
        (row,) = list(csv.DictReader(io.StringIO(export.content.decode("utf-8-sig"))))
        return record.content.decode(), row


def test_lt111_f26795_dar_zambia_accepted_shortage(replay):
    trip = replay.start("F26795", "LT111", "CAM2465ZM", "LTF074")
    assert trip.trip_type.code == "F"  # acceptance test 10
    replay.brief(trip)

    voucher = replay.voucher(trip, "19.60")
    # Acceptance test 1: no fuel top-up, no health fee
    assert voucher.totals() == {"USD": D("1037.00"), "ZMW": D("1640.00")}
    replay.approve(voucher)
    page = replay.pay_out(voucher)
    # Acceptance test 2
    b = voucher.breakdown()
    assert (b.notes, b.usd_balance, b.kwacha_for_balance, b.kwacha_paid) == (
        D("1000"),
        D("37"),
        D("725"),
        D("2365"),
    )
    assert "USD 1,000.00" in page and "ZMW 2,365" in page

    # Acceptance test 4
    shortage, html = replay.record_shortage(trip, "38669", "38484", "33.27")
    # The allowance is kept exact (116.007 L); screens, PDF and CSV show whole litres, as on paper.
    assert (shortage.loss, round(shortage.allowance), shortage.chargeable) == (185, 116, 69)
    assert shortage.deduction == D("2295.63") and "2,295.63" in html and "116 L" in html
    docs = replay.documents(trip, received=18)
    replay.close_refused(docs)  # acceptance test 9: open shortage holds the trip
    replay.driver_signs("shortage", shortage.pk, "driver")
    replay.close_refused(docs)  # signed by the driver, not yet authorised
    response = replay.dashboard.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]), {"pin": "1234"}
    )
    assert response.status_code == 302
    replay.close(docs)

    record, row = replay.outputs(trip, ["briefing", "petty-cash", "shortage", "documents-returned"])
    assert "F26795" in record
    assert row["usd_total"] == "1037.00" and row["zmw_total"] == "1640.00"
    assert row["kwacha_paid"] == "2365" and row["shortage_deduction_zmw"] == "2295.63"


def test_lt056_f26739_with_fuel_top_up_and_health_fee(replay):
    trip = replay.start("F26739", "LT056", "CAM1001ZM", "LTF056")  # placeholder registration
    replay.brief(trip)
    voucher = replay.voucher(trip, "19.17", tick=["Fuel top-up to border", "Health fee"])
    # Acceptance test 3
    assert voucher.totals() == {"USD": D("1107.00"), "ZMW": D("1940.00")}
    replay.approve(voucher)
    replay.pay_out(voucher)
    b = voucher.breakdown()
    assert (b.notes, b.usd_balance, b.kwacha_for_balance, b.kwacha_paid) == (
        D("1100"),
        D("7"),
        D("134"),
        D("2074"),
    )
    # No shortage; unticked documents never block closing (acceptance test 9)
    docs = replay.documents(trip, received=5)
    replay.close(docs)
    _, row = replay.outputs(trip, ["briefing", "petty-cash", "documents-returned"])
    assert row["usd_total"] == "1107.00" and row["kwacha_paid"] == "2074"
    assert row["shortage_status"] == ""


def test_lt139_f26744_disputed_shortage(replay):
    trip = replay.start("F26744", "LT139", "CAM1002ZM", "LTF139")  # placeholder registration
    replay.brief(trip)
    voucher = replay.voucher(trip, "19.60")
    replay.approve(voucher)
    replay.pay_out(voucher)

    # placeholder litres and fuel rate: SPEC gives only "disputed by driver" for LT139
    shortage, _ = replay.record_shortage(trip, "38000", "37800", "33.27")
    assert shortage.chargeable == 86
    response = replay.tablet.post(
        reverse("shortage-dispute", args=[trip.pk]), {"reason": "Meter reading wrong"}
    )
    assert response.status_code == 200
    shortage.refresh_from_db()
    # Acceptance test 5: in the manager's queue, nothing deducted until resolved
    assert shortage.disputed and shortage.deduction is None
    queue = replay.dashboard.get(reverse("dashboard:approvals")).content.decode()
    assert "Meter reading wrong" in queue

    docs = replay.documents(trip, received=18)
    replay.close_refused(docs)
    refused = replay.dashboard.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]),
        {"action": Shortage.WAIVED, "note": "", "pin": "1234"},
    )
    assert refused.status_code == 400  # waiving needs a reason
    replay.dashboard.post(
        reverse("dashboard:shortage_decide", args=[shortage.pk]),
        {"action": Shortage.WAIVED, "note": "Depot meter fault confirmed", "pin": "1234"},
    )
    shortage.refresh_from_db()
    assert shortage.is_authorised and shortage.status == "Waived"
    assert not shortage.deduction  # waived: nothing is deducted
    replay.close(docs)

    _, row = replay.outputs(trip, ["briefing", "petty-cash", "shortage", "documents-returned"])
    assert row["shortage_status"] == "Waived"
    assert row["shortage_deduction_zmw"] in ("", "0", "0.00")
