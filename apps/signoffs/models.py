from django.conf import settings
from django.db import models, transaction
from django.db.models import DateTimeField, Func

from apps.accounts.models import Role

from .fingerprint import fingerprint


def _server_clock():
    # The database's wall clock, never the tablet's. clock_timestamp() (not now()) so rows
    # written in one transaction still sort in the order they were signed.
    return Func(function="clock_timestamp", output_field=DateTimeField())


class SignOff(models.Model):
    """One signature on one version of one form. Insert-only: a Postgres trigger blocks
    UPDATE and DELETE. A signature is cancelled by adding a SignOffCancellation row."""

    class Method(models.TextChoices):
        PIN = "pin", "PIN"
        SIGNATURE = "signature", "Signature"

    form_type = models.CharField(max_length=40)
    form_id = models.PositiveBigIntegerField()
    form_version = models.PositiveIntegerField()
    step = models.CharField(max_length=40)
    # Null for drivers, who have no account; their name is typed from the trip.
    signer_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    signer_name = models.CharField(max_length=200)
    role = models.CharField(max_length=20)
    method = models.CharField(max_length=10, choices=Method)
    tablet = models.ForeignKey(
        "accounts.Tablet", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    device_label = models.CharField(max_length=100, blank=True)
    server_time = models.DateTimeField(db_default=_server_clock())
    content_sha256 = models.CharField(max_length=64)
    # Driver's stylus signature, or a copy of the signer's specimen for PIN steps.
    signature_image = models.BinaryField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["form_type", "form_id", "form_version", "step"], name="one_signoff_per_step"
            )
        ]
        indexes = [models.Index(fields=["form_type", "form_id"])]

    def __str__(self):
        return f"{self.form_type}#{self.form_id} v{self.form_version} {self.step}"

    @property
    def role_label(self):
        """The role as people read it ("Ops Head"), also for rows saved before a rename."""
        try:
            return Role(self.role).label
        except ValueError:  # "driver" and anything else that is not an account role
            return self.role.replace("_", " ").capitalize()


class SignOffCancellation(models.Model):
    """Marks a sign-off as no longer valid (its form was edited). Insert-only."""

    signoff = models.OneToOneField(SignOff, on_delete=models.PROTECT, related_name="cancellation")
    reason = models.CharField(max_length=200)
    new_version = models.PositiveIntegerField()
    server_time = models.DateTimeField(db_default=_server_clock())

    def __str__(self):
        return f"Cancelled: {self.signoff}"


class FormVersion(models.Model):
    """Snapshot of a form's content when a version was first signed. Insert-only."""

    form_type = models.CharField(max_length=40)
    form_id = models.PositiveBigIntegerField()
    version = models.PositiveIntegerField()
    content = models.JSONField()
    content_sha256 = models.CharField(max_length=64)
    server_time = models.DateTimeField(db_default=_server_clock())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["form_type", "form_id", "version"], name="one_snapshot_per_version"
            )
        ]

    def __str__(self):
        return f"{self.form_type}#{self.form_id} v{self.version}"


class SignableForm(models.Model):
    """Base for every form that gets signed (briefing, petty cash, shortage, ...).

    Subclasses set FORM_TYPE and implement canonical_content(): everything a signer is
    vouching for. Saving a changed form that already has active sign-offs bumps `version`,
    which cancels them. Children saved on their own (voucher lines) must go through the
    parent's save() for this to see the change.
    """

    FORM_TYPE = ""

    version = models.PositiveIntegerField(default=1)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self._cancel_signoffs_if_edited() and kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "version"}
            super().save(*args, **kwargs)

    def canonical_content(self):
        raise NotImplementedError

    def signoff_summary(self):
        return str(self)

    def signing_blocked(self, step_name):
        """A reason this step can't be signed yet ("" = fine). Checked by engine.sign()."""
        return ""

    def after_signoff(self, signoff):
        """Called inside engine.sign()'s transaction once the sign-off row exists."""

    def skipped_steps(self):
        """Steps that don't need signing right now."""
        return set()

    def signature_signer_name(self, step_name):
        """Name printed for a drawn-signature step (the driver), taken from the form, not typed."""
        return ""

    def _cancel_signoffs_if_edited(self):
        if self._state.adding:
            return False
        signed = list(
            SignOff.objects.filter(
                form_type=self.FORM_TYPE, form_id=self.pk, form_version=self.version
            ).filter(cancellation__isnull=True)
        )
        if not signed or fingerprint(self.canonical_content()) == signed[0].content_sha256:
            return False
        old_version, self.version = self.version, self.version + 1
        SignOffCancellation.objects.bulk_create(
            SignOffCancellation(
                signoff=so,
                reason=f"Edited (v{old_version} → v{self.version})",
                new_version=self.version,
            )
            for so in signed
        )
        return True
