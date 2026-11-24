from apps.briefing.models import BriefingOverride


def approvals(request):
    """The count on the Approvals tab. Shown to every signed-in dashboard user."""
    if not request.user.is_authenticated:
        return {}
    return {"approvals_count": len(BriefingOverride.open_requests())}
