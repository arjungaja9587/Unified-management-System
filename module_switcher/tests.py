from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.test import TestCase

from accounts.models import User
from audit.models import AuditLog
from module_switcher.models import (
    ActiveModuleSelection,
    ManagementModule,
    UserModuleAccess,
)
from module_switcher.services import (
    activate_module,
    approve_module_activation_request,
    grant_module_access,
    reject_module_activation_request,
    revoke_module_access,
    request_module_activation,
)
from organizations.access import require_workspace_module_access
from organizations.models import Organization, OrganizationMembership, Workspace
from permissions.models import Permission, Role
from student.models import Course, Department


class ModuleAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner", password="safe-test-password")
        self.workspace = Workspace.objects.create(owner=self.user, name="Owner workspace")
        self.student_module = ManagementModule.objects.get(key="student")
        self.employee_module = ManagementModule.objects.get(key="employee")
        self.grant = UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=self.student_module,
        )
        self.grant.permissions.add(Permission.objects.get(codename="student.read"))

    def test_module_switch_requires_granted_access_and_keeps_one_selection(self):
        first = activate_module(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="student",
        )
        self.assertEqual(first.module_id, self.student_module.pk)

        with self.assertRaises(PermissionDenied):
            activate_module(
                user=self.user,
                workspace_id=self.workspace.pk,
                module_key="employee",
            )

        grant_module_access(
            actor=self.user,
            workspace_id=self.workspace.pk,
            user=self.user,
            module_key="employee",
            permission_codenames=["employee.read"],
        )
        second = activate_module(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="employee",
        )
        self.assertEqual(second.pk, first.pk)
        self.assertEqual(second.module_id, self.employee_module.pk)
        self.grant.refresh_from_db()
        self.assertFalse(self.grant.is_active)
        self.assertIsNotNone(self.grant.revoked_at)
        from audit.models import AuditLog

        self.assertEqual(
            AuditLog.objects.filter(action=AuditLog.Action.MODULE_SWITCH).count(),
            2,
        )

    def test_legacy_multiple_grants_without_assignment_cannot_be_activated(self):
        second_grant = UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=self.employee_module,
        )

        with self.assertRaises(PermissionDenied):
            activate_module(
                user=self.user,
                workspace_id=self.workspace.pk,
                module_key="student",
            )

        self.assertTrue(self.grant.is_active)
        self.assertTrue(second_grant.is_active)
        self.assertFalse(
            ActiveModuleSelection.objects.filter(workspace=self.workspace).exists()
        )

    def test_for_user_scopes_records_to_workspace_and_module_grants(self):
        other_user = User.objects.create_user(username="other", password="safe-test-password")
        other_workspace = Workspace.objects.create(owner=other_user, name="Other workspace")
        other_grant = UserModuleAccess.objects.create(
            workspace=other_workspace,
            user=other_user,
            module=self.student_module,
        )
        other_grant.permissions.add(Permission.objects.get(codename="student.read"))
        restricted_user = User.objects.create_user(username="restricted", password="safe-test-password")
        restricted_workspace = Workspace.objects.create(
            owner=restricted_user,
            name="Restricted workspace",
        )
        UserModuleAccess.objects.create(
            workspace=restricted_workspace,
            user=restricted_user,
            module=self.student_module,
        )
        Department.objects.create(
            workspace=restricted_workspace,
            name="Restricted department",
            code="REST",
        )
        own_department = Department.objects.create(
            workspace=self.workspace,
            name="Science",
            code="SCI",
        )
        other_department = Department.objects.create(
            workspace=other_workspace,
            name="Arts",
            code="ART",
        )

        self.assertQuerySetEqual(
            Department.objects.for_user(self.user),
            [own_department],
            transform=lambda department: department,
        )
        self.assertQuerySetEqual(
            Department.objects.for_user(other_user),
            [other_department],
            transform=lambda department: department,
        )
        self.assertFalse(Department.objects.for_user(restricted_user).exists())
        self.assertFalse(Department.objects.for_user(User()).exists())

    def test_organization_workspace_is_visible_only_to_active_members_with_module_access(self):
        organization = Organization.objects.create(name="Example Organization")
        role = Role.objects.get(key="organization_admin", organization__isnull=True)
        OrganizationMembership.objects.create(
            organization=organization,
            user=self.user,
            role=role,
            status=OrganizationMembership.Status.ACTIVE,
        )
        organization_workspace = Workspace.objects.create(
            organization=organization,
            owner=self.user,
            name="Organization workspace",
        )
        UserModuleAccess.objects.create(
            workspace=organization_workspace,
            user=self.user,
            module=self.student_module,
        ).permissions.add(Permission.objects.get(codename="student.read"))
        department = Department.objects.create(
            workspace=organization_workspace,
            name="Engineering",
            code="ENG",
        )
        member = User.objects.create_user(username="org-member", password="safe-test-password")
        OrganizationMembership.objects.create(
            organization=organization,
            user=member,
            role=Role.objects.get(key="staff", organization__isnull=True),
            status=OrganizationMembership.Status.ACTIVE,
        )
        grant_module_access(
            actor=self.user,
            workspace_id=organization_workspace.pk,
            user=member,
            module_key="student",
            permission_codenames=["student.read"],
        )
        outside_user = User.objects.create_user(username="outside", password="safe-test-password")

        self.assertQuerySetEqual(
            Department.objects.for_user(self.user),
            [department],
            transform=lambda record: record,
        )
        self.assertQuerySetEqual(
            Department.objects.for_user(member),
            [department],
            transform=lambda record: record,
        )
        self.assertFalse(Department.objects.for_user(outside_user).exists())

    def test_related_records_cannot_cross_workspace(self):
        other_user = User.objects.create_user(username="other-owner", password="safe-test-password")
        other_workspace = Workspace.objects.create(owner=other_user, name="Other workspace")
        other_department = Department.objects.create(
            workspace=other_workspace,
            name="Arts",
            code="ART",
        )
        course = Course(
            workspace=self.workspace,
            department=other_department,
            name="History",
            code="HIST",
        )

        with self.assertRaises(ValidationError):
            course.save()

    def test_module_access_grant_is_limited_to_workspace_managers(self):
        outsider = User.objects.create_user(username="outside", password="safe-test-password")
        grant = grant_module_access(
            actor=self.user,
            workspace_id=self.workspace.pk,
            user=self.user,
            module_key="student",
            permission_codenames=["student.read"],
        )
        self.assertEqual(grant.user_id, self.user.pk)
        self.assertEqual(
            grant.permissions.get().codename,
            "student.read",
        )

        with self.assertRaises(PermissionDenied):
            grant_module_access(
                actor=outsider,
                workspace_id=self.workspace.pk,
                user=self.user,
                module_key="employee",
            )

    def test_module_roles_only_grant_permissions_from_their_assigned_system(self):
        student_manager = Role.objects.get(key="student_manager")
        self.assertEqual(student_manager.module_id, self.student_module.pk)
        self.assertTrue(
            student_manager.permissions.filter(codename="student.manage").exists()
        )
        self.assertFalse(
            student_manager.permissions.filter(
                codename="employee.manage"
            ).exists()
        )

        grant_module_access(
            actor=self.user,
            workspace_id=self.workspace.pk,
            user=self.user,
            module_key="student",
            permission_codenames=["student.read"],
            role=student_manager,
        )
        require_workspace_module_access(
            user=self.user,
            workspace=self.workspace,
            module_key="student",
            permission="student.manage",
        )

        with self.assertRaises(ValidationError):
            with transaction.atomic():
                student_manager.permissions.add(
                    Permission.objects.get(codename="employee.manage")
                )
        with self.assertRaises(PermissionDenied):
            grant_module_access(
                actor=self.user,
                workspace_id=self.workspace.pk,
                user=self.user,
                module_key="employee",
                role=student_manager,
            )

    def test_organization_roles_do_not_grant_module_permissions_without_a_module_role(self):
        organization = Organization.objects.create(name="Role-scoped Organization")
        membership_role = Role.objects.get(
            key="organization_admin",
            organization__isnull=True,
        )
        OrganizationMembership.objects.create(
            organization=organization,
            user=self.user,
            role=membership_role,
            status=OrganizationMembership.Status.ACTIVE,
        )
        workspace = Workspace.objects.create(
            organization=organization,
            owner=self.user,
            name="Role-scoped workspace",
        )
        grant_module_access(
            actor=self.user,
            workspace_id=workspace.pk,
            user=self.user,
            module_key="student",
        )

        with self.assertRaises(PermissionDenied):
            require_workspace_module_access(
                user=self.user,
                workspace=workspace,
                module_key="student",
                permission="student.read",
            )

        grant_module_access(
            actor=self.user,
            workspace_id=workspace.pk,
            user=self.user,
            module_key="student",
            role=Role.objects.get(key="student_organization_admin"),
        )
        require_workspace_module_access(
            user=self.user,
            workspace=workspace,
            module_key="student",
            permission="student.read",
        )

    def test_platform_super_admin_needs_explicit_hospital_record_permission(self):
        super_admin = User.objects.create_superuser(
            username="clinical-platform-admin",
            password="safe-admin-test-password",
        )

        with self.assertRaises(PermissionDenied):
            require_workspace_module_access(
                user=super_admin,
                workspace=self.workspace,
                module_key="hospital",
                permission="medical_record.read",
            )

    def test_super_admin_can_revoke_access_and_clear_the_active_module(self):
        selection = activate_module(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="student",
        )
        super_admin = User.objects.create_superuser(
            username="access-revoker",
            password="safe-admin-test-password",
        )

        revoked_grant = revoke_module_access(
            actor=super_admin,
            workspace_id=self.workspace.pk,
            user=self.user,
            module_key="student",
        )

        self.grant.refresh_from_db()
        self.assertFalse(self.grant.is_active)
        self.assertIsNotNone(self.grant.revoked_at)
        self.assertFalse(
            ActiveModuleSelection.objects.filter(pk=selection.pk).exists()
        )
        self.assertEqual(
            AuditLog.objects.filter(
                subject_type="module_switcher.usermoduleaccess",
                subject_id=str(revoked_grant.pk),
                actor=super_admin,
            ).count(),
            1,
        )

    def test_activation_request_requires_super_admin_approval(self):
        activation_request = request_module_activation(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="employee",
        )
        self.assertEqual(
            activation_request.status,
            activation_request.Status.PENDING,
        )
        self.assertFalse(
            UserModuleAccess.objects.filter(
                workspace=self.workspace,
                user=self.user,
                module=self.employee_module,
                is_active=True,
            ).exists()
        )

        with self.assertRaises(PermissionDenied):
            approve_module_activation_request(
                actor=self.user,
                request_id=activation_request.pk,
            )

        super_admin = User.objects.create_superuser(
            username="platform-admin",
            password="safe-admin-test-password",
        )
        approved_request = approve_module_activation_request(
            actor=super_admin,
            request_id=activation_request.pk,
        )
        grant = UserModuleAccess.objects.get(
            workspace=self.workspace,
            user=self.user,
            module=self.employee_module,
        )
        self.assertEqual(approved_request.Status.APPROVED, approved_request.status)
        self.assertEqual(approved_request.reviewed_by_id, super_admin.pk)
        self.assertTrue(grant.is_active)
        self.assertTrue(grant.permissions.filter(codename="employee.read").exists())
        self.grant.refresh_from_db()
        self.assertFalse(self.grant.is_active)
        self.assertEqual(
            ActiveModuleSelection.objects.get(
                user=self.user,
                workspace=self.workspace,
            ).module_id,
            self.employee_module.pk,
        )

    def test_super_admin_can_reject_and_user_can_resubmit_request(self):
        activation_request = request_module_activation(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="employee",
        )
        super_admin = User.objects.create_superuser(
            username="request-reviewer",
            password="safe-admin-test-password",
        )

        rejected_request = reject_module_activation_request(
            actor=super_admin,
            request_id=activation_request.pk,
        )
        self.assertEqual(rejected_request.Status.REJECTED, rejected_request.status)
        self.assertFalse(
            UserModuleAccess.objects.filter(
                workspace=self.workspace,
                user=self.user,
                module=self.employee_module,
            ).exists()
        )

        resubmitted_request = request_module_activation(
            user=self.user,
            workspace_id=self.workspace.pk,
            module_key="employee",
        )
        self.assertEqual(resubmitted_request.pk, activation_request.pk)
        self.assertEqual(resubmitted_request.Status.PENDING, resubmitted_request.status)
