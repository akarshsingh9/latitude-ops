"""Deleting Settings values: ops manager and admin only, and never a value that trips still use."""

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.catalog.models import (
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
    TripType,
)
from apps.fleet.models import DocumentType

pytestmark = pytest.mark.django_db

CATALOG = {
    "customers": Customer,
    "loading-terminals": LoadingTerminal,
    "offload-points": OffloadPoint,
    "products": Product,
}


@pytest.fixture
def admin_user(make_user):
    return make_user("boss", Role.ADMIN)


def login(client, user):
    client.force_login(user)
    return client


def delete_url(slug, pk):
    return reverse("dashboard:catalog_delete", args=[slug, pk])


def flashed(response):
    return " ".join(str(m) for m in response.context["messages"])


# --- who may delete -----------------------------------------------------------------------------


@pytest.mark.parametrize("slug,model", CATALOG.items())
def test_ops_manager_and_admin_can_delete_an_unused_value(client, manager, admin_user, slug, model):
    for user in (manager, admin_user):
        entry = model.objects.create(name=f"Spare {user.username}")
        response = login(client, user).post(delete_url(slug, entry.pk), follow=True)
        assert not model.objects.filter(pk=entry.pk).exists()
        assert f"Deleted Spare {user.username}" in flashed(response)


def test_django_superuser_can_delete_too(client, db, django_user_model):
    root = django_user_model.objects.create_superuser("root", password="x")
    entry = Customer.objects.create(name="Spare")
    login(client, root).post(delete_url("customers", entry.pk))
    assert not Customer.objects.filter(pk=entry.pk).exists()


def test_ops_officer_and_roleless_user_cannot_delete(client, officer, dashboard_user):
    entry = Customer.objects.create(name="Spare")
    for user in (officer, dashboard_user):
        response = login(client, user).post(delete_url("customers", entry.pk))
        assert response.status_code == 403
        assert Customer.objects.filter(pk=entry.pk).exists()


def test_delete_needs_login_and_post(client, manager):
    entry = Customer.objects.create(name="Spare")
    anonymous = client.post(delete_url("customers", entry.pk))
    assert anonymous.status_code == 302 and "/dashboard/login/" in anonymous["Location"]
    assert login(client, manager).get(delete_url("customers", entry.pk)).status_code == 405
    assert Customer.objects.filter(pk=entry.pk).exists()


def test_delete_buttons_are_only_shown_to_those_who_may_use_them(
    client, manager, officer, dashboard_user
):
    Customer.objects.create(name="Spare")
    url = reverse("dashboard:catalog_list", args=["customers"])
    assert "Delete" in login(client, manager).get(url).content.decode()
    for user in (officer, dashboard_user):
        assert "Delete" not in login(client, user).get(url).content.decode()


# --- values that are in use stay ----------------------------------------------------------------


def test_a_value_used_by_a_trip_is_refused_and_kept(client, manager, make_trip):
    trip = make_trip()
    checks = {
        "customers": trip.customer,
        "loading-terminals": trip.loading_terminal,
        "offload-points": trip.offload_point,
        "products": trip.product,
    }
    for slug, entry in checks.items():
        response = login(client, manager).post(delete_url(slug, entry.pk), follow=True)
        assert type(entry).objects.filter(pk=entry.pk).exists(), slug
        assert "used by 1 trip" in flashed(response), slug
        assert "Deleted" not in flashed(response), slug


def test_a_value_other_entries_were_merged_into_is_refused(client, manager):
    target = Customer.objects.create(name="Uno")
    Customer.objects.create(name="Uno (typo)", merged_into=target)
    response = login(client, manager).post(delete_url("customers", target.pk), follow=True)
    assert Customer.objects.filter(pk=target.pk).exists()
    assert "merged" in flashed(response)


def test_unknown_list_or_missing_value_is_404(client, manager):
    login(client, manager)
    assert client.post(delete_url("nope", 1)).status_code == 404
    assert client.post(delete_url("customers", 99999)).status_code == 404


# --- routes, trip types, briefing documents -----------------------------------------------------


def test_an_unused_route_is_deleted_with_its_cost_lines(client, manager):
    route = Route.objects.create(name="TEST - ROUTE")
    from apps.catalog import services

    services.save_new_version(
        route,
        [{"name": "Tolls", "currency": "USD", "amount": 10, "unit": "trip",
          "default_quantity": 1, "note": "", "on_by_default": True}],
    )  # fmt: skip
    response = login(client, manager).post(
        reverse("dashboard:route_delete", args=[route.pk]), follow=True
    )
    assert not Route.objects.filter(pk=route.pk).exists()
    assert "Deleted TEST - ROUTE" in flashed(response)


def test_a_route_used_by_a_trip_is_kept(client, manager, make_trip):
    trip = make_trip()
    response = login(client, manager).post(
        reverse("dashboard:route_delete", args=[trip.route.pk]), follow=True
    )
    assert Route.objects.filter(pk=trip.route.pk).exists()
    assert "used by" in flashed(response)


def test_route_delete_is_for_managers_and_admins_only(client, officer, make_trip):
    route = Route.objects.create(name="TEST - ROUTE")
    login(client, officer)
    assert client.post(reverse("dashboard:route_delete", args=[route.pk])).status_code == 403
    assert Route.objects.filter(pk=route.pk).exists()


def test_trip_type_delete(client, manager, make_trip):
    spare = TripType.objects.create(code="ZZ", name="Spare type")
    login(client, manager).post(reverse("dashboard:trip_type_delete", args=[spare.pk]))
    assert not TripType.objects.filter(pk=spare.pk).exists()

    used = make_trip("F26795").trip_type
    response = client.post(reverse("dashboard:trip_type_delete", args=[used.pk]), follow=True)
    assert TripType.objects.filter(pk=used.pk).exists()
    assert "used by 1 trip" in flashed(response) and "Active" in flashed(response)


def test_briefing_document_delete_keeps_existing_briefings(client, manager, officer, make_trip):
    trip = make_trip()
    doc = DocumentType.objects.get(pk=trip.briefing.items[0]["doc"])
    items_before = list(trip.briefing.items)
    response = login(client, manager).post(
        reverse("dashboard:briefing_document_delete", args=[doc.pk]), follow=True
    )
    assert not DocumentType.objects.filter(pk=doc.pk).exists()
    assert "Deleted" in flashed(response) and doc.name in flashed(response)
    trip.briefing.refresh_from_db()
    assert trip.briefing.items == items_before  # a started briefing keeps its own copy

    other = DocumentType.objects.first()
    login(client, officer)
    assert (
        client.post(reverse("dashboard:briefing_document_delete", args=[other.pk])).status_code
        == 403
    )
    assert DocumentType.objects.filter(pk=other.pk).exists()


def test_every_settings_list_offers_delete_to_a_manager(client, manager):
    login(client, manager)
    Route.objects.create(name="TEST - ROUTE")
    for url in (
        reverse("dashboard:trip_types"),
        reverse("dashboard:routes"),
        reverse("dashboard:briefing_documents"),
    ):
        assert "Delete" in client.get(url).content.decode(), url
