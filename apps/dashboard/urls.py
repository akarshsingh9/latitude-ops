from django.contrib.auth.views import LoginView
from django.urls import path
from django.views.generic import RedirectView

from .views import approvals, core, fleet, settings, trips

app_name = "dashboard"

fleet_home = RedirectView.as_view(url="/dashboard/fleet/trucks/", permanent=False)

urlpatterns = [
    path("", core.home, name="home"),
    path(
        "login/",
        LoginView.as_view(template_name="dashboard/login.html", redirect_authenticated_user=True),
        name="login",
    ),
    path("logout/", core.logout_view, name="logout"),
    path("trips/", trips.trips, name="trips"),
    path("trips/export.csv", trips.export_csv, name="trips_export"),
    path("trips/<str:manifest>/", trips.trip_record, name="trip_record"),
    path("trips/<str:manifest>/pdf/<slug:form>/", trips.form_pdf, name="trip_pdf"),
    path("trips/<str:manifest>/pack.zip", trips.trip_pack, name="trip_pack"),
    path("approvals/", approvals.approvals, name="approvals"),
    path("approvals/badge/", approvals.badge, name="approvals_badge"),
    path("approvals/vouchers/<int:pk>/", approvals.voucher_detail, name="voucher"),
    path("approvals/vouchers/<int:pk>/decide/", approvals.voucher_decide, name="voucher_decide"),
    path("approvals/overrides/<int:pk>/", approvals.override_detail, name="override"),
    path("approvals/overrides/<int:pk>/decide/", approvals.override_decide, name="override_decide"),
    path("approvals/shortages/<int:pk>/", approvals.shortage_detail, name="shortage"),
    path("approvals/shortages/<int:pk>/decide/", approvals.shortage_decide, name="shortage_decide"),
    # Fleet
    path("fleet/", fleet_home, name="fleet"),
    path("fleet/<slug:kind>/", fleet.fleet_list, name="fleet_list"),
    path("fleet/<slug:kind>/add/", fleet.fleet_edit, name="fleet_add"),
    path("fleet/<slug:kind>/import/", fleet.fleet_import, name="fleet_import"),
    path("fleet/<slug:kind>/<int:pk>/", fleet.fleet_edit, name="fleet_edit"),
    # Settings
    path("settings/", settings.index, name="settings"),
    path("settings/lists/<slug:slug>/", settings.catalog_list, name="catalog_list"),
    path("settings/lists/<slug:slug>/add/", settings.catalog_edit, name="catalog_add"),
    path("settings/lists/<slug:slug>/<int:pk>/", settings.catalog_edit, name="catalog_edit"),
    path(
        "settings/lists/<slug:slug>/<int:pk>/delete/",
        settings.catalog_delete,
        name="catalog_delete",
    ),
    path("settings/routes/", settings.routes, name="routes"),
    path("settings/routes/<int:pk>/delete/", settings.route_delete, name="route_delete"),
    path("settings/routes/new/", settings.route_new, name="route_new"),
    path("settings/routes/<int:pk>/", settings.routes, name="route"),
    path("settings/trip-types/", settings.trip_types, name="trip_types"),
    path("settings/trip-types/new/", settings.trip_type_edit, name="trip_type_add"),
    path("settings/trip-types/<int:pk>/", settings.trip_type_edit, name="trip_type_edit"),
    path(
        "settings/trip-types/<int:pk>/delete/", settings.trip_type_delete, name="trip_type_delete"
    ),
    path(
        "settings/briefing-documents/<int:pk>/delete/",
        settings.briefing_document_delete,
        name="briefing_document_delete",
    ),
    path("settings/loss-allowance/", settings.loss_allowance, name="loss_allowance"),
    path("settings/briefing-documents/", settings.briefing_documents, name="briefing_documents"),
    path("settings/to-confirm/", settings.to_confirm, name="to_confirm"),
    path(
        "settings/to-confirm/<slug:slug>/<int:pk>/confirm/",
        settings.confirm_entry,
        name="confirm_entry",
    ),
    path(
        "settings/to-confirm/<slug:slug>/<int:pk>/merge/",
        settings.merge_entry,
        name="merge_entry",
    ),
]
