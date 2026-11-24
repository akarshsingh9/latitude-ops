from apps.briefing.models import BriefingOverride
from apps.pettycash.models import Voucher
from apps.shortage.models import Shortage


def approvals(request):
    """The count on the Approvals tab. Shown to every signed-in dashboard user."""
    if not request.user.is_authenticated:
        return {}
    return {
        "approvals_count": len(BriefingOverride.open_requests())
        + len(Voucher.awaiting_approval())
        + len(Shortage.awaiting_manager())
    }
