from django.db import models

from apps.catalog.provisional import ProvisionalMixin

from .normalise import format_phone


class Status(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"


class VehicleBase(models.Model):
    fleet_no = models.CharField(max_length=20, unique=True)
    # Not unique: Myca has duplicates. The importer flags them in data_issue instead of failing.
    registration = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    # What is still wrong with this row after clean-up. Blank = nothing to fix.
    data_issue = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["fleet_no"]

    def save(self, *args, **kwargs):
        self.fleet_no = self.fleet_no.strip().upper()
        super().save(*args, **kwargs)


class Truck(VehicleBase, ProvisionalMixin):
    class Meta(VehicleBase.Meta):
        pass

    def __str__(self):
        # Pickers show only the fleet number and registration (SPEC.md section 3).
        return f"{self.fleet_no} · {self.registration}" if self.registration else self.fleet_no


class Trailer(VehicleBase):
    class Kind(models.TextChoices):
        TANKER = "tanker", "Tanker"
        SEMI = "semi", "Interlink semi"
        LINK = "link", "Interlink link"
        OTHER = "other", "Other"

    kind = models.CharField(max_length=10, choices=Kind, default=Kind.OTHER)

    class Meta(VehicleBase.Meta):
        pass

    def __str__(self):
        return f"{self.fleet_no} · {self.registration}" if self.registration else self.fleet_no

    def save(self, *args, **kwargs):
        self.fleet_no = self.fleet_no.strip().upper()
        if self.kind == self.Kind.OTHER:  # not chosen: work it out from LTF / LTS / LTL
            self.kind = self.kind_for(self.fleet_no)
        super().save(*args, **kwargs)

    @classmethod
    def kind_for(cls, fleet_no):
        prefix = fleet_no[:3].upper()
        return {"LTF": cls.Kind.TANKER, "LTS": cls.Kind.SEMI, "LTL": cls.Kind.LINK}.get(
            prefix, cls.Kind.OTHER
        )

    @property
    def interlink_set(self):
        """The InterlinkSet this trailer belongs to, if any."""
        for attr in ("as_semi", "as_link"):
            try:
                return getattr(self, attr)
            except InterlinkSet.DoesNotExist:
                continue
        return None


class InterlinkSet(models.Model):
    """An LTSnnn semi paired with LTLnnn: a trip uses one tanker or one interlink set."""

    number = models.CharField(max_length=10, unique=True)
    semi = models.OneToOneField(Trailer, on_delete=models.PROTECT, related_name="as_semi")
    link = models.OneToOneField(Trailer, on_delete=models.PROTECT, related_name="as_link")

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return f"Set {self.number} · {self.semi.fleet_no} + {self.link.fleet_no}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.semi_id and self.semi.kind != Trailer.Kind.SEMI:
            raise ValidationError({"semi": "The semi must be an LTS trailer."})
        if self.link_id and self.link.kind != Trailer.Kind.LINK:
            raise ValidationError({"link": "The link must be an LTL trailer."})
        if self.semi_id and self.link_id and self.semi.fleet_no[3:] != self.link.fleet_no[3:]:
            raise ValidationError("The semi and link numbers must match (LTS001 with LTL001).")


class Driver(models.Model):
    name = models.CharField(max_length=120)
    # Normalised +260XXXXXXXXX strings. Drivers are not tied to a truck (SPEC.md section 3).
    phones = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    data_issue = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def phones_display(self):
        return [format_phone(p) for p in self.phones]


class DocumentType(models.Model):
    """A row on the briefing checklist.

    The Valid / Expired / N/A mark is recorded per trip on the briefing, not here.
    """

    class AppliesTo(models.TextChoices):
        TRUCK = "truck", "Truck"
        DRIVER = "driver", "Driver"

    name = models.CharField(max_length=80)
    applies_to = models.CharField(max_length=10, choices=AppliesTo)
    active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["applies_to", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["applies_to", "name"], name="uniq_document_type_name")
        ]

    def __str__(self):
        return f"{self.get_applies_to_display()}: {self.name}"
