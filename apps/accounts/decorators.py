from functools import wraps

from django.http import HttpResponse
from django.shortcuts import redirect

ENROL_URL = "/tablet/enrol/"


def tablet_required(view):
    """Tablet screens need a registered device. There is no login step."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if getattr(request, "tablet", None) is None:
            if request.headers.get("HX-Request"):
                return HttpResponse(status=401, headers={"HX-Redirect": ENROL_URL})
            return redirect(ENROL_URL)
        return view(request, *args, **kwargs)

    return wrapper
