from django.contrib import admin
from django.contrib.admin.models import LogEntry

from audit.models import AuditLog
from core.admin import SuperuserOnlyAdmin


@admin.register(AuditLog)
class AuditLogAdmin(SuperuserOnlyAdmin):
    list_display = ("created_at", "workspace", "actor", "action", "subject_type", "subject_id")
    list_filter = ("action", "workspace")
    search_fields = ("subject_type", "subject_id", "actor__username", "workspace__name")
    readonly_fields = (
        "id",
        "workspace",
        "created_at",
        "updated_at",
        "actor",
        "action",
        "subject_type",
        "subject_id",
        "metadata",
        "ip_address",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LogEntry)
class AdminLogEntryAdmin(SuperuserOnlyAdmin):
    list_display = ("action_time", "user", "content_type", "object_repr", "action_flag")
    list_filter = ("action_flag", "content_type")
    search_fields = ("user__username", "object_repr", "change_message")
    readonly_fields = (
        "action_time",
        "user",
        "content_type",
        "object_id",
        "object_repr",
        "action_flag",
        "change_message",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
