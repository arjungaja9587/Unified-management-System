from django.apps import apps
from django.contrib.admin.models import LogEntry
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.core.paginator import Paginator
from django.http import HttpResponse
import csv
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User
from audit.models import AuditLog
from audit.services import record_audit_event
from core.models import WorkspaceOwnedModel
from module_switcher.models import (
    RegistrationApplication,
    ManagementModule,
    ModuleActivationRequest,
    UserModuleAccess,
)
from organizations.models import Organization
from module_switcher.services import (
    approve_registration_application,
    reject_registration_application,
)


MODULE_APP_LABELS = {
    "student": "student",
    "employee": "employee",
    "inventory": "inventory",
    "hospital": "hospital",
    "business": "business",
}


@login_required
def admin_dashboard(request):
    if not request.user.is_superuser:
        raise PermissionDenied

    record_counts = {module_key: 0 for module_key in MODULE_APP_LABELS}
    for model in apps.get_models():
        if (
            model._meta.abstract
            or model._meta.proxy
            or model._meta.app_label not in MODULE_APP_LABELS.values()
            or not issubclass(model, WorkspaceOwnedModel)
        ):
            continue
        module_key = getattr(model, "module_key", None)
        if module_key in record_counts:
            record_counts[module_key] += model._base_manager.count()

    modules = []
    for module in ManagementModule.objects.all():
        app_label = MODULE_APP_LABELS.get(module.key)
        record_count = record_counts.get(module.key, 0)
        active_user_count = UserModuleAccess.objects.filter(
            module=module,
            module__is_enabled=True,
            is_active=True,
            user__is_active=True,
            workspace__is_active=True,
        ).filter(
            Q(workspace__organization__isnull=True)
            | Q(workspace__organization__is_active=True)
        ).values("user_id").distinct().count()
        activity_count = AuditLog.objects.filter(
            subject_type__startswith=f"{module.key}.",
        ).count()
        max_record_count = max(record_counts.values(), default=0)
        modules.append(
            {
                "module": module,
                "active_users": active_user_count,
                "records": record_count,
                "activity_count": activity_count,
                "usage_percent": (
                    round(record_count * 100 / max_record_count)
                    if max_record_count
                    else 0
                ),
                "users_url": (
                    reverse("admin:module_switcher_usermoduleaccess_changelist")
                    + f"?module__id__exact={module.pk}"
                ),
                "module_admin_url": reverse(
                    "admin:module_switcher_managementmodule_changelist"
                ),
                "app_label": app_label,
            }
        )

    recent_activity = AuditLog.objects.select_related(
        "workspace",
        "actor",
    ).order_by("-created_at")[:8]
    recent_admin_changes = LogEntry.objects.select_related(
        "user",
        "content_type",
    ).order_by("-action_time")[:8]

    total_records = sum(record_counts.values())
    pending_applications = (
        RegistrationApplication.objects.filter(
            status=RegistrationApplication.Status.PENDING_APPROVAL
        )
        .select_related(
            "user",
            "module",
            "requested_role",
            "workspace",
            "workspace__organization",
        )
        .order_by("-submitted_at")[:10]
    )
    pending_application_count = RegistrationApplication.objects.filter(
        status=RegistrationApplication.Status.PENDING_APPROVAL
    ).count()
    approved_application_count = RegistrationApplication.objects.filter(
        status=RegistrationApplication.Status.APPROVED
    ).count()
    rejected_application_count = RegistrationApplication.objects.filter(
        status=RegistrationApplication.Status.REJECTED
    ).count()
    context = {
        "active_page": "admin",
        "total_users": User.objects.count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "pending_users": User.objects.filter(account_status=User.AccountStatus.PENDING_APPROVAL).count(),
        "approved_users": User.objects.filter(account_status=User.AccountStatus.APPROVED).count(),
        "rejected_users": User.objects.filter(account_status=User.AccountStatus.REJECTED).count(),
        "suspended_users": User.objects.filter(account_status=User.AccountStatus.SUSPENDED).count(),
        "deactivated_users": User.objects.filter(account_status=User.AccountStatus.DEACTIVATED).count(),
        "total_organizations": Organization.objects.count(),
        "active_organizations": Organization.objects.filter(is_active=True).count(),
        "total_records": total_records,
        "pending_application_count": pending_application_count,
        "approved_application_count": approved_application_count,
        "rejected_application_count": rejected_application_count,
        "pending_applications": pending_applications,
        "pending_activation_requests": ModuleActivationRequest.objects.filter(
            status=ModuleActivationRequest.Status.PENDING
        ).count(),
        "modules": modules,
        "recent_registrations": User.objects.order_by("-date_joined")[:8],
        "recent_activity": recent_activity,
        "recent_admin_changes": recent_admin_changes,
        "links": {
            "users": reverse("admin:accounts_user_changelist"),
            "organizations": reverse("admin:organizations_organization_changelist"),
            "workspaces": reverse("admin:organizations_workspace_changelist"),
            "modules": reverse("admin:module_switcher_managementmodule_changelist"),
            "access": reverse("admin:module_switcher_usermoduleaccess_changelist"),
            "requests": reverse("admin:module_switcher_moduleactivationrequest_changelist"),
            "applications": reverse("admin:module_switcher_registrationapplication_changelist"),
            "approval_history": reverse("admin:module_switcher_approvalhistory_changelist"),
            "workflows": reverse("admin:module_switcher_approvalworkflow_changelist"),
            "id_configurations": reverse("admin:module_switcher_idconfiguration_changelist"),
            "identifier_history": reverse("admin:module_switcher_identifierhistory_changelist"),
            "roles": reverse("admin:permissions_role_changelist"),
            "permissions": reverse("admin:permissions_permission_changelist"),
            "audit": reverse("admin:audit_auditlog_changelist"),
            "admin_log": reverse("admin:admin_logentry_changelist"),
        },
    }
    return render(request, "pages/admin_dashboard.html", context)


def _require_super_admin(request):
    if not request.user.is_superuser:
        raise PermissionDenied


@login_required
def admin_application_center(request):
    _require_super_admin(request)
    queryset = (
        RegistrationApplication.objects.select_related(
            "user",
            "workspace",
            "workspace__organization",
            "module",
            "requested_role",
        )
        .order_by("-submitted_at")
    )
    status = request.GET.get("status", "").strip()
    module_key = request.GET.get("module", "").strip()
    organization = request.GET.get("organization", "").strip()
    search = request.GET.get("q", "").strip()[:100]
    if status:
        queryset = queryset.filter(status=status)
    if module_key:
        queryset = queryset.filter(module__key=module_key)
    if organization:
        queryset = queryset.filter(
            Q(workspace__organization__name__icontains=organization)
        )
    if search:
        queryset = queryset.filter(
            Q(reference_number__icontains=search)
            | Q(user__username__icontains=search)
            | Q(user__email__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
        )
    page = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "pages/admin_applications.html",
        {
            "active_page": "admin",
            "applications": page,
            "page_obj": page,
            "status": status,
            "module_key": module_key,
            "organization": organization,
            "query": search,
            "modules": ManagementModule.objects.filter(is_enabled=True),
            "status_choices": RegistrationApplication.Status.choices,
        },
    )


@login_required
def admin_application_detail(request, application_id):
    _require_super_admin(request)
    application = get_object_or_404(
        RegistrationApplication.objects.select_related(
            "user",
            "workspace",
            "workspace__organization",
            "module",
            "requested_role",
            "reviewed_by",
        ),
        pk=application_id,
    )
    if request.method == "POST":
        action = request.POST.get("action", "").strip()
        if action == "approve":
            try:
                approve_registration_application(
                    actor=request.user,
                    application_id=application.pk,
                    ip_address=request.META.get("REMOTE_ADDR"),
                )
                messages.success(request, "Registration application approved.")
            except (PermissionDenied, ValidationError) as exc:
                messages.error(request, str(exc))
        elif action == "reject":
            reason = request.POST.get("reason", "").strip()
            if not reason:
                messages.error(request, "A rejection reason is required.")
            else:
                try:
                    reject_registration_application(
                        actor=request.user,
                        application_id=application.pk,
                        reason=reason,
                        ip_address=request.META.get("REMOTE_ADDR"),
                    )
                    messages.success(request, "Registration application rejected.")
                except (PermissionDenied, ValidationError) as exc:
                    messages.error(request, str(exc))
        else:
            messages.error(request, "A valid approval action is required.")
        return redirect("admin_application_detail", application_id=application.pk)
    return render(
        request,
        "pages/admin_application_detail.html",
        {
            "active_page": "admin",
            "application": application,
            "history": application.approval_history.select_related("actor", "step").all(),
        },
    )


@login_required
def admin_user_center(request):
    _require_super_admin(request)
    queryset = User.objects.all().order_by("-date_joined")
    search = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "").strip()
    module_key = request.GET.get("module", "").strip()
    if search:
        queryset = queryset.filter(
            Q(username__icontains=search)
            | Q(email__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
        )
    if status:
        queryset = queryset.filter(account_status=status)
    if module_key:
        queryset = queryset.filter(
            module_access__module__key=module_key,
            module_access__is_active=True,
        ).distinct()
    page = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "pages/admin_users.html",
        {
            "active_page": "admin",
            "users": page,
            "page_obj": page,
            "query": search,
            "status": status,
            "module_key": module_key,
            "status_choices": User.AccountStatus.choices,
            "modules": ManagementModule.objects.filter(is_enabled=True),
        },
    )


@login_required
@require_POST
@transaction.atomic
def admin_set_user_status(request, user_id):
    _require_super_admin(request)
    target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
    if target.pk == request.user.pk:
        messages.error(request, "Super Admin accounts cannot be changed from this screen.")
        return redirect("admin_user_center")
    status = request.POST.get("status", "").strip()
    valid_statuses = {choice[0] for choice in User.AccountStatus.choices}
    if status not in valid_statuses:
        messages.error(request, "A valid account status is required.")
        return redirect("admin_user_center")

    target.account_status = status
    target.is_active = status not in (
        User.AccountStatus.SUSPENDED,
        User.AccountStatus.DEACTIVATED,
        User.AccountStatus.REJECTED,
    )
    target.save(update_fields=["account_status", "is_active"])
    workspace_ids = set(
        target.owned_workspaces.filter(is_active=True).values_list("pk", flat=True)
    )
    workspace_ids.update(
        target.module_access.filter(is_active=True).values_list("workspace_id", flat=True)
    )
    from organizations.models import Workspace

    for workspace in Workspace.objects.filter(pk__in=workspace_ids):
        record_audit_event(
            workspace=workspace,
            actor=request.user,
            action=AuditLog.Action.UPDATE,
            subject_type="accounts.user",
            subject_id=target.pk,
            metadata={"event": "account_status_changed", "status": status},
            ip_address=request.META.get("REMOTE_ADDR"),
        )
    messages.success(request, f"{target.username} account status changed to {status}.")
    return redirect("admin_user_center")


@login_required
def admin_audit_center(request):
    _require_super_admin(request)
    queryset = AuditLog.objects.select_related(
        "workspace",
        "actor",
    ).order_by("-created_at")
    search = request.GET.get("q", "").strip()[:100]
    action = request.GET.get("action", "").strip()
    subject = request.GET.get("subject", "").strip()[:100]
    if search:
        queryset = queryset.filter(
            Q(subject_type__icontains=search)
            | Q(subject_id__icontains=search)
            | Q(actor__username__icontains=search)
            | Q(workspace__name__icontains=search)
        )
    if action:
        queryset = queryset.filter(action=action)
    if subject:
        queryset = queryset.filter(subject_type__icontains=subject)

    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="ums-audit-log.csv"'
        writer = csv.writer(response)
        writer.writerow([
            "Date",
            "Workspace",
            "Actor",
            "Action",
            "Subject type",
            "Subject ID",
            "IP address",
        ])
        for event in queryset.iterator():
            writer.writerow([
                event.created_at.isoformat(),
                event.workspace.name,
                event.actor.username if event.actor else "System",
                event.action,
                event.subject_type,
                event.subject_id,
                event.ip_address or "",
            ])
        record_audit_event(
            workspace=queryset.first().workspace if queryset.exists() else None,
            actor=request.user,
            action=AuditLog.Action.EXPORT,
            subject_type="audit.auditlog",
            subject_id="",
            metadata={"event": "audit_log_export", "row_count": queryset.count()},
            ip_address=request.META.get("REMOTE_ADDR"),
        ) if queryset.exists() else None
        return response

    page = Paginator(queryset, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "pages/admin_audit.html",
        {
            "active_page": "admin",
            "events": page,
            "page_obj": page,
            "query": search,
            "action": action,
            "subject": subject,
            "action_choices": AuditLog.Action.choices,
        },
    )
