from django.contrib import admin

from .models import FormVersion, SignOff, SignOffCancellation


class ReadOnlyAdmin(admin.ModelAdmin):
    """Sign-off tables are insert-only (database trigger); the admin only lets you look."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SignOff)
class SignOffAdmin(ReadOnlyAdmin):
    list_display = ("server_time", "form_type", "form_id", "form_version", "step", "signer_name")
    list_filter = ("form_type", "role")
    exclude = ("signature_image",)


@admin.register(SignOffCancellation)
class SignOffCancellationAdmin(ReadOnlyAdmin):
    list_display = ("server_time", "signoff", "reason")


@admin.register(FormVersion)
class FormVersionAdmin(ReadOnlyAdmin):
    list_display = ("server_time", "form_type", "form_id", "version")
