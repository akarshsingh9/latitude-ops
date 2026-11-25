import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.fleet.models import Driver, Trailer, Truck

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "url",
    [
        "/dashboard/",
        "/dashboard/fleet/trucks/",
        "/dashboard/fleet/trailers/",
        "/dashboard/fleet/drivers/",
        "/dashboard/settings/",
        "/dashboard/settings/routes/",
        "/dashboard/settings/trip-types/",
        "/dashboard/settings/to-confirm/",
    ],
)
def test_anonymous_user_is_sent_to_login(client, url):
    response = client.get(url)
    assert response.status_code == 302
    assert response["Location"].startswith("/dashboard/login/")


def test_user_without_a_role_can_sign_in_and_open_fleet(client, dashboard_user):
    dashboard_user.set_password("pw12345!")
    dashboard_user.save()
    response = client.post(
        "/dashboard/login/", {"username": "clerk", "password": "pw12345!"}, follow=True
    )
    assert response.status_code == 200 and response.request["PATH_INFO"] == "/dashboard/trips/"
    assert client.get("/dashboard/fleet/trucks/").status_code == 200


def test_logout_is_post_only(dashboard_client):
    assert dashboard_client.get("/dashboard/logout/").status_code == 405
    assert dashboard_client.post("/dashboard/logout/").status_code == 302
    assert dashboard_client.get("/dashboard/").status_code == 302


def test_truck_list_and_search(dashboard_client):
    Truck.objects.create(fleet_no="LT111", registration="CAM2465ZM")
    Truck.objects.create(fleet_no="LT139", registration="CAN1619ZM")
    html = dashboard_client.get("/dashboard/fleet/trucks/").content.decode()
    assert "LT111" in html and "LT139" in html and "<html" in html
    html = dashboard_client.get("/dashboard/fleet/trucks/?q=1619").content.decode()
    assert "LT139" in html and "LT111" not in html


def test_htmx_tab_switch_returns_fragment_only(dashboard_client):
    Trailer.objects.create(fleet_no="LTF074", registration="CAM2472ZM")
    response = dashboard_client.get("/dashboard/fleet/trailers/", headers={"HX-Request": "true"})
    html = response.content.decode()
    assert "LTF074" in html and 'id="fleet-body"' in html
    assert "Add trailer" in html  # the buttons follow the tab
    assert "<html" not in html and "Latitude Trucking" not in html
    assert "HX-Request" in response["Vary"]


def test_fix_banner_and_issue_filter(dashboard_client):
    Truck.objects.create(fleet_no="LT111", registration="CAM2465ZM")
    Truck.objects.create(fleet_no="LT500", registration="???", data_issue="Bad registration")
    html = dashboard_client.get("/dashboard/fleet/trucks/").content.decode()
    assert "1 truck looks wrong" in html
    html = dashboard_client.get("/dashboard/fleet/trucks/?issues=1").content.decode()
    assert "LT500" in html and "LT111" not in html


def test_merged_trucks_are_hidden_from_the_list(dashboard_client):
    real = Truck.objects.create(fleet_no="LT111")
    Truck.objects.create(fleet_no="LT111A", merged_into=real)
    html = dashboard_client.get("/dashboard/fleet/trucks/").content.decode()
    assert "LT111A" not in html


def test_trailer_list_shows_interlink_set(dashboard_client):
    from apps.fleet.models import InterlinkSet

    semi = Trailer.objects.create(fleet_no="LTS001", registration="BAK3304ZM")
    link = Trailer.objects.create(fleet_no="LTL001", registration="BAK3038ZM")
    InterlinkSet.objects.create(number="001", semi=semi, link=link)
    html = dashboard_client.get("/dashboard/fleet/trailers/").content.decode()
    assert "Set 001 · with LTL001" in html and "Set 001 · with LTS001" in html


def test_add_truck_cleans_registration(dashboard_client):
    response = dashboard_client.post(
        "/dashboard/fleet/trucks/add/",
        {"fleet_no": "lt111", "registration": "CAM 2465", "status": "active"},
    )
    assert response.status_code == 302
    truck = Truck.objects.get()
    assert (truck.fleet_no, truck.registration, truck.data_issue) == ("LT111", "CAM2465ZM", "")


def test_saving_a_fixed_registration_clears_the_flag(dashboard_client):
    truck = Truck.objects.create(fleet_no="LT500", registration="???", data_issue="Bad")
    dashboard_client.post(
        f"/dashboard/fleet/trucks/{truck.pk}/",
        {"fleet_no": "LT500", "registration": "CAN1613", "status": "active"},
    )
    truck.refresh_from_db()
    assert truck.registration == "CAN1613ZM" and truck.data_issue == ""


def test_edit_driver_normalises_phones(dashboard_client):
    driver = Driver.objects.create(name="Mulenga Elijah", phones=["2600964157296"], data_issue="x")
    dashboard_client.post(
        f"/dashboard/fleet/drivers/{driver.pk}/",
        {
            "name": "Mulenga Elijah",
            "status": "active",
            "phones_text": "0964157296 / +265 987 470 543",
        },
    )
    driver.refresh_from_db()
    assert driver.phones == ["+260964157296", "+265987470543"]
    assert "Malawi" in driver.data_issue


def test_unknown_fleet_list_is_404(dashboard_client):
    assert dashboard_client.get("/dashboard/fleet/boats/").status_code == 404


def test_csv_upload_shows_the_same_report_and_dry_run_saves_nothing(dashboard_client):
    csv_bytes = b"fleet_no,registration\nLT111,CAK 518ZM\nLT112,\n"
    upload = SimpleUploadedFile("trucks.csv", csv_bytes, content_type="text/csv")
    response = dashboard_client.post(
        "/dashboard/fleet/trucks/import/", {"file": upload, "dry_run": "on"}
    )
    html = response.content.decode()
    assert "CAK 518ZM → CAK518ZM" in html and "dry run" in html and "LT112" in html
    assert Truck.objects.count() == 0
    upload = SimpleUploadedFile("trucks.csv", csv_bytes, content_type="text/csv")
    dashboard_client.post("/dashboard/fleet/trucks/import/", {"file": upload})
    assert Truck.objects.count() == 2


def test_csv_upload_with_wrong_columns_shows_an_error(dashboard_client):
    upload = SimpleUploadedFile("x.csv", b"colour\nred\n", content_type="text/csv")
    response = dashboard_client.post("/dashboard/fleet/trucks/import/", {"file": upload})
    assert "Missing column" in response.content.decode()


def test_add_trailer_form_has_type_and_interlink_partner(dashboard_client):
    html = dashboard_client.get("/dashboard/fleet/trailers/add/").content.decode()
    assert 'name="kind"' in html and 'name="interlink_partner"' in html


def test_add_interlink_semi_with_its_link_partner(dashboard_client):
    link = Trailer.objects.create(fleet_no="LTL005", registration="BAK1111ZM")
    response = dashboard_client.post(
        "/dashboard/fleet/trailers/add/",
        {
            "fleet_no": "LTS005",
            "registration": "BAK2222ZM",
            "kind": "",
            "interlink_partner": link.pk,
            "status": "active",
        },
    )
    assert response.status_code == 302
    semi = Trailer.objects.get(fleet_no="LTS005")
    assert semi.kind == Trailer.Kind.SEMI
    assert semi.interlink_set.number == "005" and semi.interlink_set.link == link


def test_trailer_type_can_be_chosen_and_partner_changed_or_removed(dashboard_client):
    from apps.fleet.models import InterlinkSet

    semi = Trailer.objects.create(fleet_no="LTS007")
    link = Trailer.objects.create(fleet_no="LTL007")
    InterlinkSet.objects.create(number="007", semi=semi, link=link)
    url = f"/dashboard/fleet/trailers/{semi.pk}/"
    page = dashboard_client.get(url).context["form"]
    assert page.fields["interlink_partner"].initial == link
    dashboard_client.post(
        url,
        {
            "fleet_no": "LTS007",
            "registration": "",
            "kind": "semi",
            "interlink_partner": "",
            "status": "active",
        },
    )
    assert InterlinkSet.objects.count() == 0
    tanker = dashboard_client.post(
        "/dashboard/fleet/trailers/add/",
        {"fleet_no": "XYZ1", "registration": "", "kind": "tanker", "status": "active"},
    )
    assert tanker.status_code == 302 and Trailer.objects.get(fleet_no="XYZ1").kind == "tanker"


def test_interlink_partner_must_be_the_other_kind_with_same_number(dashboard_client):
    other_semi = Trailer.objects.create(fleet_no="LTS008")
    wrong_number = Trailer.objects.create(fleet_no="LTL009")
    base = {"registration": "", "status": "active", "kind": ""}
    r = dashboard_client.post(
        "/dashboard/fleet/trailers/add/",
        {**base, "fleet_no": "LTS010", "interlink_partner": other_semi.pk},
    )
    assert r.status_code == 200 and "other kind" in r.content.decode()
    r = dashboard_client.post(
        "/dashboard/fleet/trailers/add/",
        {**base, "fleet_no": "LTS010", "interlink_partner": wrong_number.pk},
    )
    assert r.status_code == 200 and "same number" in r.content.decode()
    assert not Trailer.objects.filter(fleet_no="LTS010").exists()


def test_dashboard_is_branded_latitude_trucking(dashboard_client):
    html = dashboard_client.get("/dashboard/", follow=True).content.decode()
    assert "Latitude Trucking" in html and "Ping server" not in html and "Office" not in html
