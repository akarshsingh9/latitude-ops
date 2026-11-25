import io
import zipfile
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.shortage.models import Shortage

pytestmark = pytest.mark.django_db


def urls(manifest="F26795"):
    return {
        "record": reverse("dashboard:trip_record", args=[manifest]),
        "pdf": reverse("dashboard:trip_pdf", args=[manifest, "petty-cash"]),
        "pack": reverse("dashboard:trip_pack", args=[manifest]),
        "export": reverse("dashboard:trips_export"),
    }


def test_every_url_needs_login(client, paid_trip):
    paid_trip("F26795")
    for url in urls().values():
        response = client.get(url)
        assert response.status_code == 302 and "/dashboard/login/" in response["Location"], url


def test_record_shows_summary_and_log_without_fingerprints(dashboard_client, paid_trip):
    trip = paid_trip("F26795")
    page = dashboard_client.get(urls()["record"]).content.decode()
    assert "USD 1,037.00 + ZMW 1,640.00" in page  # acceptance test 1
    assert "USD 1,000.00 + ZMW 2,365" in page  # acceptance test 2
    assert "Prepared" in page and "Drawn signature" in page
    assert "sha256" not in page.lower() and "fingerprint" not in page.lower()
    assert f"{trip.manifest_no}-petty-cash-{trip.voucher.number}.pdf" in page


def test_unknown_manifest_is_404(dashboard_client):
    assert dashboard_client.get(urls("ZZ99999")["record"]).status_code == 404


def test_briefing_pdf_is_a_pdf_with_a_filename(dashboard_client, paid_trip):
    paid_trip("F26795")
    url = reverse("dashboard:trip_pdf", args=["F26795", "briefing"])
    response = dashboard_client.get(url)
    assert response.status_code == 200 and response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert "F26795-briefing.pdf" in response["Content-Disposition"]


def test_unsigned_form_has_no_pdf(dashboard_client, paid_trip):
    paid_trip("F26795")
    shortage_url = reverse("dashboard:trip_pdf", args=["F26795", "shortage"])
    assert dashboard_client.get(shortage_url).status_code == 404  # not started
    assert (
        dashboard_client.get(reverse("dashboard:trip_pdf", args=["F26795", "nope"])).status_code
        == 404
    )


def test_voucher_pdf_html_has_the_url_and_every_signature(paid_trip, rf):
    from apps.trips import pdf, record

    trip = paid_trip("F26795")
    kind = record.BY_SLUG["petty-cash"]
    context = pdf.pdf_context(
        trip, kind, trip.voucher, "https://ops.example/dashboard/trips/F26795/"
    )
    from django.template.loader import render_to_string

    html = render_to_string(kind.pdf_template, context)
    assert "https://ops.example/dashboard/trips/F26795/" in html
    assert html.count("data:image/png;base64,") == 4  # prepared, approved, driver, paying officer


def test_pack_zip_holds_only_signed_forms(dashboard_client, paid_trip, manager):
    trip = paid_trip("F26795")
    shortage = Shortage.start(trip)
    shortage.loaded_l, shortage.offloaded_l, shortage.fuel_rate = 38669, 38484, Decimal("33.27")
    shortage.save()
    response = dashboard_client.get(urls()["pack"])
    assert response["Content-Type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert sorted(names) == sorted(
        ["F26795-briefing.pdf", f"F26795-petty-cash-{trip.voucher.number}.pdf"]
    )


def test_pack_is_404_with_nothing_signed(dashboard_client, make_trip):
    make_trip("F26795")
    assert dashboard_client.get(urls()["pack"]).status_code == 404


def test_csv_export_respects_filters(dashboard_client, paid_trip, make_trip):
    paid_trip("F26795")
    make_trip("FL26506")
    response = dashboard_client.get(urls()["export"], {"q": "FL2"})
    assert response["Content-Type"].startswith("text/csv")
    text = response.content.decode("utf-8-sig")
    assert text.startswith("manifest,") and "FL26506" in text and "F26795" not in text
    assert "attachment" in response["Content-Disposition"]


def test_trips_list_links_to_record_and_export(dashboard_client, paid_trip):
    paid_trip("F26795")
    page = dashboard_client.get(reverse("dashboard:trips"), {"q": "F267"}).content.decode()
    assert urls()["record"] in page and "Export CSV" in page and "q=F267" in page
    assert "USD 1,037.00" in page and urls()["pack"] in page
