from decimal import Decimal

from django import forms

from apps.catalog.models import (
    CostLine,
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
    TripDocument,
    TripType,
    TripTypeDocument,
)
from apps.fleet.models import DocumentType, Driver, InterlinkSet, Trailer, Truck
from apps.fleet.normalise import normalise_phones, normalise_registration


class StyledForm:
    """Gives every text-like widget the .input look from static/src/app.css."""

    def style_widgets(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "h-6 w-6")
            elif not isinstance(widget, forms.HiddenInput):
                widget.attrs.setdefault("class", "input")


class StyledModelForm(StyledForm, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_widgets()


class VehicleForm(StyledModelForm):
    def clean_fleet_no(self):
        return self.cleaned_data["fleet_no"].strip().upper()

    def clean_registration(self):
        # Fix what can be fixed; what cannot is kept and flagged, not refused.
        value, self._issue = normalise_registration(self.cleaned_data.get("registration"))
        return value

    def save(self, commit=True):
        self.instance.data_issue = getattr(self, "_issue", "")
        return super().save(commit)


class TruckForm(VehicleForm):
    class Meta:
        model = Truck
        fields = ["fleet_no", "registration", "status"]


class TrailerForm(VehicleForm):
    kind = forms.ChoiceField(
        label="Type",
        required=False,
        choices=[("", "Work out from fleet no (LTF / LTS / LTL)")] + Trailer.Kind.choices,
    )
    interlink_partner = forms.ModelChoiceField(
        label="Interlink partner",
        required=False,
        queryset=Trailer.objects.none(),
        help_text="For an interlink: pick the semi (LTS) for a link, or the link (LTL) for a semi.",
    )

    class Meta:
        model = Trailer
        fields = ["fleet_no", "registration", "kind", "interlink_partner", "status"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = self.instance.interlink_set if self.instance.pk else None
        partner = None
        if current:
            partner = current.link if current.semi_id == self.instance.pk else current.semi
        free = Trailer.objects.filter(
            kind__in=[Trailer.Kind.SEMI, Trailer.Kind.LINK],
            as_semi__isnull=True,
            as_link__isnull=True,
        )
        if partner:
            free = Trailer.objects.filter(pk__in=[partner.pk, *free.values_list("pk", flat=True)])
        self.fields["interlink_partner"].queryset = free.exclude(pk=self.instance.pk)
        self.fields["interlink_partner"].initial = partner
        self.fields["kind"].initial = self.instance.kind if self.instance.pk else ""
        self.style_widgets()

    def clean(self):
        cleaned = super().clean()
        partner = cleaned.get("interlink_partner")
        fleet_no = cleaned.get("fleet_no", "")
        kind = cleaned.get("kind") or Trailer.kind_for(fleet_no)
        cleaned["kind"] = kind
        if partner:
            if kind not in (Trailer.Kind.SEMI, Trailer.Kind.LINK):
                self.add_error(
                    "interlink_partner", "Only an interlink semi or link can have a partner."
                )
            elif partner.kind == kind:
                self.add_error(
                    "interlink_partner", "Pick a trailer of the other kind (semi with link)."
                )
            elif partner.fleet_no[3:] != fleet_no[3:]:
                self.add_error(
                    "interlink_partner",
                    f"{fleet_no} pairs with the trailer that has the same number.",
                )
        return cleaned

    def save(self, commit=True):
        trailer = super().save(commit)
        if commit:
            self._save_partner(trailer, self.cleaned_data.get("interlink_partner"))
        return trailer

    def _save_partner(self, trailer, partner):
        InterlinkSet.objects.filter(semi=trailer).delete()
        InterlinkSet.objects.filter(link=trailer).delete()
        if partner:
            semi, link = (
                (trailer, partner) if trailer.kind == Trailer.Kind.SEMI else (partner, trailer)
            )
            InterlinkSet.objects.create(number=semi.fleet_no[3:], semi=semi, link=link)


class DriverForm(StyledModelForm):
    phones_text = forms.CharField(
        label="Phone numbers", required=False, help_text="Separate several numbers with /"
    )

    class Meta:
        model = Driver
        fields = ["name", "status"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["phones_text"].initial = " / ".join(self.instance.phones_display)
        self.style_widgets()

    def save(self, commit=True):
        phones, issues, _ = normalise_phones(self.cleaned_data.get("phones_text"))
        self.instance.phones = phones
        self.instance.data_issue = "; ".join(issues)
        return super().save(commit)


class CustomerForm(StyledModelForm):
    class Meta:
        model = Customer
        fields = ["name"]


class LoadingTerminalForm(StyledModelForm):
    class Meta:
        model = LoadingTerminal
        fields = ["name"]


class OffloadPointForm(StyledModelForm):
    class Meta:
        model = OffloadPoint
        fields = ["name", "kind"]


class ProductForm(StyledModelForm):
    class Meta:
        model = Product
        fields = ["name", "loss_allowance_pct"]


class RouteForm(StyledModelForm):
    class Meta:
        model = Route
        fields = ["name", "source"]


class CostLineForm(StyledForm, forms.Form):
    name = forms.CharField(max_length=120)
    currency = forms.ChoiceField(choices=CostLine.Currency.choices, initial="USD")
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    unit = forms.ChoiceField(choices=CostLine.Unit.choices, initial="trip")
    default_quantity = forms.DecimalField(
        max_digits=8, decimal_places=2, min_value=Decimal("0"), initial=Decimal("1")
    )
    note = forms.CharField(max_length=120, required=False)
    on_by_default = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_widgets()


class BaseCostLineFormSet(forms.BaseFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        # The Remove button on each line ticks this box (see _cost_line_row.html).
        form.fields["DELETE"].widget.attrs.update({"x-ref": "del", "class": "sr-only"})


class TripTypeForm(StyledModelForm):
    new_required = forms.CharField(
        label="New required documents",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="One per line",
    )
    new_optional = forms.CharField(
        label="New optional documents",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="One per line",
    )

    class Meta:
        model = TripType
        fields = ["code", "name", "active"]

    CHOICES = [("", "Not used"), ("required", "Required"), ("optional", "Optional")]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = {}
        if self.instance.pk:
            self.fields["code"].disabled = True  # trips are matched on the code
            current = {
                td.document_id: "required" if td.required else "optional"
                for td in self.instance.type_documents.all()
            }
        self.documents = list(TripDocument.objects.all())
        for doc in self.documents:
            self.fields[f"doc_{doc.pk}"] = forms.ChoiceField(
                label=doc.name,
                choices=self.CHOICES,
                required=False,
                initial=current.get(doc.pk, ""),
            )
        self.style_widgets()

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()

    def document_fields(self):
        return [self[f"doc_{doc.pk}"] for doc in self.documents]

    def save(self, commit=True):
        trip_type = super().save(commit)
        wanted = {}
        for doc in self.documents:
            choice = self.cleaned_data.get(f"doc_{doc.pk}")
            if choice:
                wanted[doc.pk] = choice == "required"
        for field, required in (("new_required", True), ("new_optional", False)):
            for line in self.cleaned_data.get(field, "").splitlines():
                name = line.strip()
                if name:
                    doc, _ = TripDocument.objects.get_or_create(name=name)
                    wanted[doc.pk] = required
        existing = {td.document_id: td for td in trip_type.type_documents.all()}
        for doc_id, td in existing.items():
            if doc_id not in wanted:
                td.delete()
        next_order = max([td.sort_order for td in existing.values()], default=-1) + 1
        for doc_id, required in wanted.items():
            td = existing.get(doc_id)
            if td is None:
                TripTypeDocument.objects.create(
                    trip_type=trip_type,
                    document_id=doc_id,
                    required=required,
                    sort_order=next_order,
                )
                next_order += 1
            elif td.required != required:
                td.required = required
                td.save(update_fields=["required"])
        return trip_type


class CsvUploadForm(StyledForm, forms.Form):
    file = forms.FileField(label="CSV file")
    dry_run = forms.BooleanField(
        required=False, initial=True, label="Check only, do not save anything"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_widgets()


class LossAllowanceForm(StyledModelForm):
    class Meta:
        model = Product
        fields = ["loss_allowance_pct"]


class DocumentTypeForm(StyledModelForm):
    class Meta:
        model = DocumentType
        fields = ["name", "applies_to", "sort_order", "active"]
        labels = {"sort_order": "Sequence on checklist", "applies_to": "Checked for"}
