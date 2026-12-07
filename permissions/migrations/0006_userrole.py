import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0005_system_role_hierarchy"),
        ("organizations", "0002_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="UserRole",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("is_active", models.BooleanField(default=True)),
                ("granted_at", models.DateTimeField(auto_now_add=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("granted_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="granted_explicit_roles", to=settings.AUTH_USER_MODEL)),
                ("role", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="explicit_user_assignments", to="permissions.role")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="explicit_roles", to=settings.AUTH_USER_MODEL)),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="explicit_user_roles", to="organizations.workspace")),
            ],
        ),
        migrations.AddConstraint(
            model_name="userrole",
            constraint=models.UniqueConstraint(fields=("workspace", "user", "role"), name="user_role_workspace_uniq"),
        ),
        migrations.AddIndex(
            model_name="userrole",
            index=models.Index(fields=["user", "workspace", "is_active"], name="user_role_active_idx"),
        ),
    ]
