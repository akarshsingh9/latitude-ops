from decimal import Decimal

from django.conf import settings
from django.db import connection, models
from django.utils import timezone

from apps.catalog.models import CostLine
from apps.signoffs import engine
from apps.signoffs.models import SignableForm

from . import payout

CENT, RATE_PLACES = Decimal("0.01"), Decimal("0.0001")


def _fixed(value, places=CENT):
    """The value as the database stores it, so the fingerprint matches in memory and reloaded."""
    return None if value is None else Decimal(value).quantize(places)


RATE_UNITS = (CostLine.Unit.PER_NIGHT, CostLine.Unit.PER_KM, CostLine.Unit.PER_DAY)
UNIT_WORDS = {"night": "nights", "km": "km", "day": "days"}


def next_number():
    """PCV-d-00001, PCV-d-00002 ... from a Postgres sequence: two tablets never share a number."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval('pettycash_voucher_number_seq')")
        return f"PCV-d-{cursor.fetchone()[0]:05d}"


class Voucher(SignableForm):
    """The petty cash voucher (SPEC.md section 6). One per trip.

    Lines are copied from the route's cost template when the voucher is made, so later Settings
    changes never alter it. The collector (who takes the cash) is recorded at payout and is not part
    of the fingerprint, so changing it doesn't cancel the approval.
    """

    FORM_TYPE = "pettycash"

    trip = models.OneToOneField("trips.Trip", on_delete=models.CASCADE, related_name="voucher")
    number = models.CharField(max_length=20, unique=True, editable=False)
    template = models.ForeignKey(
        "catalog.CostTemplate", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Paid in USD notes. Empty means "the default": the USD total rounded down to $100.
    usd_notes = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    collector_is_driver = models.BooleanField(default=True)
    collector_name = models.CharField(max_length=120, blank=True)
    collector_nrc = models.CharField(max_length=30, blank=True)
    sent_back_reason = models.CharField(max_length=300, blank=True)
    sent_back_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    sent_back_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.number} {self.trip}"

    @classmethod
    def start(cls, trip):
        template = trip.route.current_template()
        voucher = cls.objects.create(trip=trip, template=template, number=next_number())
        voucher.load_template_lines()
        return voucher

    def load_template_lines(self):
        """(Re)build the lines from the template this voucher was made from."""
        self.lines.all().delete()
        if self.template is None:
            return
        for order, line in enumerate(self.template.lines.all()):
            rated = line.unit in RATE_UNITS
            VoucherLine.objects.create(
                voucher=self,
                name=line.name,
                currency=line.currency,
                unit=line.unit,
                unit_rate=line.amount if rated else None,
                quantity=line.default_quantity if rated else Decimal("1"),
                amount=line.line_total,
                note=line.note,
                included=line.on_by_default,
                from_template=True,
                sort_order=order,
            )

    # --- money ---------------------------------------------------------------------------------

    def totals(self):
        """{"USD": Decimal, "ZMW": Decimal} over the ticked lines."""
        totals = {"USD": Decimal("0"), "ZMW": Decimal("0")}
        for line in self.lines.all():
            if line.included:
                totals[line.currency] += line.amount
        return totals

    @property
    def effective_notes(self):
        if self.usd_notes is not None:
            return self.usd_notes
        return payout.default_notes(self.totals()["USD"])

    def breakdown(self):
        """The payout breakdown, or None while it can't be worked out (bad notes, rate missing)."""
        totals = self.totals()
        try:
            return payout.breakdown(totals["USD"], totals["ZMW"], self.effective_notes, self.rate)
        except ValueError:
            return None

    def payout_problem(self):
        totals = self.totals()
        try:
            payout.breakdown(totals["USD"], totals["ZMW"], self.effective_notes, self.rate)
        except ValueError as error:
            return str(error)
        return ""

    # --- state ---------------------------------------------------------------------------------

    @property
    def is_paid(self):
        return engine.active_signoffs(self).filter(step="paid_officer").exists()

    @property
    def is_locked(self):
        return self.is_paid

    @property
    def collector_display(self):
        if self.collector_is_driver:
            return self.trip.driver.name
        return self.collector_name

    def canonical_content(self):
        trip = self.trip
        totals = self.totals()
        return {
            "number": self.number,
            "manifest": trip.manifest_no,
            "truck": str(trip.truck),
            "driver": trip.driver.name,
            "route": trip.route.name,
            "template": self.template.version if self.template else None,
            "lines": [line.canonical() for line in self.lines.all()],
            "total_usd": _fixed(totals["USD"]),
            "total_zmw": _fixed(totals["ZMW"]),
            "usd_notes": _fixed(self.effective_notes),
            "rate": _fixed(self.rate, RATE_PLACES),
        }

    def signoff_summary(self):
        trip = self.trip
        return f"Petty cash {self.number} · {trip.truck.fleet_no} · {trip.manifest_no}"

    def signing_blocked(self, step_name):
        if step_name == "prepared":
            if not self.trip.briefing.is_signed:
                return "Sign the briefing first."
            if self.unapproved_expired():
                return "An expired document needs the ops manager's override first."
            if not any(line.included for line in self.lines.all()):
                return "Tick at least one line."
            problem = self.payout_problem()
            if problem:
                return problem
        if step_name == "paid_driver" and not self.collector_is_driver:
            if not (self.collector_name.strip() and self.collector_nrc.strip()):
                return "Enter the collector's name and NRC."
        return ""

    def unapproved_expired(self):
        """Expired briefing documents the ops manager hasn't approved an override for (SPEC 5)."""
        return self.trip.briefing.unapproved_expired()

    def signature_signer_name(self, step_name):
        return self.collector_display

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number()
        adding = self._state.adding
        super().save(*args, **kwargs)
        if not adding:  # an edit may have cancelled sign-offs, which moves the trip back
            self._refresh_trip_stage()

    def _refresh_trip_stage(self):
        from apps.trips.stages import refresh_stage

        refresh_stage(self.trip)

    def after_signoff(self, signoff):
        if signoff.step == "approved" and self.sent_back_reason:
            type(self).objects.filter(pk=self.pk).update(sent_back_reason="")
            self.sent_back_reason = ""
        self._refresh_trip_stage()

    def send_back(self, manager, reason):
        """The manager returns the voucher to the preparer. Sign-offs are cancelled, not deleted."""
        engine.cancel_signoffs(self, f"Sent back: {reason}")
        now = timezone.now()
        type(self).objects.filter(pk=self.pk).update(
            sent_back_reason=reason, sent_back_by=manager, sent_back_at=now
        )
        self.sent_back_reason, self.sent_back_by, self.sent_back_at = reason, manager, now
        self._refresh_trip_stage()

    @classmethod
    def _awaiting_approval(cls):
        """Prepared and not yet approved, on the current version: next_step() == "approved",
        worked out in SQL so the cost doesn't grow with the number of old vouchers."""
        return cls.objects.filter(
            engine.step_signed(cls, "prepared"), ~engine.step_signed(cls, "approved")
        )

    @classmethod
    def awaiting_approval(cls):
        """Vouchers the ops manager has to approve, oldest first."""
        return list(
            cls._awaiting_approval()
            .select_related("trip__truck", "trip__driver")
            .annotate(prepared_time=engine.step_signed_at(cls, "prepared"))
            .order_by("prepared_time", "pk")
        )

    @classmethod
    def awaiting_approval_count(cls):
        return cls._awaiting_approval().count()

    def prepared_signoff(self):
        return engine.active_signoffs(self).filter(step="prepared").first()

    def prepared_at(self):
        so = self.prepared_signoff()
        return so.server_time if so else self.created_at


class VoucherLine(models.Model):
    voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name="lines")
    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3, choices=CostLine.Currency)
    unit = models.CharField(max_length=6, choices=CostLine.Unit, default=CostLine.Unit.PER_TRIP)
    # Per night / km / day lines: amount = unit_rate x quantity. Other lines: amount is typed.
    unit_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1"))
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    note = models.CharField(max_length=120, blank=True)
    included = models.BooleanField(default=True)
    from_template = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.name} {self.currency} {self.amount}"

    @property
    def is_rated(self):
        return self.unit in RATE_UNITS

    @property
    def unit_label(self):
        return UNIT_WORDS.get(self.unit, "")

    @property
    def display_note(self):
        if self.note:
            return self.note
        if self.is_rated:
            qty, rate = self.quantity.normalize(), (self.unit_rate or Decimal("0")).normalize()
            return f"{qty:f} {UNIT_WORDS[self.unit]} × {rate:f}"
        return ""

    def recalculate(self):
        if self.is_rated:
            self.amount = (self.unit_rate or Decimal("0")) * self.quantity

    def canonical(self):
        return {
            "name": self.name,
            "currency": self.currency,
            "unit": self.unit,
            "unit_rate": _fixed(self.unit_rate),
            "quantity": _fixed(self.quantity),
            "amount": _fixed(self.amount),
            "note": self.note,
            "included": self.included,
        }
