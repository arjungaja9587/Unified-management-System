from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction

from core.models import WorkspaceOwnedModel


class StudentRecord(WorkspaceOwnedModel):
    module_key = "student"

    class Meta:
        abstract = True


class Department(StudentRecord):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=24)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    hod = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_department_hod",
    )
    teachers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="student_department_teacher",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="student_dept_ws_code_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "name"], name="student_dept_ws_name_idx"),
        ]

    def __str__(self):
        return self.name


class Course(StudentRecord):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="courses")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=32)
    description = models.TextField(blank=True)
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="student_course_ws_code_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "department", "is_active"], name="student_course_dept_idx"),
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class Student(StudentRecord):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        GRADUATED = "graduated", "Graduated"
        SUSPENDED = "suspended", "Suspended"
        WITHDRAWN = "withdrawn", "Withdrawn"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_profiles",
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="students")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="students")
    admission_number = models.CharField(max_length=40)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    admission_date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    notes = models.TextField(blank=True)
    profile_photo = models.FileField(upload_to="student/photos/", blank=True)
    document = models.FileField(upload_to="student/documents/", blank=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "admission_number"],
                name="student_ws_admission_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "last_name", "first_name"], name="student_ws_name_idx"),
            models.Index(fields=["workspace", "status"], name="student_ws_status_idx"),
            models.Index(fields=["workspace", "email"], name="student_ws_email_idx"),
        ]

    def __str__(self):
        return f"{self.admission_number} — {self.first_name} {self.last_name}"

    def clean(self):
        super().clean()
        course_department_id = Course.objects.filter(
            pk=self.course_id,
        ).values_list("department_id", flat=True).first()
        if (
            self.department_id
            and course_department_id is not None
            and course_department_id != self.department_id
        ):
            raise ValidationError({"course": "The course must belong to the selected department."})

    def attendance_percentage(self, start_date=None, end_date=None):
        records = self.attendance.all()
        if start_date:
            records = records.filter(attendance_date__gte=start_date)
        if end_date:
            records = records.filter(attendance_date__lte=end_date)
        total = records.count()
        if not total:
            return 0
        present = records.filter(status__in=[Attendance.Status.PRESENT, Attendance.Status.LATE]).count()
        return round(present * 100 / total, 2)


class Attendance(StudentRecord):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        EXCUSED = "excused", "Excused"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="attendance")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="attendance")
    attendance_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_attendance_records",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course", "attendance_date"],
                name="student_attendance_day_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "attendance_date", "status"], name="student_att_ws_date_idx"),
            models.Index(fields=["student", "attendance_date"], name="student_att_student_date_idx"),
        ]


class Examination(StudentRecord):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="examinations")
    name = models.CharField(max_length=120)
    exam_date = models.DateField()
    maximum_marks = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["-exam_date", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "course", "name", "exam_date"],
                name="student_exam_course_date_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "exam_date"], name="student_exam_ws_date_idx"),
        ]

    def __str__(self):
        return self.name


class Marks(StudentRecord):
    examination = models.ForeignKey(Examination, on_delete=models.CASCADE, related_name="marks")
    subject = models.ForeignKey(
        "Subject",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="marks",
    )
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="marks")
    score = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    remarks = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_marks_entered",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["examination", "student"], name="student_exam_mark_uniq"),
        ]
        indexes = [
            models.Index(fields=["workspace", "student"], name="student_mark_ws_student_idx"),
        ]

    def clean(self):
        super().clean()
        if self.examination_id and self.score is not None:
            maximum_marks = Examination.objects.filter(pk=self.examination_id).values_list(
                "maximum_marks",
                flat=True,
            ).first()
            if maximum_marks is not None and self.score > maximum_marks:
                raise ValidationError({"score": "Score cannot exceed the examination maximum."})

    @property
    def percentage(self):
        maximum = self.examination.maximum_marks
        if not maximum:
            return 0
        return round((self.score / maximum) * 100, 2)

    @property
    def grade(self):
        percentage = float(self.percentage)
        if percentage >= 90:
            return "A+"
        if percentage >= 80:
            return "A"
        if percentage >= 70:
            return "B"
        if percentage >= 60:
            return "C"
        if percentage >= 50:
            return "D"
        return "F"


class FeeRecord(StudentRecord):
    class Status(models.TextChoices):
        DUE = "due", "Due"
        PARTIAL = "partial", "Partially paid"
        PAID = "paid", "Paid"
        WAIVED = "waived", "Waived"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="fee_records")
    reference = models.CharField(max_length=64)
    description = models.CharField(max_length=160)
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

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "reference"], name="student_fee_ws_ref_uniq"),
            models.CheckConstraint(
                condition=models.Q(amount_paid__lte=models.F("amount")),
                name="student_fee_paid_lte_amount",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "status", "due_date"], name="student_fee_ws_due_idx"),
            models.Index(fields=["student", "due_date"], name="student_fee_student_due_idx"),
        ]


class Subject(StudentRecord):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="subjects")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=32)
    description = models.TextField(blank=True)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_student_subjects",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "course", "code"],
                name="student_subject_ws_course_code_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "course", "is_active"], name="student_subject_ws_course_idx"),
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class FeeStructure(StudentRecord):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="fee_structures")
    name = models.CharField(max_length=120)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="USD")
    due_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-due_date", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "course", "name"],
                name="student_fee_structure_ws_course_name_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.course.code} — {self.name}"


class FeePayment(StudentRecord):
    fee_record = models.ForeignKey(
        FeeRecord,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    paid_at = models.DateTimeField()
    payment_method = models.CharField(max_length=40)
    reference = models.CharField(max_length=64, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_fee_payments",
    )

    class Meta:
        ordering = ["-paid_at"]
        indexes = [
            models.Index(fields=["workspace", "paid_at"], name="student_payment_ws_paid_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "fee_record", "reference"],
                name="student_payment_ws_fee_ref_uniq",
            ),
        ]

    def clean(self):
        super().clean()
        if self.fee_record_id:
            fee = FeeRecord.objects.filter(pk=self.fee_record_id).first()
            if fee and fee.workspace_id != self.workspace_id:
                raise ValidationError({"fee_record": "The fee record must belong to this workspace."})
            if fee:
                remaining = fee.amount - fee.amount_paid
                if self.amount > remaining:
                    raise ValidationError({"amount": "Payment cannot exceed the outstanding fee."})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            fee = FeeRecord.objects.select_for_update().get(pk=self.fee_record_id)
            total_paid = sum(
                (payment.amount for payment in fee.payments.all()),
                fee.amount * 0,
            )
            fee.amount_paid = total_paid
            if total_paid >= fee.amount:
                fee.status = FeeRecord.Status.PAID
            elif total_paid > 0:
                fee.status = FeeRecord.Status.PARTIAL
            else:
                fee.status = FeeRecord.Status.DUE
            fee.save(update_fields=["amount_paid", "status", "updated_at"])


class Announcement(StudentRecord):
    title = models.CharField(max_length=160)
    body = models.TextField()
    course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    published_at = models.DateTimeField()
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_announcements",
    )
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-published_at"]
        indexes = [
            models.Index(fields=["workspace", "is_published", "published_at"], name="student_ann_ws_pub_idx"),
        ]
