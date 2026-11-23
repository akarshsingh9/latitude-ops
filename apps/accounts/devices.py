import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Tablet

COOKIE = "latitude_device"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365 * 10
# No 0/O/1/I/L: the code is read off a screen and typed on the tablet.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
CODE_VALID_FOR = timedelta(hours=24)
LAST_SEEN_EVERY = timedelta(minutes=1)


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def new_enrolment_code(tablet):
    """Issue a fresh one-time code. Returns the plain code; only its hash is stored."""
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    tablet.enrolment_code_hash = _hash(code)
    tablet.enrolment_expires_at = timezone.now() + CODE_VALID_FOR
    tablet.save(update_fields=["enrolment_code_hash", "enrolment_expires_at"])
    return code


def create_tablet(code, label="Ops desk tablet"):
    tablet = Tablet.objects.create(code=code, label=label)
    return tablet, new_enrolment_code(tablet)


def enrol(code):
    """Swap a valid one-time code for a device token. Returns (tablet, token) or None."""
    with transaction.atomic():
        tablet = (
            Tablet.objects.select_for_update()
            .filter(
                enrolment_code_hash=_hash((code or "").strip().upper()),
                enrolment_expires_at__gt=timezone.now(),
                revoked_at__isnull=True,
            )
            .first()
        )
        if tablet is None:
            return None
        token = secrets.token_urlsafe(32)
        tablet.token_hash = _hash(token)
        tablet.enrolment_code_hash = ""
        tablet.enrolment_expires_at = None
        tablet.enrolled_at = timezone.now()
        tablet.save()
        return tablet, token


def tablet_for_token(token):
    return Tablet.objects.filter(
        token_hash=_hash(token), enrolled_at__isnull=False, revoked_at__isnull=True
    ).first()


def touch(tablet):
    now = timezone.now()
    if tablet.last_seen_at is None or now - tablet.last_seen_at > LAST_SEEN_EVERY:
        Tablet.objects.filter(pk=tablet.pk).update(last_seen_at=now)
        tablet.last_seen_at = now
