from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def money(value):
    """1,037.00"""
    return "" if value is None else f"{Decimal(value):,.2f}"


@register.filter
def money_plain(value, places=2):
    """1037.00 (no thousands separator: goes back into an input)."""
    return "" if value is None else f"{Decimal(value):.{int(places)}f}"


@register.filter
def whole(value):
    """2,365"""
    return "" if value is None else f"{Decimal(value):,.0f}"


@register.filter
def normalise(value):
    """4.00 -> 4, 2.50 -> 2.5"""
    return "" if value is None else f"{Decimal(value).normalize():f}"
