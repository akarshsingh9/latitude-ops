from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from . import views

urlpatterns = [
    path("health", views.health),
    path("manifest.webmanifest", views.manifest),
    path("sw.js", views.service_worker),
    path("pdf-test/", views.pdf_test),
    path("_ping/", views.ping),
    path("dashboard/", include("apps.dashboard.urls")),
    path("admin/", admin.site.urls),
    path("", include("apps.accounts.urls")),
    path("", include("apps.signoffs.urls")),
    path("", include("apps.briefing.urls")),
    path("", include("apps.pettycash.urls")),
    path("", include("apps.shortage.urls")),
    path("", include("apps.docsreturn.urls")),
    path("", include("apps.trips.urls")),
]

if settings.DEBUG and "tests.signable" in settings.INSTALLED_APPS:
    from tests.signable.views import demo

    urlpatterns.insert(0, path("dev/signoff-demo/", demo))
