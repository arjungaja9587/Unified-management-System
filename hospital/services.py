from django.core.exceptions import ValidationError
from django.db import transaction

from hospital.models import Appointment, Doctor, Patient
from organizations.access import lock_workspace_for_user, require_workspace_module_access


@transaction.atomic
def schedule_appointment(
    *,
    user,
    workspace_id,
    patient_id,
    doctor_id,
    scheduled_start,
    scheduled_end,
    reason="",
):
    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)
    require_workspace_module_access(
        user=user,
        workspace=workspace,
        module_key="hospital",
        permission="appointment.manage",
    )
    if not Doctor.objects.for_user(user).filter(
        pk=doctor_id,
        workspace=workspace,
        is_active=True,
    ).exists():
        raise Doctor.DoesNotExist
    doctor = Doctor.objects.select_for_update().get(
        pk=doctor_id,
        workspace=workspace,
        is_active=True,
    )
    patient = Patient.objects.for_user(user).get(
        pk=patient_id,
        workspace=workspace,
        status=Patient.Status.ACTIVE,
    )
    if scheduled_end <= scheduled_start:
        raise ValidationError({"scheduled_end": "Appointment end must be after its start."})

    overlapping_appointments = Appointment.objects.filter(
        workspace=workspace,
        doctor=doctor,
        status__in=[Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED],
        scheduled_start__lt=scheduled_end,
        scheduled_end__gt=scheduled_start,
    )
    if overlapping_appointments.exists():
        raise ValidationError("The doctor already has an appointment during this time.")

    return Appointment.objects.create(
        workspace=workspace,
        patient=patient,
        doctor=doctor,
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        reason=reason,
        created_by=user,
    )


@transaction.atomic
def update_appointment(
    *,
    user,
    workspace_id,
    appointment_id,
    patient_id,
    doctor_id,
    scheduled_start,
    scheduled_end,
    reason="",
    status=Appointment.Status.SCHEDULED,
):
    workspace = lock_workspace_for_user(user=user, workspace_id=workspace_id)
    require_workspace_module_access(
        user=user,
        workspace=workspace,
        module_key="hospital",
        permission="appointment.manage",
    )
    try:
        status = Appointment.Status(status)
    except ValueError as exc:
        raise ValidationError({"status": "Choose a valid appointment status."}) from exc

    appointment = Appointment.objects.select_for_update().get(
        pk=appointment_id,
        workspace=workspace,
    )
    doctor = Doctor.objects.select_for_update().filter(
        pk=doctor_id,
        workspace=workspace,
        is_active=True,
    ).first()
    if doctor is None:
        raise Doctor.DoesNotExist
    patient = Patient.objects.filter(
        pk=patient_id,
        workspace=workspace,
        status=Patient.Status.ACTIVE,
    ).first()
    if patient is None:
        raise Patient.DoesNotExist
    if scheduled_end <= scheduled_start:
        raise ValidationError({"scheduled_end": "Appointment end must be after its start."})

    if status in (Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED):
        overlapping_appointments = Appointment.objects.filter(
            workspace=workspace,
            doctor=doctor,
            status__in=[Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED],
            scheduled_start__lt=scheduled_end,
            scheduled_end__gt=scheduled_start,
        ).exclude(pk=appointment.pk)
        if overlapping_appointments.exists():
            raise ValidationError("The doctor already has an appointment during this time.")

    appointment.patient = patient
    appointment.doctor = doctor
    appointment.scheduled_start = scheduled_start
    appointment.scheduled_end = scheduled_end
    appointment.reason = reason
    appointment.status = status
    appointment.full_clean()
    appointment.save()
    return appointment
