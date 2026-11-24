from django.urls import path

from . import views

urlpatterns = [
    path("trips/<int:trip_id>/shortage/", views.shortage_page, name="shortage"),
    path("trips/<int:trip_id>/shortage/body/", views.shortage_body, name="shortage-body"),
    path("trips/<int:trip_id>/shortage/start/", views.start, name="shortage-start"),
    path("trips/<int:trip_id>/shortage/fields/", views.fields, name="shortage-fields"),
    path("trips/<int:trip_id>/shortage/dispute/", views.dispute, name="shortage-dispute"),
    path("trips/<int:trip_id>/shortage/withdraw/", views.withdraw, name="shortage-withdraw"),
    path("trips/<int:trip_id>/shortage/discard/", views.discard, name="shortage-discard"),
]
