from functools import wraps

from django.http import HttpResponse
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache

ENROL_URL = "/tablet/enrol/"


def tablet_required(view):
    """Tablet screens need a registered device. There is no login step.

    Tablet pages are also never cached: swiping back must show the current state (a trip that has
    just been signed), not the page as it was when the tablet left it.
    """

    @never_cache
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if getattr(request, "tablet", None) is None:
            if request.headers.get("HX-Request"):
                return HttpResponse(status=401, headers={"HX-Redirect": ENROL_URL})
            return redirect(ENROL_URL)
        return view(request, *args, **kwargs)

    return wrapper
