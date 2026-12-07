from django.core.exceptions import ValidationError
from django.db import transaction

from audit.models import AuditLog
from hospital.models import Appointment, Doctor, MedicalRecord, Patient
from organizations.access import lock_workspace_for_user, require_workspace_module_access


def record_audit_event(*, workspace, actor, action, subject_type, subject_id="", metadata=None, ip_address=None):
    return AuditLog.objects.create(
        workspace=workspace,
        actor=actor,
        action=action,
        subject_type=subject_type,
        subject_id=str(subject_id),
        metadata=metadata or {},
        ip_address=ip_address,
    )


@transaction.atomic
def get_medical_record_for_user(*, user, record_id, ip_address=None):
    record = MedicalRecord.objects.for_user(user).get(pk=record_id)
    record_audit_event(
        workspace=record.workspace,
        actor=user,
        action=AuditLog.Action.VIEW,
        subject_type="hospital.medicalrecord",
        subject_id=record.pk,
        metadata={"event": "medical_record_access"},
        ip_address=ip_address,
    )
    return record


@transaction.atomic
def save_medical_record_for_user(
    *,
    user,
    workspace_id,
    data,
    record_id=None,
    ip_address=None,
):
    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)
    require_workspace_module_access(
        user=user,
        workspace=workspace,
        module_key="hospital",
        permission="medical_record.write",
    )

    if record_id:
        allowed_record = MedicalRecord.objects.for_user(
            user,
            permission="medical_record.write",
        ).filter(pk=record_id, workspace=workspace).exists()
        if not allowed_record:
            raise MedicalRecord.DoesNotExist
        record = MedicalRecord.objects.select_for_update().get(
            pk=record_id,
            workspace=workspace,
        )
        action = AuditLog.Action.UPDATE
    else:
        record = MedicalRecord(workspace=workspace, created_by=user)
        action = AuditLog.Action.CREATE

    allowed_fields = {
        "patient",
        "doctor",
        "appointment",
        "recorded_at",
        "diagnosis",
        "clinical_notes",
    }
    for field, value in data.items():
        if field not in allowed_fields:
            raise ValidationError({"data": f"Field '{field}' cannot be set here."})
        if field == "appointment" and value is None:
            setattr(record, field, None)
            continue
        if field in {"patient", "doctor", "appointment"}:
            model = {
                "patient": Patient,
                "doctor": Doctor,
                "appointment": Appointment,
            }[field]
            value = model.objects.for_user(user).get(
                pk=getattr(value, "pk", value),
                workspace=workspace,
            )
        setattr(record, field, value)

    record.created_by = user
    record.full_clean()
    record.save()
    record_audit_event(
        workspace=workspace,
        actor=user,
        action=action,
        subject_type="hospital.medicalrecord",
        subject_id=record.pk,
        metadata={"event": f"medical_record_{action}"},
        ip_address=ip_address,
    )
    return record


@transaction.atomic
def delete_medical_record_for_user(*, user, workspace_id, record_id, ip_address=None):
    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)
    require_workspace_module_access(
        user=user,
        workspace=workspace,
        module_key="hospital",
        permission="medical_record.write",
    )
    allowed_record = MedicalRecord.objects.for_user(
        user,
        permission="medical_record.write",
    ).filter(pk=record_id, workspace=workspace).exists()
    if not allowed_record:
        raise MedicalRecord.DoesNotExist
    record = MedicalRecord.objects.select_for_update().get(
        pk=record_id,
        workspace=workspace,
    )
    record_id = record.pk
    record.delete()
    record_audit_event(
        workspace=workspace,
        actor=user,
        action=AuditLog.Action.DELETE,
        subject_type="hospital.medicalrecord",
        subject_id=record_id,
        metadata={"event": "medical_record_delete"},
        ip_address=ip_address,
    )
