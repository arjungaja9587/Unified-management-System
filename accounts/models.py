from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(blank=True, db_index=True)
    phone_number = models.CharField(max_length=32, blank=True)
    preferred_name = models.CharField(max_length=80, blank=True)

    class AccountStatus(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"
        DEACTIVATED = "deactivated", "Deactivated"

    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.APPROVED,
        db_index=True,
    )
    application_reference = models.CharField(max_length=32, blank=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["is_active", "username"], name="accounts_user_active_name_idx"),
        ]
