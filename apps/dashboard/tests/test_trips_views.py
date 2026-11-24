import pytest
from django.urls import reverse

from apps.catalog.models import Customer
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
    assert "Ops officer ·" in dashboard_client.get(reverse(URL)).content.decode()


def test_provisional_entries_show_an_alert(dashboard_client, db):
    assert "need confirming" not in dashboard_client.get(reverse(URL)).content.decode()
    Customer.objects.create(name="New customer", is_provisional=True)
    assert "need confirming" in dashboard_client.get(reverse(URL)).content.decode()
