import pytest

from apps.accounts import specimens
from apps.signoffs import engine
from apps.signoffs.engine import SignOffRefused

pytestmark = pytest.mark.django_db

OTHER_PNG = b"\x89PNG\r\n\x1a\n" + b"different"


def test_pin_signoff_stamps_a_copy_of_the_specimen(voucher, officer, png):
    so = engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    so.refresh_from_db()
    assert bytes(so.signature_image) == png


def test_changing_the_specimen_later_leaves_old_signoffs_alone(voucher, officer, png):
    so = engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    specimens.set_specimen(officer, OTHER_PNG)
    so.refresh_from_db()
    assert bytes(so.signature_image) == png


def test_no_specimen_means_no_pin_signoff(voucher, make_user):
    user = make_user("nospecimen", specimen=False)
    with pytest.raises(SignOffRefused, match="signature on file"):
        engine.sign(voucher, "prepared", signer_user=user, pin="1234")


def test_specimen_must_be_a_small_png(officer):
    with pytest.raises(ValueError):
        specimens.set_specimen(officer, b"GIF89a....")
    with pytest.raises(ValueError):
        specimens.set_specimen(officer, b"\x89PNG\r\n\x1a\n" + b"x" * 300_000)


def test_data_url_from_signature_pad_is_decoded(officer, png):
    import base64

    specimens.set_specimen_from_data_url(
        officer, "data:image/png;base64," + base64.b64encode(png).decode()
    )
    officer.refresh_from_db()
    assert bytes(officer.signature_specimen) == png
    with pytest.raises(ValueError):
        specimens.set_specimen_from_data_url(officer, "data:image/jpeg;base64,AAAA")
