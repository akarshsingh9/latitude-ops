import hashlib
import json
import sys

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.dashboard.templatetags.assets import asset

# Static files the tablet app keeps in its cache (SPEC section 15: no offline data entry).
PRECACHE = [
    "css/app.css",
    "vendor/htmx.min.js",
    "vendor/alpine.min.js",
    "vendor/signature_pad.min.js",
    "img/latitude-logo.jpg",
    "img/icon-192.png",
    "img/icon-512.png",
    "img/apple-touch-icon.png",
]


@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error", "db": "error"}, status=503)
    return JsonResponse({"status": "ok", "db": "ok"})


@staff_member_required
def pdf_test(request):
    # Imported here so the rest of the site works even if Pango is missing on the server.
    import weasyprint

    html = render_to_string(
        "pdf/test.html",
        {
            "server_time": timezone.localtime(),
            "python_version": sys.version.split()[0],
            "weasyprint_version": weasyprint.__version__,
        },
    )
    pdf = weasyprint.HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="pdf-test.pdf"'
    return response


def ping(request):
    return render(request, "_smoke.html#ping", {"server_time": timezone.localtime()})


@require_safe
def manifest(request):
    data = {
        "name": "Latitude Ops",
        "short_name": "Latitude",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#1e293b",
        "theme_color": "#1e293b",
        "icons": [
            {"src": static("img/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("img/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("img/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }
    return HttpResponse(json.dumps(data, indent=2), content_type="application/manifest+json")


@require_safe
@never_cache
def service_worker(request):
    """Served from the site root so the worker's scope is the whole tablet app."""
    urls = [asset(path) for path in PRECACHE]
    cache = "latitude-static-" + hashlib.sha256(" ".join(urls).encode()).hexdigest()[:12]
    js = render_to_string(
        "sw.js",
        {"cache": cache, "urls": json.dumps(urls), "static_prefix": json.dumps(static(""))},
    )
    return HttpResponse(js, content_type="text/javascript")
