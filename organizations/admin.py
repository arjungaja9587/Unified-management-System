from django.contrib import admin

from core.admin import SuperuserOnlyAdmin
from organizations.models import Organization, OrganizationMembership, Workspace


@admin.register(Organization)
class OrganizationAdmin(SuperuserOnlyAdmin):
    list_display = ("name", "slug", "email", "is_active", "created_at")
    list_filter = ("is_active",)
    list_editable = ("is_active",)
    search_fields = ("name", "legal_name", "email", "slug")
    readonly_fields = ("created_at", "updated_at")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Workspace)
class WorkspaceAdmin(SuperuserOnlyAdmin):
    list_display = ("name", "organization", "owner", "is_active", "created_at")
    list_filter = ("is_active", "organization")
    list_editable = ("is_active",)
    search_fields = ("name", "slug", "owner__username", "organization__name")
    readonly_fields = ("scope_key", "created_at", "updated_at")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(SuperuserOnlyAdmin):
    list_display = ("organization", "user", "role", "status", "joined_at")
    list_filter = ("status", "organization", "role")
    list_editable = ("status",)
    search_fields = ("organization__name", "user__username", "user__email")
    readonly_fields = ("created_at", "updated_at")

    def has_delete_permission(self, request, obj=None):
        return False
