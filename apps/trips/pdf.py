"""Typed PDFs of signed forms (SPEC.md section 13) and the ZIP of the trip pack."""

import base64
import io
import zipfile
from functools import lru_cache

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from apps.signoffs import engine

from . import record

PAPER_ROWS = 14  # the paper voucher has this many printed rows


@lru_cache(maxsize=1)
def logo_data_url():
    path = settings.BASE_DIR / "static" / "img" / "latitude-logo.jpg"
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def render_pdf(template_name, context):
    # Imported here so the rest of the site works even if Pango is missing on the server.
    import weasyprint

    html = render_to_string(template_name, context)
    return weasyprint.HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()


def pdf_context(trip, kind, form, record_url):
    context = {
        "trip": trip,
        "kind": kind,
        "form": form,
        "signoffs": [
            {"so": so, "label": record.step_label(kind.form_type, so.step, form)}
            for so in engine.active_signoffs(form).order_by("server_time")
        ],
        "record_url": record_url,
        "printed": timezone.localtime(),
    }
    if kind.slug == "petty-cash":
        lines = [line for line in form.lines.all() if line.included]
        context.update(
            lines=lines,
            blank_rows=range(max(0, PAPER_ROWS - len(lines))),
            logo=logo_data_url(),
            boxes=[
                ("PREPARED BY:", "prepared", ""),
                ("APPROVED BY:", "approved", ""),
                ("RECEIVED BY:", "paid_driver", form.collector_display),
                ("PAID OUT BY:", "paid_officer", ""),
            ],
            totals=form.totals(),
            breakdown=form.breakdown(),
            by_step={item["so"].step: item["so"] for item in context["signoffs"]},
        )
    elif kind.slug == "briefing":
        context["sections"] = [
            ("Truck documents", form.items_for("truck")),
            ("Driver documents", form.items_for("driver")),
        ]
    return context


def form_pdf(trip, slug, record_url):
    """PDF bytes for one fully signed form, or None if it is missing or not fully signed."""
    kind = record.BY_SLUG[slug]
    form = record.get_form(trip, kind)
    if form is None or not record.is_fully_signed(form):
        return None
    return render_pdf(kind.pdf_template, pdf_context(trip, kind, form, record_url))


def pack_zip(trip, record_url):
    """ZIP bytes of every fully signed form's PDF, or None if no form is signed yet."""
    buffer = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in record.trip_forms(trip):
            if item["signed"]:
                archive.writestr(item["filename"], form_pdf(trip, item["slug"], record_url))
                count += 1
    return buffer.getvalue() if count else None
