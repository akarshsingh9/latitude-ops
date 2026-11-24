from django.urls import path

from . import views

urlpatterns = [
    path("trips/<int:trip_id>/petty-cash/", views.voucher_page, name="petty-cash"),
    path("trips/<int:trip_id>/petty-cash/body/", views.voucher_body, name="petty-cash-body"),
    path("trips/<int:trip_id>/petty-cash/line/<int:line_id>/", views.line, name="petty-cash-line"),
    path(
        "trips/<int:trip_id>/petty-cash/line/<int:line_id>/delete/",
        views.line_delete,
        name="petty-cash-line-delete",
    ),
    path("trips/<int:trip_id>/petty-cash/add/", views.line_add, name="petty-cash-add"),
    path("trips/<int:trip_id>/petty-cash/reset/", views.reset, name="petty-cash-reset"),
    path("trips/<int:trip_id>/petty-cash/payout-plan/", views.set_payout, name="petty-cash-plan"),
    path(
        "trips/<int:trip_id>/petty-cash/collector/",
        views.set_collector,
        name="petty-cash-collector",
    ),
    path("trips/<int:trip_id>/pay-out/", views.payout_page, name="pay-out"),
    path(
        "trips/<int:trip_id>/pay-out/collector/", views.payout_collector, name="pay-out-collector"
    ),
    path("trips/<int:trip_id>/pay-out/sign/", views.payout_sign, name="pay-out-sign"),
]
