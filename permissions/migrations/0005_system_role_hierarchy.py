from django.db import migrations, models


PERMISSION_CODES = [
    ("student", "student.profile.view", "View personal student profile", False),
    ("student", "student.attendance.view", "View student attendance", False),
    ("student", "student.marks.view", "View marks and examination results", False),
    ("student", "student.courses.view", "View course details", False),
    ("student", "student.fees.view", "View personal fee records", False),
    ("student", "student.announcements.manage", "Publish permitted academic announcements", False),
    ("student", "student.attendance.manage", "Manage student attendance", False),
    ("student", "student.marks.manage", "Enter and update marks", False),
    ("student", "student.department.manage", "Manage department academic operations", False),
    ("student", "student.reports.view", "Generate department reports", False),

    ("employee", "employee.profile.view", "View personal employee profile", False),
    ("employee", "employee.attendance.view", "View employee attendance", False),
    ("employee", "employee.leave.request", "Submit leave requests", False),
    ("employee", "employee.leave.review", "Review team leave requests", False),
    ("employee", "employee.leave.approve", "Approve employee leave requests", False),
    ("employee", "employee.tasks.manage", "Assign and monitor employee tasks", False),
    ("employee", "employee.payroll.view", "View salary records", False),
    ("employee", "employee.payroll.manage", "Manage payroll operations", False),
    ("employee", "employee.department.manage", "Manage department employees", False),
    ("employee", "employee.reports.view", "Generate employee reports", False),

    ("inventory", "inventory.products.view", "View permitted products", False),
    ("inventory", "inventory.products.manage", "Manage products and categories", False),
    ("inventory", "inventory.stock.record", "Record assigned stock movements", False),
    ("inventory", "inventory.stock.manage", "Manage and approve stock movements", False),
    ("inventory", "inventory.suppliers.manage", "Manage supplier records", False),
    ("inventory", "inventory.purchases.approve", "Approve purchase requests", False),
    ("inventory", "inventory.policy.manage", "Manage inventory policies", False),
    ("inventory", "inventory.reports.view", "Review inventory and financial reports", False),

    ("hospital", "hospital.appointments.view", "View permitted appointments", False),
    ("hospital", "hospital.appointments.request", "Request appointments", False),
    ("hospital", "hospital.appointments.manage", "Manage appointments", False),
    ("hospital", "hospital.departments.manage", "Manage hospital department operations", False),
    ("hospital", "hospital.reports.view", "View departmental hospital reports", False),
    ("hospital", "hospital.billing.view", "View hospital bills", False),
    ("hospital", "hospital.billing.manage", "Manage hospital billing", False),

    ("business", "business.profile.view", "View personal business profile", False),
    ("business", "business.tasks.view", "View assigned tasks", False),
    ("business", "business.tasks.manage", "Assign and monitor tasks", False),
    ("business", "business.projects.view", "View assigned projects", False),
    ("business", "business.projects.manage", "Manage projects", False),
    ("business", "business.customers.manage", "Manage permitted customer records", False),
    ("business", "business.department.manage", "Manage business departments", False),
    ("business", "business.financial.manage", "Manage financial records", False),
    ("business", "business.reports.view", "Generate business reports", False),
]


ROLE_HIERARCHY = [
    ("student", "student_student", "Student", 1, [
        "student.profile.view", "student.attendance.view", "student.marks.view",
        "student.courses.view", "student.fees.view", "student.read",
    ]),
    ("student", "student_teacher", "Teacher / Lecturer", 2, [
        "student.read", "student.manage", "student.attendance.view",
        "student.attendance.manage", "student.marks.view", "student.marks.manage",
        "student.courses.view", "student.announcements.manage",
    ]),
    ("student", "student_hod", "Head of Department", 3, [
        "student.read", "student.manage", "student.attendance.manage",
        "student.marks.manage", "student.department.manage", "student.reports.view",
    ]),

    ("employee", "employee_employee", "Employee", 1, [
        "employee.profile.view", "employee.attendance.view", "employee.leave.request",
        "employee.payroll.view", "employee.read",
    ]),
    ("employee", "employee_team_leader", "Team Leader / Manager", 2, [
        "employee.read", "employee.attendance.view", "employee.leave.review",
        "employee.tasks.manage", "employee.reports.view",
    ]),
    ("employee", "employee_department_head", "Department Head / HR Admin", 3, [
        "employee.read", "employee.manage", "employee.leave.approve",
        "employee.department.manage", "employee.payroll.manage", "employee.reports.view",
    ]),

    ("inventory", "inventory_staff", "Inventory Staff / Operator", 1, [
        "inventory.read", "inventory.products.view", "inventory.stock.record",
    ]),
    ("inventory", "inventory_manager", "Inventory Manager", 2, [
        "inventory.read", "stock.manage", "inventory.products.manage",
        "inventory.stock.manage", "inventory.suppliers.manage", "inventory.reports.view",
    ]),
    ("inventory", "inventory_store_head", "Store Head / Operations Admin", 3, [
        "inventory.read", "stock.manage", "inventory.products.manage",
        "inventory.stock.manage", "inventory.suppliers.manage",
        "inventory.purchases.approve", "inventory.policy.manage", "inventory.reports.view",
    ]),

    ("hospital", "hospital_patient", "Patient", 1, [
        "hospital.read", "hospital.appointments.view", "hospital.appointments.request",
        "prescription.read", "hospital.billing.view",
    ]),
    ("hospital", "hospital_medical_staff", "Doctor / Medical Staff", 2, [
        "hospital.read", "hospital.appointments.manage", "medical_record.read",
        "medical_record.write", "prescription.read", "prescription.write",
    ]),
    ("hospital", "hospital_department_head", "Department Head / Hospital Admin", 3, [
        "hospital.read", "hospital.appointments.manage", "hospital.departments.manage",
        "hospital.reports.view", "hospital.billing.manage",
    ]),

    ("business", "business_staff", "Employee / Staff", 1, [
        "business.read", "business.profile.view", "business.tasks.view",
        "business.projects.view",
    ]),
    ("business", "business_team_manager", "Team Manager", 2, [
        "business.read", "business.tasks.manage", "business.projects.manage",
        "business.customers.manage", "business.reports.view",
    ]),
    ("business", "business_department_head", "Department Head / Business Admin", 3, [
        "business.read", "customer.manage", "invoice.manage", "project.manage",
        "business.projects.manage", "business.customers.manage",
        "business.department.manage", "business.financial.manage", "business.reports.view",
    ]),
]


def seed_hierarchy(apps, schema_editor):
    alias = schema_editor.connection.alias
    ManagementModule = apps.get_model("module_switcher", "ManagementModule")
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")

    modules = {module.key: module for module in ManagementModule.objects.using(alias).all()}

    for module_key, codename, name, is_sensitive in PERMISSION_CODES:
        Permission.objects.using(alias).update_or_create(
            codename=codename,
            defaults={
                "module_id": modules[module_key].pk,
                "name": name,
                "description": "",
                "is_sensitive": is_sensitive,
            },
        )

    for module_key, key, name, level, permission_codes in ROLE_HIERARCHY:
        module = modules[module_key]
        role = Role.objects.using(alias).update_or_create(
            scope_key="global",
            key=key,
            defaults={
                "organization_id": None,
                "module_id": module.pk,
                "name": name,
                "description": f"Level {level} role for {module.name}.",
                "is_system": True,
                "level": level,
            },
        )[0]
        role.permissions.set(
            Permission.objects.using(alias).filter(
                codename__in=permission_codes,
                module_id=module.pk,
            )
        )

    super_admin = Role.objects.using(alias).update_or_create(
        scope_key="global",
        key="super_admin",
        defaults={
            "organization_id": None,
            "module_id": None,
            "name": "Super Admin",
            "description": "Common global authority across all management systems.",
            "is_system": True,
            "level": 4,
        },
    )[0]
    super_admin.permissions.set(
        Permission.objects.using(alias).filter(module__isnull=True)
    )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0004_role_module"),
        ("module_switcher", "0005_usermoduleaccess_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="role",
            name="level",
            field=models.PositiveSmallIntegerField(
                choices=[(1, "Level 1"), (2, "Level 2"), (3, "Level 3"), (4, "Super Admin")],
                default=1,
            ),
        ),
        migrations.RunPython(seed_hierarchy, noop_reverse),
    ]
