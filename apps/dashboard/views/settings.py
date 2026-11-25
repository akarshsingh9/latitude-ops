from django.contrib import messages
from django.db import transaction
from django.forms import formset_factory, modelformset_factory
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog import services
from apps.catalog.models import (
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
    TripType,
)
from apps.fleet.models import DocumentType, Truck

from ..decorators import dashboard_login_required, settings_delete_required
from ..forms import (
    BaseCostLineFormSet,
    CostLineForm,
    CustomerForm,
    DocumentTypeForm,
    LoadingTerminalForm,
    LossAllowanceForm,
    OffloadPointForm,
    ProductForm,
    RouteForm,
    TripTypeForm,
)

CATALOG = {
    "customers": {"model": Customer, "form": CustomerForm, "title": "Customers", "one": "customer"},
    "loading-terminals": {
        "model": LoadingTerminal,
        "form": LoadingTerminalForm,
        "title": "Loading terminals",
        "one": "loading terminal",
    },
    "offload-points": {
        "model": OffloadPoint,
        "form": OffloadPointForm,
        "title": "Offload points",
        "one": "offload point",
    },
    "products": {"model": Product, "form": ProductForm, "title": "Products", "one": "product"},
}
# Everything the tablet can add to (Not listed? Add ...), for the to-confirm list.
PROVISIONAL = {"trucks": (Truck, "Trucks")}
PROVISIONAL.update({key: (c["model"], c["title"]) for key, c in CATALOG.items()})


def _catalog(slug):
    try:
        return CATALOG[slug]
    except KeyError:
        raise Http404("Unknown list") from None


@dashboard_login_required
def index(request):
    # Underscored keys so the template can look them up (to_confirm.offload_points).
    to_confirm = {
        slug.replace("-", "_"): m.objects.to_confirm().count()
        for slug, (m, _) in PROVISIONAL.items()
    }
    context = {
        "to_confirm": to_confirm,
        "to_confirm_total": sum(to_confirm.values()),
        "routes_to_check": Route.objects.filter(source=Route.Source.MYCA, active=True).count(),
    }
    return render(request, "dashboard/settings/index.html", context)


# ---- simple pick lists ---------------------------------------------------------------------


@dashboard_login_required
def catalog_list(request, slug):
    cfg = _catalog(slug)
    context = {"slug": slug, "cfg": cfg, "rows": cfg["model"].objects.live()}
    return render(request, "dashboard/settings/catalog_list.html", context)


@dashboard_login_required
def catalog_edit(request, slug, pk=None):
    cfg = _catalog(slug)
    instance = get_object_or_404(cfg["model"], pk=pk) if pk else None
    form = cfg["form"](request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("dashboard:catalog_list", slug=slug)
    verb = "Edit" if instance else "Add"
    context = {
        "form": form,
        "title": f"{verb} {cfg['one']}",
        "back_url": f"/dashboard/settings/lists/{slug}/",
        "back_label": cfg["title"],
    }
    return render(request, "dashboard/form.html", context)


# ---- deleting a value (ops manager and admin) ---------------------------------------------


def _delete(request, entry, label, hint=""):
    """Delete a Settings value nothing uses. Otherwise keep it and say what is using it."""
    name = str(entry)
    reason = services.delete_if_unused(entry)
    if reason:
        messages.error(request, f"Can't delete {label} {name}: {reason}.{hint}")
    else:
        messages.success(request, f"Deleted {name}.")


@settings_delete_required
@require_POST
def catalog_delete(request, slug, pk):
    cfg = _catalog(slug)
    _delete(request, get_object_or_404(cfg["model"].objects.live(), pk=pk), cfg["one"])
    return redirect("dashboard:catalog_list", slug=slug)


@settings_delete_required
@require_POST
def route_delete(request, pk):
    _delete(request, get_object_or_404(Route, pk=pk), "route")
    return redirect("dashboard:routes")


@settings_delete_required
@require_POST
def trip_type_delete(request, pk):
    hint = " Edit it and untick Active to stop using it."
    _delete(request, get_object_or_404(TripType, pk=pk), "trip type", hint)
    return redirect("dashboard:trip_types")


@settings_delete_required
@require_POST
def briefing_document_delete(request, pk):
    _delete(request, get_object_or_404(DocumentType, pk=pk), "briefing document")
    return redirect("dashboard:briefing_documents")


# ---- routes and cost templates -------------------------------------------------------------

CostLineFormSet = formset_factory(
    CostLineForm, formset=BaseCostLineFormSet, extra=0, can_delete=True
)
LINE_FIELDS = services.LINE_FIELDS


def _initial_lines(template):
    if template is None:
        return []
    return [{f: getattr(line, f) for f in LINE_FIELDS} for line in template.lines.all()]


@dashboard_login_required
def routes(request, pk=None):
    all_routes = Route.objects.all()
    route = get_object_or_404(Route, pk=pk) if pk else all_routes.first()
    formset = current = None
    saved_message = ""
    if route:
        current = route.current_template()
        if request.method == "POST":
            formset = CostLineFormSet(request.POST, prefix="lines")
            if formset.is_valid():
                lines = [
                    {f: form.cleaned_data[f] for f in LINE_FIELDS}
                    for form in formset
                    if form.cleaned_data and not form.cleaned_data.get("DELETE")
                ]
                template = services.save_new_version(route, lines, request.user)
                message = f"Saved as version {template.version}." if template else "No changes."
                request.session["route_saved"] = message
                return redirect("dashboard:route", pk=route.pk)
        else:
            formset = CostLineFormSet(initial=_initial_lines(current), prefix="lines")
            saved_message = request.session.pop("route_saved", "")
    context = {
        "routes": all_routes,
        "route": route,
        "current": current,
        "next_version": (current.version if current else 0) + 1,
        "formset": formset,
        "saved_message": saved_message,
    }
    return render(request, "dashboard/settings/routes.html", context)


@dashboard_login_required
def route_new(request):
    form = RouteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        route = form.save()
        return redirect("dashboard:route", pk=route.pk)
    context = {
        "form": form,
        "title": "New route",
        "back_url": "/dashboard/settings/routes/",
        "back_label": "Route cost templates",
    }
    return render(request, "dashboard/form.html", context)


# ---- trip types ----------------------------------------------------------------------------


@dashboard_login_required
def trip_types(request):
    summary = []
    for trip_type in TripType.objects.prefetch_related("type_documents__document"):
        docs = list(trip_type.type_documents.all())
        required = [d.document.name for d in docs if d.required]
        optional = [d.document.name for d in docs if not d.required]
        summary.append((trip_type, required, optional))
    return render(request, "dashboard/settings/trip_types.html", {"summary": summary})


@dashboard_login_required
def trip_type_edit(request, pk=None):
    instance = get_object_or_404(TripType, pk=pk) if pk else None
    form = TripTypeForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
        return redirect("dashboard:trip_types")
    context = {"form": form, "instance": instance}
    return render(request, "dashboard/settings/trip_type_form.html", context)


# ---- loss allowance and briefing documents -------------------------------------------------

LossFormSet = modelformset_factory(Product, form=LossAllowanceForm, extra=0)
DocumentTypeFormSet = modelformset_factory(DocumentType, form=DocumentTypeForm, extra=2)


@dashboard_login_required
def loss_allowance(request):
    formset = LossFormSet(request.POST or None, queryset=Product.objects.live())
    if request.method == "POST" and formset.is_valid():
        formset.save()
        return redirect("dashboard:settings")
    return render(request, "dashboard/settings/loss_allowance.html", {"formset": formset})


@dashboard_login_required
def briefing_documents(request):
    formset = DocumentTypeFormSet(request.POST or None, queryset=DocumentType.objects.all())
    if request.method == "POST" and formset.is_valid():
        formset.save()
        return redirect("dashboard:briefing_documents")
    return render(request, "dashboard/settings/briefing_documents.html", {"formset": formset})


# ---- provisional entries -------------------------------------------------------------------


@dashboard_login_required
def to_confirm(request):
    groups = []
    for slug, (model, title) in PROVISIONAL.items():
        pending = list(model.objects.to_confirm().select_related("created_on_tablet"))
        if pending:
            targets = list(model.objects.live().filter(is_provisional=False))
            groups.append({"slug": slug, "title": title, "pending": pending, "targets": targets})
    return render(request, "dashboard/settings/to_confirm.html", {"groups": groups})


def _pending(slug, pk):
    if slug not in PROVISIONAL:
        raise Http404("Unknown list")
    model = PROVISIONAL[slug][0]
    return model, get_object_or_404(model.objects.to_confirm(), pk=pk)


@require_POST
@dashboard_login_required
def confirm_entry(request, slug, pk):
    _, entry = _pending(slug, pk)
    services.confirm(entry, request.user)
    return redirect("dashboard:to_confirm")


@require_POST
@dashboard_login_required
def merge_entry(request, slug, pk):
    model, entry = _pending(slug, pk)
    target = get_object_or_404(model.objects.live(), pk=request.POST.get("target") or 0)
    try:
        services.merge(entry, target, request.user)
    except ValueError:
        raise Http404("Cannot merge those entries") from None
    return redirect("dashboard:to_confirm")
