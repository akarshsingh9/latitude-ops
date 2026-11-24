from django.urls import path

from . import views

urlpatterns = [
    path("trips/<int:trip_id>/documents/", views.docs_page, name="documents"),
    path("trips/<int:trip_id>/documents/body/", views.docs_body, name="documents-body"),
    path("trips/<int:trip_id>/documents/tick/", views.tick, name="documents-tick"),
]
