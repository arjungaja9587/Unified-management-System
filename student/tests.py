from decimal import Decimal

from django.core.exceptions import ValidationError
from datetime import timedelta
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from module_switcher.models import ManagementModule, UserModuleAccess
from organizations.models import Workspace
from permissions.models import Permission
from student.models import (
    Attendance,
    Course,
    Department,
    FeeRecord,
    FeePayment,
    Marks,
    Examination,
    Student,
)


class StudentManagementPhaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="student-admin",
            password="Strong-Test-Password-482!",
        )
        self.workspace = Workspace.objects.create(
            owner=self.user,
            name="Student Test Workspace",
        )
        module = ManagementModule.objects.get(key="student")
        grant = UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=module,
        )
        grant.permissions.add(
            Permission.objects.get(codename="student.read"),
            Permission.objects.get(codename="student.manage"),
        )
        self.department = Department.objects.create(
            workspace=self.workspace,
            name="Science",
            code="SCI",
        )
        self.course = Course.objects.create(
            workspace=self.workspace,
            department=self.department,
            name="Physics",
            code="PHY",
            year=1,
        )
        self.student = Student.objects.create(
            workspace=self.workspace,
            department=self.department,
            course=self.course,
            admission_number="STU-001",
            first_name="Ari",
            last_name="Learner",
            admission_date=timezone.localdate(),
        )
        self.client.force_login(self.user)

    def test_attendance_percentage_counts_present_and_late(self):
        today = timezone.localdate()
        Attendance.objects.create(
            workspace=self.workspace,
            student=self.student,
            course=self.course,
            attendance_date=today,
            status=Attendance.Status.PRESENT,
        )
        Attendance.objects.create(
            workspace=self.workspace,
            student=self.student,
            course=self.course,
            attendance_date=today - timedelta(days=1),
            status=Attendance.Status.ABSENT,
        )
        Attendance.objects.create(
            workspace=self.workspace,
            student=self.student,
            course=self.course,
            attendance_date=today - timedelta(days=2),
            status=Attendance.Status.LATE,
        )

        self.assertEqual(self.student.attendance_percentage(), 66.67)

    def test_marks_calculate_percentage_and_grade(self):
        examination = Examination.objects.create(
            workspace=self.workspace,
            course=self.course,
            name="Midterm",
            exam_date=timezone.localdate(),
            maximum_marks=Decimal("100"),
        )
        marks = Marks.objects.create(
            workspace=self.workspace,
            examination=examination,
            student=self.student,
            score=Decimal("82"),
        )

        self.assertEqual(marks.percentage, 82)
        self.assertEqual(marks.grade, "A")

    def test_fee_payment_updates_paid_amount_and_status(self):
        fee = FeeRecord.objects.create(
            workspace=self.workspace,
            student=self.student,
            reference="FEE-001",
            description="Tuition",
            amount=Decimal("1000"),
            amount_paid=Decimal("0"),
        )
        payment = FeePayment.objects.create(
            workspace=self.workspace,
            fee_record=fee,
            amount=Decimal("400"),
            paid_at=timezone.now(),
            payment_method="cash",
            reference="PAY-001",
            received_by=self.user,
        )

        fee.refresh_from_db()
        self.assertEqual(fee.amount_paid, Decimal("400"))
        self.assertEqual(fee.status, FeeRecord.Status.PARTIAL)
        self.assertEqual(payment.reference, "PAY-001")

    def test_fee_payment_rejects_overpayment(self):
        fee = FeeRecord.objects.create(
            workspace=self.workspace,
            student=self.student,
            reference="FEE-002",
            description="Materials",
            amount=Decimal("100"),
        )
        with self.assertRaises(ValidationError):
            FeePayment.objects.create(
                workspace=self.workspace,
                fee_record=fee,
                amount=Decimal("101"),
                paid_at=timezone.now(),
                payment_method="card",
                received_by=self.user,
            )

    def test_student_record_url_is_workspace_and_module_scoped(self):
        response = self.client.get(
            reverse(
                "module_record_detail",
                args=[
                    self.workspace.pk,
                    "student",
                    "students",
                    self.student.pk,
                ],
            )
        )
        self.assertEqual(response.status_code, 200)

        other_user = User.objects.create_user(
            username="other-student-admin",
            password="Strong-Test-Password-482!",
        )
        other_workspace = Workspace.objects.create(
            owner=other_user,
            name="Other Workspace",
        )
        other_department = Department.objects.create(
            workspace=other_workspace,
            name="Arts",
            code="ART",
        )
        other_course = Course.objects.create(
            workspace=other_workspace,
            department=other_department,
            name="History",
            code="HIST",
        )
        other_student = Student.objects.create(
            workspace=other_workspace,
            department=other_department,
            course=other_course,
            admission_number="STU-999",
            first_name="Other",
            last_name="Student",
            admission_date=timezone.localdate(),
        )

        denied = self.client.get(
            reverse(
                "module_record_detail",
                args=[
                    other_workspace.pk,
                    "student",
                    "students",
                    other_student.pk,
                ],
            )
        )
        self.assertEqual(denied.status_code, 404)
