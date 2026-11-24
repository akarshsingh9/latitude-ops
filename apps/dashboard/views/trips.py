from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from apps.signoffs.models import SignOff
from apps.trips.models import Trip

from ..decorators import dashboard_login_required
from .settings import PROVISIONAL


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
    """{trip id: latest active SignOff}. Only the briefing exists so far; later forms join here."""
    form_to_trip = {}
    for trip in trips:
        briefing = getattr(trip, "briefing", None)
        if briefing is not None:
            form_to_trip[briefing.pk] = trip.pk
    latest = {}
    signoffs = SignOff.objects.filter(
        form_type="briefing", form_id__in=form_to_trip, cancellation__isnull=True
    ).order_by("server_time")
    for so in signoffs:
        latest[form_to_trip[so.form_id]] = so
    return latest


@dashboard_login_required
def trips(request):
    rows = list(filtered_trips(request.GET).select_related("briefing"))
    latest = last_signoffs(rows)
    for trip in rows:
        trip.last_signoff = latest.get(trip.pk)
    to_confirm = sum(model.objects.to_confirm().count() for model, _ in PROVISIONAL.values())
    context = {
        "trips": rows,
        "to_confirm": to_confirm,
        "stages": Trip.Stage.choices,
        "params": request.GET,
    }
    template = (
        "dashboard/trips/_table.html"
        if request.headers.get("HX-Request")
        else ("dashboard/trips/list.html")
    )
    return render(request, template, context)
