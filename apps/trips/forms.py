from django import forms
from django.db import IntegrityError, transaction

from apps.briefing.models import Briefing
from apps.catalog.models import (
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
)
from apps.fleet.models import Driver, InterlinkSet, Status, Trailer, Truck

from .manifest import ManifestError, parse_manifest
from .models import Trip
from .stages import refresh_stage


def trucks():
    return Truck.objects.live().filter(status=Status.ACTIVE).order_by("fleet_no")


def trailer_choices():
    """Tankers (and other single trailers) as trailer:<id>, interlink sets as set:<id>.

    The semi and link of a set are never offered on their own.
    """
    singles = Trailer.objects.filter(status=Status.ACTIVE).exclude(
        kind__in=[Trailer.Kind.SEMI, Trailer.Kind.LINK]
    )
    sets = InterlinkSet.objects.select_related("semi", "link").filter(
        semi__status=Status.ACTIVE, link__status=Status.ACTIVE
    )
    return [(f"trailer:{t.pk}", str(t)) for t in singles] + [(f"set:{s.pk}", str(s)) for s in sets]


class TripForm(forms.Form):
    manifest_no = forms.CharField(max_length=20)
    truck = forms.ModelChoiceField(trucks())
    trailer_choice = forms.ChoiceField()
    driver = forms.ModelChoiceField(Driver.objects.filter(status=Status.ACTIVE))
    route = forms.ModelChoiceField(Route.objects.filter(active=True))
    loading_terminal = forms.ModelChoiceField(LoadingTerminal.objects.live())
    customer = forms.ModelChoiceField(Customer.objects.live())
    offload_point = forms.ModelChoiceField(OffloadPoint.objects.live())
    product = forms.ModelChoiceField(Product.objects.live())
    litres_ordered = forms.IntegerField(min_value=1)

    def __init__(self, *args, trip=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.trip = trip
        self.existing_trip = None
        self.trip_type = None
        self.fields["truck"].queryset = trucks()
        choices = trailer_choices()
        if trip is not None:  # keep the current pick even if it was retired since
            current = (
                f"set:{trip.interlink_set_id}"
                if trip.interlink_set_id
                else f"trailer:{trip.trailer_id}"
            )
            if current not in dict(choices):
                choices.insert(0, (current, trip.trailer_display))
            self.fields["manifest_no"].disabled = True
            self.fields["manifest_no"].initial = trip.manifest_no
        self.fields["trailer_choice"].choices = choices

    def clean_manifest_no(self):
        if self.trip is not None:
            return self.trip.manifest_no
        try:
            number, self.trip_type = parse_manifest(self.cleaned_data["manifest_no"])
        except ManifestError as exc:
            raise forms.ValidationError(str(exc)) from None
        self.existing_trip = Trip.objects.filter(manifest_no=number).first()
        if self.existing_trip:
            raise forms.ValidationError("This manifest number has been used before.")
        return number

    def save(self, tablet=None):
        """Create the trip and its briefing, or update the trip and re-version its briefing."""
        data = self.cleaned_data
        kind, _, pk = data["trailer_choice"].partition(":")
        fields = {
            name: data[name]
            for name in (
                "truck",
                "driver",
                "route",
                "loading_terminal",
                "customer",
                "offload_point",
                "product",
                "litres_ordered",
            )
        }
        fields["trailer_id"] = int(pk) if kind == "trailer" else None
        fields["interlink_set_id"] = int(pk) if kind == "set" else None
        try:
            with transaction.atomic():
                if self.trip is None:
                    trip = Trip.objects.create(
                        manifest_no=data["manifest_no"],
                        trip_type=self.trip_type,
                        created_on_tablet=tablet,
                        **fields,
                    )
                    Briefing.start(trip)
                    return trip
                trip = self.trip
                for name, value in fields.items():
                    setattr(trip, name, value)
                trip.save()
                briefing = trip.briefing
                briefing.trip = trip  # the briefing's fingerprint reads the new details
                briefing.save()  # a signed briefing becomes a new version, its sign-offs cancelled
                refresh_stage(trip)
                return trip
        except IntegrityError:
            self.add_error("manifest_no", "This manifest number has been used before.")
            return None
