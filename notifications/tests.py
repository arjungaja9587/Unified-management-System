from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from module_switcher.models import ManagementModule, UserModuleAccess
from notifications.models import Notification
from organizations.models import Workspace


class NotificationInboxTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="notification-user",
            password="safe-test-password",
        )
        self.workspace = Workspace.objects.create(
            owner=self.user,
            name="Notification workspace",
        )
        UserModuleAccess.objects.create(
            workspace=self.workspace,
            user=self.user,
            module=ManagementModule.objects.get(key="student"),
        )
        self.client.force_login(self.user)

    def test_inbox_shows_only_visible_unexpired_workspace_notifications(self):
        visible = Notification.objects.create(
            workspace=self.workspace,
            recipient=self.user,
            title="Class update",
            message="A class was updated.",
            category=Notification.Category.STUDENT,
        )
        Notification.objects.create(
            workspace=self.workspace,
            recipient=self.user,
            title="Expired update",
            message="This update has expired.",
            expires_at=timezone.now() - timedelta(days=1),
        )
        other_user = User.objects.create_user(
            username="other-notification-user",
            password="safe-test-password",
        )
        other_workspace = Workspace.objects.create(
            owner=other_user,
            name="Other workspace",
        )
        Notification.objects.create(
            workspace=other_workspace,
            recipient=self.user,
            title="Private update",
            message="This belongs to another workspace.",
        )

        response = self.client.get(reverse("notifications"))

        self.assertContains(response, visible.title)
        self.assertNotContains(response, "Expired update")
        self.assertNotContains(response, "Private update")

    def test_user_can_mark_own_notification_read(self):
        notification = Notification.objects.create(
            workspace=self.workspace,
            recipient=self.user,
            title="Action required",
            message="Please review this update.",
        )

        response = self.client.post(
            reverse("notifications"),
            {"notification_id": notification.pk},
        )

        notification.refresh_from_db()
        self.assertRedirects(response, reverse("notifications"))
        self.assertIsNotNone(notification.read_at)

    def test_category_filter_and_mark_all_read(self):
        student_notification = Notification.objects.create(
            workspace=self.workspace,
            recipient=self.user,
            title="Student update",
            message="Student notification.",
            category=Notification.Category.STUDENT,
        )
        system_notification = Notification.objects.create(
            workspace=self.workspace,
            recipient=self.user,
            title="System update",
            message="System notification.",
            category=Notification.Category.SYSTEM,
        )

        response = self.client.get(reverse("notifications"), {"category": "student"})
        self.assertContains(response, student_notification.title)
        self.assertNotContains(response, system_notification.title)

        response = self.client.post(reverse("notifications"), {"mark_all": "1"})
        self.assertRedirects(response, reverse("notifications"))
        student_notification.refresh_from_db()
        system_notification.refresh_from_db()
        self.assertIsNotNone(student_notification.read_at)
        self.assertIsNotNone(system_notification.read_at)

    def test_mark_read_rejects_missing_id(self):
        response = self.client.post(reverse("notifications"))

        self.assertEqual(response.status_code, 400)
