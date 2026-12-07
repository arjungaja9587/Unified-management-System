from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from audit.models import AuditLog
from module_switcher.models import ManagementModule, RegistrationApplication, UserModuleAccess
from organizations.models import Organization, Workspace
from student.models import Department
from permissions.models import Role


class PlatformAdminDashboardTests(TestCase):
    password = "Strong-Admin-Test-Password-491!"

    def setUp(self):
        self.super_admin = User.objects.create_superuser(
            username="platform-admin",
            password=self.password,
        )
        self.owner = User.objects.create_user(
            username="workspace-owner",
            password=self.password,
            email="owner@example.test",
        )
        self.organization = Organization.objects.create(
            name="Admin Dashboard Org",
            slug="admin-dashboard-org",
        )
        self.workspace = Workspace.objects.create(
            owner=self.owner,
            name="Dashboard workspace",
        )
        self.student_module = ManagementModule.objects.get(key="student")
        UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.owner,
            module=self.student_module,
        )
        Department.objects.create(
            workspace=self.workspace,
            name="Admin Dashboard Department",
            code="ADM",
        )
        AuditLog.objects.create(
            workspace=self.workspace,
            actor=self.owner,
            action=AuditLog.Action.CREATE,
            subject_type="student.department",
            subject_id="department-1",
        )
        self.client.force_login(self.super_admin)

    def test_dashboard_summarizes_platform_usage_and_recent_activity(self):
        response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_users"], 2)
        self.assertEqual(response.context["active_users"], 2)
        self.assertEqual(response.context["total_organizations"], 1)
        self.assertEqual(response.context["total_records"], 1)
        student_stats = next(
            item for item in response.context["modules"]
            if item["module"].key == "student"
        )
        self.assertEqual(student_stats["active_users"], 1)
        self.assertEqual(student_stats["records"], 1)
        self.assertEqual(self.client.get(student_stats["users_url"]).status_code, 200)
        self.assertContains(response, "Platform overview")
        self.assertContains(response, "System usage")

    def test_dashboard_lists_pending_registration_applications(self):
        from permissions.models import Role

        applicant = User.objects.create_user(
            username="pending-dashboard-user",
            password=self.password,
            account_status=User.AccountStatus.PENDING_APPROVAL,
        )
        application = RegistrationApplication.objects.create(
            reference_number="UMS-DASH-0001",
            workspace=self.workspace,
            user=applicant,
            module=self.student_module,
            requested_role=Role.objects.get(key="student_student"),
        )

        response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pending_application_count"], 1)
        self.assertContains(response, "Registration approval center")
        self.assertContains(response, application.reference_number)

    def test_audit_center_is_super_admin_only_and_exports_read_only_events(self):
        response = self.client.get(reverse("admin_audit_center"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Audit logs")

        export = self.client.get(reverse("admin_audit_center"), {"export": "csv"})
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export["Content-Type"], "text/csv")

        ordinary = User.objects.create_user(username="audit-reader", password=self.password)
        self.client.force_login(ordinary)
        self.assertEqual(
            self.client.get(reverse("admin_audit_center")).status_code,
            403,
        )

    def test_custom_application_center_and_user_status_actions_are_super_admin_only(self):
        applicant = User.objects.create_user(
            username="phase-seven-applicant",
            password=self.password,
            account_status=User.AccountStatus.PENDING_APPROVAL,
        )
        application = RegistrationApplication.objects.create(
            reference_number="UMS-PHASE7-0001",
            workspace=self.workspace,
            user=applicant,
            module=self.student_module,
            requested_role=Role.objects.get(key="student_student"),
        )

        center = self.client.get(reverse("admin_application_center"))
        self.assertEqual(center.status_code, 200)
        self.assertContains(center, application.reference_number)

        detail = self.client.get(
            reverse("admin_application_detail", args=[application.pk])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Application details")

        status_response = self.client.post(
            reverse("admin_set_user_status", args=[applicant.pk]),
            {"status": "suspended"},
        )
        self.assertRedirects(status_response, reverse("admin_user_center"))
        applicant.refresh_from_db()
        self.assertEqual(applicant.account_status, User.AccountStatus.SUSPENDED)
        self.assertFalse(applicant.is_active)

        ordinary = User.objects.create_user(username="phase-seven-user", password=self.password)
        self.client.force_login(ordinary)
        self.assertEqual(
            self.client.get(reverse("admin_application_center")).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("admin_user_center")).status_code,
            403,
        )

    def test_super_admin_login_redirects_to_the_central_dashboard(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": self.super_admin.username, "password": self.password},
        )

        self.assertRedirects(response, reverse("admin_dashboard"))

    def test_non_superusers_cannot_open_the_platform_dashboard(self):
        user = User.objects.create_user(username="ordinary-user", password=self.password)
        self.client.force_login(user)

        response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_management_models_are_available_in_the_superuser_admin(self):
        model_admin_urls = (
            "admin:accounts_user_changelist",
            "admin:organizations_organization_changelist",
            "admin:organizations_workspace_changelist",
            "admin:organizations_organizationmembership_changelist",
            "admin:module_switcher_managementmodule_changelist",
            "admin:module_switcher_usermoduleaccess_changelist",
            "admin:module_switcher_moduleactivationrequest_changelist",
            "admin:permissions_role_changelist",
            "admin:permissions_permission_changelist",
            "admin:audit_auditlog_changelist",
            "admin:admin_logentry_changelist",
        )

        for route_name in model_admin_urls:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)

    def test_custom_user_model_is_registered_for_admin_management(self):
        self.assertTrue(admin.site.is_registered(User))
