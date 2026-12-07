from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from business.models import Customer, Invoice, Transaction
from employee.models import Department as EmployeeDepartment
from hospital.models import Appointment, Doctor, MedicalRecord, Patient
from inventory.models import Category, Product, StockMovement
from module_switcher.models import ManagementModule, UserModuleAccess
from module_switcher.services import grant_module_access
from organizations.models import Workspace
from permissions.models import Permission
from module_switcher.identifiers import reserve_identifier, preview_next_identifier
from student.models import Department, Student, Course
from permissions.models import Role


class ModuleRecordManagementTests(TestCase):
    password = "Strong-Record-Test-Password-412!"

    def setUp(self):
        self.user = User.objects.create_user(
            username="record-manager",
            password=self.password,
        )
        self.workspace = Workspace.objects.create(
            owner=self.user,
            name="Records workspace",
        )
        self.client.force_login(self.user)
        self.permission_sets = {
            "student": ("student.read", "student.manage"),
            "employee": ("employee.read", "employee.manage"),
            "inventory": ("inventory.read", "stock.manage"),
            "hospital": (
                "hospital.read",
                "appointment.manage",
                "medical_record.read",
                "medical_record.write",
                "prescription.read",
                "prescription.write",
                "hospital.billing.manage",
            ),
            "business": (
                "business.read",
                "customer.manage",
                "project.manage",
                "invoice.manage",
            ),
        }
        self.assign_module("student")

    def assign_module(self, module_key, permission_codenames=None, *, user=None, workspace=None):
        return grant_module_access(
            actor=user or self.user,
            workspace_id=(workspace or self.workspace).pk,
            user=user or self.user,
            module_key=module_key,
            permission_codenames=(
                permission_codenames
                if permission_codenames is not None
                else self.permission_sets[module_key]
            ),
        )

    def url(self, route_name, module_key, resource_key=None, record_id=None):
        kwargs = {
            "workspace_id": self.workspace.pk,
            "module_key": module_key,
        }
        if resource_key is not None:
            kwargs["resource_key"] = resource_key
        if record_id is not None:
            kwargs["record_id"] = record_id
        return reverse(route_name, kwargs=kwargs)

    def test_identifier_reservation_is_monotonic_and_preview_does_not_reserve(self):
        module = ManagementModule.objects.get(key="inventory")
        preview = preview_next_identifier(
            workspace=self.workspace,
            module=module,
            identifier_key="inventory",
            sequence_key="GENERAL",
        )
        self.assertEqual(preview, "PRD-000001")

        first = reserve_identifier(
            workspace=self.workspace,
            module=module,
            identifier_key="inventory",
            sequence_key="GENERAL",
            actor=self.user,
            subject_type="inventory.product",
        )
        preview_after = preview_next_identifier(
            workspace=self.workspace,
            module=module,
            identifier_key="inventory",
            sequence_key="GENERAL",
        )
        second = reserve_identifier(
            workspace=self.workspace,
            module=module,
            identifier_key="inventory",
            sequence_key="GENERAL",
            actor=self.user,
            subject_type="inventory.product",
        )

        self.assertEqual(first, "PRD-000001")
        self.assertEqual(preview_after, "PRD-000002")
        self.assertEqual(second, "PRD-000002")

    def test_record_center_lists_resources_for_all_five_modules(self):
        resource_by_module = {
            "student": "Students",
            "employee": "Employees",
            "inventory": "Products",
            "hospital": "Patients",
            "business": "Customers",
        }
        for module_key, label in resource_by_module.items():
            with self.subTest(module=module_key):
                self.assign_module(module_key)
                response = self.client.get(
                    self.url("module_record_center", module_key)
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, label)

    def test_primary_records_can_be_created_with_existing_module_models(self):
        posts = (
            (
                "student",
                "departments",
                {"name": "Science", "code": "SCI", "description": "Science department"},
                Department,
                {"name": "Science"},
            ),
            (
                "employee",
                "departments",
                {"name": "People", "code": "HR", "description": "People team"},
                EmployeeDepartment,
                {"name": "People"},
            ),
            (
                "inventory",
                "categories",
                {"name": "General", "code": "GEN", "description": "General stock"},
                Category,
                {"name": "General"},
            ),
            (
                "hospital",
                "patients",
                {
                    "patient_number": "P-42",
                    "first_name": "Ari",
                    "last_name": "Patient",
                    "sex": Patient.Sex.UNSPECIFIED,
                    "status": Patient.Status.ACTIVE,
                },
                Patient,
                {"patient_number": "P-42"},
            ),
            (
                "business",
                "customers",
                {"name": "Acme", "company_name": "Acme Ltd", "email": "buyer@example.test"},
                Customer,
                {"name": "Acme"},
            ),
        )
        for module_key, resource_key, data, model, lookup in posts:
            with self.subTest(module=module_key):
                self.assign_module(module_key)
                response = self.client.post(
                    self.url("module_record_create", module_key, resource_key),
                    data,
                )
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    model.objects.filter(workspace=self.workspace, **lookup).exists()
                )

        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action=AuditLog.Action.CREATE,
            ).exclude(subject_type__startswith="module_switcher.").count(),
            len(posts),
        )

    def test_student_record_can_be_updated_and_deleted_with_confirmation(self):
        department = Department.objects.create(
            workspace=self.workspace,
            name="Initial",
            code="INIT",
        )
        edit_url = self.url(
            "module_record_edit",
            "student",
            "departments",
            department.pk,
        )
        response = self.client.post(
            edit_url,
            {"name": "Updated", "code": "UPD", "description": "Edited"},
        )
        self.assertEqual(response.status_code, 302)
        department.refresh_from_db()
        self.assertEqual(department.name, "Updated")

        delete_url = self.url(
            "module_record_delete",
            "student",
            "departments",
            department.pk,
        )
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        response = self.client.post(delete_url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Department.objects.filter(pk=department.pk).exists())
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                subject_id=str(department.pk),
                action=AuditLog.Action.DELETE,
            ).exists()
        )

    def test_student_role_only_sees_own_student_records(self):
        department = Department.objects.create(
            workspace=self.workspace,
            name="Science",
            code="SCI",
        )
        course = Course.objects.create(
            workspace=self.workspace,
            department=department,
            name="Computer Science",
            code="CS",
        )
        own = Student.objects.create(
            workspace=self.workspace,
            user=self.user,
            department=department,
            course=course,
            admission_number="STU-OWN",
            first_name="Record",
            last_name="Owner",
            admission_date="2026-01-01",
        )
        other = Student.objects.create(
            workspace=self.workspace,
            department=department,
            course=course,
            admission_number="STU-OTHER",
            first_name="Other",
            last_name="Student",
            admission_date="2026-01-01",
        )
        grant_module_access(
            actor=self.user,
            workspace_id=self.workspace.pk,
            user=self.user,
            module_key="student",
            permission_codenames=["student.read", "student.profile.view"],
            role=Role.objects.get(key="student_student"),
        )

        response = self.client.get(
            self.url("module_record_list", "student", "students")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, own.admission_number)
        self.assertNotContains(response, other.admission_number)

    def test_record_queries_and_related_choices_are_workspace_scoped(self):
        Department.objects.create(
            workspace=self.workspace,
            name="Visible",
            code="VIS",
        )
        outsider = User.objects.create_user(
            username="other-record-owner",
            password=self.password,
        )
        other_workspace = Workspace.objects.create(owner=outsider, name="Other")
        hidden = Department.objects.create(
            workspace=other_workspace,
            name="Private",
            code="PRIV",
        )

        response = self.client.get(
            self.url("module_record_list", "student", "departments")
        )
        self.assertContains(response, "Visible")
        self.assertNotContains(response, "Private")

        foreign_workspace_url = reverse(
            "module_record_detail",
            kwargs={
                "workspace_id": self.workspace.pk,
                "module_key": "student",
                "resource_key": "departments",
                "record_id": hidden.pk,
            },
        )
        self.assertEqual(self.client.get(foreign_workspace_url).status_code, 404)

    def test_write_routes_require_the_resource_write_permission(self):
        reader = User.objects.create_user(
            username="record-reader",
            password=self.password,
        )
        reader_workspace = Workspace.objects.create(owner=reader, name="Reader workspace")
        student_module = ManagementModule.objects.get(key="student")
        grant = UserModuleAccess.objects.create(
            workspace=reader_workspace,
            user=reader,
            module=student_module,
        )
        grant.permissions.add(Permission.objects.get(codename="student.read"))
        self.client.force_login(reader)

        list_url = reverse(
            "module_record_list",
            kwargs={
                "workspace_id": reader_workspace.pk,
                "module_key": "student",
                "resource_key": "departments",
            },
        )
        create_url = reverse(
            "module_record_create",
            kwargs={
                "workspace_id": reader_workspace.pk,
                "module_key": "student",
                "resource_key": "departments",
            },
        )
        self.assertNotContains(self.client.get(list_url), "Add record")
        self.assertEqual(
            self.client.post(create_url, {"name": "No", "code": "NO"}).status_code,
            403,
        )

    def test_financial_and_sensitive_resources_require_restricted_permissions(self):
        reader = User.objects.create_user(
            username="restricted-record-reader",
            password=self.password,
        )
        reader_workspace = Workspace.objects.create(owner=reader, name="Restricted")
        self.client.force_login(reader)

        restricted_labels = {
            "employee": (("Payroll records", "employee.manage"),),
            "hospital": (
                ("Medical records", "medical_record.read"),
                ("Prescriptions", "prescription.read"),
                ("Hospital bills", "hospital.billing.manage"),
            ),
            "business": (
                ("Invoices", "invoice.manage"),
                ("Transactions", "invoice.manage"),
            ),
        }
        for module_key, resources in restricted_labels.items():
            read_permission = f"{module_key}.read"
            self.assign_module(
                module_key,
                [read_permission],
                user=reader,
                workspace=reader_workspace,
            )
            center_url = reverse(
                "module_record_center",
                kwargs={
                    "workspace_id": reader_workspace.pk,
                    "module_key": module_key,
                },
            )
            response = self.client.get(center_url)
            for label, _ in resources:
                self.assertNotContains(response, label)

            self.assign_module(
                module_key,
                [
                    read_permission,
                    *{permission for _, permission in resources},
                ],
                user=reader,
                workspace=reader_workspace,
            )
            response = self.client.get(center_url)
            for label, _ in resources:
                self.assertContains(response, label)

    def test_inventory_stock_movement_uses_service_and_prevents_negative_stock(self):
        self.assign_module("inventory")
        category = Category.objects.create(
            workspace=self.workspace,
            name="Stock",
            code="STK",
        )
        product = Product.objects.create(
            workspace=self.workspace,
            category=category,
            sku="SKU-42",
            name="Test item",
            unit_price=Decimal("3.00"),
        )
        create_url = self.url(
            "module_record_create",
            "inventory",
            "stock-movements",
        )
        response = self.client.post(
            create_url,
            {
                "product": product.pk,
                "kind": StockMovement.Kind.PURCHASE,
                "quantity": "5",
                "reference": "PO-42",
            },
        )
        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(product.stock_on_hand, Decimal("5.000"))

        response = self.client.post(
            create_url,
            {
                "product": product.pk,
                "kind": StockMovement.Kind.SALE,
                "quantity": "8",
                "reference": "SO-42",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "negative")
        product.refresh_from_db()
        self.assertEqual(product.stock_on_hand, Decimal("5.000"))
        self.assertEqual(
            StockMovement.objects.filter(workspace=self.workspace).count(),
            1,
        )

    def test_medical_record_create_and_detail_are_audited_without_clinical_content(self):
        self.assign_module("hospital")
        patient = Patient.objects.create(
            workspace=self.workspace,
            patient_number="P-100",
            first_name="Private",
            last_name="Patient",
        )
        doctor = Doctor.objects.create(
            workspace=self.workspace,
            doctor_number="D-100",
            first_name="Rae",
            last_name="Doctor",
            specialty="General",
        )
        diagnosis = "Restricted diagnosis text"
        create_url = self.url(
            "module_record_create",
            "hospital",
            "medical-records",
        )
        response = self.client.post(
            create_url,
            {
                "patient": patient.pk,
                "doctor": doctor.pk,
                "recorded_at": (timezone.now() - timedelta(minutes=1)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
                "diagnosis": diagnosis,
                "clinical_notes": "Private notes",
            },
        )
        self.assertEqual(response.status_code, 302)
        record = MedicalRecord.objects.get(workspace=self.workspace)

        response = self.client.get(
            self.url(
                "module_record_detail",
                "hospital",
                "medical-records",
                record.pk,
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, diagnosis)
        access_event = AuditLog.objects.get(
            workspace=self.workspace,
            subject_id=str(record.pk),
            action=AuditLog.Action.VIEW,
        )
        self.assertEqual(access_event.metadata, {"event": "medical_record_access"})
        self.assertNotIn(diagnosis, str(access_event.metadata))

    def test_business_invoice_and_transaction_forms_create_financial_records(self):
        self.assign_module("business")
        customer = Customer.objects.create(
            workspace=self.workspace,
            name="Acme",
            email="finance@example.test",
        )
        invoice_response = self.client.post(
            self.url("module_record_create", "business", "invoices"),
            {
                "customer": customer.pk,
                "invoice_number": "INV-42",
                "issued_on": "2026-12-01",
                "due_on": "2026-12-31",
                "subtotal": "100.00",
                "tax_amount": "10.00",
                "total": "110.00",
                "amount_paid": "0.00",
                "currency": "USD",
                "status": Invoice.Status.SENT,
                "notes": "",
            },
        )
        self.assertEqual(invoice_response.status_code, 302)
        invoice = Invoice.objects.get(
            workspace=self.workspace,
            invoice_number="INV-42",
        )

        transaction_response = self.client.post(
            self.url("module_record_create", "business", "transactions"),
            {
                "kind": Transaction.Kind.INCOME,
                "category": "Consulting",
                "description": "Invoice payment",
                "amount": "110.00",
                "currency": "USD",
                "occurred_on": "2026-12-02",
                "customer": customer.pk,
                "invoice": invoice.pk,
                "reference": "PAY-42",
            },
        )
        self.assertEqual(transaction_response.status_code, 302)
        self.assertTrue(
            Transaction.objects.filter(
                workspace=self.workspace,
                reference="PAY-42",
                invoice=invoice,
            ).exists()
        )

    def test_appointment_forms_create_and_update_through_the_scheduling_service(self):
        self.assign_module("hospital")
        patient = Patient.objects.create(
            workspace=self.workspace,
            patient_number="P-200",
            first_name="Sam",
            last_name="Patient",
        )
        doctor = Doctor.objects.create(
            workspace=self.workspace,
            doctor_number="D-200",
            first_name="Lee",
            last_name="Doctor",
            specialty="Family medicine",
        )
        starts = timezone.now() + timedelta(days=3)
        ends = starts + timedelta(minutes=45)
        create_url = self.url(
            "module_record_create",
            "hospital",
            "appointments",
        )
        response = self.client.post(
            create_url,
            {
                "patient": patient.pk,
                "doctor": doctor.pk,
                "scheduled_start": starts.strftime("%Y-%m-%dT%H:%M"),
                "scheduled_end": ends.strftime("%Y-%m-%dT%H:%M"),
                "reason": "Initial consultation",
            },
        )
        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get(workspace=self.workspace)

        edit_url = self.url(
            "module_record_edit",
            "hospital",
            "appointments",
            appointment.pk,
        )
        response = self.client.post(
            edit_url,
            {
                "patient": patient.pk,
                "doctor": doctor.pk,
                "scheduled_start": starts.strftime("%Y-%m-%dT%H:%M"),
                "scheduled_end": ends.strftime("%Y-%m-%dT%H:%M"),
                "reason": "Rescheduled",
                "status": Appointment.Status.CANCELLED,
            },
        )
        self.assertEqual(response.status_code, 302)
        appointment.refresh_from_db()
        self.assertEqual(appointment.reason, "Rescheduled")
        self.assertEqual(appointment.status, Appointment.Status.CANCELLED)
