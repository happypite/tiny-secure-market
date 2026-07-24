from django.contrib import admin

from .models import Conversation, Message


class SuperuserOnlyAdminMixin:
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ("public_id", "sender", "body", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Conversation)
class ConversationAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("product", "buyer", "seller", "updated_at")
    search_fields = ("product__title", "buyer__username", "seller__username")
    readonly_fields = ("public_id", "created_at", "updated_at")
    inlines = [MessageInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Message)
class MessageAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("conversation", "sender", "created_at")
    search_fields = ("body", "sender__username")
    readonly_fields = ("public_id", "conversation", "sender", "body", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
