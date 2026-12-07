from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction

from core.models import WorkspaceOwnedModel
from organizations.access import lock_workspace_for_user, require_workspace_module_access


class InventoryRecord(WorkspaceOwnedModel):
    module_key = "inventory"

    class Meta:
        abstract = True


class Category(InventoryRecord):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=32)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="inventory_cat_ws_code_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "name"], name="inventory_cat_ws_name_idx"),
        ]

    def __str__(self):
        return self.name


class Supplier(InventoryRecord):
    name = models.CharField(max_length=160)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    contact_name = models.CharField(max_length=120, blank=True)
    tax_identifier = models.CharField(max_length=64, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["workspace", "name"], name="inventory_supplier_name_idx"),
            models.Index(fields=["workspace", "email"], name="inventory_supplier_email_idx"),
        ]

    def __str__(self):
        return self.name


class Product(InventoryRecord):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="products",
    )
    sku = models.CharField(max_length=64)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=24, default="unit")
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    stock_on_hand = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )
    reorder_level = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "sku"], name="inventory_product_ws_sku_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "name"], name="inventory_product_ws_name_idx"),
            models.Index(fields=["workspace", "category", "is_active"], name="inventory_product_cat_idx"),
            models.Index(fields=["workspace", "stock_on_hand", "reorder_level"], name="inventory_product_stock_idx"),
        ]

    @property
    def is_low_stock(self):
        return self.stock_on_hand <= self.reorder_level

    def __str__(self):
        return f"{self.sku} — {self.name}"


class Purchase(InventoryRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        RECEIVED = "received", "Received"
        CANCELLED = "cancelled", "Cancelled"

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    reference = models.CharField(max_length=64)
    purchase_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_purchases",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "reference"], name="inventory_purchase_ws_ref_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "purchase_date", "status"], name="inventory_purchase_date_idx"),
            models.Index(fields=["supplier", "purchase_date"], name="inventory_purch_supplier_idx"),
        ]


class PurchaseLine(InventoryRecord):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_lines")
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["purchase", "product"], name="inventory_purchase_product_uniq"),
        ]

    @property
    def line_total(self):
        return self.quantity * self.unit_cost


class Sale(InventoryRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=64)
    sale_date = models.DateField()
    customer_name = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_sales",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "reference"], name="inventory_sale_ws_ref_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "sale_date", "status"], name="inventory_sale_date_idx"),
        ]


class SaleLine(InventoryRecord):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_lines")
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sale", "product"], name="inventory_sale_product_uniq"),
        ]

    @property
    def line_total(self):
        return self.quantity * self.unit_price


class StockMovement(InventoryRecord):
    class Kind(models.TextChoices):
        PURCHASE = "purchase", "Purchase"
        SALE = "sale", "Sale"
        ADJUSTMENT = "adjustment", "Adjustment"
        RETURN = "return", "Return"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_movements")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    quantity_delta = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    reference = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements_recorded",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(quantity_delta=0),
                name="inventory_movement_nonzero",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "product", "created_at"], name="inventory_stock_product_idx"),
            models.Index(fields=["workspace", "kind", "created_at"], name="inventory_stock_kind_idx"),
        ]


@transaction.atomic
def record_stock_movement(*, product_id, workspace_id, kind, quantity, actor, reference="", note=""):
    try:
        movement_kind = StockMovement.Kind(kind)
        amount = Decimal(quantity)
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise ValidationError("Invalid stock movement kind or quantity.") from exc
    if not amount.is_finite() or amount == 0:
        raise ValidationError({"quantity": "Quantity cannot be zero."})
    if movement_kind != StockMovement.Kind.ADJUSTMENT and amount < 0:
        raise ValidationError({"quantity": "Quantity must be greater than zero."})

    workspace = lock_workspace_for_user(user=actor, workspace_id=workspace_id)
    require_workspace_module_access(
        user=actor,
        workspace=workspace,
        module_key="inventory",
        permission="stock.manage",
    )
    product = Product.objects.select_for_update().get(
        pk=product_id,
        workspace=workspace,
    )
    delta = (
        -amount
        if movement_kind == StockMovement.Kind.SALE
        else amount
    )
    next_stock = product.stock_on_hand + delta
    if next_stock < 0:
        raise ValidationError({"quantity": "The movement would make stock negative."})

    product.stock_on_hand = next_stock
    product.save(update_fields=["stock_on_hand", "updated_at"])
    return StockMovement.objects.create(
        workspace_id=workspace_id,
        product=product,
        kind=movement_kind,
        quantity_delta=delta,
        reference=reference,
        note=note,
        recorded_by=actor,
    )
