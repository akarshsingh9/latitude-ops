from django import forms
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.accounts.decorators import tablet_required
from apps.catalog import services
from apps.catalog.models import Customer, LoadingTerminal, OffloadPoint, Product
from apps.fleet.models import Truck

from .forms import TripForm, trucks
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


def picker(field, label, groups, selected="", add_text=""):
    """Context for tablet/_picker.html: a search-and-tap list instead of a native dropdown."""
    selected = str(selected or "")
    shown = next(
        (str(text) for _, items in groups for pk, text in items if str(pk) == selected), ""
    )
    return {
        "field": field,
        "label": label,
        "add_text": add_text,
        "groups": groups,
        "selected": selected,
        "selected_label": shown,
    }


def picker_context(field, selected=""):
    """A "Not listed? Add ..." picker: truck, terminal, customer, offload point or product."""
    _, label, add_text = PICKERS[field]
    return picker(field, label, picker_options(field), selected, add_text)


def find_trips(q):
    trips = Trip.objects.select_related("truck", "driver", "route")
    q = (q or "").strip()
    if q:
        trips = trips.filter(
            Q(manifest_no__icontains=q)
            | Q(truck__fleet_no__icontains=q)
            | Q(driver__name__icontains=q)
        )
    return trips


@tablet_required
def home(request):
    q = request.GET.get("q", "")
    trips = list(find_trips(q).select_related("briefing"))
    for trip in trips:
        trip.is_locked = trip.briefing.is_locked  # signed: offer "Edit signed form"
    context = {
        "trips": trips,
        "q": q,
        # Later stages fill these in as their forms exist.
        "tiles": [
            ("Waiting for approval", 0),
            ("Ready to pay out", 0),
            ("On the road", 0),
            ("Back · forms to finish", 0),
        ],
    }
    template = "tablet/_trip_rows.html" if request.headers.get("HX-Request") else "tablet/home.html"
    return render(request, template, context)


def _form_context(form, trip=None):
    context = {"form": form, "trip": trip}
    for field in PICKERS:
        context[f"pick_{field}"] = picker_context(field, form[field].value())
    fields = form.fields
    context["pick_trailer_choice"] = picker(
        "trailer_choice",
        "Trailer or interlink set",
        [("", list(fields["trailer_choice"].choices))],
        form["trailer_choice"].value(),
    )
    context["pick_driver"] = picker(
        "driver",
        "Driver",
        [("", [(d.pk, d.name) for d in fields["driver"].queryset])],
        form["driver"].value(),
    )
    context["pick_route"] = picker(
        "route",
        "Route",
        [("", [(r.pk, r.name) for r in fields["route"].queryset])],
        form["route"].value(),
    )
    return context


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
        response = render(request, "tablet/_picker.html", {"p": picker_context(field, entry.pk)})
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
