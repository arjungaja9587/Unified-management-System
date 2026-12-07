from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.services import get_medical_record_for_user, save_medical_record_for_user
from hospital.models import Appointment, Doctor, MedicalRecord, Patient
from hospital.services import schedule_appointment, update_appointment
from module_switcher.models import ManagementModule, UserModuleAccess
from organizations.models import Workspace
from permissions.models import Permission


class MedicalRecordAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="clinician", password="safe-test-password")
        self.workspace = Workspace.objects.create(owner=self.user, name="Clinic workspace")
        module = ManagementModule.objects.get(key="hospital")
        self.grant = UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=module,
        )
        self.grant.permissions.add(Permission.objects.get(codename="hospital.read"))
        self.patient = Patient.objects.create(
            workspace=self.workspace,
            patient_number="P-100",
            first_name="Alex",
            last_name="Patient",
        )
        self.doctor = Doctor.objects.create(
            workspace=self.workspace,
            doctor_number="D-100",
            first_name="Rae",
            last_name="Doctor",
            specialty="General",
        )
        self.record = MedicalRecord.objects.create(
            workspace=self.workspace,
            patient=self.patient,
            doctor=self.doctor,
            recorded_at=timezone.now(),
            diagnosis="Private diagnosis",
            clinical_notes="Private notes",
            created_by=self.user,
        )

    def test_medical_records_require_explicit_permission(self):
        self.assertFalse(MedicalRecord.objects.for_user(self.user).exists())
        self.grant.permissions.add(Permission.objects.get(codename="medical_record.read"))
        self.assertQuerySetEqual(
            MedicalRecord.objects.for_user(self.user),
            [self.record],
            transform=lambda record: record,
        )

    def test_sensitive_record_access_is_audited_without_logging_clinical_content(self):
        self.grant.permissions.add(Permission.objects.get(codename="medical_record.read"))

        record = get_medical_record_for_user(user=self.user, record_id=self.record.pk)

        self.assertEqual(record.pk, self.record.pk)
        event = AuditLog.objects.get(subject_id=str(self.record.pk))
        self.assertEqual(event.action, AuditLog.Action.VIEW)
        self.assertEqual(event.metadata, {"event": "medical_record_access"})
        self.assertNotIn("Private diagnosis", str(event.metadata))

    def test_medical_record_writes_are_permission_checked_and_audited(self):
        self.grant.permissions.add(Permission.objects.get(codename="medical_record.write"))
        record = save_medical_record_for_user(
            user=self.user,
            workspace_id=self.workspace.pk,
            data={
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "recorded_at": timezone.now(),
                "diagnosis": "New diagnosis",
            },
        )

        event = AuditLog.objects.get(subject_id=str(record.pk))
        self.assertEqual(event.action, AuditLog.Action.CREATE)
        self.assertEqual(event.metadata, {"event": "medical_record_create"})

    def test_appointment_scheduling_checks_permission_and_prevents_overlap(self):
        self.grant.permissions.add(Permission.objects.get(codename="appointment.manage"))
        starts = timezone.now() + timedelta(days=1)
        ends = starts + timedelta(minutes=30)
        appointment = schedule_appointment(
            user=self.user,
            workspace_id=self.workspace.pk,
            patient_id=self.patient.pk,
            doctor_id=self.doctor.pk,
            scheduled_start=starts,
            scheduled_end=ends,
        )
        self.assertEqual(appointment.patient_id, self.patient.pk)

        with self.assertRaises(ValidationError):
            schedule_appointment(
                user=self.user,
                workspace_id=self.workspace.pk,
                patient_id=self.patient.pk,
                doctor_id=self.doctor.pk,
                scheduled_start=starts + timedelta(minutes=15),
                scheduled_end=ends + timedelta(minutes=15),
            )

    def test_appointment_update_prevents_overlaps_and_accepts_cancellation(self):
        self.grant.permissions.add(
            Permission.objects.get(codename="appointment.manage")
        )
        starts = timezone.now() + timedelta(days=2)
        ends = starts + timedelta(minutes=30)
        existing = schedule_appointment(
            user=self.user,
            workspace_id=self.workspace.pk,
            patient_id=self.patient.pk,
            doctor_id=self.doctor.pk,
            scheduled_start=starts,
            scheduled_end=ends,
        )
        later = schedule_appointment(
            user=self.user,
            workspace_id=self.workspace.pk,
            patient_id=self.patient.pk,
            doctor_id=self.doctor.pk,
            scheduled_start=ends + timedelta(minutes=30),
            scheduled_end=ends + timedelta(minutes=60),
        )

        with self.assertRaises(ValidationError):
            update_appointment(
                user=self.user,
                workspace_id=self.workspace.pk,
                appointment_id=later.pk,
                patient_id=self.patient.pk,
                doctor_id=self.doctor.pk,
                scheduled_start=starts,
                scheduled_end=ends,
            )

        cancelled = update_appointment(
            user=self.user,
            workspace_id=self.workspace.pk,
            appointment_id=later.pk,
            patient_id=self.patient.pk,
            doctor_id=self.doctor.pk,
            scheduled_start=starts,
            scheduled_end=ends,
            status=Appointment.Status.CANCELLED,
        )
        self.assertEqual(cancelled.status, Appointment.Status.CANCELLED)
        self.assertNotEqual(existing.pk, cancelled.pk)
