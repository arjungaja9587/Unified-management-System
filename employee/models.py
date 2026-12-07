from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from core.models import WorkspaceOwnedModel


class EmployeeRecord(WorkspaceOwnedModel):
    module_key = "employee"

    class Meta:
        abstract = True


class Department(EmployeeRecord):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=24)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="employee_dept_ws_code_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "name"], name="employee_dept_ws_name_idx"),
        ]

    def __str__(self):
        return self.name


class Designation(EmployeeRecord):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="designations",
    )
    title = models.CharField(max_length=120)
    grade = models.CharField(max_length=32, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "department", "title"],
                name="employee_designation_dept_title_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "department", "is_active"], name="employee_desig_dept_idx"),
        ]

    def __str__(self):
        return self.title


class Employee(EmployeeRecord):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ON_LEAVE = "on_leave", "On leave"
        TERMINATED = "terminated", "Terminated"
        RESIGNED = "resigned", "Resigned"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profiles",
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees")
    designation = models.ForeignKey(Designation, on_delete=models.PROTECT, related_name="employees")
    employee_number = models.CharField(max_length=40)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    hire_date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "employee_number"],
                name="employee_ws_number_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "last_name", "first_name"], name="employee_ws_name_idx"),
            models.Index(fields=["workspace", "department", "status"], name="employee_ws_dept_status_idx"),
            models.Index(fields=["workspace", "email"], name="employee_ws_email_idx"),
        ]

    def __str__(self):
        return f"{self.employee_number} — {self.first_name} {self.last_name}"

    def clean(self):
        super().clean()
        designation_department_id = Designation.objects.filter(
            pk=self.designation_id,
        ).values_list("department_id", flat=True).first()
        if (
            self.department_id
            and designation_department_id is not None
            and designation_department_id != self.department_id
        ):
            raise ValidationError({"designation": "The designation must belong to the selected department."})


class EmployeeAttendance(EmployeeRecord):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        REMOTE = "remote", "Remote"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance")
    attendance_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date"],
                name="employee_attendance_day_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "attendance_date", "status"], name="employee_att_ws_date_idx"),
            models.Index(fields=["employee", "attendance_date"], name="employee_att_emp_date_idx"),
        ]


class LeaveRequest(EmployeeRecord):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.CharField(max_length=40)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leave_requests_reviewed",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="employee_leave_end_gte_start",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status", "start_date"], name="employee_leave_ws_status_idx"),
            models.Index(fields=["employee", "start_date", "end_date"], name="employee_leave_emp_dates_idx"),
        ]


class PayrollRecord(EmployeeRecord):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payroll_records")
    period_start = models.DateField()
    period_end = models.DateField()
    gross_pay = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    net_pay = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")
    paid_at = models.DateTimeField(null=True, blank=True)
    reference = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "period_start", "period_end"],
                name="employee_payroll_period_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")),
                name="employee_payroll_end_gte_start",
            ),
            models.CheckConstraint(
                condition=models.Q(deductions__lte=models.F("gross_pay")),
                name="employee_payroll_deduct_lte_gross",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    net_pay=models.F("gross_pay") - models.F("deductions"),
                ),
                name="employee_payroll_net_matches",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "period_start", "period_end"], name="employee_payroll_period_idx"),
            models.Index(fields=["employee", "paid_at"], name="employee_payroll_paid_idx"),
        ]
