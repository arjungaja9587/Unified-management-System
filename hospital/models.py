from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.models import WorkspaceOwnedModel, WorkspaceOwnedQuerySet


class HospitalRecord(WorkspaceOwnedModel):
    module_key = "hospital"

    class Meta:
        abstract = True


class Patient(HospitalRecord):
    class Sex(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        INTERSEX = "intersex", "Intersex"
        UNSPECIFIED = "unspecified", "Unspecified"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        DECEASED = "deceased", "Deceased"

    patient_number = models.CharField(max_length=40)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hospital_patient_profiles",
    )
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    date_of_birth = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=16, choices=Sex.choices, default=Sex.UNSPECIFIED)
    phone_number = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    emergency_contact_name = models.CharField(max_length=120, blank=True)
    emergency_contact_phone = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "patient_number"],
                name="hospital_patient_ws_number_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "last_name", "first_name"], name="hospital_patient_name_idx"),
            models.Index(fields=["workspace", "phone_number"], name="hospital_patient_phone_idx"),
        ]

    def __str__(self):
        return f"{self.patient_number} — {self.first_name} {self.last_name}"


class Doctor(HospitalRecord):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="doctor_profiles",
    )
    doctor_number = models.CharField(max_length=40)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    specialty = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "doctor_number"],
                name="hospital_doctor_ws_number_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "specialty", "is_active"], name="hospital_doctor_specialty_idx"),
        ]

    def __str__(self):
        return f"Dr. {self.first_name} {self.last_name}"


class Appointment(HospitalRecord):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CONFIRMED = "confirmed", "Confirmed"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No-show"

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="appointments")
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="appointments")
    scheduled_start = models.DateTimeField()
    scheduled_end = models.DateTimeField()
    reason = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments_created",
    )

    class Meta:
        ordering = ["scheduled_start"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(scheduled_end__gt=models.F("scheduled_start")),
                name="hospital_appointment_end_after_start",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "scheduled_start", "status"], name="hospital_appt_ws_start_idx"),
            models.Index(fields=["doctor", "scheduled_start"], name="hospital_appt_doctor_start_idx"),
            models.Index(fields=["patient", "scheduled_start"], name="hosp_appt_patient_start_idx"),
        ]


class MedicalRecordQuerySet(WorkspaceOwnedQuerySet):
    def for_user(self, user, permission="medical_record.read"):
        return super().for_user(user, permission=permission)


class MedicalRecord(HospitalRecord):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="medical_records")
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="medical_records")
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="medical_records",
    )
    recorded_at = models.DateTimeField()
    diagnosis = models.TextField(blank=True)
    clinical_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="medical_records_created",
    )

    objects = MedicalRecordQuerySet.as_manager()

    class Meta:
        ordering = ["-recorded_at"]
        indexes = [
            models.Index(fields=["workspace", "patient", "recorded_at"], name="hospital_medrec_patient_idx"),
            models.Index(fields=["workspace", "recorded_at"], name="hospital_medrec_recorded_idx"),
        ]


class PrescriptionQuerySet(WorkspaceOwnedQuerySet):
    def for_user(self, user, permission="prescription.read"):
        return super().for_user(user, permission=permission)


class Prescription(HospitalRecord):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="prescriptions")
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="prescriptions")
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="prescriptions",
    )
    medication = models.CharField(max_length=160)
    dosage = models.CharField(max_length=120)
    instructions = models.TextField(blank=True)
    prescribed_at = models.DateTimeField()
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prescriptions_created",
    )

    objects = PrescriptionQuerySet.as_manager()

    class Meta:
        ordering = ["-prescribed_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(ends_on__isnull=True)
                    | models.Q(starts_on__isnull=True)
                    | models.Q(ends_on__gte=models.F("starts_on"))
                ),
                name="hospital_prescription_dates_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "patient", "prescribed_at"], name="hospital_rx_patient_idx"),
        ]


class HospitalBill(HospitalRecord):
    class Status(models.TextChoices):
        DUE = "due", "Due"
        PARTIAL = "partial", "Partially paid"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="bills")
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bills",
    )
    bill_number = models.CharField(max_length=64)
    description = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    amount_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DUE)
    issued_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "bill_number"],
                name="hospital_bill_ws_number_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__lte=models.F("amount")),
                name="hospital_bill_paid_lte_amount",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status", "due_date"], name="hospital_bill_due_idx"),
            models.Index(fields=["patient", "issued_at"], name="hospital_bill_patient_date_idx"),
        ]
