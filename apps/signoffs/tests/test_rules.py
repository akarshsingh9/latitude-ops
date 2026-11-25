from decimal import Decimal

import pytest

from apps.signoffs import engine
from apps.signoffs.engine import SignOffRefused
from tests.signable.models import DemoVoucher

pytestmark = pytest.mark.django_db


def prepare(voucher, officer):
    return engine.sign(voucher, "prepared", signer_user=officer, pin="1234")


def test_full_petty_cash_order_succeeds(voucher, officer, manager, png):
    prepare(voucher, officer)
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    engine.sign(voucher, "paid_driver", signer_name="Morrice Chilunga", signature_png=png)
    engine.sign(voucher, "paid_officer", signer_user=officer, pin="1234")
    assert engine.next_step(voucher) is None


def test_preparer_cannot_approve_own_voucher(officer, manager):
    # AT6. The petty cash flow already limits approval to the ops manager role; this flow lets a
    # manager prepare too, so only the not-same-signer rule stands between them and approval.
    voucher = DemoVoucher.objects.create(usd_total=Decimal("10.00"), flow="demo_manager_prepares")
    engine.sign(voucher, "prepared", signer_user=manager, pin="1234")
    with pytest.raises(SignOffRefused, match="own"):
        engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    assert engine.next_step(voucher).name == "approved"


def test_officer_cannot_approve(voucher, officer):
    prepare(voucher, officer)
    with pytest.raises(SignOffRefused, match="Ops Head"):
        engine.sign(voucher, "approved", signer_user=officer, pin="1234")


def test_payout_before_approval_is_refused(voucher, officer, png):
    prepare(voucher, officer)
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "paid_driver", signer_name="Driver", signature_png=png)
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "paid_officer", signer_user=officer, pin="1234")
    assert engine.next_step(voucher).name == "approved"


def test_steps_cannot_be_skipped(voucher, manager):
    with pytest.raises(SignOffRefused, match="first"):
        engine.sign(voucher, "approved", signer_user=manager, pin="1234")


def test_step_cannot_be_signed_twice(voucher, officer):
    prepare(voucher, officer)
    with pytest.raises(SignOffRefused, match="already"):
        prepare(voucher, officer)


def test_unknown_step_is_refused(voucher, officer):
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "nonsense", signer_user=officer, pin="1234")


def test_signature_step_needs_a_signature_and_a_name(voucher, officer, manager, png):
    prepare(voucher, officer)
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "paid_driver", signer_name="Driver")
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "paid_driver", signature_png=png)
    with pytest.raises(SignOffRefused):
        engine.sign(voucher, "paid_driver", signer_name="Driver", signature_png=b"not a png")


def test_signoff_records_who_when_where(voucher, officer, tablet):
    so = engine.sign(
        voucher, "prepared", signer_user=officer, pin="1234", tablet=tablet,
        device_label="Ops desk tablet · TAB-01",
    )  # fmt: skip
    so.refresh_from_db()
    assert (so.signer_user, so.role, so.method) == (officer, "ops_officer", "pin")
    assert so.tablet == tablet
    assert so.device_label == "Ops desk tablet · TAB-01"
    assert so.server_time is not None
    assert len(so.content_sha256) == 64
