from dataclasses import dataclass
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import FieldDoesNotExist, PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.forms import modelform_factory
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from audit.models import AuditLog
from audit.services import (
    delete_medical_record_for_user,
    get_medical_record_for_user,
    record_audit_event,
    save_medical_record_for_user,
)
from business.models import Customer, Invoice, Project, Task, Transaction
from employee.models import (
    Department as EmployeeDepartment,
    Designation,
    Employee,
    EmployeeAttendance,
    LeaveRequest,
    PayrollRecord,
)
from hospital.models import (
    Appointment,
    Doctor,
    HospitalBill,
    MedicalRecord,
    Patient,
    Prescription,
)
from hospital.services import schedule_appointment, update_appointment
from inventory.models import (
    Category,
    Product,
    StockMovement,
    Supplier,
    record_stock_movement,
)
from module_switcher.models import ManagementModule
from module_switcher.services import activate_module
from module_switcher.identifiers import reserve_identifier
from organizations.access import (
    active_system_role,
    require_workspace_module_access,
)
from organizations.models import Workspace
from student.models import (
    Attendance,
    Course,
    Department as StudentDepartment,
    Examination,
    FeeRecord,
    Marks,
    Student,
    Subject,
    FeeStructure,
    FeePayment,
    Announcement,
)


@dataclass(frozen=True)
class RecordResource:
    key: str
    label: str
    model: type[models.Model]
    fields: tuple[str, ...]
    columns: tuple[str, ...]
    read_permission: str
    write_permission: str | None
    search_fields: tuple[str, ...] = ()
    actor_field: str | None = None
    form_kind: str | None = None
    create_fields: tuple[str, ...] | None = None
    editable: bool = True
    deletable: bool = True
    creatable: bool = True


def _resource(
    key,
    label,
    model,
    fields,
    columns,
    read_permission,
    write_permission,
    search_fields=(),
    actor_field=None,
    form_kind=None,
    create_fields=None,
    editable=True,
    deletable=True,
    creatable=True,
):
    return RecordResource(
        key=key,
        label=label,
        model=model,
        fields=tuple(fields),
        columns=tuple(columns),
        read_permission=read_permission,
        write_permission=write_permission,
        search_fields=tuple(search_fields),
        actor_field=actor_field,
        form_kind=form_kind,
        create_fields=tuple(create_fields) if create_fields else None,
        editable=editable,
        deletable=deletable,
        creatable=creatable,
    )


RECORD_RESOURCES = {
    "student": (
        _resource("departments", "Departments", StudentDepartment, ("name", "code", "description", "hod", "teachers", "is_active"), ("name", "code", "hod", "is_active"), "student.read", "student.manage", ("name", "code")),
        _resource("courses", "Courses", Course, ("department", "name", "code", "description", "duration_months", "year", "is_active"), ("code", "name", "department", "year", "is_active"), "student.read", "student.manage", ("name", "code")),
        _resource("subjects", "Subjects", Subject, ("course", "name", "code", "description", "teacher", "is_active"), ("code", "name", "course", "teacher", "is_active"), "student.read", "student.manage", ("name", "code")),
        _resource("students", "Students", Student, ("department", "course", "admission_number", "first_name", "last_name", "email", "phone_number", "date_of_birth", "admission_date", "status", "notes", "profile_photo", "document"), ("admission_number", "first_name", "last_name", "course", "status"), "student.read", "student.manage", ("admission_number", "first_name", "last_name", "email")),
        _resource("attendance", "Attendance", Attendance, ("student", "course", "attendance_date", "status", "note"), ("student", "course", "attendance_date", "status"), "student.read", "student.manage", ("status", "note"), actor_field="recorded_by"),
        _resource("examinations", "Examinations", Examination, ("course", "name", "exam_date", "maximum_marks", "is_published"), ("name", "course", "exam_date", "maximum_marks", "is_published"), "student.read", "student.manage", ("name",)),
        _resource("marks", "Marks", Marks, ("examination", "subject", "student", "score", "remarks"), ("examination", "subject", "student", "score"), "student.read", "student.manage", ("remarks",), actor_field="entered_by"),
        _resource("fee-structures", "Fee structures", FeeStructure, ("course", "name", "amount", "currency", "due_date", "is_active"), ("name", "course", "amount", "currency", "due_date", "is_active"), "student.manage", "student.manage", ("name",)),
        _resource("fees", "Fee records", FeeRecord, ("student", "reference", "description", "amount", "amount_paid", "currency", "due_date", "status"), ("reference", "student", "amount", "amount_paid", "due_date", "status"), "student.manage", "student.manage", ("reference", "description")),
        _resource("fee-payments", "Fee payments", FeePayment, ("fee_record", "amount", "paid_at", "payment_method", "reference"), ("fee_record", "amount", "paid_at", "payment_method", "reference"), "student.manage", "student.manage", ("reference",), actor_field="received_by"),
        _resource("announcements", "Announcements", Announcement, ("title", "body", "course", "department", "published_at", "is_published"), ("title", "course", "department", "published_at", "is_published"), "student.read", "student.announcements.manage", ("title", "body"), actor_field="published_by"),
    ),
    "employee": (
        _resource("departments", "Departments", EmployeeDepartment, ("name", "code", "description", "is_active"), ("name", "code", "is_active"), "employee.read", "employee.manage", ("name", "code")),
        _resource("designations", "Designations", Designation, ("department", "title", "grade", "description", "is_active"), ("title", "department", "grade", "is_active"), "employee.read", "employee.manage", ("title", "grade")),
        _resource("employees", "Employees", Employee, ("department", "designation", "employee_number", "first_name", "last_name", "email", "phone_number", "hire_date", "status"), ("employee_number", "first_name", "last_name", "department", "designation", "status"), "employee.read", "employee.manage", ("employee_number", "first_name", "last_name", "email")),
        _resource("attendance", "Attendance", EmployeeAttendance, ("employee", "attendance_date", "status", "check_in", "check_out", "note"), ("employee", "attendance_date", "status", "check_in", "check_out"), "employee.read", "employee.manage", ("status", "note")),
        _resource("leave-requests", "Leave requests", LeaveRequest, ("employee", "leave_type", "start_date", "end_date", "reason", "status"), ("employee", "leave_type", "start_date", "end_date", "status"), "employee.read", "employee.manage", ("leave_type", "reason")),
        _resource("payroll", "Payroll records", PayrollRecord, ("employee", "period_start", "period_end", "gross_pay", "deductions", "net_pay", "currency", "paid_at", "reference"), ("employee", "period_start", "period_end", "net_pay", "currency", "paid_at"), "employee.manage", "employee.manage", ("reference",)),
    ),
    "inventory": (
        _resource("categories", "Categories", Category, ("name", "code", "parent", "description"), ("name", "code", "parent"), "inventory.read", "stock.manage", ("name", "code")),
        _resource("suppliers", "Suppliers", Supplier, ("name", "email", "phone_number", "contact_name", "tax_identifier", "address", "is_active"), ("name", "contact_name", "email", "phone_number", "is_active"), "inventory.read", "stock.manage", ("name", "contact_name", "email")),
        _resource("products", "Products", Product, ("category", "supplier", "sku", "name", "description", "unit", "unit_price", "reorder_level", "currency", "is_active"), ("sku", "name", "category", "stock_on_hand", "reorder_level", "is_active"), "inventory.read", "stock.manage", ("sku", "name", "description")),
        _resource("stock-movements", "Stock movements", StockMovement, ("product", "kind", "quantity_delta", "unit_cost", "reference", "note", "recorded_by"), ("product", "kind", "quantity_delta", "reference", "created_at"), "inventory.read", "stock.manage", ("reference", "note"), form_kind="stock_movement", editable=False, deletable=False),
    ),
    "hospital": (
        _resource("patients", "Patients", Patient, ("patient_number", "first_name", "last_name", "date_of_birth", "sex", "phone_number", "email", "address", "emergency_contact_name", "emergency_contact_phone", "status"), ("patient_number", "first_name", "last_name", "phone_number", "status"), "hospital.read", "appointment.manage", ("patient_number", "first_name", "last_name", "phone_number", "email")),
        _resource("doctors", "Doctors", Doctor, ("doctor_number", "first_name", "last_name", "specialty", "email", "phone_number", "is_active"), ("doctor_number", "first_name", "last_name", "specialty", "is_active"), "hospital.read", "appointment.manage", ("doctor_number", "first_name", "last_name", "specialty")),
        _resource("appointments", "Appointments", Appointment, ("patient", "doctor", "scheduled_start", "scheduled_end", "reason", "status"), ("patient", "doctor", "scheduled_start", "scheduled_end", "status"), "hospital.read", "appointment.manage", ("reason", "status"), actor_field="created_by", form_kind="appointment", create_fields=("patient", "doctor", "scheduled_start", "scheduled_end", "reason")),
        _resource("medical-records", "Medical records", MedicalRecord, ("patient", "doctor", "appointment", "recorded_at", "diagnosis", "clinical_notes"), ("patient", "doctor", "recorded_at"), "medical_record.read", "medical_record.write", ("diagnosis", "clinical_notes"), actor_field="created_by", form_kind="medical_record"),
        _resource("prescriptions", "Prescriptions", Prescription, ("patient", "doctor", "appointment", "medication", "dosage", "instructions", "prescribed_at", "starts_on", "ends_on"), ("patient", "medication", "dosage", "prescribed_at", "ends_on"), "prescription.read", "prescription.write", ("medication", "dosage", "instructions"), actor_field="created_by"),
        _resource("bills", "Hospital bills", HospitalBill, ("patient", "appointment", "bill_number", "description", "amount", "amount_paid", "currency", "due_date", "status", "issued_at"), ("bill_number", "patient", "amount", "amount_paid", "due_date", "status"), "hospital.billing.manage", "hospital.billing.manage", ("bill_number", "description")),
    ),
    "business": (
        _resource("customers", "Customers", Customer, ("customer_number", "name", "company_name", "email", "phone_number", "billing_address", "notes", "is_active"), ("customer_number", "name", "company_name", "email", "phone_number", "is_active"), "business.read", "customer.manage", ("name", "company_name", "email")),
        _resource("projects", "Projects", Project, ("customer", "code", "name", "description", "starts_on", "due_on", "status", "budget", "currency"), ("code", "name", "customer", "starts_on", "due_on", "status"), "business.read", "project.manage", ("code", "name", "description")),
        _resource("tasks", "Tasks", Task, ("project", "title", "description", "due_at", "status", "priority"), ("title", "project", "due_at", "status", "priority"), "business.read", "project.manage", ("title", "description"), actor_field="created_by"),
        _resource("invoices", "Invoices", Invoice, ("customer", "project", "invoice_number", "issued_on", "due_on", "subtotal", "tax_amount", "total", "amount_paid", "currency", "status", "notes"), ("invoice_number", "customer", "issued_on", "due_on", "total", "amount_paid", "status"), "invoice.manage", "invoice.manage", ("invoice_number", "notes")),
        _resource("transactions", "Transactions", Transaction, ("kind", "category", "description", "amount", "currency", "occurred_on", "customer", "project", "invoice", "reference"), ("kind", "category", "description", "amount", "occurred_on", "reference"), "invoice.manage", "invoice.manage", ("category", "description", "reference")),
    ),
}

RESOURCE_LOOKUP = {
    (module_key, resource.key): resource
    for module_key, resources in RECORD_RESOURCES.items()
    for resource in resources
}

MODULE_PRESENTATION = {
    "student": ("bi-mortarboard", "violet"),
    "employee": ("bi-people", "blue"),
    "inventory": ("bi-box-seam", "orange"),
    "hospital": ("bi-heart-pulse", "red"),
    "business": ("bi-briefcase", "green"),
}


class StockMovementForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none())
    kind = forms.ChoiceField(choices=StockMovement.Kind.choices)
    quantity = forms.DecimalField(
        max_digits=14,
        decimal_places=3,
        label="Quantity",
        help_text="Use a negative quantity only for an adjustment.",
    )
    unit_cost = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
        required=False,
    )
    reference = forms.CharField(max_length=80, required=False)
    note = forms.CharField(max_length=255, required=False)

    def __init__(self, *args, workspace, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(
            workspace=workspace,
            is_active=True,
        )
        for field in self.fields.values():
            field.widget.attrs["class"] = "record-control"
        self.fields["quantity"].widget.attrs.update({"type": "number", "step": "any"})
        self.fields["unit_cost"].widget.attrs.update({"type": "number", "step": "any"})

    def clean(self):
        cleaned_data = super().clean()
        quantity = cleaned_data.get("quantity")
        kind = cleaned_data.get("kind")
        if quantity is not None:
            if not quantity.is_finite() or quantity == 0:
                self.add_error("quantity", "Quantity must be a non-zero number.")
            elif kind != StockMovement.Kind.ADJUSTMENT and quantity < 0:
                self.add_error("quantity", "Only an adjustment can reduce stock.")
        return cleaned_data


def _module_context(module):
    icon, color = MODULE_PRESENTATION.get(module.key, ("bi-grid", "violet"))
    return {
        "name": module.name,
        "slug": module.key,
        "description": module.description,
        "icon": icon,
        "color": color,
    }


def _workspace_and_module(request, workspace_id, module_key):
    workspace = get_object_or_404(
        Workspace.objects.for_user(request.user).filter(is_active=True),
        pk=workspace_id,
    )
    if (
        not request.user.is_superuser
        and getattr(request.user, "account_status", "approved")
        != "approved"
    ):
        raise PermissionDenied("Only approved accounts can access management records.")
    module = get_object_or_404(
        ManagementModule,
        key=module_key,
        is_enabled=True,
    )
    require_workspace_module_access(
        user=request.user,
        workspace=workspace,
        module_key=module.key,
    )
    activate_module(
        user=request.user,
        workspace_id=workspace.pk,
        module_key=module.key,
    )
    request.session["active_workspace_id"] = str(workspace.pk)
    return workspace, module


def _resource(module_key, resource_key):
    try:
        return RESOURCE_LOOKUP[(module_key, resource_key)]
    except KeyError as exc:
        raise Http404("Record type not found.") from exc


def _require_resource_permission(request, workspace, module_key, permission):
    if not permission:
        raise PermissionDenied
    require_workspace_module_access(
        user=request.user,
        workspace=workspace,
        module_key=module_key,
        permission=permission,
    )


def _can_access_resource(request, workspace, module_key, permission):
    try:
        _require_resource_permission(request, workspace, module_key, permission)
    except PermissionDenied:
        return False
    return True


def _resource_queryset(request, workspace, resource, permission=None):
    if request.user.is_superuser:
        return resource.model.objects.filter(workspace=workspace)
    queryset = resource.model.objects.for_user(
        request.user,
        permission=permission or resource.read_permission,
    ).filter(workspace=workspace)
    role = active_system_role(user=request.user, workspace=workspace)
    if role is None:
        return queryset

    if role.key in {"student_student"}:
        if resource.key == "students":
            queryset = queryset.filter(user=request.user)
        elif resource.key in {"attendance", "marks", "fees", "fee-payments"}:
            if resource.key == "fees":
                queryset = queryset.filter(student__user=request.user)
            elif resource.key == "fee-payments":
                queryset = queryset.filter(fee_record__student__user=request.user)
            elif resource.key == "attendance":
                queryset = queryset.filter(student__user=request.user)
            elif resource.key == "marks":
                queryset = queryset.filter(student__user=request.user)

    if role.key in {"employee_employee"}:
        if resource.key == "employees":
            queryset = queryset.filter(user=request.user)
        elif resource.key in {"attendance", "leave-requests", "payroll"}:
            queryset = queryset.filter(
                **(
                    {"employee__user": request.user}
                    if resource.key in {"attendance", "leave-requests", "payroll"}
                    else {}
                )
            )

    if role.key in {"hospital_patient"}:
        if resource.key == "patients":
            queryset = queryset.filter(user=request.user)
        elif resource.key in {"appointments", "medical-records", "prescriptions", "bills"}:
            queryset = queryset.filter(patient__user=request.user)

    if role.key in {"business_staff"}:
        if resource.key == "tasks":
            queryset = queryset.filter(
                Q(assigned_to=request.user) | Q(created_by=request.user)
            )
        elif resource.key in {"projects", "customers", "invoices", "transactions"}:
            queryset = queryset.none()

    if role.level >= 3:
        pass

    return queryset


def _resource_form(resource, *, data, files=None, instance, workspace, creating):
    if resource.form_kind == "stock_movement":
        return StockMovementForm(data=data, workspace=workspace)

    fields = resource.fields
    if creating and resource.create_fields is not None:
        fields = resource.create_fields
    form_class = modelform_factory(resource.model, fields=fields)
    form = form_class(data=data, files=files, instance=instance)
    if creating:
        identifier_fields = {
            "admission_number",
            "employee_number",
            "sku",
            "patient_number",
            "customer_number",
            "code",
            "invoice_number",
        }
        for field_name in identifier_fields.intersection(form.fields):
            form.fields[field_name].required = False
    for field_name, form_field in form.fields.items():
        form_field.widget.attrs["class"] = "record-control"
        try:
            model_field = resource.model._meta.get_field(field_name)
        except FieldDoesNotExist:
            continue
        if isinstance(model_field, models.DateTimeField):
            form_field.widget = forms.DateTimeInput(
                attrs={"class": "record-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            )
        elif isinstance(model_field, models.DateField):
            form_field.widget = forms.DateInput(
                attrs={"class": "record-control", "type": "date"},
                format="%Y-%m-%d",
            )
        elif isinstance(model_field, models.TimeField):
            form_field.widget = forms.TimeInput(
                attrs={"class": "record-control", "type": "time"},
                format="%H:%M",
            )
        elif isinstance(model_field, (models.DecimalField, models.IntegerField)):
            form_field.widget.attrs["type"] = "number"
            form_field.widget.attrs["step"] = "any"
        if isinstance(form_field, forms.ModelChoiceField):
            related_model = model_field.remote_field.model
            try:
                related_model._meta.get_field("workspace")
            except FieldDoesNotExist:
                continue
            form_field.queryset = related_model.objects.filter(workspace=workspace)
    return form


def _display_value(record, field_name):
    display_method = getattr(record, f"get_{field_name}_display", None)
    if callable(display_method):
        return display_method()
    value = getattr(record, field_name, None)
    return str(value) if value is not None else "—"


def _column_definitions(resource):
    return [
        {
            "key": field_name,
            "label": resource.model._meta.get_field(field_name).verbose_name.title(),
        }
        for field_name in resource.columns
    ]


def _record_url(route_name, workspace, module_key, resource, record=None):
    args = [workspace.pk, module_key, resource.key]
    if record is not None:
        args.append(record.pk)
    return reverse(route_name, args=args)


def _audit_record(request, workspace, resource, record, action, subject_id=None):
    record_audit_event(
        workspace=workspace,
        actor=request.user,
        action=action,
        subject_type=resource.model._meta.label_lower,
        subject_id=record.pk if subject_id is None else subject_id,
        metadata={"event": f"{resource.key}_{action}"},
        ip_address=request.META.get("REMOTE_ADDR"),
    )


@require_http_methods(["GET"])
@login_required
def module_record_center(request, workspace_id, module_key):
    workspace, module = _workspace_and_module(request, workspace_id, module_key)
    resource_cards = []
    for resource in RECORD_RESOURCES.get(module.key, ()):
        if not _can_access_resource(
            request,
            workspace,
            module.key,
            resource.read_permission,
        ):
            continue
        resource_cards.append(
            {
                "resource": resource,
                "count": _resource_queryset(request, workspace, resource).count(),
                "can_create": bool(
                    resource.write_permission
                    and resource.creatable
                    and _can_access_resource(
                        request,
                        workspace,
                        module.key,
                        resource.write_permission,
                    )
                ),
                "list_url": _record_url(
                    "module_record_list",
                    workspace,
                    module.key,
                    resource,
                ),
                "create_url": _record_url(
                    "module_record_create",
                    workspace,
                    module.key,
                    resource,
                ),
            }
        )
    return render(
        request,
        "pages/record_center.html",
        {
            "active_page": "records",
            "module": _module_context(module),
            "workspace": workspace,
            "resources": resource_cards,
        },
    )


@require_http_methods(["GET"])
@login_required
def module_record_list(request, workspace_id, module_key, resource_key):
    workspace, module = _workspace_and_module(request, workspace_id, module_key)
    resource = _resource(module.key, resource_key)
    _require_resource_permission(request, workspace, module.key, resource.read_permission)

    queryset = _resource_queryset(request, workspace, resource)
    query = request.GET.get("q", "").strip()[:100]
    if query and resource.search_fields:
        search = Q()
        for field_name in resource.search_fields:
            search |= Q(**{f"{field_name}__icontains": query})
        queryset = queryset.filter(search)

    if resource.key in {"students", "attendance", "marks", "fees"}:
        department_id = request.GET.get("department", "").strip()
        course_id = request.GET.get("course", "").strip()
        status = request.GET.get("status", "").strip()
        if department_id:
            queryset = queryset.filter(
                Q(department_id=department_id)
                | Q(student__department_id=department_id)
                | Q(examination__course__department_id=department_id)
                | Q(course__department_id=department_id)
            )
        if course_id:
            queryset = queryset.filter(
                Q(course_id=course_id)
                | Q(student__course_id=course_id)
                | Q(examination__course_id=course_id)
            )
        if status:
            if hasattr(resource.model, "Status"):
                queryset = queryset.filter(status=status)

    sort = request.GET.get("sort", "").strip()
    if sort:
        descending = sort.startswith("-")
        sort_field = sort.lstrip("-")
        if any(field.name == sort_field for field in resource.model._meta.fields):
            queryset = queryset.order_by(sort)
        else:
            queryset = queryset.order_by("pk")

    page = Paginator(queryset, 25).get_page(request.GET.get("page"))
    if resource.key in {"medical-records", "prescriptions"}:
        record_audit_event(
            workspace=workspace,
            actor=request.user,
            action=AuditLog.Action.VIEW,
            subject_type=resource.model._meta.label_lower,
            metadata={"event": f"{resource.key}_list"},
            ip_address=request.META.get("REMOTE_ADDR"),
        )
    records = [
        {
            "record": record,
            "cells": [_display_value(record, field_name) for field_name in resource.columns],
        }
        for record in page.object_list
    ]
    can_write = bool(
        resource.write_permission
        and _can_access_resource(request, workspace, module.key, resource.write_permission)
    )
    return render(
        request,
        "pages/record_list.html",
        {
            "active_page": "records",
            "module": _module_context(module),
            "workspace": workspace,
            "resource": resource,
            "columns": _column_definitions(resource),
            "records": records,
            "page_obj": page,
            "query": query,
            "department": request.GET.get("department", "").strip(),
            "course": request.GET.get("course", "").strip(),
            "status": request.GET.get("status", "").strip(),
            "sort": request.GET.get("sort", "").strip(),
            "departments": (
                StudentDepartment.objects.filter(workspace=workspace)
                if module.key == "student"
                else ()
            ),
            "courses": (
                Course.objects.filter(workspace=workspace)
                if module.key == "student"
                else ()
            ),
            "can_create": can_write and resource.creatable,
            "can_edit": can_write and resource.editable,
            "can_delete": can_write and resource.deletable,
            "create_url": _record_url(
                "module_record_create",
                workspace,
                module.key,
                resource,
            ),
            "center_url": reverse(
                "module_record_center",
                args=[workspace.pk, module.key],
            ),
        },
    )


def _get_record(request, workspace, resource, record_id, permission=None):
    return get_object_or_404(
        _resource_queryset(request, workspace, resource, permission=permission),
        pk=record_id,
    )


def _detail_fields(resource, record):
    return [
        {
            "label": resource.model._meta.get_field(field_name).verbose_name.title(),
            "value": _display_value(record, field_name),
        }
        for field_name in resource.fields
    ]


@require_http_methods(["GET"])
@login_required
def module_record_detail(request, workspace_id, module_key, resource_key, record_id):
    workspace, module = _workspace_and_module(request, workspace_id, module_key)
    resource = _resource(module.key, resource_key)
    _require_resource_permission(request, workspace, module.key, resource.read_permission)
    record = _get_record(request, workspace, resource, record_id)
    if resource.form_kind == "medical_record":
        if request.user.is_superuser:
            _audit_record(request, workspace, resource, record, AuditLog.Action.VIEW)
        else:
            record = get_medical_record_for_user(
                user=request.user,
                record_id=record.pk,
                ip_address=request.META.get("REMOTE_ADDR"),
            )
    elif resource.key == "prescriptions":
        _audit_record(request, workspace, resource, record, AuditLog.Action.VIEW)
    can_write = bool(
        resource.write_permission
        and _can_access_resource(request, workspace, module.key, resource.write_permission)
    )
    return render(
        request,
        "pages/record_detail.html",
        {
            "active_page": "records",
            "module": _module_context(module),
            "workspace": workspace,
            "resource": resource,
            "record": record,
            "fields": _detail_fields(resource, record),
            "can_edit": can_write and resource.editable,
            "can_delete": can_write and resource.deletable,
            "edit_url": _record_url(
                "module_record_edit",
                workspace,
                module.key,
                resource,
                record,
            ),
            "delete_url": _record_url(
                "module_record_delete",
                workspace,
                module.key,
                resource,
                record,
            ),
            "list_url": _record_url(
                "module_record_list",
                workspace,
                module.key,
                resource,
            ),
        },
    )


def _save_resource(request, workspace, module, resource, form, instance, creating):
    if resource.form_kind == "stock_movement":
        data = form.cleaned_data
        return record_stock_movement(
            product_id=data["product"].pk,
            workspace_id=workspace.pk,
            kind=data["kind"],
            quantity=data["quantity"],
            actor=request.user,
            reference=data["reference"],
            note=data["note"],
        )
    if resource.form_kind == "appointment":
        data = form.cleaned_data
        if creating:
            return schedule_appointment(
                user=request.user,
                workspace_id=workspace.pk,
                patient_id=data["patient"].pk,
                doctor_id=data["doctor"].pk,
                scheduled_start=data["scheduled_start"],
                scheduled_end=data["scheduled_end"],
                reason=data["reason"],
            )
        return update_appointment(
            user=request.user,
            workspace_id=workspace.pk,
            appointment_id=instance.pk,
            patient_id=data["patient"].pk,
            doctor_id=data["doctor"].pk,
            scheduled_start=data["scheduled_start"],
            scheduled_end=data["scheduled_end"],
            reason=data["reason"],
            status=data["status"],
        )
    if resource.form_kind == "medical_record" and not request.user.is_superuser:
        return save_medical_record_for_user(
            user=request.user,
            workspace_id=workspace.pk,
            data=form.cleaned_data,
            record_id=None if creating else instance.pk,
            ip_address=request.META.get("REMOTE_ADDR"),
        )
    record = form.save(commit=False)
    if creating:
        record.workspace = workspace
        if resource.actor_field:
            setattr(record, resource.actor_field, request.user)
        if resource.key == "students" and not record.admission_number:
            record.admission_number = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="student",
                sequence_key=getattr(record.course, "code", "default"),
                year=getattr(record.course, "year", None),
                actor=request.user,
            )
        elif resource.key == "employees" and not record.employee_number:
            joining_year = getattr(record, "hire_date", None)
            record.employee_number = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="employee",
                sequence_key=getattr(record.department, "code", "default"),
                year=joining_year.year if joining_year else None,
                actor=request.user,
            )
        elif resource.key == "products" and not record.sku:
            record.sku = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="inventory",
                sequence_key=getattr(record.category, "code", "default"),
                actor=request.user,
            )
        elif resource.key == "patients" and not record.patient_number:
            record.patient_number = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="hospital",
                year=timezone.localdate().year,
                actor=request.user,
            )
        elif resource.key == "customers" and not record.customer_number:
            record.customer_number = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="business_customer",
                actor=request.user,
            )
        elif resource.key == "projects" and not record.code:
            record.code = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="business_project",
                year=timezone.localdate().year,
                actor=request.user,
            )
        elif resource.key == "invoices" and not record.invoice_number:
            record.invoice_number = reserve_identifier(
                workspace=workspace,
                module=module,
                identifier_key="business_invoice",
                year=timezone.localdate().year,
                actor=request.user,
            )
    record.save()
    return record


def _record_form_view(request, workspace_id, module_key, resource_key, record_id=None):
    workspace, module = _workspace_and_module(request, workspace_id, module_key)
    resource = _resource(module.key, resource_key)
    _require_resource_permission(request, workspace, module.key, resource.write_permission)
    creating = record_id is None
    if (creating and not resource.creatable) or (not creating and not resource.editable):
        raise PermissionDenied
    instance = (
        resource.model(workspace=workspace)
        if creating
        else _get_record(
            request,
            workspace,
            resource,
            record_id,
            permission=resource.write_permission,
        )
    )
    form = _resource_form(
        resource,
        data=request.POST if request.method == "POST" else None,
        files=request.FILES if request.method == "POST" else None,
        instance=instance,
        workspace=workspace,
        creating=creating,
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                record = _save_resource(
                    request,
                    workspace,
                    module,
                    resource,
                    form,
                    instance,
                    creating,
                )
                if resource.form_kind != "medical_record" or request.user.is_superuser:
                    _audit_record(
                        request,
                        workspace,
                        resource,
                        record,
                        AuditLog.Action.CREATE if creating else AuditLog.Action.UPDATE,
                    )
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                for field_name, errors in exc.error_dict.items():
                    form.add_error(field_name if field_name in form.fields else None, errors)
            else:
                form.add_error(None, exc)
        else:
            messages.success(request, f"{resource.label} saved.")
            return redirect(
                "module_record_detail",
                workspace_id=workspace.pk,
                module_key=module.key,
                resource_key=resource.key,
                record_id=record.pk,
            )
    return render(
        request,
        "pages/record_form.html",
        {
            "active_page": "records",
            "module": _module_context(module),
            "workspace": workspace,
            "resource": resource,
            "form": form,
            "creating": creating,
            "list_url": _record_url(
                "module_record_list",
                workspace,
                module.key,
                resource,
            ),
        },
    )


@require_http_methods(["GET", "POST"])
@login_required
def module_record_create(request, workspace_id, module_key, resource_key):
    return _record_form_view(request, workspace_id, module_key, resource_key)


@require_http_methods(["GET", "POST"])
@login_required
def module_record_edit(request, workspace_id, module_key, resource_key, record_id):
    return _record_form_view(request, workspace_id, module_key, resource_key, record_id)


@require_http_methods(["GET", "POST"])
@login_required
def module_record_delete(request, workspace_id, module_key, resource_key, record_id):
    workspace, module = _workspace_and_module(request, workspace_id, module_key)
    resource = _resource(module.key, resource_key)
    if not resource.deletable:
        raise PermissionDenied
    _require_resource_permission(request, workspace, module.key, resource.write_permission)
    record = _get_record(
        request,
        workspace,
        resource,
        record_id,
        permission=resource.write_permission,
    )
    list_url = _record_url("module_record_list", workspace, module.key, resource)
    cascades = any(
        relation.on_delete is models.CASCADE
        for relation in resource.model._meta.related_objects
    )
    if request.method == "POST":
        record_id = record.pk
        try:
            with transaction.atomic():
                if resource.form_kind == "medical_record" and not request.user.is_superuser:
                    delete_medical_record_for_user(
                        user=request.user,
                        workspace_id=workspace.pk,
                        record_id=record.pk,
                        ip_address=request.META.get("REMOTE_ADDR"),
                    )
                else:
                    record.delete()
                    _audit_record(
                        request,
                        workspace,
                        resource,
                        record,
                        AuditLog.Action.DELETE,
                        subject_id=record_id,
                    )
        except ProtectedError:
            messages.error(
                request,
                "This record is referenced by other records and cannot be deleted.",
            )
            return redirect(list_url)
        messages.success(request, f"{resource.label} entry deleted.")
        return redirect(list_url)
    return render(
        request,
        "pages/record_confirm_delete.html",
        {
            "active_page": "records",
            "module": _module_context(module),
            "workspace": workspace,
            "resource": resource,
            "record": record,
            "list_url": list_url,
            "has_cascade_children": cascades,
        },
    )
