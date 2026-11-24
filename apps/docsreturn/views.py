from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import tablet_required
from apps.signoffs import engine
from apps.trips.models import Trip

from .models import DocsReturn


def _trip(trip_id):
    return get_object_or_404(
        Trip.objects.select_related("truck", "driver", "route", "product", "trip_type"),
        pk=trip_id,
    )


def _docs(trip, *, create=False):
    docs = DocsReturn.objects.filter(trip=trip).first()
    if docs is None and create and trip.stage in (Trip.Stage.ON_TRIP, Trip.Stage.CLOSED):
        docs = DocsReturn.start(trip)
    return docs


def _context(trip, docs):
    in_count, total = docs.received_count()
    return {
        "trip": trip,
        "docs": docs,
        "locked": docs.is_locked,
        "items": docs.items,
        "in_count": in_count,
        "total": total,
        "blocked": docs.signing_blocked("officer"),
        "signoffs": list(engine.active_signoffs(docs).order_by("server_time")),
        "next_step": engine.next_step(docs),
        "active": "documents",
    }


@tablet_required
def docs_page(request, trip_id):
    trip = _trip(trip_id)
    docs = _docs(trip, create=True)
    if docs is None:  # the voucher is not paid out yet
        return redirect("petty-cash", trip_id=trip.pk)
    return render(request, "tablet/docsreturn.html", _context(trip, docs))


@tablet_required
def docs_body(request, trip_id):
    """Re-fetched after the sign-off, and polled (footer only) while a shortage is open."""
    trip = _trip(trip_id)
    docs = _docs(trip)
    if docs is None:
        return HttpResponse(status=404)
    return render(request, "tablet/_docsreturn_body.html", _context(trip, docs))


@tablet_required
@require_POST
def tick(request, trip_id):
    """One tick. The row is locked while it changes, so ticks made in quick succession never
    overwrite each other. Answers 204: the page already shows the tick."""
    trip = _trip(trip_id)
    try:
        doc_id = int(request.POST.get("doc", ""))
    except ValueError:
        return HttpResponse(status=400)
    with transaction.atomic():
        docs = DocsReturn.objects.select_for_update().filter(trip=trip).first()
        if docs is None:
            return HttpResponse(status=404)
        if not docs.is_locked:
            if not docs.set_received(doc_id, request.POST.get("received") == "1"):
                return HttpResponse(status=400)
            docs.save()
    return HttpResponse(status=204)
