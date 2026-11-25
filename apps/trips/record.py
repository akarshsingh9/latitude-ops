"""Read-only assembly of everything on a trip record.

Shared by the dashboard page, the PDFs and the CSV export, so they never disagree. Nothing here
writes, and nothing exposes a sign-off fingerprint.
"""

from dataclasses import dataclass

from django.core.exceptions import ObjectDoesNotExist

from apps.briefing.models import BriefingOverride
from apps.signoffs import engine
from apps.signoffs.models import SignOff


@dataclass(frozen=True)
class FormKind:
    slug: str  # used in URLs and file names
    label: str
    related_name: str  # Trip -> form
    form_type: str  # SignOff.form_type
    pdf_template: str


FORMS = (
    FormKind("briefing", "Briefing", "briefing", "briefing", "pdf/briefing.html"),
    FormKind("petty-cash", "Petty cash", "voucher", "pettycash", "pdf/pettycash.html"),
    FormKind("shortage", "Shortage", "shortage", "shortage", "pdf/shortage.html"),
    FormKind("documents-returned", "Documents", "docsreturn", "docsreturn", "pdf/docsreturn.html"),
)
BY_SLUG = {kind.slug: kind for kind in FORMS}

STEP_LABELS = {
    "briefing": {"officer": "Ops sign-off", "driver": "Driver"},
    "pettycash": {
        "prepared": "Prepared",
        "approved": "Approved",
        "paid_driver": "Received",
        "paid_officer": "Paid out",
    },
    "shortage": {"driver": "Driver accepts", "authorised": "Authorised"},
    "docsreturn": {"officer": "Closed"},
}
METHODS = {"pin": "PIN", "signature": "Drawn signature"}


def get_form(trip, kind):
    try:
        return getattr(trip, kind.related_name)
    except ObjectDoesNotExist:
        return None


def is_fully_signed(form):
    """Every step has signed (or is skipped) and at least one sign-off is on the current version."""
    return engine.active_signoffs(form).exists() and engine.next_step(form) is None


def pdf_filename(trip, kind, form):
    if kind.slug == "petty-cash" and form is not None:
        return f"{trip.manifest_no}-petty-cash-{form.number}.pdf"
    return f"{trip.manifest_no}-{kind.slug}.pdf"


def trip_forms(trip):
    """[{slug, label, form, signed, filename}] in paper order, whether or not each form exists."""
    rows = []
    for kind in FORMS:
        form = get_form(trip, kind)
        rows.append(
            {
                "slug": kind.slug,
                "label": kind.label,
                "form": form,
                "signed": form is not None and is_fully_signed(form),
                "filename": pdf_filename(trip, kind, form),
            }
        )
    return rows


def step_label(form_type, step, form=None):
    if form_type == "shortage" and step == "authorised" and form is not None:
        if form.resolution == form.WAIVED:
            return "Waived"
        if form.resolution == form.UPHELD:
            return "Upheld"
    return STEP_LABELS.get(form_type, {}).get(step, step.replace("_", " ").capitalize())


def signoff_rows(trip):
    """One row per sign-off on any of the trip's forms (cancelled ones too), plus the manager's
    briefing override decisions, oldest first."""
    rows = []
    forms = {}
    for kind in FORMS:
        form = get_form(trip, kind)
        if form is not None:
            forms[kind.form_type] = (kind, form)
    for kind, form in forms.values():
        signoffs = list(
            SignOff.objects.filter(form_type=kind.form_type, form_id=form.pk)
            .select_related("cancellation")
            .order_by("server_time")
        )
        versions = {so.form_version for so in signoffs}
        for so in signoffs:
            label = step_label(kind.form_type, so.step, form)
            cancel = getattr(so, "cancellation", None)
            if len(versions) > 1 or cancel is not None:
                label = f"{label} (v{so.form_version})"
            rows.append(
                {
                    "time": so.server_time,
                    "form": kind.label,
                    "step_label": label,
                    "name": so.signer_name,
                    "role": so.role_label,
                    "method": METHODS.get(so.method, so.method),
                    "device": so.device_label,
                    "status": "cancelled" if cancel else "valid",
                    "cancel_reason": cancel.reason if cancel else "",
                    "cancel_time": cancel.server_time if cancel else None,
                }
            )
    briefing = forms.get("briefing")
    if briefing is not None:
        decided = BriefingOverride.objects.filter(
            briefing=briefing[1], decided_at__isnull=False
        ).select_related("decided_by")
        for o in decided:
            rows.append(
                {
                    "time": o.decided_at,
                    "form": "Briefing",
                    "step_label": f"Override {o.get_status_display().lower()}: {o.doc_name}",
                    "name": o.decided_by.get_full_name() or o.decided_by.username,
                    "role": o.decided_by.get_role_display(),
                    "method": "PIN",
                    "device": "Dashboard",
                    "status": "valid",
                    "cancel_reason": "",
                    "cancel_time": None,
                }
            )
    return sorted(rows, key=lambda r: r["time"])


def summary(trip):
    """The figures on the record's header card. Missing forms give None."""
    voucher = get_form(trip, BY_SLUG["petty-cash"])
    shortage = get_form(trip, BY_SLUG["shortage"])
    docs = get_form(trip, BY_SLUG["documents-returned"])
    return {
        "advance": voucher.totals() if voucher else None,
        "paid_out": voucher.breakdown() if voucher and voucher.is_paid else None,
        "shortage": shortage,
        "docs": docs.received_count() if docs else None,
    }
