from django.db import models

from apps.catalog.models import (
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
    TripType,
)
from apps.fleet.models import Driver, InterlinkSet, Trailer, Truck


class Trip(models.Model):
    class Stage(models.TextChoices):
        BRIEFING = "briefing", "Briefing draft"
        PETTY_CASH = "petty_cash", "Petty cash"
        APPROVAL = "approval", "Waiting approval"
        PAY_OUT = "pay_out", "Ready to pay out"
        ON_TRIP = "on_trip", "On the road"
        CLOSED = "closed", "Closed"

    manifest_no = models.CharField(max_length=20, unique=True)
    trip_type = models.ForeignKey(TripType, on_delete=models.PROTECT, related_name="+")
    truck = models.ForeignKey(Truck, on_delete=models.PROTECT, related_name="trips")
    # A trip uses one tanker or one interlink set (SPEC.md section 3).
    trailer = models.ForeignKey(
        Trailer, null=True, blank=True, on_delete=models.PROTECT, related_name="trips"
    )
    interlink_set = models.ForeignKey(
        InterlinkSet, null=True, blank=True, on_delete=models.PROTECT, related_name="trips"
    )
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="trips")
    route = models.ForeignKey(Route, on_delete=models.PROTECT, related_name="trips")
    loading_terminal = models.ForeignKey(
        LoadingTerminal, on_delete=models.PROTECT, related_name="trips"
    )
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="trips")
    offload_point = models.ForeignKey(OffloadPoint, on_delete=models.PROTECT, related_name="trips")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="trips")
    litres_ordered = models.PositiveIntegerField()
    stage = models.CharField(max_length=20, choices=Stage, default=Stage.BRIEFING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_on_tablet = models.ForeignKey(
        "accounts.Tablet", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(trailer__isnull=False, interlink_set__isnull=True)
                    | models.Q(trailer__isnull=True, interlink_set__isnull=False)
                ),
                name="trip_one_tanker_or_set",
            )
        ]

    def __str__(self):
        return f"{self.truck.fleet_no} · {self.manifest_no}"

    @property
    def trailer_display(self):
        if self.interlink_set_id:
            return str(self.interlink_set)
        return str(self.trailer)

    @property
    def next_action(self):
        return {
            self.Stage.BRIEFING: "Finish briefing",
            self.Stage.PETTY_CASH: "Petty cash",
            self.Stage.APPROVAL: "Waiting for Ops Head",
            self.Stage.PAY_OUT: "Pay out",
            self.Stage.ON_TRIP: "On the road",
            self.Stage.CLOSED: "Closed",
        }.get(self.stage, "")
