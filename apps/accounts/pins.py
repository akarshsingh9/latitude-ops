import re
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import Argon2PasswordHasher
from django.db import transaction
from django.utils import timezone

MAX_ATTEMPTS = 5

# Built directly, not via get_hasher(): PINs are always Argon2, whatever PASSWORD_HASHERS says.
_hasher = Argon2PasswordHasher()


@dataclass(frozen=True)
class PinResult:
    ok: bool
    locked: bool = False
    attempts_left: int = MAX_ATTEMPTS


def set_pin(user, pin):
    if not re.fullmatch(r"\d{4}", pin or ""):
        raise ValueError("PIN must be exactly 4 digits.")
    user.pin_hash = _hasher.encode(pin, _hasher.salt())
    user.pin_failed_attempts = 0
    user.pin_locked_at = None
    user.save(update_fields=["pin_hash", "pin_failed_attempts", "pin_locked_at"])


def reset_pin_lock(user):
    user.pin_failed_attempts = 0
    user.pin_locked_at = None
    user.save(update_fields=["pin_failed_attempts", "pin_locked_at"])


def verify_pin(user, pin):
    """Check a PIN on the server and count failures.

    Runs in its own transaction with the user row locked, so a failed attempt is committed even
    if the caller then refuses the sign-off, and parallel guesses can't slip past the counter.
    """
    with transaction.atomic():
        locked_user = get_user_model().objects.select_for_update().get(pk=user.pk)
        if locked_user.pin_locked_at:
            return PinResult(ok=False, locked=True, attempts_left=0)
        if not locked_user.pin_hash:
            return PinResult(ok=False)
        if _hasher.verify(pin or "", locked_user.pin_hash):
            if locked_user.pin_failed_attempts:
                locked_user.pin_failed_attempts = 0
                locked_user.save(update_fields=["pin_failed_attempts"])
            return PinResult(ok=True)
        locked_user.pin_failed_attempts += 1
        if locked_user.pin_failed_attempts >= MAX_ATTEMPTS:
            locked_user.pin_locked_at = timezone.now()
        locked_user.save(update_fields=["pin_failed_attempts", "pin_locked_at"])
        is_locked = locked_user.pin_locked_at is not None
        return PinResult(
            ok=False,
            locked=is_locked,
            attempts_left=max(0, MAX_ATTEMPTS - locked_user.pin_failed_attempts),
        )
