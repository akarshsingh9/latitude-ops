"""Every change to a voucher goes through here, so the voucher is always saved afterwards and a
changed form cancels its sign-offs (SPEC.md section 11). A paid voucher is read-only."""

from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.catalog.models import CostLine

from . import payout
from .models import VoucherLine


class VoucherError(Exception):
    """A change that can't be made. str(exc) is safe to show."""


def parse_decimal(text, *, what, places=2, maximum=Decimal("99999999")):
    text = (text or "").replace(",", "").strip()
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise VoucherError(f"{what} must be a number.") from None
    if not value.is_finite() or value < 0 or value > maximum:
        raise VoucherError(f"{what} is out of range.")
    return value.quantize(Decimal(1).scaleb(-places))


def _editable(voucher):
    if voucher.is_locked:
        raise VoucherError("This voucher is paid out and can't be changed.")


def _line(voucher, line_id):
    try:
        return voucher.lines.get(pk=line_id)
    except VoucherLine.DoesNotExist, ValueError, TypeError:
        raise VoucherError("That line no longer exists.") from None


@transaction.atomic
def update_line(voucher, line_id, *, included=None, amount=None, quantity=None):
    _editable(voucher)
    line = _line(voucher, line_id)
    if included is not None:
        line.included = included
    if quantity is not None and line.is_rated:
        line.quantity = parse_decimal(quantity, what="Quantity", maximum=Decimal("99999"))
        line.recalculate()
    if amount is not None and not line.is_rated:
        line.amount = parse_decimal(amount, what="Amount")
    line.save()
    voucher.save()
    return line


@transaction.atomic
def add_line(voucher, name, currency, amount):
    _editable(voucher)
    name = (name or "").strip()
    if not name:
        raise VoucherError("Give the line a name.")
    if currency not in CostLine.Currency.values:
        raise VoucherError("Choose USD or ZMW.")
    last = voucher.lines.order_by("sort_order").last()
    line = VoucherLine.objects.create(
        voucher=voucher,
        name=name[:120],
        currency=currency,
        amount=parse_decimal(amount, what="Amount"),
        sort_order=(last.sort_order + 1) if last else 0,
    )
    voucher.save()
    return line


@transaction.atomic
def delete_line(voucher, line_id):
    _editable(voucher)
    line = _line(voucher, line_id)
    if line.from_template:
        raise VoucherError("Template lines are unticked, not removed.")
    line.delete()
    voucher.save()


@transaction.atomic
def reset_to_template(voucher):
    _editable(voucher)
    voucher.load_template_lines()
    voucher.usd_notes = None
    voucher.save()


@transaction.atomic
def set_payout(voucher, *, notes, rate):
    """notes: "" means the default (USD total rounded down to $100). rate: "" clears it."""
    _editable(voucher)
    voucher.usd_notes = parse_decimal(notes, what="USD notes") if (notes or "").strip() else None
    if voucher.usd_notes == payout.default_notes(voucher.totals()["USD"]):
        voucher.usd_notes = None  # still the default, so it keeps following the lines
    voucher.rate = (
        parse_decimal(rate, what="Rate", places=4, maximum=Decimal("99999"))
        if (rate or "").strip()
        else None
    )
    voucher.save()


@transaction.atomic
def set_collector(voucher, *, is_driver, name="", nrc=""):
    """Recorded at payout; not part of what the manager approves, so it never cancels sign-offs."""
    _editable(voucher)
    voucher.collector_is_driver = is_driver
    voucher.collector_name = "" if is_driver else (name or "").strip()[:120]
    voucher.collector_nrc = "" if is_driver else (nrc or "").strip()[:30]
    voucher.save()
