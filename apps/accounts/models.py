from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    OPS_OFFICER = "ops_officer", "Ops officer"
    OPS_MANAGER = "ops_manager", "Ops manager"
    ADMIN = "admin", "Admin"


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=Role, blank=True)
    # Argon2 hash of the 4-digit sign-off PIN. Not the login password.
    pin_hash = models.CharField(max_length=255, blank=True)
    pin_failed_attempts = models.PositiveSmallIntegerField(default=0)
    pin_locked_at = models.DateTimeField(null=True, blank=True)
    # Handwritten signature drawn once at setup; copied onto each PIN sign-off.
    signature_specimen = models.BinaryField(null=True, blank=True)
    signature_specimen_set_at = models.DateTimeField(null=True, blank=True)

    @property
    def display_label(self):
        return f"{self.get_full_name() or self.username} · {self.get_role_display()}"


class Tablet(models.Model):
    """A registered tablet. It stays signed in as a device; people sign with a PIN."""

    code = models.CharField(max_length=20, unique=True)
    label = models.CharField(max_length=60, default="Ops desk tablet")
    enrolment_code_hash = models.CharField(max_length=64, blank=True)
    enrolment_expires_at = models.DateTimeField(null=True, blank=True)
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    enrolled_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return f"{self.label} · {self.code}"
