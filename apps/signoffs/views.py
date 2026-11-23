from django.contrib.auth import get_user_model
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from . import engine
from .flows import PIN


@require_http_methods(["GET", "POST"])
def signoff_modal(request, form_type, form_id, step):
    """The "Signing as + PIN" modal. HTMX swaps it into #modal; on success the modal closes."""
    on_dashboard = request.user.is_authenticated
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
