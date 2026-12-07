import uuid

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.signals import m2m_changed
from django.dispatch import receiver


class Role(models.Model):
    class Level(models.IntegerChoices):
        LEVEL_1 = 1, "Level 1"
        LEVEL_2 = 2, "Level 2"
        LEVEL_3 = 3, "Level 3"
        LEVEL_4 = 4, "Super Admin"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="roles",
    )
    key = models.SlugField(max_length=48)
    scope_key = models.CharField(max_length=36, editable=False)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    is_system = models.BooleanField(default=False)
    level = models.PositiveSmallIntegerField(
        choices=Level.choices,
        default=Level.LEVEL_1,
    )
    module = models.ForeignKey(
        "module_switcher.ManagementModule",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roles",
    )
    permissions = models.ManyToManyField(
        "permissions.Permission",
        blank=True,
        related_name="roles",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope_key", "key"],
                name="role_scope_key_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "key"], name="role_org_key_idx"),
        ]

    def clean(self):
        super().clean()
        if self.organization_id and self.is_system:
            raise ValidationError({"is_system": "Organization roles cannot be system roles."})
        if self.module_id and self.pk:
            invalid_permissions = self.permissions.exclude(module_id=self.module_id)
            if invalid_permissions.exists():
                raise ValidationError(
                    {"permissions": "A system role can only include permissions from its module."}
                )

    def save(self, *args, **kwargs):
        self.scope_key = str(self.organization_id or "global")
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Permission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    module = models.ForeignKey(
        "module_switcher.ManagementModule",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="permissions",
    )
    codename = models.CharField(
        max_length=80,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$",
                message="Use lowercase, dot-separated permission codes.",
            ),
        ],
    )
    name = models.CharField(max_length=140)
    description = models.CharField(max_length=255, blank=True)
    is_sensitive = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["module", "codename"], name="permission_module_code_idx"),
            models.Index(fields=["is_sensitive", "codename"], name="permission_sensitive_idx"),
        ]

    def __str__(self):
        prefix = self.module.key if self.module_id else "global"
        return f"{prefix}.{self.codename}"


class UserRole(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="explicit_roles",
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name="explicit_user_assignments",
    )
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="explicit_user_roles",
    )
    granted_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_explicit_roles",
    )
    is_active = models.BooleanField(default=True)
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "role"],
                name="user_role_workspace_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "workspace", "is_active"], name="user_role_active_idx"),
        ]

    def clean(self):
        super().clean()
        if self.role_id and self.role.module_id:
            if self.workspace_id:
                from organizations.models import Workspace

                workspace = Workspace.objects.filter(pk=self.workspace_id).first()
                if (
                    workspace
                    and workspace.organization_id
                    and self.role.organization_id not in (
                        None,
                        workspace.organization_id,
                    )
                ):
                    raise ValidationError(
                        {"role": "The role belongs to another organization."}
                    )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


@receiver(m2m_changed, sender=Role.permissions.through)
def validate_role_permission_module(sender, instance, action, reverse, pk_set, **kwargs):
    if action != "pre_add" or not pk_set:
        return

    permission_model = apps.get_model("permissions", "Permission")
    if reverse:
        roles = Role.objects.filter(pk__in=pk_set).only("module_id")
        permission_module_id = instance.module_id
        if roles.exclude(module_id=permission_module_id).exists():
            raise ValidationError(
                "A role can only include permissions from its module."
            )
        return

    invalid_permissions = permission_model.objects.filter(pk__in=pk_set).exclude(
        module_id=instance.module_id
    )
    if invalid_permissions.exists():
        if instance.module_id:
            raise ValidationError(
                "A system role can only include permissions from its module."
            )
        raise ValidationError("Global roles can only include global permissions.")
