import pytest
from django.urls import reverse

from apps.catalog.models import Customer
from apps.dashboard.views.trips import PAGE_SIZE
from apps.signoffs import engine
from apps.trips.models import Trip

pytestmark = pytest.mark.django_db
URL = "dashboard:trips"


def test_trips_list_needs_login(client):
    response = client.get(reverse(URL))
    assert response.status_code == 302 and "/dashboard/login/" in response["Location"]


def test_any_signed_in_user_sees_trips(dashboard_client, make_trip):
    make_trip("F26795")
    page = dashboard_client.get(reverse(URL)).content.decode()
    assert "F26795" in page and "Briefing draft" in page


def test_filters(dashboard_client, make_trip):
    first = make_trip("F26795")
    make_trip("FL26506")
    Trip.objects.filter(pk=first.pk).update(stage=Trip.Stage.PETTY_CASH)
    url = reverse(URL)

    def manifests(**params):
        page = dashboard_client.get(url, params, HTTP_HX_REQUEST="true").content.decode()
        return [m for m in ("F26795", "FL26506") if m in page]

    assert manifests() == ["F26795", "FL26506"]
    assert manifests(q="FL2") == ["FL26506"]
    assert manifests(q=first.truck.fleet_no) == ["F26795"]
    assert manifests(stage="petty_cash") == ["F26795"]
    assert manifests(**{"from": "2999-01-01"}) == []
    assert manifests(**{"to": "2000-01-01"}) == []
    assert manifests(**{"from": "not a date"}) == ["F26795", "FL26506"]


def test_last_signoff_shows_role_and_time(dashboard_client, make_trip, officer):
    trip = make_trip()
    briefing = trip.briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.sop_explained = True
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    page = dashboard_client.get(reverse(URL)).content.decode()
    assert "Lucky Test ·" in page and "Ops Manager ·" not in page  # the person, not the role


def test_provisional_entries_show_an_alert(dashboard_client, db):
    assert "need confirming" not in dashboard_client.get(reverse(URL)).content.decode()
    Customer.objects.create(name="New customer", is_provisional=True)
    assert "need confirming" in dashboard_client.get(reverse(URL)).content.decode()


def test_list_does_not_load_signature_images(dashboard_client, make_trip, officer):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    trip = make_trip()
    briefing = trip.briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.sop_explained = True
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    with CaptureQueriesContext(connection) as queries:
        page = dashboard_client.get(reverse(URL)).content.decode()
    assert "Lucky Test ·" in page  # the last sign-off still shows
    assert not any("signature_image" in q["sql"] for q in queries)


def test_list_is_paged_by_page_size(dashboard_client, make_trip):
    total = PAGE_SIZE + 1
    for n in range(total):
        make_trip(f"F{40000 + n}")
    url = reverse(URL)
    first = dashboard_client.get(url).content.decode()
    assert first.count("/dashboard/trips/F4") == PAGE_SIZE  # one manifest link per row
    assert f"Showing 1–{PAGE_SIZE} of {total}" in first
    second = dashboard_client.get(url, {"page": 2}).content.decode()
    assert "F40000" in second and f"Showing {total}–{total} of {total}" in second
    # The oldest trip is last; the newest ones are all on page 1
    assert f"F{40000 + PAGE_SIZE}" in first and f"F{40000 + PAGE_SIZE}" not in second
    # A page past the end gives the last page, not an error
    assert dashboard_client.get(url, {"page": 99}).status_code == 200
    assert dashboard_client.get(url, {"page": "x"}).status_code == 200


def test_pager_links_keep_the_filters_and_export_ignores_the_page(dashboard_client, make_trip):
    for n in range(PAGE_SIZE + 1):
        make_trip(f"F{50000 + n}")
    page = dashboard_client.get(reverse(URL), {"q": "F5", "page": 1}).content.decode()
    assert "q=F5&amp;page=2" in page
    export = dashboard_client.get(reverse(URL), {"q": "F5", "page": 2}).content.decode()
    assert "page=" not in export.split('id="export-csv"')[1].split(">")[0]
