from django.contrib import admin

from .models import Briefing, BriefingOverride


@admin.register(Briefing)
class BriefingAdmin(admin.ModelAdmin):
    list_display = ("trip", "version", "created_at")
    # Marks are the record and signed forms version themselves: look, don't edit.
    readonly_fields = ("trip", "version", "items", "created_at")


@admin.register(BriefingOverride)
class BriefingOverrideAdmin(admin.ModelAdmin):
    list_display = ("briefing", "doc_name", "status", "requested_at")
    list_filter = ("status",)
