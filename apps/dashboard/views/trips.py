from datetime import date, datetime, time, timedelta

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.signoffs.models import SignOff
from apps.trips import export, pdf, record
from apps.trips.models import Trip

from ..decorators import dashboard_login_required
from .settings import PROVISIONAL

PAGE_SIZE = 25


def _parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def filtered_trips(params):
    trips = Trip.objects.select_related("truck", "driver", "route")
    q = params.get("q", "").strip()
    if q:
        trips = trips.filter(
            Q(manifest_no__icontains=q)
            | Q(truck__fleet_no__icontains=q)
            | Q(driver__name__icontains=q)
        )
    stage = params.get("stage", "")
    if stage in Trip.Stage.values:
        trips = trips.filter(stage=stage)
    start = _parse_date(params.get("from", ""))
    end = _parse_date(params.get("to", ""))
    if start:
        trips = trips.filter(created_at__gte=_day_start(start))
    if end:
        trips = trips.filter(created_at__lt=_day_start(end + timedelta(days=1)))
    return trips


def last_signoffs(trips):
    """{trip id: latest active SignOff} across the briefing and the petty cash voucher."""
    from apps.pettycash.models import Voucher

    trips = list(trips)
    owner = {}  # (form_type, form_id) -> trip id
    for trip in trips:
        briefing = getattr(trip, "briefing", None)
        if briefing is not None:
            owner[("briefing", briefing.pk)] = trip.pk
    for voucher in Voucher.objects.filter(trip__in=trips):
        owner[("pettycash", voucher.pk)] = voucher.trip_id
    latest = {}
    # Only the name, role and time are shown here. The signature images (up to 200 KB each) are
    # for the PDFs and are never loaded for this list.
    signoffs = (
        SignOff.objects.filter(
            form_type__in=("briefing", "pettycash"),
            form_id__in={form_id for _, form_id in owner},
            cancellation__isnull=True,
        )
        .defer("signature_image")
        .order_by("server_time")
    )
    for so in signoffs:
        trip_id = owner.get((so.form_type, so.form_id))
        if trip_id is not None:
            latest[trip_id] = so
    return latest


@dashboard_login_required
def trips(request):
    paginator = Paginator(
        filtered_trips(request.GET)
        .select_related("briefing", "voucher", "shortage")
        .prefetch_related("voucher__lines"),
        PAGE_SIZE,
    )
    page = paginator.get_page(request.GET.get("page"))  # a bad or too-high page gives a real one
    rows = list(page.object_list)
    latest = last_signoffs(rows)
    for trip in rows:
        trip.last_signoff = latest.get(trip.pk)
        voucher = getattr(trip, "voucher", None)
        trip.advance = voucher.totals() if voucher else None
        shortage = getattr(trip, "shortage", None)
        trip.shortage_text = (
            f"{shortage.chargeable:,} L · {shortage.status.lower()}"
            if shortage and shortage.has_figures
            else ""
        )
    to_confirm = sum(model.objects.to_confirm().count() for model, _ in PROVISIONAL.values())
    filters = request.GET.copy()
    filters.pop("page", None)  # the pager links and the CSV export carry the filters, not the page
    context = {
        "trips": rows,
        "page": page,
        "to_confirm": to_confirm,
        "stages": Trip.Stage.choices,
        "params": request.GET,
        "export_query": filters.urlencode(),
        "pager_query": filters.urlencode() + "&" if filters else "",
    }
    template = (
        "dashboard/trips/_table.html"
        if request.headers.get("HX-Request")
        else ("dashboard/trips/list.html")
    )
    return render(request, template, context)


TABS = (
    ("overview", "Overview"),
    ("briefing", "Briefing"),
    ("petty-cash", "Petty cash"),
    ("shortage", "Shortage"),
    ("documents", "Documents"),
    ("log", "Sign-off log"),
)


def _trip_or_404(manifest):
    return get_object_or_404(
        Trip.objects.select_related(
            "truck", "trailer", "interlink_set", "driver", "route", "customer", "trip_type"
        ),
        manifest_no=manifest,
    )


def _record_url(request, trip):
    return request.build_absolute_uri(reverse("dashboard:trip_record", args=[trip.manifest_no]))


def _download(content, filename, content_type):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@require_safe
@dashboard_login_required
def trip_record(request, manifest):
    trip = _trip_or_404(manifest)
    forms = record.trip_forms(trip)
    by_slug = {f["slug"]: f for f in forms}
    context = {
        "trip": trip,
        "forms": forms,
        "by_slug": by_slug,
        "summary": record.summary(trip),
        "log": record.signoff_rows(trip),
        "any_pdf": any(f["signed"] for f in forms),
        "tabs": TABS,
        "pettycash_form": by_slug["petty-cash"]["form"],
        "docs_form": by_slug["documents-returned"]["form"],
    }
    return render(request, "dashboard/trips/record.html", context)


@require_safe
@dashboard_login_required
def form_pdf(request, manifest, form):
    trip = _trip_or_404(manifest)
    if form not in record.BY_SLUG:
        raise Http404
    content = pdf.form_pdf(trip, form, _record_url(request, trip))
    if content is None:
        raise Http404("That form is not fully signed yet.")
    filename = record.pdf_filename(
        trip, record.BY_SLUG[form], record.get_form(trip, record.BY_SLUG[form])
    )
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


@require_safe
@dashboard_login_required
def trip_pack(request, manifest):
    trip = _trip_or_404(manifest)
    content = pdf.pack_zip(trip, _record_url(request, trip))
    if content is None:
        raise Http404("Nothing is fully signed yet.")
    return _download(content, f"{trip.manifest_no}-pack.zip", "application/zip")


@require_safe
@dashboard_login_required
def export_csv(request):
    trips = filtered_trips(request.GET).select_related(
        "trip_type", "truck", "trailer", "interlink_set", "driver", "route", "customer",
        "loading_terminal", "offload_point", "product",
    )  # fmt: skip
    import io

    stream = io.BytesIO()
    export.write_csv(trips, stream)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    return _download(stream.getvalue(), f"latitude-trips-{stamp}.csv", "text/csv; charset=utf-8")
