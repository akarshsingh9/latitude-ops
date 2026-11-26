import pytest
from django.urls import reverse

from apps.briefing.models import Briefing
from apps.catalog import services
from apps.catalog.models import Customer, LoadingTerminal, OffloadPoint, Product, Route
from apps.fleet.models import Driver, InterlinkSet, Trailer, Truck
from apps.signoffs import engine
from apps.trips.models import Trip

pytestmark = pytest.mark.django_db


@pytest.fixture
def form_data():
    truck = Truck.objects.create(fleet_no="LT111", registration="CAM2465ZM")
    tanker = Trailer.objects.create(fleet_no="LTF074", registration="CAM2472ZM")
    driver = Driver.objects.create(name="Morrice Chilunga", phones=["+260966063505"])
    return {
        "manifest_no": "F26795",
        "truck": truck.pk,
        "trailer_choice": f"trailer:{tanker.pk}",
        "driver": driver.pk,
        "route": Route.objects.get(name="DAR - ZAMBIA").pk,
        "loading_terminal": LoadingTerminal.objects.create(name="Mount Meru").pk,
        "customer": Customer.objects.create(name="Uno Energies").pk,
        "offload_point": OffloadPoint.objects.create(name="Ashrami depot").pk,
        "product": Product.objects.get(name="Diesel (LSD)").pk,
        "litres_ordered": 39000,
    }


def test_tablet_screens_need_a_registered_tablet(client):
    for url in ("/", reverse("start-trip")):
        response = client.get(url)
        assert response.status_code == 302 and response["Location"] == "/tablet/enrol/"


def test_start_trip_creates_trip_and_briefing(tablet_client, form_data):
    response = tablet_client.post(reverse("start-trip"), form_data)
    trip = Trip.objects.get(manifest_no="F26795")
    assert response.status_code == 302 and response["Location"] == f"/trips/{trip.pk}/briefing/"
    assert trip.trip_type.code == "F"
    assert trip.stage == Trip.Stage.BRIEFING
    assert trip.created_on_tablet is not None
    briefing = trip.briefing
    assert len(briefing.items) == 11  # 7 truck + 4 driver documents, all unmarked
    assert all(i["mark"] == "" for i in briefing.items)
    assert briefing.phone_zambia.replace(" ", "") == "+260966063505"


@pytest.mark.parametrize("manifest, code", [("FL26506", "FL"), ("EO12345", "EO")])
def test_trip_type_comes_from_the_prefix(tablet_client, form_data, manifest, code):
    tablet_client.post(reverse("start-trip"), {**form_data, "manifest_no": manifest})
    assert Trip.objects.get(manifest_no=manifest).trip_type.code == code


def test_unknown_trip_type_is_refused(tablet_client, form_data):
    response = tablet_client.post(reverse("start-trip"), {**form_data, "manifest_no": "XY12345"})
    assert response.status_code == 200
    assert "Unknown trip type &#x27;XY&#x27;. Ask the admin to add it in Settings." in (
        response.content.decode()
    )
    assert not Trip.objects.exists()


def test_duplicate_manifest_is_refused_with_link(tablet_client, form_data):
    tablet_client.post(reverse("start-trip"), form_data)
    response = tablet_client.post(reverse("start-trip"), {**form_data, "manifest_no": "f26795"})
    trip = Trip.objects.get()
    assert response.status_code == 200
    assert "used before" in response.content.decode()
    assert f"/trips/{trip.pk}/briefing/" in response.content.decode()
    assert Trip.objects.count() == 1


def test_litres_are_required_and_not_prefilled(tablet_client, form_data):
    page = tablet_client.get(reverse("start-trip")).content.decode()
    assert 'name="litres_ordered"' in page and 'value=""' in page
    response = tablet_client.post(reverse("start-trip"), {**form_data, "litres_ordered": ""})
    assert response.status_code == 200 and not Trip.objects.exists()


def test_interlink_set_is_offered_whole_and_halves_are_not(tablet_client, form_data):
    semi = Trailer.objects.create(fleet_no="LTS010", registration="CAM1ZM")
    link = Trailer.objects.create(fleet_no="LTL010", registration="CAM2ZM")
    interlink = InterlinkSet.objects.create(number="010", semi=semi, link=link)
    page = tablet_client.get(reverse("pick", args=["trailer_choice"])).content.decode()
    assert f'data-value="set:{interlink.pk}"' in page
    assert f"trailer:{semi.pk}" not in page and f"trailer:{link.pk}" not in page
    tablet_client.post(
        reverse("start-trip"), {**form_data, "trailer_choice": f"set:{interlink.pk}"}
    )
    trip = Trip.objects.get()
    assert trip.interlink_set == interlink and trip.trailer is None


def test_manifest_check_chip(tablet_client, make_trip):
    url = reverse("manifest-check")
    ok = tablet_client.get(url, {"manifest_no": "F99999"}).content.decode()
    assert "Trip type F · Cross-Border Fuel" in ok and "Not used before" in ok
    bad = tablet_client.get(url, {"manifest_no": "XY1"}).content.decode()
    assert "Unknown trip type" in bad
    trip = make_trip("F26795")
    used = tablet_client.get(url, {"manifest_no": "F26795"}).content.decode()
    assert "Already used" in used and f"/trips/{trip.pk}/briefing/" in used


def test_not_listed_adds_a_provisional_entry_and_selects_it(tablet_client):
    url = reverse("add-entry", args=["offload_point"])
    assert tablet_client.get(url).status_code == 200
    response = tablet_client.post(url, {"name": "Oryx Kitwe", "kind": "retail_station"})
    entry = OffloadPoint.objects.get(name="Oryx Kitwe")
    assert entry.is_provisional and entry.created_on_tablet is not None
    html = response.content.decode()
    assert f'name="offload_point" value="{entry.pk}"' in html and "Oryx Kitwe" in html
    # Adding the same name again reuses it instead of making a second one
    tablet_client.post(url, {"name": "oryx kitwe", "kind": "retail_station"})
    assert OffloadPoint.objects.filter(name__iexact="oryx kitwe").count() == 1


def test_add_truck_and_validation_error_stays_in_modal(tablet_client):
    url = reverse("add-entry", args=["truck"])
    bad = tablet_client.post(url, {"fleet_no": "", "registration": ""})
    assert bad["HX-Retarget"] == "#modal"
    tablet_client.post(url, {"fleet_no": "lt999", "registration": "CAM1234ZM"})
    assert Truck.objects.get(fleet_no="LT999").is_provisional


def test_home_lists_and_searches_trips(tablet_client, make_trip):
    make_trip("F26795")
    other = make_trip("FL26506")
    page = tablet_client.get("/").content.decode()
    assert "F26795" in page and "FL26506" in page
    found = tablet_client.get(
        "/", {"q": other.driver.name}, HTTP_HX_REQUEST="true"
    ).content.decode()
    assert "FL26506" in found and "F26795" not in found


def test_editing_a_signed_briefing_cancels_its_signoffs(tablet_client, officer, make_trip, png):
    trip = make_trip()
    briefing = trip.briefing
    for item in briefing.items:
        briefing.set_mark(item["doc"], "valid")
    briefing.sop_explained = True
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    briefing.refresh_from_db()
    assert len(engine.active_signoffs(briefing)) == 2

    new_driver = Driver.objects.create(name="Someone Else")
    data = {
        "truck": trip.truck_id,
        "trailer_choice": f"trailer:{trip.trailer_id}",
        "driver": new_driver.pk,
        "route": trip.route_id,
        "loading_terminal": trip.loading_terminal_id,
        "customer": trip.customer_id,
        "offload_point": trip.offload_point_id,
        "product": trip.product_id,
        "litres_ordered": trip.litres_ordered,
    }
    url = reverse("edit-trip", args=[trip.pk])
    # Signed forms are locked: editing the trip is refused until "Edit signed form" is confirmed
    assert tablet_client.post(url, data)["Location"] == f"/trips/{trip.pk}/briefing/"
    trip.refresh_from_db()
    assert trip.driver != new_driver
    briefing.unlock()
    response = tablet_client.post(url, data)
    assert response.status_code == 302
    trip.refresh_from_db()
    briefing.refresh_from_db()
    assert trip.driver == new_driver and trip.manifest_no == "F26795"
    assert briefing.version == 2
    assert engine.active_signoffs(briefing).count() == 0
    assert [e["type"] for e in engine.signoff_log(briefing)] == [
        "signed",
        "signed",
        "cancelled",
        "cancelled",
    ]


def test_merging_a_provisional_entry_moves_its_trips(make_trip):
    trip = make_trip()
    provisional, _ = services.add_provisional(OffloadPoint, None, name="Ashrami depot Lusaka")
    trip.offload_point = provisional
    trip.save()
    target = OffloadPoint.objects.get(name="Ashrami depot")
    services.merge(provisional, target, user=None)
    trip.refresh_from_db()
    assert trip.offload_point == target
    assert Briefing.objects.filter(trip=trip).exists()


def test_start_trip_page_does_not_carry_the_lists(tablet_client, form_data):
    """The lists load when a picker is tapped, so the page stays small however long they are."""
    for i in range(150):
        Truck.objects.create(fleet_no=f"LT9{i:03}", registration="CAM1111ZM")
    page = tablet_client.get(reverse("start-trip")).content.decode()
    assert "LT9001" not in page and len(page) < 60_000


def test_picker_lists_search_and_mark_the_current_choice(tablet_client, form_data):
    url = reverse("pick", args=["driver"])
    Driver.objects.create(name="Chanda Harrington")
    page = tablet_client.get(url, {"driver": form_data["driver"]}).content.decode()
    assert "Morrice Chilunga" in page and "Chanda Harrington" in page
    assert 'type="search"' in page and "✓" in page  # the current driver is ticked
    # typing in the search box swaps only the list
    found = tablet_client.get(url, {"q": "chan"}, HTTP_HX_TARGET="pick-results").content.decode()
    assert "Chanda Harrington" in found and "Morrice" not in found and "<input" not in found
    none = tablet_client.get(url, {"q": "zzz"}, HTTP_HX_TARGET="pick-results").content.decode()
    assert "No matches" in none


def test_offload_point_list_is_grouped_and_every_picker_exists(tablet_client, form_data):
    OffloadPoint.objects.create(name="TAZAMA depot Ndola", kind="tazama_depot")
    page = tablet_client.get(reverse("pick", args=["offload_point"])).content.decode()
    assert "TAZAMA depot" in page and "Private depot" in page
    for field in (
        "truck",
        "trailer_choice",
        "driver",
        "route",
        "loading_terminal",
        "customer",
        "product",
    ):
        assert tablet_client.get(reverse("pick", args=[field])).status_code == 200
    assert tablet_client.get(reverse("pick", args=["litres_ordered"])).status_code == 404


def test_picker_needs_a_tablet(client):
    assert client.get(reverse("pick", args=["driver"])).status_code == 302


def test_closed_picker_shows_the_current_choice_when_editing(tablet_client, make_trip):
    trip = make_trip()
    page = tablet_client.get(reverse("edit-trip", args=[trip.pk])).content.decode()
    assert trip.driver.name in page and str(trip.truck) in page and trip.trailer_display in page


def test_home_hides_closed_trips_until_the_closed_view_is_chosen(tablet_client, make_trip):
    make_trip("F26795")
    closed = make_trip("FL26506")
    Trip.objects.filter(pk=closed.pk).update(stage=Trip.Stage.CLOSED)

    default = tablet_client.get("/").content.decode()
    assert "F26795" in default and "FL26506" not in default
    assert ">Closed<" in default  # the toggle and the tile are still there

    shown = tablet_client.get("/", {"show": "closed"}).content.decode()
    assert "FL26506" in shown and "F26795" not in shown


def test_home_search_keeps_the_closed_view(tablet_client, make_trip):
    open_trip = make_trip("F26795")
    closed = make_trip("FL26506")
    Trip.objects.filter(pk=closed.pk).update(stage=Trip.Stage.CLOSED)
    params = {"show": "closed", "q": "F"}
    found = tablet_client.get("/", params, HTTP_HX_REQUEST="true").content.decode()
    assert "FL26506" in found and open_trip.manifest_no not in found
    # An open trip's driver is not found while looking at Closed
    other = tablet_client.get(
        "/", {"show": "closed", "q": open_trip.driver.name}, HTTP_HX_REQUEST="true"
    ).content.decode()
    assert "F26795" not in other
