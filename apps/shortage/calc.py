"""Shortage arithmetic (SPEC.md section 9). Decimal only; whole litres, cents on money."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def loss(loaded, offloaded):
    return Decimal(loaded) - Decimal(offloaded)


def allowance(loaded, pct):
    """Litres allowed to be lost: loaded x allowance % (0.3 means 0.3%). Not rounded."""
    return Decimal(loaded) * Decimal(pct) / Decimal(100)


def chargeable(loaded, offloaded, pct):
    """max(0, loss - allowance), rounded to whole litres."""
    over = loss(loaded, offloaded) - allowance(loaded, pct)
    return max(Decimal(0), over).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def deduction(litres, rate):
    return (Decimal(litres) * Decimal(rate)).quantize(CENT, rounding=ROUND_HALF_UP)
