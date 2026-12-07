from django import forms
from django.contrib import admin

from core.admin import SuperuserOnlyAdmin
from permissions.models import Permission, Role, UserRole


class RoleAdminForm(forms.ModelForm):
    class Meta:
        model = Role
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        module = cleaned_data.get("module")
        permissions = cleaned_data.get("permissions")
        if permissions is not None and permissions.exclude(module=module).exists():
            self.add_error(
                "permissions",
                "A role can only include permissions from its assigned system.",
            )
        return cleaned_data


@admin.register(Role)
class RoleAdmin(SuperuserOnlyAdmin):
    form = RoleAdminForm
    list_display = ("name", "key", "module", "organization", "is_system", "updated_at")
    list_filter = ("module", "is_system", "organization")
    search_fields = ("name", "key", "description")
    filter_horizontal = ("permissions",)
    readonly_fields = ("scope_key", "created_at", "updated_at")

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "permissions" and request.resolver_match:
            object_id = request.resolver_match.kwargs.get("object_id")
            if object_id:
                role = Role.objects.filter(pk=object_id).only("module_id").first()
                if role:
                    kwargs["queryset"] = Permission.objects.filter(module_id=role.module_id)
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        if obj and obj.key == "super_admin":
            return False
        return super().has_change_permission(request, obj)


@admin.register(Permission)
class PermissionAdmin(SuperuserOnlyAdmin):
    list_display = ("codename", "name", "module", "is_sensitive")
    list_filter = ("module", "is_sensitive")
    search_fields = ("codename", "name", "description")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(UserRole)
class UserRoleAdmin(SuperuserOnlyAdmin):
    list_display = ("user", "role", "workspace", "is_active", "granted_by", "granted_at")
    list_filter = ("is_active", "role__module", "workspace")
    search_fields = ("user__username", "user__email", "role__name", "workspace__name")
    readonly_fields = ("granted_by", "granted_at", "revoked_at")
