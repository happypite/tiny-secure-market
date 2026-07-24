from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "status", "is_staff", "date_joined")
    list_filter = ("status", "is_staff", "is_superuser", "is_active")
    readonly_fields = ("public_id", "status", "suspension_reason", "is_active", "date_joined", "last_login")
    fieldsets = UserAdmin.fieldsets + (
        ("Platform moderation", {"fields": ("public_id", "status", "suspension_reason")}),
    )
    actions = []

    def _safe_moderation_targets(self, request, queryset):
        return queryset.exclude(pk=request.user.pk).filter(is_superuser=False)

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        if not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False
