import sys

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.accounts.decorators import tablet_required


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


@tablet_required
def tablet_home(request):
    return render(request, "tablet/home.html")


def dashboard_home(request):
    return render(request, "dashboard/home.html")


def ping(request):
    return render(request, "_smoke.html#ping", {"server_time": timezone.localtime()})
