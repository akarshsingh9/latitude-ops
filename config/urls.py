from django.contrib import admin
from django.urls import path

from . import views

urlpatterns = [
    path("health", views.health),
    path("pdf-test/", views.pdf_test),
    path("_ping/", views.ping),
    path("dashboard/", views.dashboard_home),
    path("admin/", admin.site.urls),
    path("", views.tablet_home),
]
