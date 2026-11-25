"""Rules for the master data that more than one screen needs."""

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from .models import CostLine, CostTemplate, Route

LINE_FIELDS = ("name", "currency", "amount", "unit", "default_quantity", "note", "on_by_default")


def delete_if_unused(entry):
    """Delete a Settings value, unless something still uses it. Returns "" when it was deleted,
    or the reason it wasn't ("used by 3 trips"). Trips, vouchers and merged entries keep their
    links to a value, so a value that has history is never removed."""
    try:
        with transaction.atomic():
            entry.delete()
    except ProtectedError as error:
        return "used by " + ", ".join(_usage(entry, error.protected_objects))
    return ""


def _usage(entry, protected):
    """["3 trips", "1 voucher"]: what stops `entry` being deleted, counted by kind."""
    merged = sum(isinstance(used, type(entry)) for used in protected)
    others = {}
    for used in protected:
        if not isinstance(used, type(entry)):
            others.setdefault(used._meta, []).append(used)
    parts = [
        f"{len(rows)} {meta.verbose_name if len(rows) == 1 else meta.verbose_name_plural}"
        for meta, rows in others.items()
    ]
    if merged:
        parts.append(f"{merged} other entr{'y' if merged == 1 else 'ies'} merged into it")
    return parts


def _line_key(values):
    return tuple(values[f] for f in LINE_FIELDS)


def save_new_version(route, lines, user=None):
    """Store `lines` (list of dicts with LINE_FIELDS) as the route's next template version.

    Old versions are never touched, so vouchers made from them keep their lines. Returns the new
    CostTemplate, or None when the lines are identical to the current version.
    """
    with transaction.atomic():
        # Lock the route so two editors can't both pick the same version number.
        Route.objects.select_for_update().get(pk=route.pk)
        current = route.current_template()
        if current is not None:
            existing = [_line_key(vars(line)) for line in current.lines.all()]
            if existing == [_line_key(line) for line in lines]:
                return None
        template = CostTemplate.objects.create(
            route=route, version=(current.version if current else 0) + 1, created_by=user
        )
        CostLine.objects.bulk_create(
            CostLine(template=template, sort_order=order, **{f: line[f] for f in LINE_FIELDS})
            for order, line in enumerate(lines)
        )
        return template


# ---- provisional entries -------------------------------------------------------------------


def _key_field(model):
    return "fleet_no" if hasattr(model, "fleet_no") else "name"


def _follow_merges(entry):
    while entry.merged_into_id:
        entry = entry.merged_into
    return entry


def add_provisional(model, tablet, **fields):
    """The tablet's "Not listed? Add ...". Returns (entry, created).

    Reuses an entry that already exists (name ignoring case; fleet number for trucks), following
    merges, so two officers adding "Oryx" don't make two.
    """
    key = _key_field(model)
    value = fields[key].strip()
    if key == "fleet_no":
        value = value.upper()
    existing = model.objects.filter(**{f"{key}__iexact": value}).first()
    if existing:
        return _follow_merges(existing), False
    fields[key] = value
    if key == "fleet_no":
        from apps.fleet.normalise import normalise_registration

        fields["registration"], fields["data_issue"] = normalise_registration(
            fields.get("registration")
        )
    entry = model.objects.create(is_provisional=True, created_on_tablet=tablet, **fields)
    return entry, True


def confirm(entry, user):
    entry.is_provisional = False
    entry.confirmed_at = timezone.now()
    entry.confirmed_by = user
    entry.save(update_fields=["is_provisional", "confirmed_at", "confirmed_by"])
    return entry


def merge(source, target, user):
    """Point everything that uses `source` at `target`, then retire `source` (never deleted)."""
    if type(source) is not type(target):
        raise ValueError("Can only merge entries of the same kind.")
    if source.pk == target.pk:
        raise ValueError("Can not merge an entry into itself.")
    if target.merged_into_id:
        raise ValueError("The target was itself merged into another entry.")
    with transaction.atomic():
        for rel in source._meta.related_objects:
            if not rel.one_to_many:
                raise NotImplementedError(f"merge() does not handle {rel.name} yet")
            rel.related_model._base_manager.filter(**{rel.field.name: source}).update(
                **{rel.field.name: target}
            )
        source.refresh_from_db()
        source.merged_into = target
        source.is_provisional = False
        source.confirmed_at = timezone.now()
        source.confirmed_by = user
        source.save(update_fields=["merged_into", "is_provisional", "confirmed_at", "confirmed_by"])
    return target
