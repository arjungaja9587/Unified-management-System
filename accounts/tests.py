from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from module_switcher.models import (
    ActiveModuleSelection,
    ManagementModule,
    ModuleActivationRequest,
    RegistrationApplication,
    UserModuleAccess,
)
from organizations.models import Organization, OrganizationMembership, Workspace
from permissions.models import Permission, Role
from notifications.models import Notification
from module_switcher.services import approve_registration_application, reject_registration_application


class OnboardingAndAuthenticationTests(TestCase):
    password = "Strong-Test-Password-482!"

    def test_homepage_shows_main_page(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bring your whole")
        self.assertContains(response, "operation")

    def test_system_selection_links_to_registration_for_enabled_modules(self):
        response = self.client.get(reverse("system_selection"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("register", args=["student"]))
        self.assertContains(response, reverse("register", args=["hospital"]))
        self.assertContains(response, reverse("login"))

    def test_personal_registration_creates_workspace_and_pending_request_only(self):
        response = self.client.post(
            reverse("register", args=["student"]),
            {
                "account_type": "personal",
                "requested_role": str(Role.objects.get(key="student_student").pk),
                "username": "student-owner",
                "first_name": "Ari",
                "last_name": "Learner",
                "email": "ari@example.test",
                "department": "Science",
                "course": "MCA",
                "academic_year": "2026",
                "grade": "Year 1",
                "password1": self.password,
                "password2": self.password,
            },
        )

        user = User.objects.get(username="student-owner")
        workspace = Workspace.objects.get(owner=user)
        activation_request = ModuleActivationRequest.objects.get(
            user=user,
            module__key="student",
        )
        self.assertRedirects(
            response,
            reverse("pending_activation", args=[activation_request.pk]),
        )
        self.assertEqual(workspace.organization, None)
        self.assertEqual(activation_request.status, ModuleActivationRequest.Status.PENDING)
        self.assertEqual(user.account_status, User.AccountStatus.PENDING_APPROVAL)
        application = RegistrationApplication.objects.get(user=user)
        self.assertEqual(application.requested_role.key, "student_student")
        self.assertEqual(application.details["course"], "MCA")
        self.assertTrue(application.reference_number.startswith("UMS-"))
        self.assertFalse(UserModuleAccess.objects.filter(user=user).exists())
        self.assertTrue(self.client.session.get("_auth_user_id"))
        status_response = self.client.get(
            reverse("pending_activation", args=[activation_request.pk])
        )
        self.assertContains(
            status_response,
            "Your registration has been submitted successfully.",
        )
        self.assertContains(status_response, application.reference_number)

    def test_super_admin_can_approve_registration_and_assign_requested_role(self):
        self.client.post(
            reverse("register", args=["student"]),
            {
                "account_type": "personal",
                "requested_role": str(Role.objects.get(key="student_student").pk),
                "username": "approved-student",
                "first_name": "Approved",
                "last_name": "Student",
                "email": "approved@example.test",
                "password1": self.password,
                "password2": self.password,
            },
        )
        user = User.objects.get(username="approved-student")
        application = RegistrationApplication.objects.get(user=user)
        super_admin = User.objects.create_superuser(
            username="registration-admin",
            password=self.password,
        )

        approved = approve_registration_application(
            actor=super_admin,
            application_id=application.pk,
        )

        user.refresh_from_db()
        application.refresh_from_db()
        grant = UserModuleAccess.objects.get(
            workspace=application.workspace,
            user=user,
            module__key="student",
        )
        self.assertEqual(approved.status, RegistrationApplication.Status.APPROVED)
        self.assertEqual(user.account_status, User.AccountStatus.APPROVED)
        self.assertEqual(grant.role_id, application.requested_role_id)
        self.assertTrue(grant.permissions.exists())

    def test_rejection_records_reason_and_updates_account_status(self):
        self.client.post(
            reverse("register", args=["employee"]),
            {
                "account_type": "personal",
                "requested_role": str(Role.objects.get(key="employee_employee").pk),
                "username": "rejected-employee",
                "first_name": "Rejected",
                "last_name": "Employee",
                "email": "rejected@example.test",
                "password1": self.password,
                "password2": self.password,
            },
        )
        user = User.objects.get(username="rejected-employee")
        application = RegistrationApplication.objects.get(user=user)
        super_admin = User.objects.create_superuser(
            username="rejection-admin",
            password=self.password,
        )

        rejected = reject_registration_application(
            actor=super_admin,
            application_id=application.pk,
            reason="Incomplete employment information.",
        )

        user.refresh_from_db()
        self.assertEqual(rejected.status, RegistrationApplication.Status.REJECTED)
        self.assertEqual(rejected.rejection_reason, "Incomplete employment information.")
        self.assertEqual(user.account_status, User.AccountStatus.REJECTED)
        self.assertFalse(UserModuleAccess.objects.filter(user=user).exists())

    def test_organization_registration_creates_membership_and_workspace(self):
        response = self.client.post(
            reverse("register", args=["hospital"]),
            {
                "account_type": "organization",
                "requested_role": str(Role.objects.get(key="hospital_medical_staff").pk),
                "organization_name": "North Clinic",
                "organization_legal_name": "North Clinic LLC",
                "username": "clinic-owner",
                "first_name": "Rae",
                "last_name": "Doctor",
                "email": "rae@example.test",
                "phone_number": "555-0100",
                "password1": self.password,
                "password2": self.password,
            },
        )

        user = User.objects.get(username="clinic-owner")
        organization = Organization.objects.get(name="North Clinic")
        membership = OrganizationMembership.objects.get(
            organization=organization,
            user=user,
        )
        workspace = Workspace.objects.get(organization=organization)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(membership.status, OrganizationMembership.Status.ACTIVE)
        self.assertEqual(membership.role.key, "organization_admin")
        self.assertEqual(workspace.owner_id, user.pk)
        self.assertFalse(UserModuleAccess.objects.filter(user=user).exists())

    def test_login_redirects_single_authorized_module_to_its_dashboard(self):
        user = User.objects.create_user(
            username="student-user",
            password=self.password,
        )
        workspace = Workspace.objects.create(owner=user, name="Student workspace")
        module = ManagementModule.objects.get(key="student")
        grant = UserModuleAccess.objects.create(
            workspace=workspace,
            user=user,
            module=module,
        )
        grant.permissions.add(Permission.objects.get(codename="student.read"))

        response = self.client.post(
            reverse("login"),
            {"username": "student-user", "password": self.password},
        )

        self.assertRedirects(
            response,
            reverse(
                "module_dashboard",
                kwargs={"workspace_id": workspace.pk, "module_key": "student"},
            ),
        )
        dashboard_response = self.client.get(response.url)
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertEqual(
            ActiveModuleSelection.objects.get(user=user, workspace=workspace).module_id,
            module.pk,
        )

    def test_login_with_ambiguous_legacy_assignments_requires_admin_resolution(self):
        user = User.objects.create_user(
            username="multi-user",
            password=self.password,
        )
        workspace = Workspace.objects.create(owner=user, name="Multi workspace")
        for key in ("student", "employee"):
            module = ManagementModule.objects.get(key=key)
            grant = UserModuleAccess.objects.create(
                workspace=workspace,
                user=user,
                module=module,
            )
            grant.permissions.add(Permission.objects.get(codename=f"{key}.read"))

        response = self.client.post(
            reverse("login"),
            {"username": "multi-user", "password": self.password},
            follow=True,
        )

        self.assertEqual(
            response.redirect_chain[-1][0],
            reverse("authorized_module_selection"),
        )
        self.assertContains(
            response,
            "Multiple management systems are active in this workspace",
        )

    def test_user_cannot_switch_assigned_module_without_admin_approval(self):
        user = User.objects.create_user(
            username="switch-user",
            password=self.password,
        )
        workspace = Workspace.objects.create(owner=user, name="Switch workspace")
        student = ManagementModule.objects.get(key="student")
        student_grant = UserModuleAccess.objects.create(
            workspace=workspace,
            user=user,
            module=student,
        )
        student_grant.permissions.add(Permission.objects.get(codename="student.read"))
        self.client.force_login(user)
        self.client.get(
            reverse(
                "module_dashboard",
                kwargs={"workspace_id": workspace.pk, "module_key": "student"},
            )
        )
        employee_grant = UserModuleAccess.objects.create(
            workspace=workspace,
            user=user,
            module=ManagementModule.objects.get(key="employee"),
        )
        employee_grant.permissions.add(Permission.objects.get(codename="employee.read"))
        from employee.models import Department as EmployeeDepartment

        employee_record = EmployeeDepartment.objects.create(
            workspace=workspace,
            name="HR",
            code="HR",
        )
        self.assertFalse(
            EmployeeDepartment.objects.for_user(user).filter(pk=employee_record.pk).exists()
        )
        self.assertEqual(
            self.client.get(
                reverse(
                    "module_dashboard",
                    kwargs={
                        "workspace_id": workspace.pk,
                        "module_key": "employee",
                    },
                )
            ).status_code,
            403,
        )

        response = self.client.post(
            reverse("authorized_module_selection"),
            {"module_key": "employee"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(
            ActiveModuleSelection.objects.get(user=user, workspace=workspace).module.key,
            "student",
        )
        self.assertFalse(
            ModuleActivationRequest.objects.filter(
                workspace=workspace,
                user=user,
                module__key="employee",
            ).exists()
        )

    def test_unassigned_module_request_waits_for_approval(self):
        user = User.objects.create_user(
            username="pending-user",
            password=self.password,
        )
        Workspace.objects.create(owner=user, name="Pending workspace")
        self.client.force_login(user)

        response = self.client.post(
            reverse("authorized_module_selection"),
            {"module_key": "inventory"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ModuleActivationRequest.objects.filter(user=user).exists())
        self.assertFalse(UserModuleAccess.objects.filter(user=user).exists())

    def test_module_dashboards_render_their_system_specific_visual_identity(self):
        user = User.objects.create_user(
            username="module-visual-user",
            password=self.password,
        )
        self.client.force_login(user)

        for module_key in ("student", "employee", "inventory", "hospital", "business"):
            workspace = Workspace.objects.create(
                owner=user,
                name=f"{module_key.title()} workspace",
            )
            module = ManagementModule.objects.get(key=module_key)
            UserModuleAccess.objects.create(
                workspace=workspace,
                user=user,
                module=module,
            )
            response = self.client.get(
                reverse(
                    "module_dashboard",
                    kwargs={"workspace_id": workspace.pk, "module_key": module_key},
                )
            )

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, f"module-theme-{module_key}")
            self.assertContains(response, f"module-art-{module_key}")

    def test_unassigned_user_cannot_open_module_dashboard(self):
        user = User.objects.create_user(
            username="unauthorized-user",
            password=self.password,
        )
        workspace = Workspace.objects.create(owner=user, name="Private workspace")
        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "module_dashboard",
                kwargs={"workspace_id": workspace.pk, "module_key": "student"},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_module_search_returns_catalog_matches(self):
        response = self.client.get(reverse("module_search"), {"q": "hospital"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hospital Management")
        self.assertContains(response, reverse("module_workspace", args=["hospital"]))
        self.assertNotContains(response, "Student Management")

    def test_module_search_links_authorized_modules_to_their_dashboard(self):
        user = User.objects.create_user(username="search-user", password=self.password)
        workspace = Workspace.objects.create(owner=user, name="Search workspace")
        module = ManagementModule.objects.get(key="student")
        UserModuleAccess.objects.create(
            workspace=workspace,
            user=user,
            module=module,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("module_search"), {"q": "student"})

        self.assertContains(
            response,
            reverse(
                "module_dashboard",
                kwargs={"workspace_id": workspace.pk, "module_key": "student"},
            ),
        )

    def test_module_catalog_opens_authorized_module_dashboard(self):
        user = User.objects.create_user(
            username="catalog-authorized-user",
            password=self.password,
        )
        workspace = Workspace.objects.create(owner=user, name="Catalog workspace")
        UserModuleAccess.objects.create(
            workspace=workspace,
            user=user,
            module=ManagementModule.objects.get(key="student"),
        )
        self.client.force_login(user)

        response = self.client.get(
            reverse("module_workspace", args=["student"])
        )

        self.assertRedirects(
            response,
            reverse(
                "module_dashboard",
                kwargs={"workspace_id": workspace.pk, "module_key": "student"},
            ),
        )

    def test_module_catalog_asks_for_workspace_when_module_is_authorized_twice(self):
        user = User.objects.create_user(
            username="catalog-multi-workspace-user",
            password=self.password,
        )
        module = ManagementModule.objects.get(key="student")
        for workspace_name in ("First workspace", "Second workspace"):
            workspace = Workspace.objects.create(owner=user, name=workspace_name)
            UserModuleAccess.objects.create(
                workspace=workspace,
                user=user,
                module=module,
            )
        self.client.force_login(user)

        response = self.client.get(
            reverse("module_workspace", args=["student"])
        )

        self.assertRedirects(
            response,
            reverse("authorized_module_selection"),
        )

    def test_module_detail_offers_activation_path_to_authenticated_unassigned_user(self):
        user = User.objects.create_user(
            username="catalog-unassigned-user",
            password=self.password,
        )
        self.client.force_login(user)

        response = self.client.get(
            reverse("module_workspace", args=["student"])
        )

        self.assertEqual(response.status_code, 403)

    def test_module_detail_offers_access_path_without_stale_placeholder(self):
        response = self.client.get(
            reverse("module_workspace", args=["student"])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in to check access")
        self.assertNotContains(response, "have not been implemented yet")

    def test_module_catalog_describes_workspace_access_not_missing_records(self):
        response = self.client.get(reverse("module_selection"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Access is workspace-scoped.")
        self.assertNotContains(response, "Module record pages are not available yet.")

    def test_named_system_roles_and_separate_super_admin_role_are_seeded(self):
        expected_roles = {
            "student": ("student_student", "student_teacher", "student_hod"),
            "employee": ("employee_employee", "employee_team_leader", "employee_department_head"),
            "inventory": ("inventory_staff", "inventory_manager", "inventory_store_head"),
            "hospital": ("hospital_patient", "hospital_medical_staff", "hospital_department_head"),
            "business": ("business_staff", "business_team_manager", "business_department_head"),
        }
        for module_key, keys in expected_roles.items():
            for key in keys:
                role = Role.objects.get(scope_key="global", key=key)
                self.assertEqual(role.module.key, module_key)
                self.assertIn(role.level, (1, 2, 3))

        super_admin = Role.objects.get(scope_key="global", key="super_admin")
        self.assertIsNone(super_admin.module)
        self.assertEqual(super_admin.level, 4)

    def test_profile_settings_updates_only_the_authenticated_user(self):
        user = User.objects.create_user(
            username="profile-user",
            password=self.password,
            email="before@example.test",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("profile_settings"),
            {
                "first_name": "Ari",
                "last_name": "Learner",
                "email": "ari@example.test",
                "phone_number": "555-0123",
                "preferred_name": "Ari",
            },
        )

        user.refresh_from_db()
        self.assertRedirects(response, reverse("profile_settings"))
        self.assertEqual(user.email, "ari@example.test")
        self.assertEqual(user.phone_number, "555-0123")
        self.assertEqual(user.preferred_name, "Ari")

    def test_authenticated_header_links_to_notifications_settings_and_logout(self):
        user = User.objects.create_user(username="header-user", password=self.password)
        self.client.force_login(user)

        response = self.client.get(reverse("dashboard_preview"))

        self.assertContains(response, reverse("notifications"))
        self.assertContains(response, reverse("profile_settings"))
        self.assertContains(response, 'action="/logout/"')
        self.assertContains(response, 'method="post"')

    def test_logout_requires_post_and_ends_the_session(self):
        user = User.objects.create_user(
            username="logout-user",
            password=self.password,
        )
        self.client.force_login(user)

        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, reverse("landing"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ExistingPublicPageTests(TestCase):
    def test_public_module_catalog_and_details_remain_available(self):
        catalog = self.client.get(reverse("module_selection"))
        detail = self.client.get(reverse("module_workspace", args=["student"]))

        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Student Management")
