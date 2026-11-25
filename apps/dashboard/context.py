from functools import cache

from apps.briefing.models import BriefingOverride
from apps.pettycash.models import Voucher
from apps.shortage.models import Shortage


def approvals_count():
    """Items in the manager's Approvals queue. A few fixed queries, however long the history."""
    return (
        len(BriefingOverride.open_requests())
        + Voucher.awaiting_approval_count()
        + Shortage.awaiting_manager_count()
    )


def approvals(request):
    """The count on the Approvals tab. Shown to every signed-in dashboard user.

    Passed as a callable, which the template calls only where it shows the badge, so HTMX
    partials (no nav) don't pay for it. Cached so a page that shows it twice counts once.
    """
    if not request.user.is_authenticated:
        return {}
    return {"approvals_count": cache(approvals_count)}
