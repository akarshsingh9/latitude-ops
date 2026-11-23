from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.fleet import importing
from apps.fleet.models import Driver, Trailer, Truck

from ..decorators import dashboard_login_required
from ..forms import CsvUploadForm, DriverForm, TrailerForm, TruckForm

KINDS = {
    "trucks": {"model": Truck, "form": TruckForm, "one": "truck", "many": "Trucks"},
    "trailers": {"model": Trailer, "form": TrailerForm, "one": "trailer", "many": "Trailers"},
    "drivers": {"model": Driver, "form": DriverForm, "one": "driver", "many": "Drivers"},
}
IMPORTERS = {
    "trucks": importing.import_trucks,
    "trailers": importing.import_trailers,
    "drivers": importing.import_drivers,
}


def _config(kind):
    try:
        return KINDS[kind]
    except KeyError:
        raise Http404("Unknown fleet list") from None


def _rows(kind):
    if kind == "trucks":
        return Truck.objects.live()
    if kind == "trailers":
        return Trailer.objects.select_related("as_semi__link", "as_link__semi")
    return Driver.objects.all()


@dashboard_login_required
def fleet_list(request, kind):
    cfg = _config(kind)
    rows = _rows(kind)
    issue_count = rows.exclude(data_issue="").count()
    only_issues = request.GET.get("issues") == "1"
    q = request.GET.get("q", "").strip()
    if only_issues:
        rows = rows.exclude(data_issue="")
    if q:
        if kind == "drivers":
            rows = rows.filter(name__icontains=q)
        else:
            rows = rows.filter(Q(fleet_no__icontains=q) | Q(registration__icontains=q))
    context = {
        "kind": kind,
        "cfg": cfg,
        "rows": rows,
        "issue_count": issue_count,
        "only_issues": only_issues,
        "q": q,
        "tabs": [(k, c["many"], _rows(k).count()) for k, c in KINDS.items()],
    }
    template = "dashboard/fleet/list.html"
    if request.headers.get("HX-Request"):
        template += "#body"
    response = render(request, template, context)
    response["Vary"] = "HX-Request"  # the same URL gives a fragment to HTMX and a page otherwise
    return response


@dashboard_login_required
def fleet_edit(request, kind, pk=None):
    cfg = _config(kind)
    instance = get_object_or_404(cfg["model"], pk=pk) if pk else None
    form = cfg["form"](request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("dashboard:fleet_list", kind=kind)
    title = f"Edit {cfg['one']}" if instance else f"Add {cfg['one']}"
    return render(
        request,
        "dashboard/form.html",
        {
            "form": form,
            "title": title,
            "back_url": f"/dashboard/fleet/{kind}/",
            "back_label": cfg["many"],
            "nav": "fleet",
            "issue": instance.data_issue if instance else "",
        },
    )


@dashboard_login_required
def fleet_import(request, kind):
    cfg = _config(kind)
    form = CsvUploadForm(request.POST or None, request.FILES or None)
    report = None
    if request.method == "POST" and form.is_valid():
        try:
            data = importing.decode_csv(form.cleaned_data["file"].read())
            report = IMPORTERS[kind](data, dry_run=form.cleaned_data["dry_run"])
        except importing.CsvImportError as error:
            form.add_error("file", str(error))
    return render(
        request,
        "dashboard/fleet/import.html",
        {"form": form, "report": report, "kind": kind, "cfg": cfg},
    )
