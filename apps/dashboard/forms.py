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
from apps.fleet.models import Driver, Trailer, Truck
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
    class Meta:
        model = Trailer
        fields = ["fleet_no", "registration", "status"]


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
