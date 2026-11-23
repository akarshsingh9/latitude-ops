"""Entries added on the tablet ("Not listed? Add ...") start provisional.

The dashboard then confirms them or merges them into an existing entry.
"""

from django.conf import settings
from django.db import models


class ProvisionalQuerySet(models.QuerySet):
    def live(self):
        """Everything except entries that were merged into another one."""
        return self.filter(merged_into__isnull=True)

    def to_confirm(self):
        return self.live().filter(is_provisional=True)


class ProvisionalMixin(models.Model):
    is_provisional = models.BooleanField(default=False, db_index=True)
    created_on_tablet = models.ForeignKey(
        "accounts.Tablet", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # A merged entry is never deleted: it points at the entry that replaced it.
    merged_into = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="merged_from"
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    objects = ProvisionalQuerySet.as_manager()

    class Meta:
        abstract = True
