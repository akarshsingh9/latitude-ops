import base64
import binascii

from django.utils import timezone

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 200_000
DATA_URL_PREFIX = "data:image/png;base64,"


def validate_png(data):
    if not data or not bytes(data).startswith(PNG_MAGIC):
        raise ValueError("Signature must be a PNG image.")
    if len(data) > MAX_BYTES:
        raise ValueError("Signature image is too large.")
    return bytes(data)


def set_specimen(user, png_bytes):
    user.signature_specimen = validate_png(png_bytes)
    user.signature_specimen_set_at = timezone.now()
    user.save(update_fields=["signature_specimen", "signature_specimen_set_at"])


def png_from_data_url(data_url):
    """Raw PNG bytes from what signature_pad's toDataURL() produces."""
    if not (data_url or "").startswith(DATA_URL_PREFIX):
        raise ValueError("Signature must be a PNG image.")
    try:
        return base64.b64decode(data_url[len(DATA_URL_PREFIX) :], validate=True)
    except binascii.Error as exc:
        raise ValueError("Signature image is damaged.") from exc


def set_specimen_from_data_url(user, data_url):
    set_specimen(user, png_from_data_url(data_url))
