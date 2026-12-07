from uuid import uuid4

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.forms import ProfileSettingsForm, RegistrationForm
from module_switcher.models import (
    ManagementModule,
    ModuleActivationRequest,
    RegistrationApplication,
    UserModuleAccess,
)
from module_switcher.services import (
    activate_module,
    request_module_activation,
)
from organizations.access import (
    active_system_role,
    assigned_module_grant,
    require_workspace_module_access,
)
from organizations.models import (
    Organization,
    OrganizationMembership,
    Workspace,
)
from permissions.models import Role
from notifications.models import Notification
from audit.models import AuditLog
from audit.services import record_audit_event
from student.models import (
    Attendance,
    Course,
    FeeRecord,
    Marks,
    Student,
    Subject,
)


MODULE_PRESENTATION = {
    "student": ("bi-mortarboard", "violet"),
    "employee": ("bi-people", "blue"),
    "inventory": ("bi-box-seam", "orange"),
    "hospital": ("bi-heart-pulse", "red"),
    "business": ("bi-briefcase", "green"),
}


def _module_cards():
    cards = []
    for module in ManagementModule.objects.filter(is_enabled=True):
        icon, color = MODULE_PRESENTATION.get(module.key, ("bi-grid", "violet"))
        cards.append(
            {
                "name": module.name,
                "slug": module.key,
                "description": module.description,
                "icon": icon,
                "color": color,
            }
        )
    return cards


def _workspace_for_request(request):
    workspaces = list(
        Workspace.objects.for_user(request.user)
        .filter(is_active=True)
        .select_related("organization")
        .order_by("name")
    )
    active_workspace_id = request.session.get("active_workspace_id")
    workspace = next(
        (item for item in workspaces if str(item.pk) == str(active_workspace_id)),
        None,
    )
    if workspace is None and len(workspaces) == 1:
        workspace = workspaces[0]
        request.session["active_workspace_id"] = str(workspace.pk)
    elif workspace is None:
        request.session.pop("active_workspace_id", None)
    return workspaces, workspace


def _dashboard_redirect(request):
    if request.user.is_superuser:
        return redirect("admin_dashboard")
    if request.user.account_status in (
        request.user.AccountStatus.PENDING_APPROVAL,
        request.user.AccountStatus.REJECTED,
        request.user.AccountStatus.SUSPENDED,
        request.user.AccountStatus.DEACTIVATED,
    ):
        application = (
            RegistrationApplication.objects.filter(user=request.user)
            .order_by("-submitted_at")
            .first()
        )
        if application:
            activation_request = ModuleActivationRequest.objects.filter(
                workspace=application.workspace,
                user=request.user,
                module=application.module,
            ).first()
            if activation_request:
                return redirect("pending_activation", request_id=activation_request.pk)
        return redirect("authorized_module_selection")

    _, workspace = _workspace_for_request(request)
    if workspace is None:
        return redirect("authorized_module_selection")

    grant = assigned_module_grant(user=request.user, workspace=workspace)
    if grant:
        return redirect(
            "module_dashboard",
            workspace_id=workspace.pk,
            module_key=grant.module.key,
        )
    if (
        UserModuleAccess.objects.filter(
            workspace=workspace,
            user=request.user,
            is_active=True,
            module__is_enabled=True,
        ).values("module_id").distinct().count()
        > 1
    ):
        messages.warning(
            request,
            "Multiple management systems are active in this workspace. Ask an administrator to confirm one assignment.",
        )
    return redirect("authorized_module_selection")


def system_selection(request):
    if request.user.is_authenticated:
        return _dashboard_redirect(request)
    return render(
        request,
        "pages/system_selection.html",
        {"modules": _module_cards()},
    )


def landing(request):
    return render(request, "pages/landing.html", {"modules": _module_cards()})


def login_view(request):
    if request.user.is_authenticated:
        return _dashboard_redirect(request)

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        if user.account_status in (
            user.AccountStatus.SUSPENDED,
            user.AccountStatus.DEACTIVATED,
        ):
            messages.error(request, "This account cannot access the platform.")
        else:
            login(request, user)
            return _dashboard_redirect(request)
    return render(request, "pages/login.html", {"form": form})


def register(request, module_key):
    module = get_object_or_404(
        ManagementModule,
        key=module_key,
        is_enabled=True,
    )
    if request.user.is_authenticated:
        return _dashboard_redirect(request)

    form = RegistrationForm(request.POST or None, module=module)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            requested_role = Role.objects.select_for_update().get(
                pk=form.cleaned_data["requested_role"],
                module=module,
                is_system=True,
            )
            if form.cleaned_data["account_type"] == RegistrationForm.AccountType.ORGANIZATION:
                organization_name = form.cleaned_data["organization_name"].strip()
                organization = Organization.objects.create(
                    name=organization_name,
                    slug=f"{slugify(organization_name)}-{uuid4().hex[:8]}",
                    legal_name=form.cleaned_data["organization_legal_name"].strip(),
                    email=form.cleaned_data["email"],
                    phone_number=form.cleaned_data["phone_number"],
                )
                role = Role.objects.get(
                    key="organization_admin",
                    organization__isnull=True,
                )
                OrganizationMembership.objects.create(
                    organization=organization,
                    user=user,
                    role=role,
                    status=OrganizationMembership.Status.ACTIVE,
                )
                workspace = Workspace.objects.create(
                    organization=organization,
                    owner=user,
                    name=organization.name,
                )
            else:
                workspace = Workspace.objects.create(
                    owner=user,
                    name="Personal workspace",
                )

            activation_request = request_module_activation(
                user=user,
                workspace_id=workspace.pk,
                module_key=module.key,
            )
            reference_number = f"UMS-{timezone.now().strftime('%Y%m%d')}-{uuid4().hex[:8].upper()}"
            details = {
                "department": form.cleaned_data["department"].strip(),
                "course": form.cleaned_data["course"].strip(),
                "academic_year": form.cleaned_data["academic_year"].strip(),
                "grade": form.cleaned_data["grade"].strip(),
                "designation": form.cleaned_data["designation"].strip(),
                "specialization": form.cleaned_data["specialization"].strip(),
                "professional_details": form.cleaned_data["professional_details"].strip(),
                "additional_information": form.cleaned_data["additional_information"].strip(),
                "phone_number": form.cleaned_data["phone_number"].strip(),
            }
            application = RegistrationApplication.objects.create(
                reference_number=reference_number,
                workspace=workspace,
                user=user,
                module=module,
                requested_role=requested_role,
                status=RegistrationApplication.Status.PENDING_APPROVAL,
                details=details,
            )
            user.account_status = user.AccountStatus.PENDING_APPROVAL
            user.application_reference = reference_number
            user.save(update_fields=["account_status", "application_reference"])
            Notification.objects.create(
                workspace=workspace,
                recipient=user,
                category=(
                    Notification.Category.STUDENT
                    if module.key == "student"
                    else Notification.Category.EMPLOYEE
                    if module.key == "employee"
                    else Notification.Category.INVENTORY
                    if module.key == "inventory"
                    else Notification.Category.HOSPITAL
                    if module.key == "hospital"
                    else Notification.Category.BUSINESS
                ),
                title="Registration submitted",
                message="Your registration is awaiting administrator approval.",
                target_url=reverse("pending_activation", args=[activation_request.pk]),
            )
            record_audit_event(
                workspace=workspace,
                actor=user,
                action=AuditLog.Action.CREATE,
                subject_type="module_switcher.registrationapplication",
                subject_id=application.pk,
                metadata={
                    "reference": reference_number,
                    "module": module.key,
                    "role": requested_role.key,
                    "status": application.status,
                },
            )

        login(request, user)
        return redirect(
            "pending_activation",
            request_id=activation_request.pk,
        )

    return render(
        request,
        "pages/register.html",
        {"form": form, "module": module},
    )


@login_required
def pending_activation(request, request_id):
    activation_request = get_object_or_404(
        ModuleActivationRequest.objects.select_related("module", "workspace"),
        pk=request_id,
        user=request.user,
    )
    application = RegistrationApplication.objects.filter(
        workspace=activation_request.workspace,
        user=request.user,
        module=activation_request.module,
    ).order_by("-submitted_at").first()
    if activation_request.status == ModuleActivationRequest.Status.APPROVED:
        return _dashboard_redirect(request)
    return render(
        request,
        "pages/pending_activation.html",
        {
            "activation_request": activation_request,
            "application": application,
        },
    )


@login_required
def dashboard(request):
    return _dashboard_redirect(request)


def dashboard_preview(request):
    return render(
        request,
        "pages/dashboard.html",
        {"modules": _module_cards(), "active_page": "overview"},
    )


def module_selection(request):
    if request.user.is_authenticated:
        return _dashboard_redirect(request)
    return render(
        request,
        "pages/module_selection.html",
        {"modules": _module_cards(), "active_page": "modules"},
    )


@login_required
def authorized_module_selection(request):
    if request.user.is_superuser:
        return redirect("admin:index")

    workspaces, workspace = _workspace_for_request(request)
    if request.method == "POST" and request.POST.get("workspace_id"):
        selected_workspace = get_object_or_404(
            Workspace.objects.for_user(request.user).filter(is_active=True),
            pk=request.POST["workspace_id"],
        )
        request.session["active_workspace_id"] = str(selected_workspace.pk)
        return redirect("authorized_module_selection")

    if request.method == "POST" and request.POST.get("module_key"):
        raise PermissionDenied(
            "Ordinary users cannot change their assigned management system."
        )

    assigned_grant = (
        assigned_module_grant(user=request.user, workspace=workspace)
        if workspace is not None
        else None
    )
    pending_requests = ModuleActivationRequest.objects.none()
    if workspace is not None:
        pending_requests = ModuleActivationRequest.objects.filter(
            workspace=workspace,
            user=request.user,
            status=ModuleActivationRequest.Status.PENDING,
        )

    context = {
        "modules": (
            [{
                "name": assigned_grant.module.name,
                "slug": assigned_grant.module.key,
                "description": assigned_grant.module.description,
                "icon": MODULE_PRESENTATION.get(assigned_grant.module.key, ("bi-grid", "violet"))[0],
                "color": MODULE_PRESENTATION.get(assigned_grant.module.key, ("bi-grid", "violet"))[1],
            }]
            if assigned_grant
            else []
        ),
        "workspaces": workspaces,
        "workspace": workspace,
        "authorized_module_keys": (
            {assigned_grant.module.key} if assigned_grant else set()
        ),
        "pending_module_keys": set(pending_requests.values_list("module__key", flat=True)),
        "active_page": "modules",
    }
    return render(request, "pages/module_access_selection.html", context)


@login_required
def module_dashboard(request, workspace_id, module_key):
    workspace = get_object_or_404(
        Workspace.objects.for_user(request.user).filter(is_active=True),
        pk=workspace_id,
    )
    module = get_object_or_404(
        ManagementModule,
        key=module_key,
        is_enabled=True,
    )
    try:
        require_workspace_module_access(
            user=request.user,
            workspace=workspace,
            module_key=module.key,
        )
    except PermissionDenied:
        return HttpResponseForbidden("You do not have access to this management module.")

    activate_module(
        user=request.user,
        workspace_id=workspace.pk,
        module_key=module.key,
    )
    request.session["active_workspace_id"] = str(workspace.pk)
    role = active_system_role(user=request.user, workspace=workspace)
    student_stats = None
    student_chart_labels = []
    student_chart_values = []
    if module.key == "student":
        student_queryset = Student.objects.for_user(
            request.user,
            permission="student.read",
        ).filter(workspace=workspace)
        own_profile = student_queryset.filter(user=request.user).first()
        if own_profile:
            student_queryset = Student.objects.filter(
                pk=own_profile.pk,
                workspace=workspace,
            )
            own_attendance = own_profile.attendance_percentage()
            pending_fees = FeeRecord.objects.for_user(
                request.user,
                permission="student.manage",
            ).filter(
                workspace=workspace,
                student=own_profile,
                status__in=[FeeRecord.Status.DUE, FeeRecord.Status.PARTIAL],
            ).count()
        else:
            own_attendance = 0
            pending_fees = FeeRecord.objects.for_user(
                request.user,
                permission="student.manage",
            ).filter(workspace=workspace, status__in=["due", "partial"]).count()
        student_stats = {
            "students": student_queryset.count(),
            "subjects": Subject.objects.for_user(
                request.user,
                permission="student.read",
            ).filter(workspace=workspace).count(),
            "attendance": own_attendance,
            "pending_fees": pending_fees,
        }
        from django.utils import timezone
        today = timezone.localdate()
        for offset in range(5, -1, -1):
            month_number = today.year * 12 + today.month - 1 - offset
            year, month_index = divmod(month_number, 12)
            month_index += 1
            month_name = f"{year}-{month_index:02d}"
            student_chart_labels.append(month_name)
            student_chart_values.append(
                Marks.objects.for_user(
                    request.user,
                    permission="student.read",
                ).filter(
                    workspace=workspace,
                    examination__exam_date__year=year,
                    examination__exam_date__month=month_index,
                ).count()
            )
    icon, color = MODULE_PRESENTATION.get(module.key, ("bi-grid", "violet"))
    return render(
        request,
        "pages/module_dashboard.html",
        {
            "module": {
                "name": module.name,
                "slug": module.key,
                "description": module.description,
                "icon": icon,
                "color": color,
            },
            "workspace": workspace,
            "role_name": role.name if role else None,
            "role_level": role.level if role else None,
            "student_stats": student_stats,
            "student_chart_labels": student_chart_labels,
            "student_chart_values": student_chart_values,
            "active_page": "overview",
        },
    )


def module_workspace(request, module_slug):
    module = get_object_or_404(
        ManagementModule,
        key=module_slug,
        is_enabled=True,
    )
    if request.user.is_authenticated:
        workspaces = list(
            Workspace.objects.for_user(request.user)
            .filter(is_active=True)
            .select_related("organization")
            .order_by("name")
        )
        selected_workspace_id = str(
            request.session.get("active_workspace_id", "")
        )
        assigned_grants = [
            grant
            for workspace in workspaces
            if (
                not selected_workspace_id
                or str(workspace.pk) == selected_workspace_id
            )
            for grant in [assigned_module_grant(user=request.user, workspace=workspace)]
            if grant and grant.module_id == module.pk
        ]
        if len(assigned_grants) == 1:
            grant = assigned_grants[0]
            return redirect(
                "module_dashboard",
                workspace_id=grant.workspace_id,
                module_key=module.key,
            )
        if len(assigned_grants) > 1:
            return redirect("authorized_module_selection")
        if not assigned_grants:
            raise PermissionDenied(
                "You do not have access to this management module."
            )

    icon, color = MODULE_PRESENTATION.get(module.key, ("bi-grid", "violet"))
    module_context = {
        "name": module.name,
        "slug": module.key,
        "description": module.description,
        "icon": icon,
        "color": color,
    }
    return render(
        request,
        "pages/module_workspace.html",
        {
            "module": module_context,
            "active_page": "modules",
        },
    )


def module_search(request):
    query = request.GET.get("q", "").strip()[:100]
    modules = ManagementModule.objects.filter(is_enabled=True)
    if query:
        modules = modules.filter(
            Q(name__icontains=query) | Q(description__icontains=query)
        )

    authorized_modules = {}
    if request.user.is_authenticated:
        accessible_workspaces = Workspace.objects.for_user(request.user).filter(
            is_active=True
        )
        selected_workspace_id = request.session.get("active_workspace_id")
        selected_workspace = accessible_workspaces.filter(
            pk=selected_workspace_id
        ).first()
        if selected_workspace is not None:
            search_workspaces = [selected_workspace]
        else:
            search_workspaces = list(accessible_workspaces.order_by("name"))
        for workspace in search_workspaces:
            grant = assigned_module_grant(user=request.user, workspace=workspace)
            if grant:
                authorized_modules.setdefault(grant.module_id, grant)

    results = []
    for module in modules:
        grant = authorized_modules.get(module.pk)
        icon, color = MODULE_PRESENTATION.get(module.key, ("bi-grid", "violet"))
        results.append(
            {
                "module": module,
                "icon": icon,
                "color": color,
                "url": (
                    reverse(
                        "module_dashboard",
                        kwargs={
                            "workspace_id": grant.workspace_id,
                            "module_key": module.key,
                        },
                    )
                    if grant
                    else reverse("module_workspace", args=[module.key])
                ),
                "action": "Open module" if grant else "View details",
            }
        )

    return render(
        request,
        "pages/module_search.html",
        {"query": query, "results": results, "active_page": "search"},
    )


@login_required
def profile_settings(request):
    form = ProfileSettingsForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your account settings have been saved.")
        return redirect("profile_settings")
    return render(
        request,
        "pages/profile_settings.html",
        {"form": form, "active_page": "settings"},
    )


@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect("landing")
