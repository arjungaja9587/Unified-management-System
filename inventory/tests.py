from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from inventory.models import Category, Product, StockMovement, record_stock_movement
from module_switcher.models import ManagementModule, UserModuleAccess
from organizations.models import Workspace
from permissions.models import Permission


class StockMovementTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="stock-manager", password="safe-test-password")
        self.workspace = Workspace.objects.create(owner=self.user, name="Stock workspace")
        inventory_module = ManagementModule.objects.get(key="inventory")
        self.grant = UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=inventory_module,
        )
        self.grant.permissions.add(
            Permission.objects.get(codename="inventory.read"),
            Permission.objects.get(codename="stock.manage"),
        )
        category = Category.objects.create(
            workspace=self.workspace,
            name="General",
            code="GEN",
        )
        self.product = Product.objects.create(
            workspace=self.workspace,
            category=category,
            sku="SKU-1",
            name="Sample product",
            unit_price=Decimal("10.00"),
        )

    def test_stock_movements_update_stock_atomically_and_reject_negative_stock(self):
        record_stock_movement(
            product_id=self.product.pk,
            workspace_id=self.workspace.pk,
            kind=StockMovement.Kind.PURCHASE,
            quantity=Decimal("10"),
            actor=self.user,
        )
        record_stock_movement(
            product_id=self.product.pk,
            workspace_id=self.workspace.pk,
            kind=StockMovement.Kind.SALE,
            quantity=Decimal("3"),
            actor=self.user,
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_on_hand, Decimal("7.000"))
        self.assertEqual(StockMovement.objects.for_user(self.user).count(), 2)

        with self.assertRaises(ValidationError):
            record_stock_movement(
                product_id=self.product.pk,
                workspace_id=self.workspace.pk,
                kind=StockMovement.Kind.SALE,
                quantity=Decimal("8"),
                actor=self.user,
            )

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_on_hand, Decimal("7.000"))
        self.assertEqual(StockMovement.objects.for_user(self.user).count(), 2)
