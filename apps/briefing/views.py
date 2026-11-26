from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.decorators import tablet_required
from apps.signoffs import engine
from apps.trips.models import Trip

from .models import MARKS, Briefing, BriefingOverride

Status = BriefingOverride.Status


def _briefing(trip_id):
    trip = get_object_or_404(Trip.objects.select_related("truck", "driver", "route"), pk=trip_id)
    return trip, get_object_or_404(Briefing, trip=trip)


def _context(trip, briefing):
    """What #briefing needs: the two cards and the sign-off footer."""
    signoffs = list(engine.active_signoffs(briefing).order_by("server_time"))
    next_step = engine.next_step(briefing)
    expired_ids = {i["doc"] for i in briefing.expired}
    # The latest request per item that is still Expired; older ones stay as history.
    latest = {}
    for override in briefing.overrides.select_related("decided_by"):
        if override.doc_id in expired_ids:
            latest[override.doc_id] = override
    items = [{**i, "override": latest.get(i["doc"])} for i in briefing.items]
    counts = {s: sum(1 for o in latest.values() if o.status == s) for s in Status.values}
    return {
        "trip": trip,
        "briefing": briefing,
        "locked": briefing.is_locked,
        "petty_cash_submitted": briefing.petty_cash_submitted,
        "marks": [("valid", "Valid"), ("expired", "Expired"), ("na", "N/A")],
        "truck_items": [i for i in items if i["applies_to"] == "truck"],
        "driver_items": [i for i in items if i["applies_to"] == "driver"],
        "expired_count": len(expired_ids),
        "overrides_pending": counts[Status.PENDING],
        "overrides_approved": counts[Status.APPROVED],
        "overrides_needed": len(expired_ids) - counts[Status.PENDING] - counts[Status.APPROVED],
        "signoffs": signoffs,
        "next_step": next_step,
        "waiting_for_manager": next_step is None and bool(briefing.unapproved_expired()),
        "blocked": briefing.signing_blocked(next_step.name) if next_step else "",
    }


def _body(request, trip, briefing):
    return render(request, "tablet/_briefing_body.html", _context(trip, briefing))


@tablet_required
def briefing(request, trip_id):
    trip, form = _briefing(trip_id)
    return render(request, "tablet/briefing.html", {**_context(trip, form), "active": "briefing"})


@tablet_required
def body(request, trip_id):
    """Re-fetched after a sign-off so the chips and buttons are current."""
    trip, form = _briefing(trip_id)
    return _body(request, trip, form)


@tablet_required
@require_POST
def mark(request, trip_id):
    trip, form = _briefing(trip_id)
    if form.is_locked:  # signed: changes only through All trips > Edit signed form
        return _body(request, trip, form)
    try:
        doc_id = int(request.POST.get("doc", ""))
    except ValueError:
        return HttpResponse(status=400)
    mark_value = request.POST.get("mark", "")
    if mark_value not in MARKS or not form.set_mark(doc_id, mark_value):
        return HttpResponse(status=400)
    form.save()
    return _body(request, trip, form)


@tablet_required
@require_POST
def details(request, trip_id):
    """Phone numbers and the SOP tick; saved as they change."""
    trip, form = _briefing(trip_id)
    if form.is_locked:
        return _body(request, trip, form)
    form.phone_zambia = request.POST.get("phone_zambia", form.phone_zambia).strip()[:30]
    form.phone_other = request.POST.get("phone_other", form.phone_other).strip()[:30]
    if "sop_changed" in request.POST:
        form.sop_explained = request.POST.get("sop_explained") == "on"
    form.save()
    return _body(request, trip, form)


@tablet_required
@require_http_methods(["GET", "POST"])
def override(request, trip_id, doc_id):
    """The officer asks for an override on an Expired item. The manager decides on the dashboard."""
    trip, form = _briefing(trip_id)
    item = next((i for i in form.items if i["doc"] == doc_id and i["mark"] == "expired"), None)
    if item is None or form.is_locked:
        return HttpResponse(status=404)
    last = form.overrides.filter(doc_id=doc_id).last()
    if last and last.status != Status.REFUSED:  # one open or approved request at a time
        return HttpResponse(status=404)
    error = ""
    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()
        if not reason:
            error = "Give a reason."
        else:
            BriefingOverride.objects.create(
                briefing=form,
                doc_id=doc_id,
                doc_name=item["name"],
                reason=reason[:300],
                tablet=request.tablet,
            )
            response = _body(request, trip, form)
            response.write('<div id="modal" hx-swap-oob="innerHTML"></div>')
            return response
    return render(
        request,
        "tablet/_override_modal.html",
        {"trip": trip, "item": item, "error": error, "reason": request.POST.get("reason", "")},
    )


@tablet_required
@require_POST
def unlock(request, trip_id):
    """All trips > Edit signed form, after the officer confirmed in the pop-up there. Refused (and
    nothing changes) once the preparer has signed the petty cash voucher."""
    trip, form = _briefing(trip_id)
    form.unlock()
    return redirect("briefing", trip_id=trip.pk)
