from decimal import Decimal as D

import pytest

from apps.pettycash import payout


def test_lt111_payout_at_19_60():  # acceptance test 2
    b = payout.breakdown(D("1037.00"), D("1640.00"), payout.default_notes(D("1037.00")), D("19.60"))
    assert b.notes == D("1000")
    assert b.usd_balance == D("37.00")
    assert b.kwacha_for_balance == D("725")
    assert b.kwacha_paid == D("2365")


def test_lt056_payout_at_19_17():  # acceptance test 3
    b = payout.breakdown(D("1107"), D("1940"), payout.default_notes(D("1107")), D("19.17"))
    assert (b.notes, b.usd_balance, b.kwacha_for_balance, b.kwacha_paid) == (
        D("1100"),
        D("7"),
        D("134"),
        D("2074"),
    )


@pytest.mark.parametrize(
    "total, notes, balance",
    [("1051.00", "1000", "51.00"), ("999.00", "900", "99.00"), ("1100.00", "1100", "0.00")],
)
def test_default_notes_round_down_to_100(total, notes, balance):  # acceptance test 13
    assert payout.default_notes(D(total)) == D(notes)
    b = payout.breakdown(D(total), D("0"), D(notes), D("20"))
    assert b.usd_balance == D(balance)


def test_notes_cannot_exceed_total_or_be_negative():
    with pytest.raises(ValueError, match="more than"):
        payout.breakdown(D("1037"), D("0"), D("1100"), D("19.6"))
    with pytest.raises(ValueError):
        payout.breakdown(D("1037"), D("0"), D("-1"), D("19.6"))


def test_rate_must_be_positive():
    with pytest.raises(ValueError, match="Rate"):
        payout.breakdown(D("1037"), D("0"), D("1000"), D("0"))


def test_half_kwacha_rounds_up_and_results_are_decimal():
    b = payout.breakdown(D("10"), D("0"), D("0"), D("0.05"))  # 10 × 0.05 = 0.5
    assert b.kwacha_for_balance == D("1")
    assert all(isinstance(v, D) for v in (b.notes, b.usd_balance, b.kwacha_paid))


def test_no_usd_needs_no_rate():
    b = payout.breakdown(D("0"), D("300"), D("0"), None)
    assert b.kwacha_paid == D("300")
