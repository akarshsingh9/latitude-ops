from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts import pins
from apps.accounts.models import Role
from apps.briefing.models import BriefingOverride

from ..context import approvals as approvals_context
from ..decorators import dashboard_login_required


@dashboard_login_required
def approvals(request):
    """The manager's queue. Petty cash and shortage disputes join it in Stages 4 and 5."""
    return render(
        request, "dashboard/approvals/list.html", {"overrides": BriefingOverride.open_requests()}
    )


@dashboard_login_required
def badge(request):
    """Polled every 30 s by the nav so the count stays current."""
    return render(request, "dashboard/approvals/_badge.html", approvals_context(request))


def _can_decide(user):
    return user.role == Role.OPS_MANAGER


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
