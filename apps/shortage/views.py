from decimal import Decimal, InvalidOperation

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.decorators import tablet_required
from apps.signoffs import engine
from apps.trips.models import Trip

from .models import Shortage


def _trip(trip_id):
    return get_object_or_404(
        Trip.objects.select_related("truck", "driver", "route", "product", "offload_point"),
        pk=trip_id,
    )


def _can_open(trip):
    """A shortage is recorded once the voucher is paid out, and not after the trip has closed."""
    return trip.stage == Trip.Stage.ON_TRIP


def _int(text):
    text = (text or "").replace(",", "").replace(" ", "").strip()
    return int(text) if text.isdigit() and len(text) <= 9 else None


def _rate(text):
    try:
        value = Decimal((text or "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not value.is_finite() or value < 0 or value > Decimal("99999"):
        return None
    return value.quantize(Decimal("0.01"))


def _context(trip, shortage):
    next_step = engine.next_step(shortage) if shortage else None
    return {
        "trip": trip,
        "shortage": shortage,
        "can_open": _can_open(trip),
        "locked": shortage.is_locked if shortage else False,
        "signoffs": list(engine.active_signoffs(shortage).order_by("server_time"))
        if shortage
        else [],
        "next_step": next_step,
        "blocked": shortage.signing_blocked(next_step.name) if next_step else "",
        "can_discard": shortage.can_discard() if shortage else False,
        "declaration": shortage.declaration_text() if shortage and shortage.chargeable else "",
        "active": "shortage",
    }


def _body(request, trip, shortage):
    return render(request, "tablet/_shortage_body.html", _context(trip, shortage))


@tablet_required
def shortage_page(request, trip_id):
    trip = _trip(trip_id)
    shortage = Shortage.objects.filter(trip=trip).first()
    if shortage is None and not _can_open(trip):
        return redirect("petty-cash", trip_id=trip.pk)
    return render(request, "tablet/shortage.html", _context(trip, shortage))


@tablet_required
def shortage_body(request, trip_id):
    trip = _trip(trip_id)
    shortage = Shortage.objects.filter(trip=trip).first()
    if shortage is None:
        return HttpResponse(status=404)
    return _body(request, trip, shortage)


@tablet_required
@require_POST
def start(request, trip_id):
    trip = _trip(trip_id)
    if not _can_open(trip):
        return HttpResponse(status=404)
    if not Shortage.objects.filter(trip=trip).exists():
        Shortage.start(trip)
    return redirect("shortage", trip_id=trip.pk)


def _edit(change):
    @tablet_required
    @require_POST
    def wrapper(request, trip_id):
        trip = _trip(trip_id)
        shortage = get_object_or_404(Shortage, trip=trip)
        if not shortage.is_locked:
            change(request, shortage)
            shortage.save()
        return _body(request, trip, shortage)

    return wrapper


@_edit
def fields(request, shortage):
    post = request.POST
    if "loaded_l" in post:
        shortage.loaded_l = _int(post["loaded_l"])
    if "offloaded_l" in post:
        shortage.offloaded_l = _int(post["offloaded_l"])
    if "fuel_rate" in post:
        shortage.fuel_rate = _rate(post["fuel_rate"])


@tablet_required
@require_http_methods(["GET", "POST"])
def dispute(request, trip_id):
    """The driver disputes: the reason goes to the manager. Nothing is deducted until decided."""
    trip = _trip(trip_id)
    shortage = get_object_or_404(Shortage, trip=trip)
    if shortage.disputed or shortage.is_authorised or not shortage.has_figures:
        return HttpResponse(status=404)
    error = ""
    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()
        if not reason:
            error = "Give the driver's reason."
        else:
            shortage.dispute(reason)
            response = _body(request, trip, shortage)
            response.write('<div id="modal" hx-swap-oob="innerHTML"></div>')
            return response
    return render(
        request,
        "tablet/_dispute_modal.html",
        {"trip": trip, "error": error, "reason": request.POST.get("reason", "")},
    )


@tablet_required
@require_POST
def withdraw(request, trip_id):
    """The driver accepts after all, before the manager has decided."""
    trip = _trip(trip_id)
    shortage = get_object_or_404(Shortage, trip=trip)
    if shortage.disputed and not shortage.resolution:
        shortage.withdraw_dispute()
    return _body(request, trip, shortage)


@tablet_required
@require_POST
def discard(request, trip_id):
    trip = _trip(trip_id)
    shortage = get_object_or_404(Shortage, trip=trip)
    if shortage.can_discard():
        shortage.delete()
    return redirect("shortage", trip_id=trip.pk)
