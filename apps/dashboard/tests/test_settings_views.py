from decimal import Decimal

import pytest

from apps.catalog import services
from apps.catalog.models import Customer, OffloadPoint, Product, Route, TripType
from apps.fleet.models import DocumentType, Truck

pytestmark = pytest.mark.django_db


def _line_post(rows, prefix="lines", initial=None):
    """Build the POST body the route editor sends: one dict per line."""
    data = {
        f"{prefix}-TOTAL_FORMS": str(len(rows)),
        f"{prefix}-INITIAL_FORMS": str(initial if initial is not None else len(rows)),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }
    for i, row in enumerate(rows):
        for key, value in row.items():
            if value is True:
                data[f"{prefix}-{i}-{key}"] = "on"
            elif value is not False:
                data[f"{prefix}-{i}-{key}"] = str(value)
    return data


def _existing_rows(route):
    return [
        {
            "name": line.name,
            "currency": line.currency,
            "amount": line.amount,
            "unit": line.unit,
            "default_quantity": line.default_quantity,
            "note": line.note,
            "on_by_default": line.on_by_default,
        }
        for line in route.current_template().lines.all()
    ]


def test_settings_home_lists_every_card(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/").content.decode()
    for text in (
        "Routes &amp; cost templates",
        "Trip types",
        "Customers",
        "Loading terminals",
        "Offload points",
        "Products",
        "Loss allowance",
        "Briefing documents",
    ):
        assert text in html


def test_route_editor_shows_dar_zambia_lines(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/routes/").content.decode()
    assert "DAR - ZAMBIA" in html and "version 1" in html
    assert "Road tolls" in html and "Port inspection fee" in html
    assert "Save as version 2" in html


def test_saving_the_route_editor_unchanged_makes_no_new_version(dashboard_client):
    route = Route.objects.get(name="DAR - ZAMBIA")
    response = dashboard_client.post(
        f"/dashboard/settings/routes/{route.pk}/", _line_post(_existing_rows(route))
    )
    assert response.status_code == 302
    assert route.templates.count() == 1


def test_route_editor_saves_edit_add_and_remove_as_version_2(dashboard_client, dashboard_user):
    route = Route.objects.get(name="DAR - ZAMBIA")
    rows = _existing_rows(route)
    count = len(rows)
    rows[0]["amount"] = Decimal("250.00")  # Road tolls
    rows[1]["DELETE"] = True  # Satellite fee removed
    rows.append(  # a line added with the Add line button
        {
            "name": "Weighbridge",
            "currency": "ZMW",
            "amount": "20.00",
            "unit": "trip",
            "default_quantity": "1",
            "note": "",
            "on_by_default": True,
        }
    )
    url = f"/dashboard/settings/routes/{route.pk}/"
    assert dashboard_client.post(url, _line_post(rows, initial=count)).status_code == 302
    v2 = route.current_template()
    assert v2.version == 2 and v2.created_by == dashboard_user
    names = list(v2.lines.values_list("name", flat=True))
    assert "Satellite fee" not in names and names[-1] == "Weighbridge" and len(names) == count
    assert v2.lines.get(name="Road tolls").amount == Decimal("250.00")
    # Version 1 is untouched, so signed vouchers keep what they were made from.
    v1 = route.templates.get(version=1)
    assert v1.lines.count() == count
    assert v1.lines.get(name="Road tolls").amount == Decimal("240.00")
    assert "Saved as version 2" in dashboard_client.get(url).content.decode()


def test_blank_added_line_is_ignored(dashboard_client):
    route = Route.objects.get(name="DAR - ZAMBIA")
    rows = _existing_rows(route)
    count = len(rows)
    rows.append(
        {
            "name": "",
            "currency": "USD",
            "amount": "",
            "unit": "trip",
            "default_quantity": "1",
            "on_by_default": True,
        }
    )
    url = f"/dashboard/settings/routes/{route.pk}/"
    dashboard_client.post(url, _line_post(rows, initial=count))
    assert route.templates.count() == 1


def test_invalid_amount_keeps_the_editor_open_with_an_error(dashboard_client):
    route = Route.objects.get(name="DAR - ZAMBIA")
    rows = _existing_rows(route)
    rows[0]["amount"] = "abc"
    response = dashboard_client.post(f"/dashboard/settings/routes/{route.pk}/", _line_post(rows))
    assert response.status_code == 200 and route.templates.count() == 1


def test_new_route_starts_with_no_lines(dashboard_client):
    response = dashboard_client.post(
        "/dashboard/settings/routes/new/", {"name": "LUSAKA - BEIRA", "source": "myca"}
    )
    route = Route.objects.get(name="LUSAKA - BEIRA")
    assert response["Location"] == f"/dashboard/settings/routes/{route.pk}/"
    html = dashboard_client.get(response["Location"]).content.decode()
    assert "no lines yet" in html and "Save as version 1" in html


def test_trip_types_list_shows_the_five_seeded_codes(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/trip-types/").content.decode()
    for code in ("F", "L", "EO", "FL", "LV"):
        assert f">{code}</td>" in html


def test_trip_type_edit_changes_documents(dashboard_client):
    lv = TripType.objects.get(code="LV")
    url = f"/dashboard/settings/trip-types/{lv.pk}/"
    form = dashboard_client.get(url).context["form"]
    data = {"code": "LV", "name": "Local Vamara", "active": "on"}
    for field in form.document_fields():
        if field.value():
            data[field.html_name] = field.value()
    gate_pass = next(f for f in form.document_fields() if f.label == "Zambia council levy")
    data[gate_pass.html_name] = "required"
    data["new_optional"] = "Fuel quality certificate\n"
    assert dashboard_client.post(url, data).status_code == 302
    docs = {td.document.name: td.required for td in lv.type_documents.select_related("document")}
    assert docs["Zambia council levy"] is True
    assert docs["Fuel quality certificate"] is False
    assert len([d for d in docs.values() if d]) == 1


def test_new_trip_type_code_is_upper_cased(dashboard_client):
    response = dashboard_client.post(
        "/dashboard/settings/trip-types/new/", {"code": "ab", "name": "Special", "active": "on"}
    )
    assert response.status_code == 302 and TripType.objects.filter(code="AB").exists()


def test_catalog_add_and_duplicate_names(dashboard_client):
    url = "/dashboard/settings/lists/customers/add/"
    assert dashboard_client.post(url, {"name": "Konkola Copper Mines"}).status_code == 302
    html = dashboard_client.post(url, {"name": "konkola copper mines"}).content.decode()
    assert Customer.objects.filter(name__iexact="konkola copper mines").count() == 1
    assert "already exists" in html
    listing = dashboard_client.get("/dashboard/settings/lists/customers/").content.decode()
    assert "Konkola Copper Mines" in listing


def test_offload_point_and_product_forms(dashboard_client):
    dashboard_client.post(
        "/dashboard/settings/lists/offload-points/add/",
        {"name": "Ndola depot", "kind": "tazama_depot"},
    )
    assert OffloadPoint.objects.get(name="Ndola depot").kind == "tazama_depot"
    dashboard_client.post(
        "/dashboard/settings/lists/products/add/", {"name": "Jet A1", "loss_allowance_pct": "0.250"}
    )
    assert Product.objects.get(name="Jet A1").loss_allowance_pct == Decimal("0.250")


def test_loss_allowance_is_set_per_product(dashboard_client):
    diesel = Product.objects.get(name="Diesel (LSD)")
    petrol = Product.objects.get(name="Petrol")
    data = {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
        "form-0-id": diesel.pk,
        "form-0-loss_allowance_pct": "0.500",
        "form-1-id": petrol.pk,
        "form-1-loss_allowance_pct": "0.300",
    }
    assert dashboard_client.post("/dashboard/settings/loss-allowance/", data).status_code == 302
    diesel.refresh_from_db()
    petrol.refresh_from_db()
    assert diesel.loss_allowance_pct == Decimal("0.500")
    assert petrol.loss_allowance_pct == Decimal("0.300")


def test_loss_allowance_rejects_out_of_range(dashboard_client):
    diesel = Product.objects.get(name="Diesel (LSD)")
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": "1",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
        "form-0-id": diesel.pk,
        "form-0-loss_allowance_pct": "50",
    }
    assert dashboard_client.post("/dashboard/settings/loss-allowance/", data).status_code == 200
    diesel.refresh_from_db()
    assert diesel.loss_allowance_pct == Decimal("0.300")


def test_briefing_documents_lists_truck_and_driver_checklists(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/briefing-documents/").content.decode()
    for name in ("White book", "Cross-border permit", "Tanker medical", "Passport"):
        assert name in html
    assert DocumentType.objects.filter(applies_to="truck").count() == 7
    assert DocumentType.objects.filter(applies_to="driver").count() == 4


def test_to_confirm_lists_confirms_and_merges(dashboard_client, tablet):
    point, _ = services.add_provisional(OffloadPoint, tablet, name="Kitwe depot")
    dup, _ = services.add_provisional(Customer, tablet, name="Uno Energy")
    real = Customer.objects.create(name="Uno Energies")
    truck, _ = services.add_provisional(Truck, tablet, fleet_no="LT200", registration="CAN1619")
    html = dashboard_client.get("/dashboard/settings/to-confirm/").content.decode()
    assert "Kitwe depot" in html and "Uno Energy" in html and "LT200" in html
    home = dashboard_client.get("/dashboard/settings/").content.decode()
    assert "3 added on the tablet to confirm" in home

    base = "/dashboard/settings/to-confirm"
    assert dashboard_client.post(f"{base}/offload-points/{point.pk}/confirm/").status_code == 302
    point.refresh_from_db()
    assert not point.is_provisional

    dashboard_client.post(f"{base}/customers/{dup.pk}/merge/", {"target": real.pk})
    dup.refresh_from_db()
    assert dup.merged_into == real
    dashboard_client.post(f"{base}/trucks/{truck.pk}/confirm/")
    html = dashboard_client.get(f"{base}/").content.decode()
    assert "Nothing to confirm" in html


def test_to_confirm_actions_need_post_and_a_known_list(dashboard_client, tablet):
    point, _ = services.add_provisional(OffloadPoint, tablet, name="Kitwe depot")
    base = "/dashboard/settings/to-confirm"
    assert dashboard_client.get(f"{base}/offload-points/{point.pk}/confirm/").status_code == 405
    assert dashboard_client.post(f"{base}/widgets/{point.pk}/confirm/").status_code == 404


def test_trip_types_page_names_the_documents(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/trip-types/").content.decode()
    assert "Required documents" in html and "Optional documents" in html
    assert "Asycuda release order" in html and "Parking ZIM" in html


def test_briefing_document_fields_are_styled_and_labelled(dashboard_client):
    html = dashboard_client.get("/dashboard/settings/briefing-documents/").content.decode()
    assert 'class="input"' in html and "Sequence" in html and "Checked for" in html


def test_users_tablets_and_audit_log_cards_are_admin_only(client, make_user):
    from apps.accounts.models import Role

    cards = ("Users &amp; roles", "Tablets", "Audit log", "People &amp; access")
    for username, role in (("op", Role.OPS_OFFICER), ("mgr", Role.OPS_MANAGER), ("nobody", "")):
        client.force_login(make_user(username, role, pin=None, specimen=False))
        html = client.get("/dashboard/settings/").content.decode()
        assert not any(card in html for card in cards), username
        assert "Routes &amp; cost templates" in html  # the rest of Settings is still open
    client.force_login(make_user("boss", Role.ADMIN, pin=None, specimen=False))
    html = client.get("/dashboard/settings/").content.decode()
    assert all(card in html for card in cards)
