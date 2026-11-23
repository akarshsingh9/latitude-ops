import pytest

from apps.accounts import pins
from apps.signoffs import engine
from apps.signoffs.engine import SignOffRefused

pytestmark = pytest.mark.django_db


def test_pin_is_hashed_with_argon2(officer):
    officer.refresh_from_db()
    assert officer.pin_hash.startswith("argon2$argon2id$")
    assert "1234" not in officer.pin_hash


@pytest.mark.parametrize("bad", ["123", "12345", "abcd", "12 4", ""])
def test_pin_must_be_four_digits(officer, bad):
    with pytest.raises(ValueError):
        pins.set_pin(officer, bad)


def test_five_wrong_pins_lock_the_user_and_admin_reset_unlocks(officer):
    # AT11
    for left in (4, 3, 2, 1):
        result = pins.verify_pin(officer, "0000")
        assert (result.ok, result.locked, result.attempts_left) == (False, False, left)
    result = pins.verify_pin(officer, "0000")
    assert (result.ok, result.locked) == (False, True)

    # Locked: even the right PIN is refused.
    assert pins.verify_pin(officer, "1234").ok is False
    officer.refresh_from_db()
    assert officer.pin_locked_at is not None

    pins.reset_pin_lock(officer)
    officer.refresh_from_db()
    assert officer.pin_locked_at is None
    assert officer.pin_failed_attempts == 0
    assert pins.verify_pin(officer, "1234").ok is True


def test_success_resets_the_counter(officer):
    pins.verify_pin(officer, "0000")
    pins.verify_pin(officer, "0000")
    assert pins.verify_pin(officer, "1234").ok is True
    officer.refresh_from_db()
    assert officer.pin_failed_attempts == 0


def test_user_without_a_pin_cannot_sign(make_user):
    user = make_user("nopin", pin=None)
    assert pins.verify_pin(user, "1234").ok is False


def test_failed_attempts_survive_a_refused_signoff(voucher, officer):
    with pytest.raises(SignOffRefused, match="3 tries left|4 tries left"):
        engine.sign(voucher, "prepared", signer_user=officer, pin="0000")
    officer.refresh_from_db()
    assert officer.pin_failed_attempts == 1
    assert engine.active_signoffs(voucher).count() == 0


def test_five_wrong_pins_through_the_engine_lock_the_signer(voucher, officer):
    for _ in range(5):
        with pytest.raises(SignOffRefused):
            engine.sign(voucher, "prepared", signer_user=officer, pin="0000")
    with pytest.raises(SignOffRefused, match="locked"):
        engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    pins.reset_pin_lock(officer)
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
