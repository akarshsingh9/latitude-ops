from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    """The names people see were changed (ops_manager is now "Ops Head", ops_officer is now "Ops
    Manager"), but the codes saved in the database were NOT. Sign-offs are insert-only, so an old
    sign-off keeps its code for good, and renaming the codes would make it read as the other role.
    In code and comments, "manager" still means the Ops Head role and "officer" the Ops Manager."""

    OPS_OFFICER = "ops_officer", "Ops Manager"
    OPS_MANAGER = "ops_manager", "Ops Head"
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
    def is_admin(self):
        """Admin-only areas (users, tablets): the Admin role, or a Django superuser."""
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def can_delete_settings(self):
        """Deleting a Settings value (route, customer, ...): Ops Head, admin or superuser."""
        return self.role == Role.OPS_MANAGER or self.is_admin

    def save(self, *args, **kwargs):
        # The Admin role is what opens the Django admin site (users, tablets, PIN resets).
        # Moving someone off the Admin role takes that access away again.
        if self.role == Role.ADMIN:
            self.is_staff = self.is_superuser = True
        elif self.pk:
            was_admin = type(self).objects.filter(pk=self.pk, role=Role.ADMIN).exists()
            if was_admin:
                self.is_staff = self.is_superuser = False
        super().save(*args, **kwargs)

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
