from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts import specimens
from apps.accounts.decorators import tablet_required
from apps.signoffs import engine
from apps.trips.models import Trip

from . import services
from .models import Voucher
from .services import VoucherError

STEP_LABELS = {
    "prepared": "Prepared",
    "approved": "Approved · Ops Head, dashboard",
    "paid_driver": "Driver signs",
    "paid_officer": "Paid out · paying officer",
}


def _trip_and_voucher(trip_id, *, create=False):
    trip = get_object_or_404(
        Trip.objects.select_related("truck", "driver", "route", "product", "briefing"), pk=trip_id
    )
    voucher = Voucher.objects.filter(trip=trip).first()
    if voucher is None and create and trip.briefing.is_signed:
        voucher = Voucher.start(trip)
    return trip, voucher


def _context(trip, voucher, error=""):
    flow = engine.get_flow(voucher.FORM_TYPE)
    done = {so.step: so for so in engine.active_signoffs(voucher).order_by("server_time")}
    next_step = engine.next_step(voucher)
    return {
        "trip": trip,
        "voucher": voucher,
        "lines": list(voucher.lines.all()),
        "currencies": ("USD", "ZMW"),
        "totals": voucher.totals(),
        "breakdown": voucher.breakdown(),
        "problem": voucher.payout_problem(),
        "notes_value": voucher.effective_notes,
        "locked": voucher.is_locked,
        "next_step": next_step,
        "blocked": voucher.signing_blocked(next_step.name) if next_step else "",
        "steps": [
            {"step": s, "label": STEP_LABELS[s.name], "so": done.get(s.name)} for s in flow.steps
        ],
        "error": error,
        "active": "petty_cash",
    }


def _body(request, trip, voucher, error="", status=200):
    response = render(request, "tablet/_voucher_body.html", _context(trip, voucher, error))
    response.status_code = status
    return response


@tablet_required
def voucher_page(request, trip_id):
    trip, voucher = _trip_and_voucher(trip_id, create=True)
    if voucher is None:  # the briefing isn't signed yet
        return redirect("briefing", trip_id=trip.pk)
    return render(request, "tablet/voucher.html", _context(trip, voucher))


@tablet_required
def voucher_body(request, trip_id):
    trip, voucher = _trip_and_voucher(trip_id)
    if voucher is None:
        return HttpResponse(status=404)
    return _body(request, trip, voucher)


def _edit(change):
    """Load the voucher, make one change, re-render it. A refused change shows its message."""

    @tablet_required
    @require_POST
    def wrapper(request, trip_id, **kwargs):
        trip, voucher = _trip_and_voucher(trip_id)
        if voucher is None:
            return HttpResponse(status=404)
        try:
            change(request, voucher, **kwargs)
        except VoucherError as refusal:
            voucher.refresh_from_db()
            return _body(request, trip, voucher, str(refusal), status=409)
        voucher.refresh_from_db()
        return _body(request, trip, voucher)

    return wrapper


@_edit
def line(request, voucher, line_id):
    field = request.POST.get("field", "")
    value = request.POST.get("value", "")
    if field == "included":
        services.update_line(voucher, line_id, included=value == "1")
    elif field == "amount":
        services.update_line(voucher, line_id, amount=value)
    elif field == "quantity":
        services.update_line(voucher, line_id, quantity=value)
    else:
        raise VoucherError("Unknown change.")


@_edit
def line_add(request, voucher):
    services.add_line(
        voucher, request.POST.get("name"), request.POST.get("currency"), request.POST.get("amount")
    )


@_edit
def line_delete(request, voucher, line_id):
    services.delete_line(voucher, line_id)


@_edit
def reset(request, voucher):
    services.reset_to_template(voucher)


@_edit
def set_payout(request, voucher):
    services.set_payout(voucher, notes=request.POST.get("notes"), rate=request.POST.get("rate"))


@_edit
def set_collector(request, voucher):
    services.set_collector(
        voucher,
        is_driver=request.POST.get("who", "driver") == "driver",
        name=request.POST.get("collector_name", ""),
        nrc=request.POST.get("collector_nrc", ""),
    )


# --- pay out (T6) -----------------------------------------------------------------------------


def _payout_context(trip, voucher, error=""):
    ctx = _context(trip, voucher, error)
    active = engine.active_signoffs(voucher)
    ctx["payout"] = voucher.breakdown()
    ctx["prepared"] = active.filter(step="prepared").first()
    ctx["approved"] = active.filter(step="approved").first()
    return ctx


@tablet_required
def payout_page(request, trip_id):
    trip, voucher = _trip_and_voucher(trip_id)
    step = engine.next_step(voucher) if voucher else None
    if voucher is None or step is None or step.name not in ("paid_driver", "paid_officer"):
        return redirect("petty-cash", trip_id=trip.pk)
    return render(request, "tablet/payout.html", _payout_context(trip, voucher))


def _payout_body(request, trip, voucher, error="", trigger=""):
    voucher.refresh_from_db()
    response = render(request, "tablet/_payout_body.html", _payout_context(trip, voucher, error))
    if trigger:
        response["HX-Trigger"] = trigger
    return response


@tablet_required
@require_POST
def payout_collector(request, trip_id):
    """The 'someone else is collecting' form on the pay-out screen."""
    trip, voucher = _trip_and_voucher(trip_id)
    if voucher is None:
        return HttpResponse(status=404)
    error = ""
    try:
        services.set_collector(
            voucher,
            is_driver=request.POST.get("who", "driver") == "driver",
            name=request.POST.get("collector_name", ""),
            nrc=request.POST.get("collector_nrc", ""),
        )
    except VoucherError as refusal:
        error = str(refusal)
    return _payout_body(request, trip, voucher, error)


@tablet_required
@require_POST
def payout_sign(request, trip_id):
    """The driver's signature. The paying Ops Manager's PIN follows in a pop-up."""
    trip, voucher = _trip_and_voucher(trip_id)
    if voucher is None:
        return HttpResponse(status=404)
    error = ""
    try:
        png = specimens.png_from_data_url(request.POST.get("signature", ""))
        engine.sign(
            voucher,
            "paid_driver",
            signature_png=png,
            tablet=request.tablet,
            device_label=request.tablet.display_name,
        )
    except ValueError:
        error = "Driver's signature is missing."
    except engine.SignOffRefused as refusal:
        error = str(refusal)
    return _payout_body(request, trip, voucher, error, trigger="" if error else "driver-signed")
