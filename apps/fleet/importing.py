"""CSV import for trucks, trailers and drivers.

Our own headers (with a few aliases, matched ignoring case, spaces and punctuation):
  trucks / trailers:  fleet_no, registration, status
  drivers:            name, phone (several phone columns are joined), status

Rows that cannot be fully fixed are still imported, with the problem written to data_issue,
and listed in the report. Rows with no key (no fleet number / no name) cannot be imported.
"""

import csv
import io
import re
from dataclasses import dataclass, field

from django.db import transaction

from .models import Driver, InterlinkSet, Status, Trailer, Truck
from .normalise import normalise_phones, normalise_registration

ALIASES = {
    "fleet_no": {"fleetno", "fleetnumber", "fleet", "fleetid", "unit", "unitno"},
    "registration": {"registration", "reg", "regno", "regnumber", "registrationnumber", "plate"},
    "status": {"status", "state"},
    "name": {"name", "driver", "drivername", "fullname"},
}
PHONE_HEADERS = {"mobile", "tel", "telephone", "cell", "cellphone", "contact"}
INACTIVE = {"inactive", "disabled", "retired", "sold", "no", "false", "0"}


class CsvImportError(Exception):
    """The file itself is unusable (no header, missing a required column)."""


@dataclass
class ImportReport:
    kind: str
    dry_run: bool = False
    created: int = 0
    updated: int = 0
    sets_created: int = 0
    fixes: list = field(default_factory=list)
    flagged: list = field(default_factory=list)
    skipped: list = field(default_factory=list)

    def render(self):
        lines = [
            f"{self.kind}: {self.created} created, {self.updated} updated"
            + (f", {self.sets_created} interlink sets paired" if self.sets_created else "")
            + (" (dry run, nothing saved)" if self.dry_run else "")
        ]
        for title, rows in (
            ("Fixed automatically", self.fixes),
            ("Imported but needs fixing", self.flagged),
            ("Skipped", self.skipped),
        ):
            if rows:
                lines.append(f"\n{title} ({len(rows)}):")
                lines.extend(f"  {row}" for row in rows)
        return "\n".join(lines)


def decode_csv(data):
    """Bytes from an upload or a file; Excel sometimes saves as Windows-1252."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _canon(header):
    return re.sub(r"[^a-z0-9]", "", (header or "").lower())


def _read(text, required):
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise CsvImportError("The file is empty (no header row).")
    mapping = {}
    for header in reader.fieldnames:
        canon = _canon(header)
        if canon.startswith("phone") or canon in PHONE_HEADERS:
            mapping[header] = "phone"
            continue
        for target, names in ALIASES.items():
            if canon in names:
                mapping[header] = target
    missing = [r for r in required if r not in mapping.values()]
    if missing:
        raise CsvImportError(
            f"Missing column: {', '.join(missing)}. Found: {', '.join(reader.fieldnames)}"
        )
    rows = []
    for number, raw in enumerate(reader, start=2):  # row 1 is the header
        row = {}
        for header, value in raw.items():
            target = mapping.get(header)
            value = value.strip() if isinstance(value, str) else ""
            if not target or not value:
                continue
            if target == "phone" and "phone" in row:
                value = f"{row['phone']} / {value}"
            row[target] = value
        rows.append((number, row))
    return rows


def _status(value):
    return Status.INACTIVE if (value or "").strip().lower() in INACTIVE else Status.ACTIVE


def _finish(report, dry_run):
    if dry_run:
        transaction.set_rollback(True)
    return report


def _import_vehicles(model, kind, text, dry_run):
    report = ImportReport(kind=kind, dry_run=dry_run)
    rows = _read(text, required=["fleet_no", "registration"])
    with transaction.atomic():
        for number, row in rows:
            fleet_no = row.get("fleet_no", "").upper()
            if not fleet_no:
                report.skipped.append(f"Row {number}: no fleet number")
                continue
            raw_reg = row.get("registration", "")
            registration, issue = normalise_registration(raw_reg)
            issues = [issue] if issue else []
            if raw_reg and not issue and registration != raw_reg:
                report.fixes.append(f"Row {number} {fleet_no}: {raw_reg} → {registration}")
            other = None
            if registration:
                other = (
                    model.objects.filter(registration=registration)
                    .exclude(fleet_no=fleet_no)
                    .first()
                )
            if other:
                issues.append(f"Same registration as {other.fleet_no}")
            joined = "; ".join(issues)
            _, created = model.objects.update_or_create(
                fleet_no=fleet_no,
                defaults={
                    "registration": registration,
                    "status": _status(row.get("status")),
                    "data_issue": joined,
                },
            )
            report.created += created
            report.updated += not created
            if issues:
                report.flagged.append(f"Row {number} {fleet_no}: {joined}")
        if model is Trailer:
            report.sets_created = pair_interlink_sets()
        return _finish(report, dry_run)


def pair_interlink_sets():
    """Create an InterlinkSet for every LTSnnn that has an unpaired LTLnnn partner."""
    created = 0
    semis = Trailer.objects.filter(kind=Trailer.Kind.SEMI, as_semi__isnull=True)
    for semi in semis:
        number = semi.fleet_no[3:]
        link = Trailer.objects.filter(
            kind=Trailer.Kind.LINK, fleet_no=f"LTL{number}", as_link__isnull=True
        ).first()
        if link:
            InterlinkSet.objects.create(number=number, semi=semi, link=link)
            created += 1
    return created


def import_trucks(text, dry_run=False):
    return _import_vehicles(Truck, "Trucks", text, dry_run)


def import_trailers(text, dry_run=False):
    return _import_vehicles(Trailer, "Trailers", text, dry_run)


def import_drivers(text, dry_run=False):
    report = ImportReport(kind="Drivers", dry_run=dry_run)
    rows = _read(text, required=["name"])
    with transaction.atomic():
        for number, row in rows:
            name = row.get("name", "")
            if not name:
                report.skipped.append(f"Row {number}: no name")
                continue
            phones, issues, fixes = normalise_phones(row.get("phone"))
            report.fixes.extend(f"Row {number} {name}: {fix}" for fix in fixes)
            joined = "; ".join(issues)
            existing = Driver.objects.filter(name__iexact=name).first()
            if existing:
                existing.phones = phones
                existing.status = _status(row.get("status"))
                existing.data_issue = joined
                existing.save()
                report.updated += 1
            else:
                Driver.objects.create(
                    name=name, phones=phones, status=_status(row.get("status")), data_issue=joined
                )
                report.created += 1
            if issues:
                report.flagged.append(f"Row {number} {name}: {joined}")
        return _finish(report, dry_run)
