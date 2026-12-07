from django.db import migrations


PERMISSIONS = [
    (None, "audit.read", "View audit history", True),
    (None, "workspace.module_access.manage", "Manage workspace module access", False),
    ("student", "student.read", "View student records", False),
    ("student", "student.manage", "Manage student records", False),
    ("employee", "employee.read", "View employee records", False),
    ("employee", "employee.manage", "Manage employee records", False),
    ("inventory", "inventory.read", "View inventory records", False),
    ("inventory", "stock.manage", "Manage inventory stock", False),
    ("hospital", "hospital.read", "View hospital workspace", False),
    ("hospital", "appointment.manage", "Manage appointments", False),
    ("hospital", "medical_record.read", "View patient medical records", True),
    ("hospital", "medical_record.write", "Manage patient medical records", True),
    ("hospital", "prescription.read", "View prescriptions", True),
    ("hospital", "prescription.write", "Manage prescriptions", True),
    ("hospital", "hospital.billing.manage", "Manage hospital billing records", False),
    ("business", "business.read", "View business records", False),
    ("business", "customer.manage", "Manage customer records", False),
    ("business", "invoice.manage", "Manage business invoices", False),
    ("business", "project.manage", "Manage projects and tasks", False),
]

ROLES = [
    ("super_admin", "Super Admin", "Platform-wide administration.", True),
    ("organization_admin", "Organization Admin", "Administration within an organization.", True),
    ("manager", "Manager", "Operational management permissions.", True),
    ("staff", "Staff", "Read-focused workspace access.", True),
    ("medical_professional", "Medical Professional", "Sensitive clinical-record access.", True),
]


def seed_roles_and_permissions(apps, schema_editor):
    alias = schema_editor.connection.alias
    ManagementModule = apps.get_model("module_switcher", "ManagementModule")
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")

    modules = {
        module.key: module
        for module in ManagementModule.objects.using(alias).all()
    }
    permissions = {}
    for module_key, codename, name, is_sensitive in PERMISSIONS:
        module = modules.get(module_key)
        permission, _ = Permission.objects.using(alias).update_or_create(
            codename=codename,
            defaults={
                "module_id": module.pk if module else None,
                "name": name,
                "is_sensitive": is_sensitive,
            },
        )
        permissions[codename] = permission

    role_permissions = {
        "super_admin": list(permissions),
        "organization_admin": [
            code for code in permissions if code not in {
                "medical_record.read",
                "medical_record.write",
                "prescription.read",
                "prescription.write",
            }
        ],
        "manager": [
            "student.read",
            "student.manage",
            "employee.read",
            "employee.manage",
            "inventory.read",
            "stock.manage",
            "hospital.read",
            "appointment.manage",
            "business.read",
            "customer.manage",
            "invoice.manage",
            "project.manage",
        ],
        "staff": [
            "student.read",
            "employee.read",
            "inventory.read",
            "hospital.read",
            "business.read",
        ],
        "medical_professional": [
            "hospital.read",
            "appointment.manage",
            "medical_record.read",
            "medical_record.write",
            "prescription.read",
            "prescription.write",
        ],
    }

    for key, name, description, is_system in ROLES:
        role, _ = Role.objects.using(alias).update_or_create(
            scope_key="global",
            key=key,
            defaults={
                "organization_id": None,
                "name": name,
                "description": description,
                "is_system": is_system,
            },
        )
        role.permissions.set([permissions[code] for code in role_permissions[key]])


def remove_seeded_roles_and_permissions(apps, schema_editor):
    alias = schema_editor.connection.alias
    Role = apps.get_model("permissions", "Role")
    Permission = apps.get_model("permissions", "Permission")
    Role.objects.using(alias).filter(
        scope_key="global",
        key__in=[role[0] for role in ROLES],
    ).delete()
    Permission.objects.using(alias).filter(
        codename__in=[permission[1] for permission in PERMISSIONS],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("module_switcher", "0003_seed_management_modules"),
        ("organizations", "0002_initial"),
        ("permissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_roles_and_permissions, remove_seeded_roles_and_permissions),
    ]
