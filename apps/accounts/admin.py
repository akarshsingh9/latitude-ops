from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from . import devices, pins, specimens
from .models import Tablet, User


@admin.register(User)
class AccountUserAdmin(UserAdmin):
    list_display = ("username", "get_full_name", "role", "is_active", "pin_status")
    fieldsets = UserAdmin.fieldsets + (
        ("Sign-off", {"fields": ("role", "signoff_setup")}),
    )  # fmt: skip
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("role",)}),)
    readonly_fields = ("signoff_setup",)

    @admin.display(description="PIN")
    def pin_status(self, user):
        if user.pin_locked_at:
            return "Locked"
        return "Set" if user.pin_hash else "Not set"

    @admin.display(description="PIN and signature")
    def signoff_setup(self, user):
        if not user.pk:
            return "Save the user first."
        url = reverse("admin:accounts_user_signoff_setup", args=[user.pk])
        return format_html('<a href="{}">Set PIN, draw signature, unlock</a>', url)

    def get_urls(self):
        custom = path(
            "<int:user_id>/signoff-setup/",
            self.admin_site.admin_view(self.signoff_setup_view),
            name="accounts_user_signoff_setup",
        )
        return [custom, *super().get_urls()]

    def signoff_setup_view(self, request, user_id):
        user = get_object_or_404(User, pk=user_id)
        if not self.has_change_permission(request, user):
            raise PermissionError
        if request.method == "POST":
            action = request.POST.get("action")
            try:
                if action == "set_pin":
                    pins.set_pin(user, request.POST.get("pin", ""))
                    messages.success(request, "PIN saved.")
                elif action == "reset_lock":
                    pins.reset_pin_lock(user)
                    messages.success(request, "PIN unlocked.")
                elif action == "save_signature":
                    specimens.set_specimen_from_data_url(user, request.POST.get("signature", ""))
                    messages.success(request, "Signature saved.")
            except ValueError as error:
                messages.error(request, str(error))
            return redirect(request.path)
        return TemplateResponse(
            request,
            "admin/accounts/signoff_setup.html",
            {
                **self.admin_site.each_context(request),
                "title": "PIN and signature",
                "user_obj": user,
            },
        )


@admin.register(Tablet)
class TabletAdmin(admin.ModelAdmin):
    list_display = ("code", "label", "status", "enrolled_at", "last_seen_at")
    readonly_fields = ("status", "enrolled_at", "last_seen_at", "revoked_at")
    exclude = ("enrolment_code_hash", "enrolment_expires_at", "token_hash")
    actions = ["new_enrolment_code", "revoke"]

    @admin.display(description="Status")
    def status(self, tablet):
        if tablet.revoked_at:
            return "Revoked"
        if tablet.enrolled_at:
            return "Registered"
        if tablet.enrolment_code_hash and tablet.enrolment_expires_at:
            if tablet.enrolment_expires_at > timezone.now():
                return "Code issued, waiting for the tablet. The code is shown only once."
            return "Code expired. Use the action 'Issue a new enrolment code' on the tablet list."
        return "No code. Use the action 'Issue a new enrolment code' on the tablet list."

    def save_model(self, request, tablet, form, change):
        super().save_model(request, tablet, form, change)
        if not change:
            code = devices.new_enrolment_code(tablet)
            messages.success(request, f"Enrolment code for {tablet.code}: {code} (valid 24 hours)")

    @admin.action(description="Issue a new enrolment code")
    def new_enrolment_code(self, request, queryset):
        for tablet in queryset.filter(revoked_at__isnull=True):
            code = devices.new_enrolment_code(tablet)
            messages.success(request, f"Enrolment code for {tablet.code}: {code} (valid 24 hours)")

    @admin.action(description="Revoke selected tablets")
    def revoke(self, request, queryset):
        queryset.update(revoked_at=timezone.now())
