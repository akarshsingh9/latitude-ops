from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.fleet.models import DocumentType
from apps.signoffs import engine
from apps.signoffs.models import SignableForm

VALID, EXPIRED, NA = "valid", "expired", "na"
MARKS = (VALID, EXPIRED, NA)


class Briefing(SignableForm):
    """The departure briefing (SPEC.md section 5). One per trip.

    `items` is a snapshot of the briefing document lists when the trip was started, so later
    Settings changes don't alter a briefing in progress. Each item:
    {"doc": id, "applies_to": "truck"|"driver", "name": str, "mark": ""|"valid"|"expired"|"na"}.
    No expiry dates are stored: the mark is the record.
    """

    FORM_TYPE = "briefing"

    trip = models.OneToOneField("trips.Trip", on_delete=models.CASCADE, related_name="briefing")
    items = models.JSONField(default=list)
    phone_zambia = models.CharField(max_length=30, blank=True)
    phone_other = models.CharField(max_length=30, blank=True)
    sop_explained = models.BooleanField(default=False)
    # Set when the officer confirms "Edit signed form". Not part of the fingerprint. Cleared by the
    # next sign-off, which locks the form again.
    unlocked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Briefing {self.trip}"

    @classmethod
    def start(cls, trip):
        items = [
            {"doc": d.pk, "applies_to": d.applies_to, "name": d.name, "mark": ""}
            for d in DocumentType.objects.filter(active=True)
        ]
        phones = trip.driver.phones_display
        return cls.objects.create(trip=trip, items=items, phone_zambia=phones[0] if phones else "")

    def items_for(self, applies_to):
        return [i for i in self.items if i["applies_to"] == applies_to]

    def set_mark(self, doc_id, mark):
        if mark not in MARKS:
            raise ValueError(mark)
        for item in self.items:
            if item["doc"] == doc_id:
                item["mark"] = mark
                return True
        return False

    @property
    def unmarked(self):
        return [i for i in self.items if not i["mark"]]

    @property
    def expired(self):
        return [i for i in self.items if i["mark"] == EXPIRED]

    @property
    def is_signed(self):
        """Every step has signed. A draft (nothing signed, or only the officer) is not signed."""
        return engine.next_step(self) is None

    @property
    def petty_cash_submitted(self):
        """The preparer has signed this trip's petty cash voucher, so it is with the Ops Head (or
        approved, or paid). One query, using the same "signed on the current version and not
        cancelled" rule as the voucher's own steps."""
        from apps.pettycash.models import Voucher

        return (
            Voucher.objects.filter(trip_id=self.trip_id)
            .filter(engine.step_signed(Voucher, "prepared"))
            .exists()
        )

    @property
    def is_locked(self):
        """Read-only. A signed form stays read-only until the officer confirms an edit from All
        trips, and once the preparer has signed the petty cash voucher it is locked whatever that
        says: the briefing can't change under a voucher that is waiting for approval. It opens
        again only when that signature is cancelled (the Ops Head sends the voucher back, or the
        officer edits the voucher). Drafts are never locked."""
        return self.petty_cash_submitted or (not self.unlocked and self.is_signed)

    def unlock(self):
        if self.is_signed and not self.petty_cash_submitted:
            self.unlocked = True
            super().save(update_fields=["unlocked"])  # not an edit of the form's content

    def lock(self):
        """Back to read-only without changing anything: the signatures stay as they were."""
        if self.unlocked:
            self.unlocked = False
            super().save(update_fields=["unlocked"])

    def pending_overrides(self):
        return self.overrides.filter(status=BriefingOverride.Status.PENDING)

    def canonical_content(self):
        trip = self.trip
        return {
            "manifest": trip.manifest_no,
            "truck": str(trip.truck),
            "trailer": trip.trailer_display,
            "driver": trip.driver.name,
            "route": trip.route.name,
            "loading_terminal": trip.loading_terminal.name,
            "customer": trip.customer.name,
            "offload_point": trip.offload_point.name,
            "product": trip.product.name,
            "litres_ordered": trip.litres_ordered,
            "items": self.items,
            "phone_zambia": self.phone_zambia,
            "phone_other": self.phone_other,
            "sop_explained": self.sop_explained,
        }

    def signoff_summary(self):
        trip = self.trip
        return f"Briefing · {trip.truck.fleet_no} · {trip.manifest_no} · {trip.driver.name}"

    def without_override_request(self):
        """Expired items nobody has asked the manager about yet (or whose request was refused)."""
        missing = []
        for item in self.expired:
            last = self.overrides.filter(doc_id=item["doc"]).last()
            if last is None or last.status == BriefingOverride.Status.REFUSED:
                missing.append(item)
        return missing

    def unapproved_expired(self):
        """Expired items the Ops Head hasn't approved an override for (SPEC 5)."""
        missing = []
        for item in self.expired:
            last = self.overrides.filter(doc_id=item["doc"]).last()
            if last is None or last.status != BriefingOverride.Status.APPROVED:
                missing.append(item)
        return missing

    def sent_back(self):
        """(manager, note) while an Expired item's override was refused and not yet approved."""
        found = None
        for item in self.expired:
            requests = list(self.overrides.filter(doc_id=item["doc"]).select_related("decided_by"))
            refused = [o for o in requests if o.status == BriefingOverride.Status.REFUSED]
            if refused and requests[-1].status != BriefingOverride.Status.APPROVED:
                found = refused[-1]
        return (found.decided_by, found.decision_note) if found else None

    def signing_blocked(self, step_name):
        if step_name == "officer":
            if self.unmarked:
                return "Mark every document Valid, Expired or N/A first."
            if not self.sop_explained:
                return "Tick that the cargo loading / offloading SOP was explained."
        if step_name in ("officer", "driver") and self.without_override_request():
            return "Request an override for each Expired document first."
        return ""

    def signature_signer_name(self, step_name):
        return self.trip.driver.name

    def save(self, *args, **kwargs):
        adding = self._state.adding
        super().save(*args, **kwargs)
        if not adding:  # an edit may have cancelled sign-offs, which moves the trip back
            self._refresh_trip_stage()

    def _refresh_trip_stage(self):
        from apps.trips.stages import refresh_stage

        refresh_stage(self.trip)

    def after_signoff(self, signoff):
        if self.unlocked:
            type(self).objects.filter(pk=self.pk).update(unlocked=False)
            self.unlocked = False
        self._refresh_trip_stage()


class BriefingOverride(models.Model):
    """The officer's request to go ahead with an Expired item. The manager approves in Stage 4."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REFUSED = "refused", "Refused"

    briefing = models.ForeignKey(Briefing, on_delete=models.CASCADE, related_name="overrides")
    doc_id = models.PositiveIntegerField()
    doc_name = models.CharField(max_length=80)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    requested_at = models.DateTimeField(default=timezone.now)
    # The manager's decision, from the dashboard Approvals tab (server time).
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    tablet = models.ForeignKey(
        "accounts.Tablet", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["requested_at"]

    def __str__(self):
        return f"Override {self.doc_name}: {self.status}"

    @property
    def still_expired(self):
        """False once the item was re-marked, so there is nothing left to override."""
        return any(i["doc"] == self.doc_id and i["mark"] == EXPIRED for i in self.briefing.items)

    @classmethod
    def open_requests(cls):
        """Requests waiting for the manager, oldest first."""
        pending = cls.objects.filter(status=cls.Status.PENDING).select_related(
            "briefing__trip__truck", "briefing__trip__driver", "tablet"
        )
        return [o for o in pending if o.still_expired]
