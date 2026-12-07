from django.db import migrations


WORKFLOWS = {
    "student_student": [(3, "HOD review"), (4, "Super Admin final approval")],
    "student_teacher": [(3, "HOD review"), (4, "Super Admin final approval")],
    "student_hod": [(4, "Super Admin review")],
    "employee_employee": [(2, "Manager or HR review"), (3, "Department Head review"), (4, "Super Admin final approval")],
    "employee_team_leader": [(3, "Department Head review"), (4, "Super Admin final approval")],
    "employee_department_head": [(4, "Super Admin review")],
    "inventory_staff": [(2, "Inventory Manager or Store Head review"), (4, "Administrator final approval")],
    "inventory_manager": [(3, "Store Head review"), (4, "Super Admin final approval")],
    "inventory_store_head": [(4, "Super Admin review")],
    "hospital_patient": [(2, "Hospital registration staff review"), (4, "Super Admin final approval")],
    "hospital_medical_staff": [(3, "Hospital Administrator review"), (4, "Super Admin final approval")],
    "hospital_department_head": [(4, "Super Admin review")],
    "business_staff": [(2, "Team Manager or Business Administrator review"), (4, "Super Admin final approval")],
    "business_team_manager": [(3, "Business Administrator review"), (4, "Super Admin final approval")],
    "business_department_head": [(4, "Super Admin review")],
}


def seed_workflows(apps, schema_editor):
    alias = schema_editor.connection.alias
    Role = apps.get_model("permissions", "Role")
    ManagementModule = apps.get_model("module_switcher", "ManagementModule")
    ApprovalWorkflow = apps.get_model("module_switcher", "ApprovalWorkflow")
    ApprovalStep = apps.get_model("module_switcher", "ApprovalStep")

    for role_key, steps in WORKFLOWS.items():
        role = Role.objects.using(alias).filter(scope_key="global", key=role_key).first()
        if role is None:
            continue
        module = ManagementModule.objects.using(alias).filter(pk=role.module_id).first()
        if module is None:
            continue
        workflow = ApprovalWorkflow.objects.using(alias).update_or_create(
            module_id=module.pk,
            role_id=role.pk,
            defaults={"name": f"{role.name} approval", "is_active": True},
        )[0]
        ApprovalStep.objects.using(alias).filter(workflow_id=workflow.pk).exclude(
            order__in=[order for order, _ in enumerate(steps, start=1)]
        ).delete()
        for order, (required_level, name) in enumerate(steps, start=1):
            ApprovalStep.objects.using(alias).update_or_create(
                workflow_id=workflow.pk,
                order=order,
                defaults={
                    "required_role_level": required_level,
                    "name": name,
                },
            )


class Migration(migrations.Migration):
    dependencies = [
        ("module_switcher", "0009_registrationapplication_current_step_and_more"),
        ("permissions", "0006_userrole"),
    ]

    operations = [
        migrations.RunPython(seed_workflows, migrations.RunPython.noop),
    ]
