from decimal import Decimal

from apps.shortage import calc


def test_lt111_shortage():
    # Acceptance test 4
    assert calc.loss(38669, 38484) == 185
    assert round(calc.allowance(38669, Decimal("0.3"))) == 116
    assert calc.chargeable(38669, 38484, Decimal("0.3")) == 69
    assert calc.deduction(69, Decimal("33.27")) == Decimal("2295.63")


def test_loss_inside_allowance_is_not_chargeable():
    assert calc.chargeable(38669, 38600, Decimal("0.3")) == 0


def test_gain_is_not_chargeable():
    assert calc.chargeable(38000, 38100, Decimal("0.3")) == 0


def test_chargeable_rounds_half_up_to_whole_litres():
    # loss 10.5 over a zero allowance
    assert calc.chargeable(Decimal("100.5"), Decimal("90"), Decimal("0")) == 11


def test_deduction_is_to_the_cent():
    assert calc.deduction(1, Decimal("33.275")) == Decimal("33.28")
