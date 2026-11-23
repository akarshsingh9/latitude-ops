from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models.functions import Lower

from .provisional import ProvisionalMixin


class NamedEntry(ProvisionalMixin):
    """A pick-list entry the tablet can add to (customer, terminal, offload point, product)."""

    name = models.CharField(max_length=120)

    class Meta:
        abstract = True
        ordering = ["name"]

    def __str__(self):
        return self.name


class Customer(NamedEntry):
    class Meta(NamedEntry.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uniq_customer_name_ci",
                violation_error_message="A customer with this name already exists.",
            )
        ]


class LoadingTerminal(NamedEntry):
    class Meta(NamedEntry.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uniq_terminal_name_ci",
                violation_error_message="A loading terminal with this name already exists.",
            )
        ]


class OffloadPoint(NamedEntry):
    class Kind(models.TextChoices):
        TAZAMA_DEPOT = "tazama_depot", "TAZAMA depot"
        PRIVATE_DEPOT = "private_depot", "Private depot"
        RETAIL_STATION = "retail_station", "Retail station"

    kind = models.CharField(max_length=20, choices=Kind, default=Kind.PRIVATE_DEPOT)

    class Meta(NamedEntry.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uniq_offload_point_name_ci",
                violation_error_message="An offload point with this name already exists.",
            )
        ]


class Product(NamedEntry):
    # Shortage allowance as a percentage of litres loaded (SPEC.md section 9): 0.3 means 0.3%.
    loss_allowance_pct = models.DecimalField(
        "Loss allowance %",
        max_digits=5,
        decimal_places=3,
        default=Decimal("0.300"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("5"))],
    )

    class Meta(NamedEntry.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uniq_product_name_ci",
                violation_error_message="A product with this name already exists.",
            )
        ]


class TripType(models.Model):
    code = models.CharField(
        max_length=6, unique=True, validators=[RegexValidator(r"^[A-Z]+$", "Capital letters only.")]
    )
    name = models.CharField(max_length=80)
    active = models.BooleanField(default=True)
    documents = models.ManyToManyField("TripDocument", through="TripTypeDocument")

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} · {self.name}"


class TripDocument(models.Model):
    name = models.CharField(max_length=120, unique=True)
    # Forms made in this app tick themselves on the Documents returned screen (SPEC.md section 10).
    made_in_app = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TripTypeDocument(models.Model):
    trip_type = models.ForeignKey(TripType, on_delete=models.CASCADE, related_name="type_documents")
    document = models.ForeignKey(TripDocument, on_delete=models.PROTECT, related_name="+")
    required = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["trip_type", "-required", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["trip_type", "document"], name="uniq_trip_type_document"
            )
        ]

    def __str__(self):
        kind = "required" if self.required else "optional"
        return f"{self.trip_type.code}: {self.document} ({kind})"


class Route(models.Model):
    class Source(models.TextChoices):
        PAPER = "paper", "From Latitude's paper voucher"
        MYCA = "myca", "From Myca's budget · check against a paper voucher"

    name = models.CharField(max_length=80)  # Myca names, e.g. "DAR - ZAMBIA"
    source = models.CharField(max_length=10, choices=Source, default=Source.PAPER)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uniq_route_name_ci",
                violation_error_message="A route with this name already exists.",
            )
        ]

    def __str__(self):
        return self.name

    def current_template(self):
        return self.templates.order_by("-version").first()


class CostTemplate(models.Model):
    """One version of a route's petty-cash lines. Versions are never edited, only superseded."""

    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="templates")
    version = models.PositiveIntegerField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["route", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["route", "version"], name="uniq_route_template_version")
        ]

    def __str__(self):
        return f"{self.route} v{self.version}"


class CostLine(models.Model):
    class Currency(models.TextChoices):
        USD = "USD", "USD"
        ZMW = "ZMW", "ZMW"

    class Unit(models.TextChoices):
        PER_TRIP = "trip", "per trip"
        PER_NIGHT = "night", "per night"
        PER_KM = "km", "per km"
        PER_DAY = "day", "per day"
        ONCE_PER_TRUCK = "truck", "once per truck"

    template = models.ForeignKey(CostTemplate, on_delete=models.CASCADE, related_name="lines")
    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3, choices=Currency)
    # The default amount for a per-trip line, or the rate for per night / km / day lines.
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    unit = models.CharField(max_length=6, choices=Unit, default=Unit.PER_TRIP)
    default_quantity = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1"))
    note = models.CharField(max_length=120, blank=True)
    on_by_default = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["template", "sort_order", "id"]

    def __str__(self):
        return f"{self.name} ({self.currency} {self.amount})"

    @property
    def line_total(self):
        """Amount on a new voucher: rate × quantity. Not rounded; amounts are typed to 2 places."""
        return self.amount * self.default_quantity
