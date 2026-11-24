from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="tablet-home"),
    path("trips/new/", views.start_trip, name="start-trip"),
    path("trips/manifest-check/", views.manifest_check, name="manifest-check"),
    path("trips/pick/<slug:field>/", views.pick, name="pick"),
    path("trips/add/<slug:field>/", views.add_entry, name="add-entry"),
    path("trips/<int:trip_id>/edit/", views.edit_trip, name="edit-trip"),
]
