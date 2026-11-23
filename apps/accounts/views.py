from django.conf import settings
from django.shortcuts import redirect, render

from . import devices


def enrol(request):
    error = ""
    if request.method == "POST":
        result = devices.enrol(request.POST.get("code", ""))
        if result:
            _, token = result
            response = redirect("/")
            response.set_cookie(
                devices.COOKIE,
                token,
                max_age=devices.COOKIE_MAX_AGE,
                httponly=True,
                secure=not settings.DEBUG,
                samesite="Lax",
            )
            return response
        error = "Code not recognised or expired. Ask the admin for a new one."
    return render(request, "accounts/enrol.html", {"error": error})
