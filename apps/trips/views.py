from django import forms
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.accounts.decorators import tablet_required
from apps.catalog import services
from apps.catalog.models import Customer, LoadingTerminal, OffloadPoint, Product, Route
from apps.fleet.models import Driver, InterlinkSet, Status, Trailer, Truck

from .forms import TripForm, trailer_choices, trucks
from .manifest import ManifestError, parse_manifest
from .models import Trip

# The "Not listed? Add ..." pickers: field name -> (model, label, add-link text).
PICKERS = {
    "truck": (Truck, "Truck (horse)", "Not listed? Add a truck"),
    "loading_terminal": (LoadingTerminal, "Loading terminal", "Not listed? Add a terminal"),
    "customer": (Customer, "Customer", "Not listed? Add a customer"),
    "offload_point": (OffloadPoint, "Offload point", "Not listed? Add an offload point"),
    "product": (Product, "Product", "Not listed? Add a product"),
}


class AddEntryForm(forms.Form):
    name = forms.CharField(max_length=120, required=False)
    fleet_no = forms.CharField(max_length=20, required=False)
    registration = forms.CharField(max_length=20, required=False)
    kind = forms.ChoiceField(choices=OffloadPoint.Kind.choices, required=False)

    def __init__(self, *args, field, **kwargs):
        super().__init__(*args, **kwargs)
        self.field_name = field

    def clean(self):
        data = super().clean()
        key = "fleet_no" if self.field_name == "truck" else "name"
        if not data.get(key, "").strip():
            self.add_error(key, "Required.")
        return data


def picker_options(field):
    """[(group, [(pk, label), ...])] for a picker. Offload points are grouped by kind."""
    model = PICKERS[field][0]
    if field == "truck":
        return [("", [(t.pk, str(t)) for t in trucks()])]
    entries = model.objects.live().order_by("name")
    if field == "offload_point":
        groups = []
        for kind, label in OffloadPoint.Kind.choices:
            items = [(e.pk, e.name) for e in entries if e.kind == kind]
            if items:
                groups.append((label, items))
        return groups
    return [("", [(e.pk, e.name) for e in entries])]


FIELD_LABELS = {
    "trailer_choice": "Trailer or interlink set",
    "driver": "Driver",
    "route": "Route",
    **{field: label for field, (_, label, _) in PICKERS.items()},
}
SIMPLE_MODELS = {"driver": Driver, "route": Route, **{f: m for f, (m, _, _) in PICKERS.items()}}


def options_for(field):
    """[(group, [(value, text), ...])] behind any picker on the Start a trip form."""
    if field in PICKERS:
        return picker_options(field)
    if field == "trailer_choice":
        return [("", trailer_choices())]
    if field == "driver":
        return [("", [(d.pk, d.name) for d in Driver.objects.filter(status=Status.ACTIVE)])]
    if field == "route":
        return [("", [(r.pk, r.name) for r in Route.objects.filter(active=True)])]
    raise Http404


def selected_label(field, value):
    """What to show on the closed picker: one lookup, not the whole list."""
    value = str(value or "")
    if not value:
        return ""
    try:
        if field == "trailer_choice":
            kind, _, pk = value.partition(":")
            return str((Trailer if kind == "trailer" else InterlinkSet).objects.get(pk=int(pk)))
        return str(SIMPLE_MODELS[field].objects.get(pk=int(value)))
    except ValueError, KeyError, ObjectDoesNotExist:
        return ""


def picker(field, selected=""):
    """Context for tablet/_picker.html: the closed picker. Its list loads when it is tapped."""
    selected = str(selected or "")
    return {
        "field": field,
        "label": FIELD_LABELS[field],
        "add_text": PICKERS[field][2] if field in PICKERS else "",
        "selected": selected,
        "selected_label": selected_label(field, selected),
    }


def find_trips(q, *, closed=False):
    """Open trips by default. Closed ones only show when the Closed view is chosen."""
    trips = Trip.objects.select_related("truck", "driver", "route")
    if closed:
        trips = trips.filter(stage=Trip.Stage.CLOSED)
    else:
        trips = trips.exclude(stage=Trip.Stage.CLOSED)
    q = (q or "").strip()
    if q:
        trips = trips.filter(
            Q(manifest_no__icontains=q)
            | Q(truck__fleet_no__icontains=q)
            | Q(driver__name__icontains=q)
        )
    return trips


def edit_url(trip, voucher):
    """Where Edit opens: the first form that still needs someone, in the order of the workflow."""
    if trip.stage == Trip.Stage.BRIEFING or trip.briefing.unapproved_expired():
        return reverse(
            "briefing", args=[trip.pk]
        )  # unsigned, or waiting for the manager's override
    if trip.stage == Trip.Stage.PAY_OUT:
        return reverse("pay-out", args=[trip.pk])  # petty cash approved: pay it out
    if trip.stage in (Trip.Stage.ON_TRIP, Trip.Stage.CLOSED):
        return reverse("documents", args=[trip.pk])  # back from the road: documents returned
    return reverse("petty-cash", args=[trip.pk])  # draft, waiting for approval, or paid


@tablet_required
def home(request):
    q = request.GET.get("q", "")
    closed = request.GET.get("show") == "closed"
    trips = list(find_trips(q, closed=closed).select_related("briefing", "voucher__sent_back_by"))
    for trip in trips:
        voucher = getattr(trip, "voucher", None)
        # The manager sent the voucher back and it hasn't been prepared again yet
        briefing = trip.briefing
        trip.sent_back = None  # (manager, note): sent back and not yet approved again
        if voucher and voucher.sent_back_reason:
            trip.sent_back = (voucher.sent_back_by, voucher.sent_back_reason)
        else:
            trip.sent_back = briefing.sent_back()
        trip.edit_url = edit_url(trip, voucher)
        # Unlocked for editing but still fully signed means nothing was changed (any change
        # cancels the signatures), so coming back to All trips locks it again.
        if briefing.unlocked and briefing.is_signed:
            briefing.lock()
        trip.is_signed = briefing.is_signed  # fully signed: offer "Edit signed form"
    stage_counts = dict(Trip.objects.values_list("stage").annotate(n=Count("pk")))
    context = {
        "trips": trips,
        "q": q,
        "closed": closed,
        "tiles": [
            ("Waiting for approval", stage_counts.get(Trip.Stage.APPROVAL, 0)),
            ("Ready to pay out", stage_counts.get(Trip.Stage.PAY_OUT, 0)),
            ("On the road", stage_counts.get(Trip.Stage.ON_TRIP, 0)),
            ("Closed", stage_counts.get(Trip.Stage.CLOSED, 0)),
        ],
    }
    template = "tablet/_trip_rows.html" if request.headers.get("HX-Request") else "tablet/home.html"
    return render(request, template, context)


def _form_context(form, trip=None):
    context = {"form": form, "trip": trip}
    for field in FIELD_LABELS:
        context[f"pick_{field}"] = picker(field, form[field].value())
    return context


@tablet_required
def pick(request, field):
    """The pop-up list behind a picker, filtered by what was typed. Nothing here is saved."""
    if field not in FIELD_LABELS:
        raise Http404
    needle = request.GET.get("q", "").strip().casefold()
    groups = []
    for group, items in options_for(field):
        shown = [(pk, text) for pk, text in items if needle in str(text).casefold()]
        if shown:
            groups.append((group, shown))
    context = {
        "field": field,
        "label": FIELD_LABELS[field],
        "groups": groups,
        "q": request.GET.get("q", ""),
        # The open modal sends the current choice as "selected"; the form button sends the field.
        "selected": request.GET.get("selected", request.GET.get(field, "")),
    }
    # Typing in the search box only swaps the list, not the whole pop-up.
    template = (
        "tablet/_pick_results.html"
        if request.headers.get("HX-Target") == "pick-results"
        else "tablet/_pick_modal.html"
    )
    return render(request, template, context)


@tablet_required
@require_http_methods(["GET", "POST"])
def start_trip(request):
    form = TripForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        trip = form.save(tablet=request.tablet)
        if trip:
            return redirect("briefing", trip_id=trip.pk)
    return render(request, "tablet/start_trip.html", _form_context(form))


@tablet_required
@require_http_methods(["GET", "POST"])
def edit_trip(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    if trip.briefing.is_locked:  # signed: use All trips > Edit signed form first
        return redirect("briefing", trip_id=trip.pk)
    initial = {
        "manifest_no": trip.manifest_no,
        "truck": trip.truck_id,
        "trailer_choice": f"set:{trip.interlink_set_id}"
        if trip.interlink_set_id
        else f"trailer:{trip.trailer_id}",
        "driver": trip.driver_id,
        "route": trip.route_id,
        "loading_terminal": trip.loading_terminal_id,
        "customer": trip.customer_id,
        "offload_point": trip.offload_point_id,
        "product": trip.product_id,
        "litres_ordered": trip.litres_ordered,
    }
    form = TripForm(request.POST or None, initial=initial, trip=trip)
    if request.method == "POST" and form.is_valid():
        if form.save(tablet=request.tablet):
            return redirect("briefing", trip_id=trip.pk)
    return render(request, "tablet/start_trip.html", _form_context(form, trip))


@tablet_required
def manifest_check(request):
    """The chip under the manifest box: trip type found, and whether the number was used."""
    context = {}
    text = request.GET.get("manifest_no", "")
    if text.strip():
        try:
            number, trip_type = parse_manifest(text)
        except ManifestError as exc:
            context["error"] = str(exc)
        else:
            context["trip_type"] = trip_type
            context["existing"] = Trip.objects.filter(manifest_no=number).first()
    return render(request, "tablet/_manifest_check.html", context)


@tablet_required
@require_http_methods(["GET", "POST"])
def add_entry(request, field):
    """Not listed? Add ...: a small modal that makes a provisional entry (SPEC.md section 3)."""
    if field not in PICKERS:
        raise Http404
    model, label, _ = PICKERS[field]
    form = AddEntryForm(request.POST or None, field=field)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if field == "truck":
            fields = {"fleet_no": data["fleet_no"], "registration": data["registration"]}
        else:
            fields = {"name": data["name"]}
            if field == "offload_point" and data["kind"]:
                fields["kind"] = data["kind"]
        entry, _ = services.add_provisional(model, request.tablet, **fields)
        # Swap just the picker (other fields keep what was typed) and close the modal.
        response = render(request, "tablet/_picker.html", {"p": picker(field, entry.pk)})
        response.write('<div id="modal" hx-swap-oob="innerHTML"></div>')
        return response
    response = render(
        request,
        "tablet/_add_entry_modal.html",
        {"form": form, "field": field, "label": label, "kinds": OffloadPoint.Kind.choices},
    )
    if request.method == "POST":  # errors: show them in the modal, not in place of the picker
        response["HX-Retarget"] = "#modal"
        response["HX-Reswap"] = "innerHTML"
    return response
