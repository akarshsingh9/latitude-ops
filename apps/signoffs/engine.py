import json

from django.apps import apps
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery

from apps.accounts import pins, specimens
from apps.accounts.models import Role

from .fingerprint import canonical_json, fingerprint
from .flows import FLOWS, PIN
from .models import FormVersion, SignOff, SignOffCancellation


class SignOffRefused(Exception):
    """A sign-off that breaks the rules. str(exc) is safe to show to the user."""


def get_flow(form_type):
    try:
        return FLOWS[form_type]
    except KeyError:
        raise SignOffRefused(f"No sign-off flow for '{form_type}'.") from None


def get_form(form_type, form_id):
    """The form instance for a flow, or None if the flow has no model yet or the row is missing."""
    flow = FLOWS.get(form_type)
    if flow is None or not flow.model_label:
        return None
    model = apps.get_model(flow.model_label)
    return model.objects.filter(pk=form_id).first()


def active_signoffs(form):
    """Sign-offs on the form's current version that haven't been cancelled."""
    return SignOff.objects.filter(
        form_type=form.FORM_TYPE, form_id=form.pk, form_version=form.version
    ).filter(cancellation__isnull=True)


def _step_signoffs(model, step):
    """Active sign-offs for `step` on the current version of the outer query's form."""
    return SignOff.objects.filter(
        form_type=model.FORM_TYPE,
        form_id=OuterRef("pk"),
        form_version=OuterRef("version"),
        step=step,
        cancellation__isnull=True,
    )


def step_signed(model, step):
    """Exists() for filtering a queryset of `model` on "this step has signed the current version".
    Lets queues be filtered in SQL instead of calling next_step() on every row."""
    return Exists(_step_signoffs(model, step))


def step_signed_at(model, step):
    """Subquery(): server time of that sign-off, or NULL. For annotating and ordering queues."""
    return Subquery(_step_signoffs(model, step).values("server_time")[:1])


def next_step(form):
    done = set(active_signoffs(form).values_list("step", flat=True)) | set(form.skipped_steps())
    return next((s for s in get_flow(form.FORM_TYPE).steps if s.name not in done), None)


def signoff_log(form):
    """Signed and cancelled events, oldest first. Deliberately has no fingerprint."""
    events = []
    signoffs = SignOff.objects.filter(form_type=form.FORM_TYPE, form_id=form.pk)
    for so in signoffs:
        events.append(
            {
                "type": "signed",
                "time": so.server_time,
                "version": so.form_version,
                "step": so.step,
                "signer_name": so.signer_name,
                "role": so.role,
                "method": so.method,
                "device": so.device_label,
            }
        )
    for cancel in SignOffCancellation.objects.filter(signoff__in=signoffs).select_related(
        "signoff"
    ):
        events.append(
            {
                "type": "cancelled",
                "time": cancel.server_time,
                "version": cancel.signoff.form_version,
                "step": cancel.signoff.step,
                "signer_name": cancel.signoff.signer_name,
                "role": cancel.signoff.role,
                "reason": cancel.reason,
            }
        )
    return sorted(events, key=lambda e: e["time"])


def sign(
    form,
    step_name,
    *,
    signer_user=None,
    pin=None,
    signer_name="",
    signature_png=None,
    tablet=None,
    device_label="",
):
    """Record one sign-off after checking every rule on the server. Returns the SignOff.

    PIN steps need signer_user + pin. Signature steps (drivers) need signer_name + a PNG.
    """
    flow = get_flow(form.FORM_TYPE)
    try:
        step = flow.step(step_name)
    except KeyError:
        raise SignOffRefused(f"Unknown step '{step_name}'.") from None

    if step.method == PIN:
        image = _check_pin_signer(step, signer_user, pin)
        name, role = signer_user.get_full_name() or signer_user.username, signer_user.role
    else:
        signer_name = form.signature_signer_name(step.name) or signer_name
        image = _check_driver_signature(signer_name, signature_png)
        name, role = signer_name.strip(), step.role

    with transaction.atomic():
        locked = type(form).objects.select_for_update().get(pk=form.pk)
        _check_order(locked, flow, step, signer_user)
        blocked = locked.signing_blocked(step.name)
        if blocked:
            raise SignOffRefused(blocked)
        sha = fingerprint(locked.canonical_content())
        FormVersion.objects.get_or_create(
            form_type=locked.FORM_TYPE,
            form_id=locked.pk,
            version=locked.version,
            defaults={"content": _json_safe(locked.canonical_content()), "content_sha256": sha},
        )
        signoff = SignOff.objects.create(
            form_type=locked.FORM_TYPE,
            form_id=locked.pk,
            form_version=locked.version,
            step=step.name,
            signer_user=signer_user if step.method == PIN else None,
            signer_name=name,
            role=role,
            method=step.method,
            tablet=tablet,
            device_label=device_label,
            content_sha256=sha,
            signature_image=image,
        )
        locked.after_signoff(signoff)
        return signoff


def _check_pin_signer(step, user, pin):
    if user is None or pin is None:
        raise SignOffRefused("Choose who is signing and enter the PIN.")
    if user.role != step.role:
        raise SignOffRefused(f"Only the {Role(step.role).label} can sign as {step.display}.")
    if not user.signature_specimen:
        raise SignOffRefused("No signature on file. Ask the admin to record one.")
    result = pins.verify_pin(user, pin)
    if result.locked:
        raise SignOffRefused("PIN locked. Ask the admin to reset it.")
    if not result.ok:
        left = result.attempts_left
        raise SignOffRefused(f"Wrong PIN · {left} {'try' if left == 1 else 'tries'} left")
    return bytes(user.signature_specimen)


def _check_driver_signature(name, png):
    if not (name or "").strip():
        raise SignOffRefused("Driver's name is missing.")
    try:
        return specimens.validate_png(png)
    except ValueError:
        raise SignOffRefused("Driver's signature is missing.") from None


def _check_order(form, flow, step, signer_user):
    done = {s.step: s for s in active_signoffs(form)}
    skipped = set(form.skipped_steps())
    if step.name in done:
        raise SignOffRefused(f"The {step.display} has already signed.")
    if step.name in skipped:
        raise SignOffRefused(f"The {step.display} doesn't sign this form.")
    for earlier in flow.steps[: flow.index(step.name)]:
        if earlier.name not in done and earlier.name not in skipped:
            raise SignOffRefused(f"The {earlier.display} must sign first.")
    if step.not_same_signer_as:
        earlier = done.get(step.not_same_signer_as)
        if earlier and signer_user and earlier.signer_user_id == signer_user.pk:
            raise SignOffRefused(f"You can't sign as {step.display} on your own form.")


def _json_safe(content):
    return json.loads(canonical_json(content))


def cancel_signoffs(form, reason):
    """Cancel every active sign-off on the form and start a new version (e.g. the manager sends a
    voucher back). Adds cancellation rows only: no sign-off is updated or deleted."""
    with transaction.atomic():
        locked = type(form).objects.select_for_update().get(pk=form.pk)
        signed = list(active_signoffs(locked))
        if not signed:
            return
        new_version = locked.version + 1
        SignOffCancellation.objects.bulk_create(
            SignOffCancellation(signoff=so, reason=reason[:200], new_version=new_version)
            for so in signed
        )
        type(form).objects.filter(pk=form.pk).update(version=new_version)
        form.version = new_version
