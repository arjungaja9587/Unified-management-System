import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone


class WorkspaceOwnedQuerySet(models.QuerySet):
    def for_user(self, user, permission=None):
        if not getattr(user, "is_authenticated", False) or user.pk is None:
            return self.none()
        if user.is_superuser:
            if permission is None:
                return self
            module_key = getattr(self.model, "module_key", None)
            grants = Q(
                workspace__access_grants__user=user,
                workspace__access_grants__is_active=True,
            )
            if module_key:
                grants &= Q(workspace__access_grants__module__key=module_key)
            permission_filter = Q(
                workspace__access_grants__user=user,
                workspace__access_grants__is_active=True,
                workspace__access_grants__permissions__codename=permission,
                workspace__access_grants__permissions__module__key=module_key,
            ) | Q(
                workspace__access_grants__user=user,
                workspace__access_grants__is_active=True,
                workspace__access_grants__role__module__key=module_key,
                workspace__access_grants__role__permissions__codename=permission,
                workspace__access_grants__role__permissions__module__key=module_key,
            ) | Q(
                workspace__organization__memberships__user=user,
                workspace__organization__memberships__status="active",
                workspace__organization__memberships__role__module__isnull=True,
                workspace__organization__memberships__role__permissions__codename=permission,
                workspace__organization__memberships__role__permissions__module__isnull=True,
            )
            return self.filter(
                grants,
                permission_filter,
                workspace__is_active=True,
            ).filter(
                Q(workspace__organization__isnull=True)
                | Q(workspace__organization__is_active=True)
            ).distinct()

        scope = Q(workspace__owner=user) | Q(
            workspace__organization__memberships__user=user,
            workspace__organization__memberships__status="active",
        )
        grants = Q(
            workspace__access_grants__user=user,
            workspace__access_grants__is_active=True,
        )
        module_key = getattr(self.model, "module_key", None)
        if permission is None and module_key:
            permission = f"{module_key}.read"
        if module_key:
            grants &= Q(workspace__access_grants__module__key=module_key)

        queryset = self.filter(
            workspace__is_active=True,
        ).filter(
            scope,
            grants,
        ).filter(
            Q(workspace__organization__isnull=True)
            | Q(workspace__organization__is_active=True)
        ).distinct()
        if module_key:
            from module_switcher.models import ActiveModuleSelection, UserModuleAccess

            matching_selection = ActiveModuleSelection.objects.filter(
                workspace_id=OuterRef("workspace_id"),
                user=user,
                module__key=module_key,
            )
            any_selection = ActiveModuleSelection.objects.filter(
                workspace_id=OuterRef("workspace_id"),
                user=user,
            )
            other_active_grant = UserModuleAccess.objects.filter(
                workspace_id=OuterRef("workspace_id"),
                user=user,
                is_active=True,
            ).exclude(module__key=module_key)
            queryset = queryset.filter(
                Exists(matching_selection)
                | (~Exists(any_selection) & ~Exists(other_active_grant))
            )
        if permission:
            permission_filter = Q(
                workspace__access_grants__permissions__codename=permission,
                workspace__access_grants__permissions__module__key=module_key,
            ) | Q(
                workspace__access_grants__role__module__key=module_key,
                workspace__access_grants__role__permissions__codename=permission,
                workspace__access_grants__role__permissions__module__key=module_key,
            ) | Q(
                workspace__organization__memberships__user=user,
                workspace__organization__memberships__status="active",
                workspace__organization__memberships__role__module__isnull=True,
                workspace__organization__memberships__role__permissions__codename=permission,
                workspace__organization__memberships__role__permissions__module__isnull=True,
            )
            queryset = queryset.filter(permission_filter).distinct()
        return queryset


class WorkspaceOwnedManager(models.Manager.from_queryset(WorkspaceOwnedQuerySet)):
    pass


class WorkspaceOwnedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "organizations.Workspace",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_records",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WorkspaceOwnedManager()
    module_key = None

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if not self.workspace_id:
            return

        mismatched = []
        for field in self._meta.concrete_fields:
            if not field.is_relation or field.name == "workspace":
                continue
            related_model = field.remote_field.model
            if not any(related_field.name == "workspace" for related_field in related_model._meta.fields):
                continue
            related_id = getattr(self, field.attname)
            if related_id is None:
                continue
            related_workspace_id = (
                related_model._base_manager.filter(pk=related_id)
                .values_list("workspace_id", flat=True)
                .first()
            )
            if related_workspace_id is not None and related_workspace_id != self.workspace_id:
                mismatched.append(field.name)
        if mismatched:
            raise ValidationError(
                {
                    name: "Related records must belong to the same workspace."
                    for name in mismatched
                }
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class UploadedFile(WorkspaceOwnedModel):
    module = models.ForeignKey(
        "module_switcher.ManagementModule",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="uploads",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_files",
    )
    file = models.FileField(upload_to="ums_uploads/%Y/%m/")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=127, blank=True)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    is_sensitive = models.BooleanField(default=False)
    module_key = None

    class UploadedFileQuerySet(WorkspaceOwnedQuerySet):
        def for_user(self, user, permission=None):
            queryset = super().for_user(user, permission=permission)
            queryset = queryset.filter(
                Q(module__isnull=True)
                | Q(workspace__access_grants__module_id=F("module_id"))
            )
            if permission is None:
                queryset = queryset.filter(is_sensitive=False)
            else:
                queryset = queryset.filter(
                    Q(is_sensitive=False)
                    | Q(
                        workspace__access_grants__user=user,
                        workspace__access_grants__is_active=True,
                        workspace__access_grants__module_id=F("module_id"),
                        workspace__access_grants__permissions__codename=permission,
                        workspace__access_grants__permissions__module_id=F("module_id"),
                    )
                ).distinct()
            return queryset

    objects = UploadedFileQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=["workspace", "created_at"], name="core_upload_ws_created_idx"),
            models.Index(fields=["workspace", "is_sensitive"], name="core_upload_ws_sensitive_idx"),
        ]

    def clean(self):
        super().clean()
        if self.size_bytes > 25 * 1024 * 1024:
            raise ValidationError({"size_bytes": "Files must be 25 MB or smaller."})
        if self.uploaded_by_id and self.workspace_id:
            from accounts.models import User
            from module_switcher.models import UserModuleAccess
            from organizations.models import OrganizationMembership, Workspace

            workspace = Workspace.objects.filter(pk=self.workspace_id).values(
                "owner_id",
                "organization_id",
            ).first()
            if not workspace:
                return

            is_superuser = User.objects.filter(
                pk=self.uploaded_by_id,
                is_superuser=True,
            ).exists()
            is_workspace_member = workspace["owner_id"] == self.uploaded_by_id
            if workspace["organization_id"]:
                is_workspace_member = is_workspace_member or OrganizationMembership.objects.filter(
                    organization_id=workspace["organization_id"],
                    user_id=self.uploaded_by_id,
                    status="active",
                ).exists()
            if not is_workspace_member and not is_superuser:
                raise ValidationError({"uploaded_by": "The uploader is not a workspace member."})

            if self.module_id:
                has_module_access = UserModuleAccess.objects.filter(
                    workspace_id=self.workspace_id,
                    user_id=self.uploaded_by_id,
                    module_id=self.module_id,
                    is_active=True,
                ).exists()
                if not has_module_access and not is_superuser:
                    raise ValidationError({"module": "The uploader does not have access to this module."})

    def __str__(self):
        return self.original_name
