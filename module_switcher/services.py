from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit_event
from notifications.models import Notification
from organizations.access import (
    active_system_role,
    assigned_module_grant,
    lock_workspace_for_user,
)
from module_switcher.models import (
    ActiveModuleSelection,
    ApprovalHistory,
    ApprovalStep,
    ApprovalWorkflow,
    ModuleActivationRequest,
    ManagementModule,
    RegistrationApplication,
    UserModuleAccess,
)
from organizations.models import Workspace
from permissions.models import Permission, Role, UserRole


@transaction.atomic
def activate_module(*, user, workspace_id, module_key):
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied

    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)

    try:
        module = ManagementModule.objects.get(key=module_key, is_enabled=True)
    except ManagementModule.DoesNotExist as exc:
        raise PermissionDenied("This management module is not available.") from exc

    has_access = UserModuleAccess.objects.filter(
        workspace=workspace,
        user=user,
        module=module,
        is_active=True,
    ).exists()
    if not has_access and not user.is_superuser:
        raise PermissionDenied("You do not have access to this management module.")

    previous_selection = ActiveModuleSelection.objects.select_for_update().filter(
        workspace=workspace,
        user=user,
    ).select_related("module").first()
    assignment = assigned_module_grant(user=user, workspace=workspace)
    if not user.is_superuser and (
        assignment is None or assignment.module_id != module.pk
    ):
        raise PermissionDenied(
            "Only an administrator can change your assigned management system."
        )

    selection = previous_selection
    if selection is None:
        selection = ActiveModuleSelection(
            workspace=workspace,
            user=user,
            module=module,
        )
        selection.save()
        previous_module_key = None
    else:
        previous_module_key = selection.module.key
    if selection.module_id != module.pk:
        selection.module = module
        selection.save(update_fields=["module", "selected_at"])

    if previous_module_key != module.key:
        record_audit_event(
            workspace=workspace,
            actor=user,
            action=AuditLog.Action.MODULE_SWITCH,
            subject_type="module_switcher.activemoduleselection",
            subject_id=selection.pk,
            metadata={"from": previous_module_key, "to": module.key},
        )
    return selection


@transaction.atomic
def request_module_activation(*, user, workspace_id, module_key):
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied

    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)
    try:
        module = ManagementModule.objects.get(key=module_key, is_enabled=True)
    except ManagementModule.DoesNotExist as exc:
        raise PermissionDenied("This management module is not available.") from exc

    if UserModuleAccess.objects.filter(
        workspace=workspace,
        user=user,
        module=module,
        is_active=True,
    ).exists():
        assignment = assigned_module_grant(user=user, workspace=workspace)
        if assignment and assignment.module_id == module.pk:
            raise ValidationError("This is already your assigned management system.")

    activation_request, created = ModuleActivationRequest.objects.get_or_create(
        workspace=workspace,
        user=user,
        module=module,
        defaults={"status": ModuleActivationRequest.Status.PENDING},
    )
    if not created and activation_request.status != ModuleActivationRequest.Status.PENDING:
        activation_request.status = ModuleActivationRequest.Status.PENDING
        activation_request.reviewed_by = None
        activation_request.reviewed_at = None
        activation_request.requested_at = timezone.now()
        activation_request.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "requested_at",
            ]
        )

    record_audit_event(
        workspace=workspace,
        actor=user,
        action=AuditLog.Action.CREATE if created else AuditLog.Action.UPDATE,
        subject_type="module_switcher.moduleactivationrequest",
        subject_id=activation_request.pk,
        metadata={"module": module.key, "status": activation_request.status},
    )
    return activation_request


@transaction.atomic
def approve_module_activation_request(*, actor, request_id):
    if not getattr(actor, "is_authenticated", False) or not actor.is_superuser:
        raise PermissionDenied("Only a Super Admin can approve module access.")

    activation_request = (
        ModuleActivationRequest.objects.select_for_update()
        .select_related("workspace", "user", "module")
        .get(pk=request_id)
    )

    if activation_request.status != ModuleActivationRequest.Status.PENDING:
        raise ValidationError("Only pending requests can be approved.")
    registration_application = RegistrationApplication.objects.filter(
        workspace=activation_request.workspace,
        user=activation_request.user,
        module=activation_request.module,
        status=RegistrationApplication.Status.PENDING_APPROVAL,
    ).first()
    if registration_application is not None:
        return approve_registration_application(
            actor=actor,
            application_id=registration_application.pk,
        )
    if not activation_request.user.is_active:
        raise ValidationError("Inactive users cannot be granted module access.")
    if not activation_request.module.is_enabled:
        raise ValidationError("Disabled modules cannot be approved.")

    workspace = lock_workspace_for_user(
        user=actor,
        workspace_id=activation_request.workspace_id,
    )
    if not Workspace.objects.for_user(activation_request.user).filter(
        pk=workspace.pk,
    ).exists():
        raise ValidationError("The requester no longer has access to this workspace.")

    read_permission = Permission.objects.get(
        module=activation_request.module,
        codename=f"{activation_request.module.key}.read",
    )
    grant_module_access(
        actor=actor,
        workspace_id=workspace.pk,
        user=activation_request.user,
        module_key=activation_request.module.key,
        permission_codenames=[read_permission.codename],
    )

    activation_request.status = ModuleActivationRequest.Status.APPROVED
    activation_request.reviewed_by = actor
    activation_request.reviewed_at = timezone.now()
    activation_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])

    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type="module_switcher.moduleactivationrequest",
        subject_id=activation_request.pk,
        metadata={"module": activation_request.module.key, "status": activation_request.status},
    )
    return activation_request


@transaction.atomic
def reject_module_activation_request(*, actor, request_id):
    if not getattr(actor, "is_authenticated", False) or not actor.is_superuser:
        raise PermissionDenied("Only a Super Admin can reject module access.")

    activation_request = (
        ModuleActivationRequest.objects.select_for_update()
        .select_related("workspace", "user", "module")
        .get(pk=request_id)
    )
    if activation_request.status != ModuleActivationRequest.Status.PENDING:
        raise ValidationError("Only pending requests can be rejected.")
    registration_application = RegistrationApplication.objects.filter(
        workspace=activation_request.workspace,
        user=activation_request.user,
        module=activation_request.module,
        status=RegistrationApplication.Status.PENDING_APPROVAL,
    ).first()
    if registration_application is not None:
        return reject_registration_application(
            actor=actor,
            application_id=registration_application.pk,
            reason="Rejected through the module activation approval center.",
        )

    workspace = lock_workspace_for_user(
        user=actor,
        workspace_id=activation_request.workspace_id,
    )
    activation_request.status = ModuleActivationRequest.Status.REJECTED
    activation_request.reviewed_by = actor
    activation_request.reviewed_at = timezone.now()
    activation_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])
    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type="module_switcher.moduleactivationrequest",
        subject_id=activation_request.pk,
        metadata={"module": activation_request.module.key, "status": activation_request.status},
    )
    return activation_request


@transaction.atomic
def grant_module_access(
    *,
    actor,
    workspace_id,
    user,
    module_key,
    permission_codenames=(),
    role=None,
    ip_address=None,
):
    if user.pk is None or not user.is_active:
        raise PermissionDenied("Module access can only be granted to an active user.")
    workspace = _workspace_for_access_manager(actor=actor, workspace_id=workspace_id)

    if workspace.owner_id != user.pk:
        is_member = workspace.organization_id and workspace.organization.memberships.filter(
            user=user,
            status="active",
        ).exists()
        if not is_member:
            raise PermissionDenied("Module access can only be granted to workspace members.")

    try:
        module = ManagementModule.objects.get(key=module_key, is_enabled=True)
    except ManagementModule.DoesNotExist as exc:
        raise PermissionDenied("This management module is not available.") from exc

    requested_codes = set(permission_codenames)
    permissions = list(
        Permission.objects.filter(codename__in=requested_codes, module=module)
    )
    if {permission.codename for permission in permissions} != requested_codes:
        raise PermissionDenied("One or more permissions do not belong to this module.")
    if role is not None:
        if (
            role.module_id != module.pk
            or role.organization_id not in (None, workspace.organization_id)
            or role.key == "super_admin"
        ):
            raise PermissionDenied("The selected role is not valid for this module assignment.")

    active_grants = list(
        UserModuleAccess.objects.select_for_update()
        .filter(workspace=workspace, user=user, is_active=True)
        .exclude(module=module)
        .select_related("module")
    )
    selection = (
        ActiveModuleSelection.objects.select_for_update()
        .filter(workspace=workspace, user=user)
        .select_related("module")
        .first()
    )
    previous_module_key = (
        selection.module.key
        if selection and selection.module_id != module.pk
        else active_grants[0].module.key
        if active_grants
        else None
    )
    if active_grants:
        revoked_at = timezone.now()
        UserModuleAccess.objects.filter(
            pk__in=[grant.pk for grant in active_grants]
        ).update(is_active=False, revoked_at=revoked_at)
        UserRole.objects.filter(
            workspace=workspace,
            user=user,
            is_active=True,
        ).exclude(role__module=module).update(
            is_active=False,
            revoked_at=timezone.now(),
        )
        for old_grant in active_grants:
            record_audit_event(
                workspace=workspace,
                actor=actor,
                action=AuditLog.Action.UPDATE,
                subject_type="module_switcher.usermoduleaccess",
                subject_id=old_grant.pk,
                metadata={
                    "user_id": str(user.pk),
                    "module": old_grant.module.key,
                    "event": "access_revoked",
                    "reason": "system_reassigned",
                },
                ip_address=ip_address,
            )

    grant, created = UserModuleAccess.objects.get_or_create(
        workspace=workspace,
        user=user,
        module=module,
        defaults={"granted_by": actor, "is_active": True, "role": role},
    )
    if not created:
        grant.granted_by = actor
        grant.is_active = True
        grant.revoked_at = None
        grant.role = role
        grant.save(update_fields=["granted_by", "is_active", "revoked_at", "role"])
    if role is not None:
        explicit_role, _ = UserRole.objects.update_or_create(
            workspace=workspace,
            user=user,
            role=role,
            defaults={
                "granted_by": actor,
                "is_active": True,
                "revoked_at": None,
            },
        )
    grant.permissions.set(permissions)

    if selection is None:
        selection = ActiveModuleSelection(
            workspace=workspace,
            user=user,
            module=module,
        )
        selection.save()
    elif selection.module_id != module.pk:
        selection.module = module
        selection.save(update_fields=["module", "selected_at"])

    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.CREATE if created else AuditLog.Action.UPDATE,
        subject_type="module_switcher.usermoduleaccess",
        subject_id=grant.pk,
        metadata={
            "user_id": str(user.pk),
            "module": module.key,
            "previous_module": previous_module_key,
        },
        ip_address=ip_address,
    )
    if previous_module_key and previous_module_key != module.key:
        record_audit_event(
            workspace=workspace,
            actor=actor,
            action=AuditLog.Action.MODULE_SWITCH,
            subject_type="module_switcher.activemoduleselection",
            subject_id=selection.pk,
            metadata={
                "from": previous_module_key,
                "to": module.key,
                "source": "administrator_assignment",
            },
            ip_address=ip_address,
        )
    return grant


def _notification_category(module_key):
    categories = {
        "student": Notification.Category.STUDENT,
        "employee": Notification.Category.EMPLOYEE,
        "inventory": Notification.Category.INVENTORY,
        "hospital": Notification.Category.HOSPITAL,
        "business": Notification.Category.BUSINESS,
    }
    return categories.get(module_key, Notification.Category.SYSTEM)


def _reviewer_can_handle_step(*, actor, application, step):
    if not getattr(actor, "is_authenticated", False) or not actor.is_active:
        raise PermissionDenied("Inactive accounts cannot review registrations.")
    if actor.pk == application.user_id:
        raise PermissionDenied("Users cannot approve their own registrations.")
    if actor.is_superuser:
        return True

    actor_role = active_system_role(user=actor, workspace=application.workspace)
    if actor_role is None or actor_role.level < step.required_role_level:
        raise PermissionDenied("The reviewer is not authorized for this approval step.")
    if actor_role.level <= application.requested_role.level:
        raise PermissionDenied("Reviewers cannot approve applications at the same or higher authority level.")
    return True


@transaction.atomic
def approve_registration_application(*, actor, application_id, ip_address=None):
    application = (
        RegistrationApplication.objects.select_for_update()
        .select_related("workspace", "user", "module", "requested_role")
        .get(pk=application_id)
    )
    if application.status != RegistrationApplication.Status.PENDING_APPROVAL:
        raise ValidationError("Only pending registrations can be approved.")

    workflow = (
        ApprovalWorkflow.objects.select_related("role")
        .filter(
            module=application.module,
            role=application.requested_role,
            is_active=True,
        )
        .first()
    )
    if workflow is None:
        if not actor.is_superuser:
            raise PermissionDenied("No approval workflow is configured for this role.")
        steps = []
    else:
        steps = list(
            ApprovalStep.objects.filter(workflow=workflow).order_by("order")
        )

    if actor.is_superuser:
        final_step = steps[-1] if steps else None
    else:
        if not steps:
            raise PermissionDenied("No approval workflow is configured for this role.")
        if application.current_step >= len(steps):
            raise ValidationError("The application has no remaining approval step.")
        step = steps[application.current_step]
        _reviewer_can_handle_step(actor=actor, application=application, step=step)
        final_step = step
        application.current_step += 1

        if application.current_step < len(steps):
            previous_status = application.status
            application.save(update_fields=["current_step"])
            ApprovalHistory.objects.create(
                application=application,
                action=ApprovalHistory.Action.APPROVED,
                actor=actor,
                step=step,
                previous_status=previous_status,
                new_status=application.status,
            )
            record_audit_event(
                workspace=application.workspace,
                actor=actor,
                action=AuditLog.Action.UPDATE,
                subject_type="module_switcher.registrationapplication",
                subject_id=application.pk,
                metadata={
                    "event": "approval_step_completed",
                    "reference": application.reference_number,
                    "step": step.order,
                    "status": application.status,
                },
                ip_address=ip_address,
            )
            Notification.objects.create(
                workspace=application.workspace,
                recipient=application.user,
                category=_notification_category(application.module.key),
                title="Registration review progressed",
                message=f"Your application completed approval step {step.order}.",
            )
            return application

    previous_status = application.status
    application.status = RegistrationApplication.Status.APPROVED
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reviewed_by", "reviewed_at", "current_step"])

    application.user.account_status = application.user.AccountStatus.APPROVED
    application.user.save(update_fields=["account_status"])

    activation_request = ModuleActivationRequest.objects.select_for_update().filter(
        workspace=application.workspace,
        user=application.user,
        module=application.module,
    ).first()
    if activation_request is not None:
        activation_request.status = ModuleActivationRequest.Status.APPROVED
        activation_request.reviewed_by = actor
        activation_request.reviewed_at = timezone.now()
        activation_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])

    grant_module_access(
        actor=actor,
        workspace_id=application.workspace_id,
        user=application.user,
        module_key=application.module.key,
        permission_codenames=application.requested_role.permissions.values_list(
            "codename",
            flat=True,
        ),
        role=application.requested_role,
        ip_address=ip_address,
    )
    ApprovalHistory.objects.create(
        application=application,
        action=ApprovalHistory.Action.APPROVED,
        actor=actor,
        step=final_step,
        previous_status=previous_status,
        new_status=application.status,
    )
    record_audit_event(
        workspace=application.workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type="module_switcher.registrationapplication",
        subject_id=application.pk,
        metadata={
            "event": "registration_approved",
            "reference": application.reference_number,
            "role": application.requested_role.key,
            "status": application.status,
        },
        ip_address=ip_address,
    )
    Notification.objects.create(
        workspace=application.workspace,
        recipient=application.user,
        category=_notification_category(application.module.key),
        title="Registration approved",
        message="Your registration was approved. Your management system access is now active.",
    )
    return application


@transaction.atomic
def reject_registration_application(*, actor, application_id, reason="", ip_address=None):
    application = (
        RegistrationApplication.objects.select_for_update()
        .select_related("workspace", "user", "module", "requested_role")
        .get(pk=application_id)
    )
    if application.status != RegistrationApplication.Status.PENDING_APPROVAL:
        raise ValidationError("Only pending registrations can be rejected.")
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "A rejection reason is required."})
    if actor.pk == application.user_id:
        raise PermissionDenied("Users cannot reject their own registrations.")
    if not actor.is_superuser:
        actor_role = active_system_role(user=actor, workspace=application.workspace)
        if actor_role is None or actor_role.level <= application.requested_role.level:
            raise PermissionDenied("The reviewer cannot reject this application.")

    previous_status = application.status
    application.status = RegistrationApplication.Status.REJECTED
    application.rejection_reason = reason
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.save(
        update_fields=[
            "status",
            "rejection_reason",
            "reviewed_by",
            "reviewed_at",
        ]
    )
    application.user.account_status = application.user.AccountStatus.REJECTED
    application.user.save(update_fields=["account_status"])

    activation_request = ModuleActivationRequest.objects.select_for_update().filter(
        workspace=application.workspace,
        user=application.user,
        module=application.module,
        status=ModuleActivationRequest.Status.PENDING,
    ).first()
    if activation_request is not None:
        activation_request.status = ModuleActivationRequest.Status.REJECTED
        activation_request.reviewed_by = actor
        activation_request.reviewed_at = timezone.now()
        activation_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])

    ApprovalHistory.objects.create(
        application=application,
        action=ApprovalHistory.Action.REJECTED,
        actor=actor,
        reason=reason,
        previous_status=previous_status,
        new_status=application.status,
    )
    record_audit_event(
        workspace=application.workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type="module_switcher.registrationapplication",
        subject_id=application.pk,
        metadata={
            "event": "registration_rejected",
            "reference": application.reference_number,
            "reason": reason,
            "status": application.status,
        },
        ip_address=ip_address,
    )
    Notification.objects.create(
        workspace=application.workspace,
        recipient=application.user,
        category=_notification_category(application.module.key),
        title="Registration rejected",
        message=f"Your registration was rejected. Reason: {reason}",
    )
    return application


@transaction.atomic
def revoke_module_access(*, actor, workspace_id, user, module_key):
    workspace = _workspace_for_access_manager(actor=actor, workspace_id=workspace_id)
    grant = (
        UserModuleAccess.objects.select_for_update()
        .select_related("module")
        .filter(
            workspace=workspace,
            user=user,
            module__key=module_key,
            is_active=True,
        )
        .first()
    )
    if grant is None:
        raise ValidationError("The user has no active access to this module.")

    revoked_at = timezone.now()
    UserModuleAccess.objects.filter(pk=grant.pk).update(
        is_active=False,
        revoked_at=revoked_at,
    )
    ActiveModuleSelection.objects.filter(
        workspace=workspace,
        user=user,
        module=grant.module,
    ).delete()
    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type="module_switcher.usermoduleaccess",
        subject_id=grant.pk,
        metadata={"user_id": str(user.pk), "module": grant.module.key, "event": "access_revoked"},
    )
    grant.refresh_from_db()
    return grant


def _workspace_for_access_manager(*, actor, workspace_id):
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied
    workspace = lock_workspace_for_user(user=actor, workspace_id=workspace_id)
    is_owner = workspace.owner_id == actor.pk
    is_org_admin = workspace.organization_id and workspace.organization.memberships.filter(
        user=actor,
        status="active",
        role__module__isnull=True,
        role__permissions__module__isnull=True,
        role__permissions__codename="workspace.module_access.manage",
    ).exists()
    if not (actor.is_superuser or is_owner or is_org_admin):
        raise PermissionDenied("You cannot manage module access for this workspace.")
    return workspace
