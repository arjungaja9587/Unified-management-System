from django.db import migrations


MODULES = [
    ("student", "Student Management", "Students, courses, attendance and academic progress.", 10),
    ("employee", "Employee Management", "People, attendance, leave and payroll.", 20),
    ("inventory", "Inventory Management", "Products, suppliers, purchases and stock.", 30),
    ("hospital", "Hospital Management", "Patients, appointments, medical records and billing.", 40),
    ("business", "Business Management", "Customers, projects, tasks and business insights.", 50),
]


def seed_modules(apps, schema_editor):
    ManagementModule = apps.get_model("module_switcher", "ManagementModule")
    for key, name, description, order in MODULES:
        ManagementModule.objects.using(schema_editor.connection.alias).update_or_create(
            key=key,
            defaults={
                "name": name,
                "description": description,
                "sort_order": order,
                "is_enabled": True,
            },
        )


def remove_seeded_modules(apps, schema_editor):
    ManagementModule = apps.get_model("module_switcher", "ManagementModule")
    ManagementModule.objects.using(schema_editor.connection.alias).filter(
        key__in=[module[0] for module in MODULES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("module_switcher", "0002_initial"),
    ]

    operations = [
        migrations.RunPython(seed_modules, remove_seeded_modules),
    ]
