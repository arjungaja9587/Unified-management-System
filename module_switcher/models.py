import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class ManagementModule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True)
    is_enabled = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        indexes = [
            models.Index(fields=["is_enabled", "sort_order"], name="module_enabled_order_idx"),
        ]

    def __str__(self):
        return self.name


class UserModuleAccess(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="module_access",
    )
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.PROTECT,
        related_name="user_access",
    )
    role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="module_access_grants",
    )
    permissions = models.ManyToManyField(
        "permissions.Permission",
        blank=True,
        related_name="user_access_grants",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_module_access",
    )
    is_active = models.BooleanField(default=True)
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "module"],
                name="user_module_access_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "workspace", "is_active"], name="access_user_ws_active_idx"),
            models.Index(fields=["workspace", "module", "is_active"], name="access_ws_module_idx"),
        ]

    def clean(self):
        super().clean()
        if not self.workspace_id or not self.user_id:
            return
        from organizations.models import OrganizationMembership, Workspace

        workspace = (
            Workspace.objects.filter(pk=self.workspace_id)
            .values("owner_id", "organization_id")
            .first()
        )
        if not workspace:
            return
        if workspace["owner_id"] != self.user_id:
            is_member = workspace["organization_id"] and OrganizationMembership.objects.filter(
                organization_id=workspace["organization_id"],
                user_id=self.user_id,
                status="active",
            ).exists()
            if not is_member:
                raise ValidationError({"user": "The user is not a member of this workspace."})
        if self.role_id:
            from permissions.models import Role

            role = Role.objects.filter(pk=self.role_id).values(
                "module_id",
                "organization_id",
                "key",
            ).first()
            if role and role["module_id"] != self.module_id:
                raise ValidationError(
                    {"role": "The selected role must belong to the assigned management system."}
                )
            if role and role["organization_id"] not in (
                None,
                workspace["organization_id"],
            ):
                raise ValidationError(
                    {"role": "The selected role belongs to another organization."}
                )
            if role and role["key"] == "super_admin":
                raise ValidationError(
                    {"role": "Platform Super Admin is not a workspace module role."}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} · {self.module} · {self.workspace}"


class RegistrationApplication(models.Model):
    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference_number = models.CharField(max_length=32, unique=True)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="registration_applications",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="registration_applications",
    )
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.PROTECT,
        related_name="registration_applications",
    )
    requested_role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.PROTECT,
        related_name="registration_applications",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_APPROVAL,
        db_index=True,
    )
    details = models.JSONField(default=dict, blank=True)
    rejection_reason = models.TextField(blank=True)
    current_step = models.PositiveSmallIntegerField(default=0)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_registration_applications",
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [
            models.Index(
                fields=["module", "status", "submitted_at"],
                name="registration_mod_status_idx",
            ),
            models.Index(
                fields=["workspace", "status", "submitted_at"],
                name="registration_ws_status_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.requested_role_id
            and self.module_id
            and self.requested_role.module_id != self.module_id
        ):
            raise ValidationError({"requested_role": "The role must belong to the selected system."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference_number} · {self.user.username}"


class ApprovalWorkflow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.CASCADE,
        related_name="approval_workflows",
    )
    role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.CASCADE,
        related_name="approval_workflows",
    )
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["module", "role"],
                name="approval_workflow_module_role_uniq",
            ),
        ]

    def clean(self):
        super().clean()
        if self.role_id and self.module_id and self.role.module_id != self.module_id:
            raise ValidationError({"role": "The workflow role must belong to the management system."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.module.name}: {self.role.name}"


class ApprovalStep(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workflow = models.ForeignKey(
        ApprovalWorkflow,
        on_delete=models.CASCADE,
        related_name="steps",
    )
    order = models.PositiveSmallIntegerField()
    required_role_level = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "order"],
                name="approval_step_workflow_order_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.workflow.name} · Step {self.order}"


class ApprovalHistory(models.Model):
    class Action(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REQUESTED_INFORMATION = "requested_information", "Requested information"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(
        RegistrationApplication,
        on_delete=models.CASCADE,
        related_name="approval_history",
    )
    action = models.CharField(max_length=24, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registration_approval_actions",
    )
    step = models.ForeignKey(
        ApprovalStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="history",
    )
    reason = models.TextField(blank=True)
    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["application", "created_at"],
                name="approval_history_app_idx",
            ),
        ]


class IDConfiguration(models.Model):
    class ResetPeriod(models.TextChoices):
        NEVER = "never", "Never"
        YEARLY = "yearly", "Yearly"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="id_configurations",
    )
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.PROTECT,
        related_name="id_configurations",
    )
    key = models.CharField(max_length=48)
    prefix = models.CharField(max_length=32)
    include_year = models.BooleanField(default=False)
    separator = models.CharField(max_length=8, default="-")
    number_length = models.PositiveSmallIntegerField(default=3)
    starting_sequence = models.PositiveIntegerField(default=1)
    reset_period = models.CharField(
        max_length=8,
        choices=ResetPeriod.choices,
        default=ResetPeriod.NEVER,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "module", "key"],
                name="id_config_ws_module_key_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(number_length__gte=1),
                name="id_config_number_length_gte_1",
            ),
            models.CheckConstraint(
                condition=models.Q(starting_sequence__gte=1),
                name="id_config_start_gte_1",
            ),
        ]
        ordering = ["module__sort_order", "key"]

    def __str__(self):
        return f"{self.module.key}:{self.key}"


class IDSequence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    configuration = models.ForeignKey(
        IDConfiguration,
        on_delete=models.CASCADE,
        related_name="sequences",
    )
    sequence_key = models.CharField(max_length=96, default="default")
    period_key = models.CharField(max_length=32, blank=True)
    last_value = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["configuration", "sequence_key", "period_key"],
                name="id_sequence_scope_period_uniq",
            ),
        ]


class IdentifierHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="identifier_history",
    )
    configuration = models.ForeignKey(
        IDConfiguration,
        on_delete=models.PROTECT,
        related_name="identifier_history",
    )
    identifier = models.CharField(max_length=128)
    previous_identifier = models.CharField(max_length=128, blank=True)
    subject_type = models.CharField(max_length=120)
    subject_id = models.CharField(max_length=80)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="identifier_changes",
    )
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["workspace", "configuration", "created_at"],
                name="identifier_history_ws_idx",
            ),
        ]


class ActiveModuleSelection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="active_module_selections",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="active_module_selections",
    )
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.PROTECT,
        related_name="active_selections",
    )
    selected_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="active_module_user_workspace_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "module"], name="active_module_workspace_idx"),
        ]

    def clean(self):
        super().clean()
        if not self.workspace_id or not self.user_id or not self.module_id:
            return
        if self.user.is_superuser:
            return
        if not UserModuleAccess.objects.filter(
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            module_id=self.module_id,
            is_active=True,
        ).exists():
            raise ValidationError({"module": "The user does not have access to this module."})
        if UserModuleAccess.objects.filter(
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            is_active=True,
        ).exclude(module_id=self.module_id).exists():
            raise ValidationError(
                {"module": "Only one management system can be assigned per workspace."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} · {self.workspace} · {self.module}"


class ModuleActivationRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="module_activation_requests",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="module_activation_requests",
    )
    module = models.ForeignKey(
        ManagementModule,
        on_delete=models.PROTECT,
        related_name="activation_requests",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_module_activation_requests",
    )

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "module"],
                name="module_activation_request_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "status", "requested_at"],
                name="module_request_ws_status_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.workspace_id or not self.user_id:
            return
        from organizations.models import OrganizationMembership, Workspace

        workspace = (
            Workspace.objects.filter(pk=self.workspace_id)
            .values("owner_id", "organization_id")
            .first()
        )
        if not workspace:
            return
        if workspace["owner_id"] != self.user_id:
            is_member = workspace["organization_id"] and OrganizationMembership.objects.filter(
                organization_id=workspace["organization_id"],
                user_id=self.user_id,
                status="active",
            ).exists()
            if not is_member:
                raise ValidationError({"user": "The user is not a workspace member."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} · {self.module} · {self.get_status_display()}"


class ManagementSystem(ManagementModule):
    class Meta:
        proxy = True
        app_label = "module_switcher"
        verbose_name = "management system"
        verbose_name_plural = "management systems"


class SystemAssignment(UserModuleAccess):
    class Meta:
        proxy = True
        app_label = "module_switcher"
        verbose_name = "system assignment"
        verbose_name_plural = "system assignments"
