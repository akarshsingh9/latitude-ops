from django.contrib import admin

from .models import (
    CostTemplate,
    Customer,
    LoadingTerminal,
    OffloadPoint,
    Product,
    Route,
    TripDocument,
    TripType,
)


class NamedEntryAdmin(admin.ModelAdmin):
    list_display = ["name", "is_provisional", "merged_into"]
    list_filter = ["is_provisional"]
    search_fields = ["name"]


admin.site.register([Customer, LoadingTerminal, OffloadPoint, Product], NamedEntryAdmin)
admin.site.register([Route, TripType, TripDocument])


@admin.register(CostTemplate)
class CostTemplateAdmin(admin.ModelAdmin):
    # Versions are history: look, do not edit. Change lines in Settings, which saves a new version.
    list_display = ["route", "version", "created_by", "created_at"]

    def has_change_permission(self, request, obj=None):
        return False
