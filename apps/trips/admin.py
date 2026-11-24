from django.contrib import admin

from .models import Trip


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = ("manifest_no", "truck", "driver", "route", "stage", "created_at")
    list_filter = ("stage", "trip_type")
    search_fields = ("manifest_no", "truck__fleet_no", "driver__name")
    readonly_fields = ("created_at", "created_on_tablet")
