from django.conf import settings
from django.db import models

from core.models import WorkspaceOwnedModel, WorkspaceOwnedQuerySet


class NotificationQuerySet(WorkspaceOwnedQuerySet):
    def for_user(self, user, permission=None):
        return super().for_user(user, permission=permission).filter(recipient=user)


class Notification(WorkspaceOwnedModel):
    class Category(models.TextChoices):
        SYSTEM = "system", "System"
        WORKSPACE = "workspace", "Workspace"
        STUDENT = "student", "Student"
        EMPLOYEE = "employee", "Employee"
        INVENTORY = "inventory", "Inventory"
        HOSPITAL = "hospital", "Hospital"
        BUSINESS = "business", "Business"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.SYSTEM)
    title = models.CharField(max_length=160)
    message = models.TextField()
    target_url = models.CharField(max_length=500, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "recipient", "read_at"], name="notification_ws_user_read_idx"),
            models.Index(fields=["workspace", "category", "created_at"], name="notification_ws_category_idx"),
        ]

    def __str__(self):
        return self.title
