from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import WorkspaceOwnedModel, WorkspaceOwnedQuerySet


class AuditLogQuerySet(WorkspaceOwnedQuerySet):
    def for_user(self, user, permission="audit.read"):
        return super().for_user(user, permission=permission)


class AuditLog(WorkspaceOwnedModel):
    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"
        VIEW = "view", "View"
        EXPORT = "export", "Export"
        ACCESS_DENIED = "access_denied", "Access denied"
        MODULE_SWITCH = "module_switch", "Module switch"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=16, choices=Action.choices)
    subject_type = models.CharField(max_length=120)
    subject_id = models.CharField(max_length=80, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "created_at"], name="audit_ws_created_idx"),
            models.Index(fields=["workspace", "actor", "created_at"], name="audit_ws_actor_idx"),
            models.Index(fields=["workspace", "subject_type", "subject_id"], name="audit_ws_subject_idx"),
            models.Index(fields=["workspace", "action", "created_at"], name="audit_ws_action_idx"),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Audit log entries are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Audit log entries are append-only.")
