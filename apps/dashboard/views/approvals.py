from datetime import timedelta

from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts import pins
from apps.accounts.models import Role
from apps.briefing.models import BriefingOverride
from apps.pettycash.models import Voucher
from apps.shortage.models import Shortage
from apps.signoffs import engine
from apps.signoffs.models import SignOff

from ..context import approvals as approvals_context
from ..decorators import dashboard_login_required

DONE_DAYS = 30


def _name(user):
    return user.get_full_name() or user.username


def _waiting():
    """Everything waiting for the manager, oldest first."""
    items = []
    for voucher in Voucher.awaiting_approval():
        totals = voucher.totals()
        items.append(
            {
                "kind": "Petty cash",
                "url": reverse("dashboard:voucher", args=[voucher.pk]),
                "trip": voucher.trip,
                "summary": f"USD {totals['USD']:,.2f} + ZMW {totals['ZMW']:,.2f}",
                "detail": "Prepared by "
                + (voucher.prepared_signoff().signer_name if voucher.prepared_signoff() else ""),
                "time": voucher.prepared_at(),
            }
        )
    for o in BriefingOverride.open_requests():
        items.append(
            {
                "kind": "Briefing override",
                "url": reverse("dashboard:override", args=[o.pk]),
                "trip": o.briefing.trip,
                "summary": o.doc_name,
                "detail": o.reason,
                "time": o.requested_at,
            }
        )
    for sh in Shortage.awaiting_manager():
        items.append(
            {
                "kind": "Shortage dispute" if sh.disputed else "Shortage",
                "url": reverse("dashboard:shortage", args=[sh.pk]),
                "trip": sh.trip,
                "summary": f"{sh.chargeable:,} L · ZMW {sh.calculated_deduction:,.2f}",
                "detail": sh.dispute_reason if sh.disputed else "Driver accepted and signed",
                "time": sh.waiting_since(),
            }
        )
    return sorted(items, key=lambda i: i["time"])


def _done():
    since = timezone.now() - timedelta(days=DONE_DAYS)
    items = []
    approved = SignOff.objects.filter(
        form_type="pettycash", step="approved", server_time__gte=since
    ).order_by("-server_time")
    for so in approved:
        voucher = (
            Voucher.objects.select_related("trip__truck", "trip__driver")
            .filter(pk=so.form_id)
            .first()
        )
        if voucher is None:
            continue
        items.append(
            {
                "kind": "Petty cash",
                "url": reverse("dashboard:voucher", args=[voucher.pk]),
                "trip": voucher.trip,
                "summary": f"Approved by {so.signer_name}",
                "detail": "Cancelled (edited)" if hasattr(so, "cancellation") else "",
                "time": so.server_time,
            }
        )
    decided = BriefingOverride.objects.exclude(status=BriefingOverride.Status.PENDING).filter(
        decided_at__gte=since
    )
    for o in decided.select_related("briefing__trip__truck", "briefing__trip__driver"):
        items.append(
            {
                "kind": "Briefing override",
                "url": reverse("dashboard:override", args=[o.pk]),
                "trip": o.briefing.trip,
                "summary": f"{o.doc_name} · {o.get_status_display()}",
                "detail": o.decision_note,
                "time": o.decided_at,
            }
        )
    authorised = SignOff.objects.filter(
        form_type="shortage", step="authorised", server_time__gte=since
    ).order_by("-server_time")
    for so in authorised:
        sh = (
            Shortage.objects.select_related("trip__truck", "trip__driver")
            .filter(pk=so.form_id)
            .first()
        )
        if sh is None:
            continue
        items.append(
            {
                "kind": "Shortage",
                "url": reverse("dashboard:shortage", args=[sh.pk]),
                "trip": sh.trip,
                "summary": f"{sh.status} by {so.signer_name}",
                "detail": sh.resolution_note,
                "time": so.server_time,
            }
        )
    return sorted(items, key=lambda i: i["time"], reverse=True)


@dashboard_login_required
def approvals(request):
    """The manager queue: petty cash vouchers, briefing overrides, shortages (and disputes)."""
    tab = "done" if request.GET.get("tab") == "done" else "waiting"
    waiting = _waiting()
    return render(
        request,
        "dashboard/approvals/list.html",
        {
            "tab": tab,
            "waiting_count": len(waiting),
            "items": waiting if tab == "waiting" else _done(),
        },
    )


@dashboard_login_required
def badge(request):
    """Polled every 30 s by the nav so the count stays current."""
    return render(request, "dashboard/approvals/_badge.html", approvals_context(request))


def _can_decide(user):
    return user.role == Role.OPS_MANAGER


# --- petty cash vouchers -----------------------------------------------------------------------


def _flagged_lines(voucher):
    """The ticked lines, each marked "added" (not on the route template) or "optional" (a line the
    template leaves off by default, ticked on) so the manager can see what the officer changed."""
    optional = set()
    if voucher.template is not None:
        optional = {
            (line.name, line.currency)
            for line in voucher.template.lines.all()
            if not line.on_by_default
        }
    lines = [line for line in voucher.lines.all() if line.included]
    for line in lines:
        if not line.from_template:
            line.flag = "added"
        elif (line.name, line.currency) in optional:
            line.flag = "optional"
        else:
            line.flag = ""
    return lines


def _voucher_context(request, voucher, error=""):
    step = engine.next_step(voucher)
    done = {so.step: so for so in engine.active_signoffs(voucher)}
    briefing_signoffs = list(engine.active_signoffs(voucher.trip.briefing).order_by("server_time"))
    return {
        "voucher": voucher,
        "trip": voucher.trip,
        "lines": _flagged_lines(voucher),
        "totals": voucher.totals(),
        "breakdown": voucher.breakdown(),
        "prepared": done.get("prepared"),
        "briefing_signoffs": briefing_signoffs,
        "approved": done.get("approved"),
        "open": step is not None and step.name == "approved",
        "can_decide": _can_decide(request.user),
        "error": error,
    }


def _voucher_page(request, voucher, error="", status=200):
    return render(
        request,
        "dashboard/approvals/voucher.html",
        _voucher_context(request, voucher, error),
        status=status,
    )


@dashboard_login_required
def voucher_detail(request, pk):
    voucher = get_object_or_404(
        Voucher.objects.select_related("trip__truck", "trip__driver", "trip__route"), pk=pk
    )
    return _voucher_page(request, voucher)


@dashboard_login_required
@require_POST
def voucher_decide(request, pk):
    voucher = get_object_or_404(
        Voucher.objects.select_related("trip__truck", "trip__driver", "trip__route"), pk=pk
    )
    if not _can_decide(request.user):
        return _voucher_page(request, voucher, "Only the ops manager can decide this.", 403)
    step = engine.next_step(voucher)
    if step is None or step.name != "approved":
        return _voucher_page(request, voucher, "This voucher is no longer waiting.", 409)

    if request.POST.get("action") == "send_back":
        reason = request.POST.get("note", "").strip()
        if not reason:
            return _voucher_page(request, voucher, "Give a reason.", 400)
        voucher.send_back(request.user, reason[:300])
    else:
        try:
            engine.sign(
                voucher,
                "approved",
                signer_user=request.user,
                pin=request.POST.get("pin", ""),
                device_label="Dashboard",
            )
        except engine.SignOffRefused as refusal:
            return _voucher_page(request, voucher, str(refusal), 400)
    return redirect("dashboard:approvals")


# --- briefing overrides ------------------------------------------------------------------------


@dashboard_login_required
def override_detail(request, pk):
    override = get_object_or_404(
        BriefingOverride.objects.select_related("briefing__trip__truck", "briefing__trip__driver"),
        pk=pk,
    )
    return render(request, "dashboard/approvals/override.html", _context(request, override))


def _context(request, override, error=""):
    return {
        "override": override,
        "trip": override.briefing.trip,
        "open": override.status == BriefingOverride.Status.PENDING and override.still_expired,
        "can_decide": _can_decide(request.user),
        "error": error,
    }


@dashboard_login_required
@require_POST
def override_decide(request, pk):
    override = get_object_or_404(BriefingOverride.objects.select_related("briefing__trip"), pk=pk)
    ctx = _context(request, override)
    if not ctx["can_decide"]:
        return render(
            request,
            "dashboard/approvals/override.html",
            _context(request, override, "Only the ops manager can decide this."),
            status=403,
        )
    if not ctx["open"]:
        return render(
            request,
            "dashboard/approvals/override.html",
            _context(request, override, "This request is no longer open."),
            status=409,
        )

    if request.POST.get("action") == "send_back":
        note = request.POST.get("note", "").strip()
        if not note:
            return render(
                request,
                "dashboard/approvals/override.html",
                _context(request, override, "Give a reason."),
            )
        override.status = BriefingOverride.Status.REFUSED
        override.decision_note = note[:300]
    else:
        result = pins.verify_pin(request.user, request.POST.get("pin", ""))
        if result.locked:
            error = "PIN locked. Ask the admin to reset it."
        elif not result.ok:
            error = f"Wrong PIN · {result.attempts_left} tries left"
        else:
            error = ""
        if error:
            return render(
                request, "dashboard/approvals/override.html", _context(request, override, error)
            )
        override.status = BriefingOverride.Status.APPROVED
    override.decided_by = request.user  # the manager's own account, never the officer's
    override.decided_at = timezone.now()
    override.save()
    return redirect("dashboard:approvals")


# --- shortages and disputes --------------------------------------------------------------------


def _shortage_context(request, shortage, error=""):
    step = engine.next_step(shortage)
    return {
        "shortage": shortage,
        "trip": shortage.trip,
        "declaration": shortage.declaration_text() if shortage.chargeable else "",
        "driver_signoff": engine.active_signoffs(shortage).filter(step="driver").first(),
        "authorised": engine.active_signoffs(shortage).filter(step="authorised").first(),
        "open": step is not None and step.name == "authorised",
        "can_decide": _can_decide(request.user),
        "error": error,
    }


def _shortage_page(request, shortage, error="", status=200):
    return render(
        request,
        "dashboard/approvals/shortage.html",
        _shortage_context(request, shortage, error),
        status=status,
    )


def _get_shortage(pk):
    return get_object_or_404(
        Shortage.objects.select_related(
            "trip__truck", "trip__driver", "trip__product", "trip__offload_point"
        ),
        pk=pk,
    )


@dashboard_login_required
def shortage_detail(request, pk):
    return _shortage_page(request, _get_shortage(pk))


@dashboard_login_required
@require_POST
def shortage_decide(request, pk):
    """Authorise a shortage the driver signed, or uphold / waive one the driver disputed."""
    shortage = _get_shortage(pk)
    if not _can_decide(request.user):
        return _shortage_page(request, shortage, "Only the ops manager can decide this.", 403)
    step = engine.next_step(shortage)
    if step is None or step.name != "authorised":
        return _shortage_page(request, shortage, "This shortage is no longer waiting.", 409)
    pin = request.POST.get("pin", "")
    try:
        if shortage.disputed:
            action = request.POST.get("action")
            if action not in (Shortage.UPHELD, Shortage.WAIVED):
                return _shortage_page(request, shortage, "Choose uphold or waive.", 400)
            shortage.resolve(request.user, action, request.POST.get("note", ""), pin)
        else:
            engine.sign(
                shortage, "authorised", signer_user=request.user, pin=pin, device_label="Dashboard"
            )
    except engine.SignOffRefused as refusal:
        shortage = _get_shortage(pk)  # a refused PIN leaves nothing behind
        return _shortage_page(request, shortage, str(refusal), 400)
    return redirect("dashboard:approvals")
