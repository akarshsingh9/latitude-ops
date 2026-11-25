"""CSV export for Myca (SPEC.md section 13): one row per trip with the form data flattened.
Decimals are written as plain strings, never floats."""

import csv
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from apps.signoffs import engine

from . import record

COLUMNS = [
    "manifest",
    "trip_type",
    "stage",
    "created",
    "truck_fleet_no",
    "truck_registration",
    "trailer",
    "driver",
    "route",
    "loading_terminal",
    "customer",
    "offload_point",
    "product",
    "litres_ordered",
    "briefing_signed",
    "voucher_no",
    "usd_total",
    "zmw_total",
    "usd_notes",
    "rate",
    "kwacha_for_balance",
    "kwacha_paid",
    "paid_out",
    "cash_collected_by",
    "shortage_loaded_l",
    "shortage_offloaded_l",
    "shortage_loss_l",
    "shortage_allowance_l",
    "shortage_chargeable_l",
    "fuel_rate_zmw",
    "shortage_deduction_zmw",
    "shortage_status",
    "docs_received",
    "docs_total",
    "closed",
]


CENT, WHOLE = Decimal("0.01"), Decimal("1")


def _money(value):
    return None if value is None else Decimal(value).quantize(CENT, ROUND_HALF_UP)


def _whole(value):
    return None if value is None else Decimal(value).quantize(WHOLE, ROUND_HALF_UP)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:f}"
    return str(value)


def _stamp(value):
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if value else ""


def _signed_at(form, step):
    if form is None:
        return ""
    so = engine.active_signoffs(form).filter(step=step).first()
    return _stamp(so.server_time) if so else ""


def trip_row(trip):
    briefing = record.get_form(trip, record.BY_SLUG["briefing"])
    voucher = record.get_form(trip, record.BY_SLUG["petty-cash"])
    shortage = record.get_form(trip, record.BY_SLUG["shortage"])
    docs = record.get_form(trip, record.BY_SLUG["documents-returned"])
    totals = voucher.totals() if voucher else {}
    paid = voucher.breakdown() if voucher and voucher.is_paid else None
    row = {
        "manifest": trip.manifest_no,
        "trip_type": trip.trip_type.code,
        "stage": trip.get_stage_display(),
        "created": _stamp(trip.created_at),
        "truck_fleet_no": trip.truck.fleet_no,
        "truck_registration": trip.truck.registration,
        "trailer": trip.trailer_display,
        "driver": trip.driver.name,
        "route": trip.route.name,
        "loading_terminal": trip.loading_terminal.name,
        "customer": trip.customer.name,
        "offload_point": trip.offload_point.name,
        "product": trip.product.name,
        "litres_ordered": trip.litres_ordered,
        "briefing_signed": _signed_at(briefing, "driver"),
        "voucher_no": voucher.number if voucher else "",
        "usd_total": _money(totals.get("USD")),
        "zmw_total": _money(totals.get("ZMW")),
        "closed": _signed_at(docs, "officer"),
    }
    if paid:
        row.update(
            usd_notes=_money(paid.notes),
            rate=_money(paid.rate),
            kwacha_for_balance=_whole(paid.kwacha_for_balance),
            kwacha_paid=_whole(paid.kwacha_paid),
            paid_out=_signed_at(voucher, "paid_officer"),
            cash_collected_by=voucher.collector_display,
        )
    if shortage and shortage.has_figures:
        row.update(
            shortage_loaded_l=shortage.loaded_l,
            shortage_offloaded_l=shortage.offloaded_l,
            shortage_loss_l=shortage.loss,
            shortage_allowance_l=_whole(shortage.allowance),
            shortage_chargeable_l=shortage.chargeable,
            fuel_rate_zmw=_money(shortage.fuel_rate),
            shortage_deduction_zmw=_money(shortage.deduction),
            shortage_status=shortage.status,
        )
    if docs:
        received, total = docs.received_count()
        row.update(docs_received=received, docs_total=total)
    return {column: _text(row.get(column)) for column in COLUMNS}


def write_csv(trips, stream):
    """Writes UTF-8 with a BOM so Excel on Windows opens it correctly. `stream` takes bytes."""
    import io

    text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="", write_through=True)
    writer = csv.DictWriter(text, fieldnames=COLUMNS)
    writer.writeheader()
    for trip in trips:
        writer.writerow(trip_row(trip))
    text.detach()
