from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.models import WorkspaceOwnedModel


class BusinessRecord(WorkspaceOwnedModel):
    module_key = "business"

    class Meta:
        abstract = True


class Customer(BusinessRecord):
    name = models.CharField(max_length=160)
    customer_number = models.CharField(max_length=64, null=True, blank=True)
    company_name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(null=True, blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    billing_address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "customer_number"],
                name="business_customer_ws_number_uniq",
            ),
            models.UniqueConstraint(
                fields=["workspace", "email"],
                name="business_customer_ws_email_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "name"], name="business_customer_ws_name_idx"),
            models.Index(fields=["workspace", "company_name"], name="business_customer_company_idx"),
        ]

    def __str__(self):
        return self.name


class Project(BusinessRecord):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On hold"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="projects",
    )
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_projects",
    )
    code = models.CharField(max_length=48)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    starts_on = models.DateField(null=True, blank=True)
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    budget = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="business_project_ws_code_uniq"),
            models.CheckConstraint(
                condition=(
                    models.Q(due_on__isnull=True)
                    | models.Q(starts_on__isnull=True)
                    | models.Q(due_on__gte=models.F("starts_on"))
                ),
                name="business_project_dates_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status", "due_on"], name="business_project_status_idx"),
            models.Index(fields=["workspace", "customer"], name="business_project_customer_idx"),
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class Task(BusinessRecord):
    class Status(models.TextChoices):
        TODO = "todo", "To do"
        IN_PROGRESS = "in_progress", "In progress"
        BLOCKED = "blocked", "Blocked"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_business_tasks",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="business_tasks_created",
    )
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "due_at", "title"]
        indexes = [
            models.Index(fields=["workspace", "status", "due_at"], name="business_task_status_due_idx"),
            models.Index(fields=["workspace", "assigned_to", "status"], name="business_task_assigned_idx"),
            models.Index(fields=["project", "status"], name="biz_task_project_status_idx"),
        ]


class Invoice(BusinessRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        PARTIAL = "partial", "Partially paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        VOID = "void", "Void"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="invoices")
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    invoice_number = models.CharField(max_length=64)
    issued_on = models.DateField()
    due_on = models.DateField()
    subtotal = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    tax_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    amount_paid = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "invoice_number"],
                name="business_invoice_ws_number_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(due_on__gte=models.F("issued_on")),
                name="business_invoice_due_gte_issued",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__lte=models.F("total")),
                name="business_invoice_paid_lte_total",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status", "due_on"], name="biz_invoice_status_due_idx"),
            models.Index(fields=["customer", "issued_on"], name="biz_invoice_cust_date_idx"),
        ]


class InvoiceLine(BusinessRecord):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
    )
    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        indexes = [
            models.Index(fields=["invoice", "position"], name="biz_invoice_line_order_idx"),
        ]

    @property
    def line_total(self):
        return self.quantity * self.unit_price


class Transaction(BusinessRecord):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    category = models.CharField(max_length=80)
    description = models.CharField(max_length=255)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    currency = models.CharField(max_length=3, default="USD")
    occurred_on = models.DateField()
    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    reference = models.CharField(max_length=80, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="business_transactions",
    )

    class Meta:
        ordering = ["-occurred_on", "-created_at"]
        indexes = [
            models.Index(fields=["workspace", "kind", "occurred_on"], name="business_txn_kind_date_idx"),
            models.Index(fields=["workspace", "category", "occurred_on"], name="business_txn_category_idx"),
            models.Index(fields=["workspace", "reference"], name="business_txn_reference_idx"),
        ]
