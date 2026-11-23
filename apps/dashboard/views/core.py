from django.contrib.auth import logout
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..decorators import dashboard_login_required


@dashboard_login_required
def home(request):
    return render(request, "dashboard/home.html")


@dashboard_login_required
def placeholder(request, title):
    # Trips arrive in Stage 3 and Approvals in Stage 4.
    return render(request, "dashboard/placeholder.html", {"title": title})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("dashboard:login")
