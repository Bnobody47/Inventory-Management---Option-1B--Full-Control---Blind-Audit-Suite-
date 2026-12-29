from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuditLog, NotificationLog, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Inventory Role & Alerts", {"fields": ("role", "phone_number", "telegram_chat_id")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("Inventory Role & Alerts", {"fields": ("role", "phone_number", "telegram_chat_id")}),
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "model_name", "object_id", "user", "ip_address")
    list_filter = ("action", "model_name", "created_at")
    search_fields = ("object_id", "action", "model_name", "user__username")
    readonly_fields = ("id", "user", "action", "model_name", "object_id", "payload_json", "ip_address", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "severity", "channel", "title", "recipient", "recipient_role", "delivered")
    list_filter = ("severity", "channel", "delivered")
    readonly_fields = ("id", "created_at")
