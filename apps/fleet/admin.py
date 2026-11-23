from django.contrib import admin

from .models import DocumentType, Driver, InterlinkSet, Trailer, Truck


@admin.register(Truck)
class TruckAdmin(admin.ModelAdmin):
    list_display = ["fleet_no", "registration", "status", "is_provisional", "data_issue"]
    list_filter = ["status", "is_provisional"]
    search_fields = ["fleet_no", "registration"]


@admin.register(Trailer)
class TrailerAdmin(admin.ModelAdmin):
    list_display = ["fleet_no", "registration", "kind", "status", "data_issue"]
    list_filter = ["kind", "status"]
    search_fields = ["fleet_no", "registration"]


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    list_display = ["name", "status", "data_issue"]
    search_fields = ["name"]


admin.site.register(InterlinkSet)
admin.site.register(DocumentType)
