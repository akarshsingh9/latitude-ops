from django.contrib.auth import get_user_model
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from apps.accounts import specimens

from . import engine
from .flows import PIN, SIGNATURE


@require_http_methods(["GET", "POST"])
def signoff_modal(request, form_type, form_id, step):
    """The "Signing as + PIN" modal. HTMX swaps it into #modal; on success the modal closes."""
    # A registered tablet always signs by picking a name + PIN, even if the same browser is also
    # logged in to the dashboard (as in development). Only a non-tablet browser signs as itself.
    on_dashboard = request.tablet is None and request.user.is_authenticated
    if not on_dashboard and request.tablet is None:
        return HttpResponse(status=403)

    flow = engine.FLOWS.get(form_type)
    form = engine.get_form(form_type, form_id)
    if flow is None or form is None:
        raise Http404
    try:
        flow_step = flow.step(step)
    except KeyError:
        raise Http404 from None
    if flow_step.method != PIN:
        raise Http404  # signature steps have their own screen

    # On the dashboard you sign as yourself; on the tablet you pick from the ops staff.
    signers = None
    if not on_dashboard:
        signers = (
            get_user_model()
            .objects.filter(is_active=True, role=flow_step.role)
            .exclude(pin_hash="")
            .exclude(signature_specimen=None)
            .order_by("first_name", "username")
        )

    error = ""
    if request.method == "POST":
        signer = request.user if on_dashboard else _pick(signers, request.POST.get("signer"))
        try:
            engine.sign(
                form,
                step,
                signer_user=signer,
                pin=request.POST.get("pin", ""),
                tablet=None if on_dashboard else request.tablet,
                device_label="Dashboard" if on_dashboard else request.tablet.display_name,
            )
        except engine.SignOffRefused as refusal:
            error = str(refusal)
        else:
            return HttpResponse("", headers={"HX-Trigger": "signoff-done"})

    return render(
        request,
        "signoffs/_pin_modal.html",
        {
            "step": flow_step,
            "summary": form.signoff_summary(),
            "signers": signers,
            "signer": request.user if on_dashboard else None,
            "error": error,
            "selected": request.POST.get("signer", ""),
        },
    )


def _pick(signers, pk):
    try:
        return signers.filter(pk=int(pk)).first()
    except TypeError, ValueError:
        return None


@require_http_methods(["GET", "POST"])
def signature_modal(request, form_type, form_id, step):
    """Full-screen modal where the driver draws a signature on the tablet (also the payout)."""
    if request.tablet is None:
        return HttpResponse(status=403)
    flow = engine.FLOWS.get(form_type)
    form = engine.get_form(form_type, form_id)
    if flow is None or form is None:
        raise Http404
    try:
        flow_step = flow.step(step)
    except KeyError:
        raise Http404 from None
    if flow_step.method != SIGNATURE:
        raise Http404

    error = ""
    if request.method == "POST":
        try:
            png = specimens.png_from_data_url(request.POST.get("signature", ""))
            engine.sign(
                form,
                step,
                signature_png=png,
                tablet=request.tablet,
                device_label=request.tablet.display_name,
            )
        except ValueError:
            error = "Driver's signature is missing."
        except engine.SignOffRefused as refusal:
            error = str(refusal)
        else:
            return HttpResponse("", headers={"HX-Trigger": "signoff-done"})

    return render(
        request,
        "signoffs/_signature_modal.html",
        {
            "step": flow_step,
            "summary": form.signoff_summary(),
            "name": form.signature_signer_name(step),
            "error": error,
        },
    )
