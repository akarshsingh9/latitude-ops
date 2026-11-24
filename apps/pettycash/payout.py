"""How a voucher's cash is paid out (SPEC.md section 6). Pure Decimal maths, no database."""

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

HUNDRED = Decimal("100")


@dataclass(frozen=True)
class Breakdown:
    usd_total: Decimal
    notes: Decimal  # USD paid in notes
    usd_balance: Decimal  # USD total - notes, paid in kwacha
    rate: Decimal | None  # ZMW per USD
    kwacha_for_balance: Decimal  # whole kwacha
    zmw_lines: Decimal
    kwacha_paid: Decimal  # zmw_lines + kwacha_for_balance


def default_notes(usd_total):
    """The USD total rounded down to the nearest $100. Never more than the total."""
    return (Decimal(usd_total) / HUNDRED).to_integral_value(ROUND_DOWN) * HUNDRED


def breakdown(usd_total, zmw_total, notes, rate):
    usd_total, zmw_total = Decimal(usd_total), Decimal(zmw_total)
    notes = Decimal(notes)
    if notes < 0:
        raise ValueError("USD notes can't be negative.")
    if notes > usd_total:
        raise ValueError("USD notes can't be more than the USD total.")
    balance = usd_total - notes
    if balance > 0:
        if rate is None or Decimal(rate) <= 0:
            raise ValueError("Rate must be more than zero.")
        kwacha = (balance * Decimal(rate)).quantize(Decimal("1"), ROUND_HALF_UP)
    else:
        kwacha = Decimal("0")
    return Breakdown(
        usd_total=usd_total,
        notes=notes,
        usd_balance=balance,
        rate=None if rate is None else Decimal(rate),
        kwacha_for_balance=kwacha,
        zmw_lines=zmw_total,
        kwacha_paid=zmw_total + kwacha,
    )
