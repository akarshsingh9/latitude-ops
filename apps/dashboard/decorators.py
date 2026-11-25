from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

# Any signed-in dashboard user may view and edit Fleet and Settings: no role check on purpose.
# Users, tablets and PIN resets stay in the Django admin, which has its own staff check.
dashboard_login_required = login_required


def settings_delete_required(view):
    """Deleting a Settings value is for the ops manager and admin only (checked on the server;
    the buttons are also hidden from everyone else)."""

    @dashboard_login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.can_delete_settings:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
