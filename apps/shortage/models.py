from decimal import Decimal

from django.db import models

from apps.signoffs import engine
from apps.signoffs.models import SignableForm

from . import calc

CENT = Decimal("0.01")


def _fixed(value, places=CENT):
    return None if value is None else Decimal(value).quantize(places)


class Shortage(SignableForm):
    """Declaration of shortage (SPEC.md section 9). One per trip, opened only when there is a loss.

    The driver accepts and signs, then the ops manager authorises.
    """

    FORM_TYPE = "shortage"

    trip = models.OneToOneField("trips.Trip", on_delete=models.CASCADE, related_name="shortage")
    loaded_l = models.PositiveIntegerField(null=True, blank=True)
    offloaded_l = models.PositiveIntegerField(null=True, blank=True)
    fuel_rate = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    # Snapshot of the product's allowance when the shortage was opened.
    allowance_pct = models.DecimalField(max_digits=5, decimal_places=3)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Shortage {self.trip}"

    @classmethod
    def start(cls, trip):
        return cls.objects.create(trip=trip, allowance_pct=trip.product.loss_allowance_pct)

    # --- figures -------------------------------------------------------------------------------

    @property
    def has_figures(self):
        return None not in (self.loaded_l, self.offloaded_l, self.fuel_rate)

    @property
    def loss(self):
        if self.loaded_l is None or self.offloaded_l is None:
            return None
        return calc.loss(self.loaded_l, self.offloaded_l)

    @property
    def allowance(self):
        if self.loaded_l is None:
            return None
        return calc.allowance(self.loaded_l, self.allowance_pct)

    @property
    def chargeable(self):
        if self.loaded_l is None or self.offloaded_l is None:
            return None
        return calc.chargeable(self.loaded_l, self.offloaded_l, self.allowance_pct)

    @property
    def deduction(self):
        """Taken from the driver's pay."""
        if not self.has_figures:
            return None
        return calc.deduction(self.chargeable, self.fuel_rate)

    # --- state ---------------------------------------------------------------------------------

    @property
    def is_locked(self):
        """Figures are fixed once everyone has signed."""
        return engine.next_step(self) is None

    @property
    def is_authorised(self):
        return engine.active_signoffs(self).filter(step="authorised").exists()

    @property
    def is_open(self):
        """Still needs someone before the trip can close."""
        return not self.is_authorised

    @property
    def status(self):
        if self.is_authorised:
            return "Authorised"
        step = engine.next_step(self)
        return "Waiting for manager" if step and step.name == "authorised" else "Driver to sign"

    def declaration_text(self):
        trip = self.trip
        return (
            f"I, {trip.driver.name}, driver of {trip.truck.fleet_no} "
            f"on manifest {trip.manifest_no}, "
            f"accept the shortage of {self.chargeable:,} litres of {trip.product.name} found on "
            f"offloading at {trip.offload_point.name}. I agree that ZMW "
            f"{self.deduction:,.2f} will be deducted from my pay."
        )

    def can_discard(self):
        """An unsigned draft can be thrown away."""
        return not engine.active_signoffs(self).exists()

    # --- sign-off hooks ------------------------------------------------------------------------

    def canonical_content(self):
        trip = self.trip
        return {
            "manifest": trip.manifest_no,
            "truck": str(trip.truck),
            "driver": trip.driver.name,
            "product": trip.product.name,
            "offload_point": trip.offload_point.name,
            "loaded_l": self.loaded_l,
            "offloaded_l": self.offloaded_l,
            "fuel_rate": _fixed(self.fuel_rate),
            "allowance_pct": _fixed(self.allowance_pct, Decimal("0.001")),
            "chargeable_l": None if self.chargeable is None else int(self.chargeable),
            "deduction": _fixed(self.deduction),
        }

    def signoff_summary(self):
        trip = self.trip
        return f"Shortage · {trip.truck.fleet_no} · {trip.manifest_no} · {trip.driver.name}"

    def signature_signer_name(self, step_name):
        return self.trip.driver.name

    def signing_blocked(self, step_name):
        if not self.has_figures:
            return "Fill in loaded, offloaded and the fuel rate."
        if step_name == "driver" and not self.chargeable:
            return "Nothing to charge: the loss is within the allowance."
        return ""

    # --- the manager's queue -------------------------------------------------------------------

    @classmethod
    def _awaiting_manager(cls):
        """Driver signed, manager not yet, on the current version: next_step() == "authorised",
        worked out in SQL so the cost doesn't grow with the number of old shortages."""
        return cls.objects.filter(
            engine.step_signed(cls, "driver"), ~engine.step_signed(cls, "authorised")
        )

    @classmethod
    def awaiting_manager(cls):
        """Shortages the ops manager has to authorise, oldest signature first."""
        return list(
            cls._awaiting_manager()
            .select_related("trip__truck", "trip__driver", "trip__product", "trip__offload_point")
            .annotate(driver_time=engine.step_signed_at(cls, "driver"))
            .order_by("driver_time", "pk")
        )

    @classmethod
    def awaiting_manager_count(cls):
        return cls._awaiting_manager().count()

    def waiting_since(self):
        so = engine.active_signoffs(self).filter(step="driver").first()
        return so.server_time if so else self.created_at
