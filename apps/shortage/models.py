from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from apps.signoffs import engine
from apps.signoffs.models import SignableForm

from . import calc

CENT = Decimal("0.01")


def _fixed(value, places=CENT):
    return None if value is None else Decimal(value).quantize(places)


class Shortage(SignableForm):
    """Declaration of shortage (SPEC.md section 9). One per trip, opened only when there is a loss.

    The driver accepts and signs, or disputes. A disputed shortage skips the driver step and the
    ops manager upholds (the deduction stands) or waives it (nothing is deducted).
    """

    FORM_TYPE = "shortage"

    UPHELD, WAIVED = "upheld", "waived"

    trip = models.OneToOneField("trips.Trip", on_delete=models.CASCADE, related_name="shortage")
    loaded_l = models.PositiveIntegerField(null=True, blank=True)
    offloaded_l = models.PositiveIntegerField(null=True, blank=True)
    fuel_rate = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    # Snapshot of the product's allowance when the shortage was opened.
    allowance_pct = models.DecimalField(max_digits=5, decimal_places=3)
    disputed = models.BooleanField(default=False)
    dispute_reason = models.CharField(max_length=300, blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=10, blank=True)  # "", "upheld", "waived"
    resolution_note = models.CharField(max_length=300, blank=True)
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
    def calculated_deduction(self):
        """What the figures work out to, whatever the dispute says."""
        if not self.has_figures:
            return None
        return calc.deduction(self.chargeable, self.fuel_rate)

    @property
    def deduction(self):
        """Taken from the driver's pay: None until a dispute is resolved, 0 if waived."""
        if self.resolution == self.WAIVED:
            return Decimal("0.00")
        if self.disputed and not self.resolution:
            return None
        return self.calculated_deduction

    # --- state ---------------------------------------------------------------------------------

    @property
    def is_locked(self):
        """Figures are fixed once disputed, or once everyone has signed."""
        return self.disputed or engine.next_step(self) is None

    def skipped_steps(self):
        return {"driver"} if self.disputed else set()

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
            return "Waived" if self.resolution == self.WAIVED else "Authorised"
        if self.disputed:
            return "Disputed"
        step = engine.next_step(self)
        return "Waiting for manager" if step and step.name == "authorised" else "Driver to sign"

    def declaration_text(self):
        trip = self.trip
        return (
            f"I, {trip.driver.name}, driver of {trip.truck.fleet_no} "
            f"on manifest {trip.manifest_no}, "
            f"accept the shortage of {self.chargeable:,} litres of {trip.product.name} found on "
            f"offloading at {trip.offload_point.name}. I agree that ZMW "
            f"{self.calculated_deduction:,.2f} will be deducted from my pay."
        )

    def can_discard(self):
        """An unsigned, undisputed draft can be thrown away."""
        return not self.disputed and not engine.active_signoffs(self).exists()

    # --- dispute -------------------------------------------------------------------------------

    def dispute(self, reason):
        self.disputed = True
        self.dispute_reason = reason[:300]
        self.disputed_at = timezone.now()
        self.save()

    def withdraw_dispute(self):
        """The driver accepts after all, before the manager has decided."""
        if self.resolution:
            return
        self.disputed, self.dispute_reason, self.disputed_at = False, "", None
        self.save()

    def resolve(self, manager, resolution, note, pin):
        """The manager's decision on a dispute, with PIN. Both happen or neither does."""
        if resolution == self.WAIVED and not (note or "").strip():
            raise engine.SignOffRefused("Give a reason for waiving.")
        with transaction.atomic():
            self.resolution = resolution
            self.resolution_note = (note or "").strip()[:300]
            self.save()  # saved first so the fingerprint covers the decision
            engine.sign(self, "authorised", signer_user=manager, pin=pin, device_label="Dashboard")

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
            "disputed": self.disputed,
            "dispute_reason": self.dispute_reason,
            "resolution": self.resolution,
            "resolution_note": self.resolution_note,
        }

    def signoff_summary(self):
        trip = self.trip
        return f"Shortage · {trip.truck.fleet_no} · {trip.manifest_no} · {trip.driver.name}"

    def signature_signer_name(self, step_name):
        return self.trip.driver.name

    def signing_blocked(self, step_name):
        if not self.has_figures:
            return "Fill in loaded, offloaded and the fuel rate."
        if step_name == "driver":
            if self.disputed:
                return "The driver has disputed this."
            if not self.chargeable:
                return "Nothing to charge: the loss is within the allowance."
        if step_name == "authorised" and self.disputed and not self.resolution:
            return "Uphold or waive the dispute first."
        return ""

    # --- the manager's queue -------------------------------------------------------------------

    @classmethod
    def awaiting_manager(cls):
        waiting = []
        for shortage in cls.objects.select_related(
            "trip__truck", "trip__driver", "trip__product", "trip__offload_point"
        ):
            step = engine.next_step(shortage)
            if step and step.name == "authorised":
                waiting.append(shortage)
        return sorted(waiting, key=lambda s: s.waiting_since())

    def waiting_since(self):
        if self.disputed:
            return self.disputed_at
        so = engine.active_signoffs(self).filter(step="driver").first()
        return so.server_time if so else self.created_at
