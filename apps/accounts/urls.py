from django.urls import path

from . import views

urlpatterns = [
    path("tablet/enrol/", views.enrol, name="tablet-enrol"),
]
