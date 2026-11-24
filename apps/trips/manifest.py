"""Manifest number → trip type (SPEC.md section 4)."""

import re

from apps.catalog.models import TripType

PATTERN = re.compile(r"^([A-Z]+)(\d+)$")


class ManifestError(ValueError):
    """str(exc) is safe to show the ops officer."""


def normalise(text):
    return re.sub(r"\s+", "", text or "").upper()


def parse_manifest(text):
    """Return (normalised manifest number, TripType). The code is every letter before the digits,
    matched exactly: FL26506 is FL, never F."""
    number = normalise(text)
    if not number:
        raise ManifestError("Type the manifest number.")
    match = PATTERN.match(number)
    if not match:
        raise ManifestError("Manifest number is letters then digits, like F26795.")
    code = match.group(1)
    trip_type = TripType.objects.filter(code=code, active=True).first()
    if trip_type is None:
        raise ManifestError(f"Unknown trip type '{code}'. Ask the admin to add it in Settings.")
    return number, trip_type
