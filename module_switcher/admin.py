from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit_event
from core.admin import SuperuserOnlyAdmin
from module_switcher.models import (
    ActiveModuleSelection,
    ApprovalHistory,
    ApprovalWorkflow,
    ApprovalStep,
    IDConfiguration,
    IDSequence,
    IdentifierHistory,
    ManagementModule,
    ModuleActivationRequest,
    RegistrationApplication,
    UserModuleAccess,
)
from module_switcher.services import (
    approve_registration_application,
    approve_module_activation_request,
    grant_module_access,
    reject_registration_application,
    reject_module_activation_request,
    revoke_module_access,
)


@admin.register(ManagementModule)
class ManagementModuleAdmin(SuperuserOnlyAdmin):
    list_display = ("name", "key", "is_enabled", "sort_order", "updated_at")
    list_filter = ("is_enabled",)
    list_editable = ("is_enabled", "sort_order")
    search_fields = ("name", "key", "description")
    readonly_fields = ("created_at", "updated_at")

    def has_delete_permission(self, request, obj=None):
        return False


class UserModuleAccessAdminForm(forms.ModelForm):
    class Meta:
        model = UserModuleAccess
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        module = cleaned_data.get("module")
        permissions = cleaned_data.get("permissions")
        if (
            module
            and cleaned_data.get("is_active")
            and not module.is_enabled
        ):
            self.add_error("module", "Disabled modules cannot be granted.")
        if module and permissions:
            invalid_permissions = permissions.exclude(module=module)
            if invalid_permissions.exists():
                self.add_error(
                    "permissions",
                    "Permissions must belong to the selected module.",
                )
        role = cleaned_data.get("role")
        if role and module and role.module_id != module.pk:
            self.add_error("role", "The role must belong to the selected management system.")
        workspace = cleaned_data.get("workspace")
        user = cleaned_data.get("user")
        if module and workspace and user and cleaned_data.get("is_active"):
            conflicting_grant = UserModuleAccess.objects.filter(
                workspace=workspace,
                user=user,
                is_active=True,
            ).exclude(pk=self.instance.pk).exclude(module=module)
            if conflicting_grant.exists():
                self.add_error(
                    "module",
                    "Reassign the user through the module access workflow; multiple systems cannot be active.",
                )
        return cleaned_data


@admin.register(UserModuleAccess)
class UserModuleAccessAdmin(SuperuserOnlyAdmin):
    form = UserModuleAccessAdminForm
    list_display = (
        "user",
        "workspace",
        "module",
        "role",
        "is_active",
        "granted_by",
        "granted_at",
        "revoked_at",
    )
    list_filter = ("module", "role", "is_active", "workspace__organization")
    search_fields = (
        "user__username",
        "user__email",
        "workspace__name",
        "module__name",
    )
    filter_horizontal = ("permissions",)
    readonly_fields = ("granted_by", "granted_at", "revoked_at")
    actions = ("revoke_selected_access",)

    def save_model(self, request, obj, form, change):
        was_active = (
            UserModuleAccess.objects.filter(pk=obj.pk, is_active=True).exists()
            if change
            else False
        )
        obj.granted_by = request.user
        if obj.is_active:
            obj.revoked_at = None
        elif obj.revoked_at is None:
            obj.revoked_at = timezone.now()
        super().save_model(request, obj, form, change)
        if was_active and not obj.is_active:
            ActiveModuleSelection.objects.filter(
                workspace=obj.workspace,
                user=obj.user,
                module=obj.module,
            ).delete()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        grant = form.instance
        if grant.is_active:
            grant_module_access(
                actor=request.user,
                workspace_id=grant.workspace_id,
                user=grant.user,
                module_key=grant.module.key,
                permission_codenames=grant.permissions.values_list(
                    "codename",
                    flat=True,
                ),
                role=grant.role,
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            return
        record_audit_event(
            workspace=grant.workspace,
            actor=request.user,
            action=AuditLog.Action.UPDATE if change else AuditLog.Action.CREATE,
            subject_type="module_switcher.usermoduleaccess",
            subject_id=grant.pk,
            metadata={
                "user_id": str(grant.user_id),
                "module": grant.module.key,
                "active": grant.is_active,
                "permissions": list(grant.permissions.values_list("codename", flat=True)),
            },
            ip_address=request.META.get("REMOTE_ADDR"),
        )

    @admin.action(description="Revoke selected module access", permissions=["change"])
    def revoke_selected_access(self, request, queryset):
        grants = queryset.filter(is_active=True).select_related("workspace", "user", "module")
        revoked_count = 0
        for grant in grants:
            revoke_module_access(
                actor=request.user,
                workspace_id=grant.workspace_id,
                user=grant.user,
                module_key=grant.module.key,
            )
            revoked_count += 1
        self.message_user(
            request,
            f"Revoked access for {revoked_count} grant(s).",
            messages.SUCCESS if revoked_count else messages.INFO,
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistrationApplication)
class RegistrationApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "reference_number",
        "user",
        "module",
        "requested_role",
        "status",
        "submitted_at",
        "reviewed_by",
        "reviewed_at",
    )
    list_filter = ("status", "module", "requested_role")
    search_fields = (
        "reference_number",
        "user__username",
        "user__email",
        "workspace__name",
    )
    readonly_fields = (
        "reference_number",
        "workspace",
        "user",
        "module",
        "requested_role",
        "status",
        "details",
        "submitted_at",
        "reviewed_by",
        "reviewed_at",
        "current_step",
    )
    fields = (
        "reference_number",
        "workspace",
        "user",
        "module",
        "requested_role",
        "status",
        "details",
        "rejection_reason",
        "submitted_at",
        "reviewed_by",
        "reviewed_at",
        "current_step",
    )
    actions = ("approve_selected_applications", "reject_selected_applications")

    @admin.action(description="Approve selected pending registrations", permissions=["change"])
    def approve_selected_applications(self, request, queryset):
        approved = 0
        for application in queryset.filter(status=RegistrationApplication.Status.PENDING_APPROVAL):
            approve_registration_application(
                actor=request.user,
                application_id=application.pk,
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            approved += 1
        self.message_user(
            request,
            f"Approved {approved} registration application(s).",
            messages.SUCCESS if approved else messages.INFO,
        )

    @admin.action(description="Reject selected pending registrations", permissions=["change"])
    def reject_selected_applications(self, request, queryset):
        rejected = 0
        for application in queryset.filter(status=RegistrationApplication.Status.PENDING_APPROVAL):
            reason = application.rejection_reason.strip() or (
                "Rejected by Super Admin through the registration approval center."
            )
            reject_registration_application(
                actor=request.user,
                application_id=application.pk,
                reason=reason,
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            rejected += 1
        self.message_user(
            request,
            f"Rejected {rejected} registration application(s).",
            messages.SUCCESS if rejected else messages.INFO,
        )

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ApprovalWorkflow)
class ApprovalWorkflowAdmin(SuperuserOnlyAdmin):
    list_display = ("name", "module", "role", "is_active", "updated_at")
    list_filter = ("module", "is_active")
    search_fields = ("name", "role__name")


@admin.register(ApprovalStep)
class ApprovalStepAdmin(SuperuserOnlyAdmin):
    list_display = ("workflow", "order", "name", "required_role_level")
    list_filter = ("workflow", "required_role_level")


@admin.register(ApprovalHistory)
class ApprovalHistoryAdmin(SuperuserOnlyAdmin):
    list_display = ("application", "action", "actor", "step", "created_at")
    list_filter = ("action", "created_at")
    readonly_fields = ("application", "action", "actor", "step", "reason", "previous_status", "new_status", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IDConfiguration)
class IDConfigurationAdmin(SuperuserOnlyAdmin):
    list_display = ("workspace", "module", "key", "prefix", "include_year", "number_length", "reset_period", "is_active")
    list_filter = ("module", "include_year", "reset_period", "is_active")
    search_fields = ("key", "prefix", "workspace__name")


@admin.register(IDSequence)
class IDSequenceAdmin(SuperuserOnlyAdmin):
    list_display = ("configuration", "sequence_key", "period_key", "last_value", "updated_at")
    list_filter = ("configuration__module", "configuration__key")
    readonly_fields = ("configuration", "sequence_key", "period_key", "last_value", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IdentifierHistory)
class IdentifierHistoryAdmin(SuperuserOnlyAdmin):
    list_display = ("identifier", "subject_type", "subject_id", "changed_by", "created_at")
    readonly_fields = (
        "workspace",
        "configuration",
        "identifier",
        "previous_identifier",
        "subject_type",
        "subject_id",
        "changed_by",
        "reason",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ModuleActivationRequest)
class ModuleActivationRequestAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "workspace",
        "module",
        "status",
        "requested_at",
        "reviewed_by",
    )
    list_filter = ("status", "module")
    search_fields = ("user__username", "user__email", "workspace__name", "module__name")
    readonly_fields = (
        "workspace",
        "user",
        "module",
        "status",
        "requested_at",
        "reviewed_at",
        "reviewed_by",
    )
    actions = ("approve_pending_requests", "reject_pending_requests")

    @admin.action(description="Approve selected module access requests", permissions=["view"])
    def approve_pending_requests(self, request, queryset):
        requests = queryset.filter(status=ModuleActivationRequest.Status.PENDING)
        approved_count = 0
        for activation_request in requests:
            approve_module_activation_request(
                actor=request.user,
                request_id=activation_request.pk,
            )
            approved_count += 1
        if approved_count:
            self.message_user(
                request,
                f"Approved {approved_count} module access request(s).",
                messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                "No pending module access requests were selected.",
                messages.INFO,
            )

    @admin.action(description="Reject selected module access requests", permissions=["view"])
    def reject_pending_requests(self, request, queryset):
        requests = queryset.filter(status=ModuleActivationRequest.Status.PENDING)
        rejected_count = 0
        for activation_request in requests:
            reject_module_activation_request(
                actor=request.user,
                request_id=activation_request.pk,
            )
            rejected_count += 1
        if rejected_count:
            self.message_user(
                request,
                f"Rejected {rejected_count} module access request(s).",
                messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                "No pending module access requests were selected.",
                messages.INFO,
            )

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
