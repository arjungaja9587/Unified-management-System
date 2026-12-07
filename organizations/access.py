from django.core.exceptions import PermissionDenied
from django.db.models import Q

from module_switcher.models import ActiveModuleSelection, UserModuleAccess
from organizations.models import Workspace


def assigned_module_grant(*, user, workspace):
    if not getattr(user, "is_authenticated", False):
        return None

    grants = UserModuleAccess.objects.filter(
        workspace=workspace,
        user=user,
        is_active=True,
        module__is_enabled=True,
    ).select_related("module")
    selection = ActiveModuleSelection.objects.filter(
        workspace=workspace,
        user=user,
    ).first()
    if selection:
        return grants.filter(module_id=selection.module_id).first()

    if grants.values("module_id").distinct().count() != 1:
        return None
    return grants.first()


def active_system_role(*, user, workspace):
    grant = assigned_module_grant(user=user, workspace=workspace)
    if grant is None:
        return None
    if grant.role_id:
        return grant.role
    explicit_role = getattr(user, "explicit_roles", None)
    if explicit_role is not None:
        assignment = (
            explicit_role.filter(
                workspace=workspace,
                is_active=True,
                role__module=grant.module,
            )
            .select_related("role")
            .first()
        )
        return assignment.role if assignment else None
    return None


def has_system_permission(*, user, workspace, permission):
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        require_workspace_module_access(
            user=user,
            workspace=workspace,
            module_key=assigned_module_grant(
                user=user,
                workspace=workspace,
            ).module.key if assigned_module_grant(user=user, workspace=workspace) else "",
            permission=permission,
        )
        return True
    except PermissionDenied:
        return False


def require_workspace_module_access(*, user, workspace, module_key, permission=None):
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied
    if not workspace.is_active:
        raise PermissionDenied
    if workspace.organization_id and not workspace.organization.is_active:
        raise PermissionDenied
    if not workspace_id_is_accessible(user, workspace):
        raise PermissionDenied
    access = UserModuleAccess.objects.filter(
        workspace=workspace,
        user=user,
        module__key=module_key,
        module__is_enabled=True,
        is_active=True,
    )
    has_module_access = access.exists()
    if user.is_superuser and permission is None:
        return True
    assignment = assigned_module_grant(user=user, workspace=workspace)
    if (
        not has_module_access
        or assignment is None
        or assignment.module.key != module_key
    ):
        raise PermissionDenied
    if permission is None and has_module_access:
        return True
    if permission and has_module_access:
        if access.filter(
            Q(
                permissions__codename=permission,
                permissions__module__key=module_key,
            )
            | Q(
                role__module__key=module_key,
                role__permissions__codename=permission,
                role__permissions__module__key=module_key,
            )
        ).exists():
            return True
        if workspace.organization_id and workspace.organization.memberships.filter(
            user=user,
            status="active",
            role__module__isnull=True,
            role__permissions__module__isnull=True,
            role__permissions__codename=permission,
        ).exists():
            return True
    raise PermissionDenied


def workspace_id_is_accessible(user, workspace):
    if user.is_superuser or workspace.owner_id == user.pk:
        return True
    if not workspace.organization_id:
        return False
    return workspace.organization.memberships.filter(
        user=user,
        status="active",
    ).exists()


def lock_workspace_for_user(*, user, workspace_id):
    if not getattr(user, "is_authenticated", False) or user.pk is None:
        raise PermissionDenied
    workspace = Workspace.objects.for_user(user).filter(
        pk=workspace_id,
        is_active=True,
    ).first()
    if workspace is None:
        raise PermissionDenied

    workspace = Workspace.objects.select_for_update().get(pk=workspace.pk)
    if not Workspace.objects.for_user(user).filter(pk=workspace.pk).exists():
        raise PermissionDenied
    if workspace.organization_id and not workspace.organization.is_active:
        raise PermissionDenied
    return workspace
