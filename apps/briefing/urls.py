from django.urls import path

from . import views

urlpatterns = [
    path("trips/<int:trip_id>/briefing/", views.briefing, name="briefing"),
    path("trips/<int:trip_id>/briefing/body/", views.body, name="briefing-body"),
    path("trips/<int:trip_id>/briefing/unlock/", views.unlock, name="briefing-unlock"),
    path("trips/<int:trip_id>/briefing/mark/", views.mark, name="briefing-mark"),
    path("trips/<int:trip_id>/briefing/details/", views.details, name="briefing-details"),
    path(
        "trips/<int:trip_id>/briefing/override/<int:doc_id>/",
        views.override,
        name="briefing-override",
    ),
]
