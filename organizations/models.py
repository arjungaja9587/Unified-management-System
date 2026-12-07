import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.apps import apps
from django.db import models
from django.utils.text import slugify


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    legal_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["is_active", "name"], name="org_active_name_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class WorkspaceQuerySet(models.QuerySet):
    def for_user(self, user):
        if not getattr(user, "is_authenticated", False) or user.pk is None:
            return self.none()
        if user.is_superuser:
            return self
        return self.filter(
            models.Q(owner=user)
            | models.Q(
                organization__memberships__user=user,
                organization__memberships__status="active",
            ),
            is_active=True,
        ).filter(
            models.Q(organization__isnull=True)
            | models.Q(organization__is_active=True)
        ).distinct()


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="workspaces",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_workspaces",
    )
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180)
    scope_key = models.CharField(max_length=36, editable=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WorkspaceQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope_key", "slug"],
                name="workspace_scope_slug_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "is_active"], name="workspace_org_active_idx"),
            models.Index(fields=["owner", "is_active"], name="workspace_owner_active_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        self.scope_key = str(self.organization_id or self.owner_id)
        self.full_clean()
        return super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.organization_id and self.owner_id:
            is_active_member = OrganizationMembership.objects.filter(
                organization_id=self.organization_id,
                user_id=self.owner_id,
                status=OrganizationMembership.Status.ACTIVE,
            ).exists()
            if not is_active_member:
                raise ValidationError({"owner": "The workspace owner must be an active organization member."})

    def __str__(self):
        return self.name


class OrganizationMembership(models.Model):
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )
    role = models.ForeignKey(
        "permissions.Role",
        on_delete=models.PROTECT,
        related_name="memberships",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.INVITED)
    joined_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="org_membership_org_user_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "status"], name="membership_org_status_idx"),
            models.Index(fields=["user", "status"], name="membership_user_status_idx"),
        ]

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    def clean(self):
        super().clean()
        role_model = apps.get_model("permissions", "Role")
        role = (
            role_model.objects.filter(pk=self.role_id)
            .values("organization_id", "key", "module_id")
            .first()
            if self.role_id
            else None
        )
        if role and role["organization_id"] not in (None, self.organization_id):
            raise ValidationError({"role": "The selected role belongs to another organization."})
        if role and role["key"] == "super_admin":
            raise ValidationError({"role": "The Super Admin role cannot be assigned as an organization role."})
        if role and role["module_id"] is not None:
            raise ValidationError(
                {"role": "System-specific roles must be assigned to a module access grant."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} @ {self.organization}"
