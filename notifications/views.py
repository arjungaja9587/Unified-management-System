from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from notifications.models import Notification


@login_required
@require_http_methods(["GET", "POST"])
def notification_inbox(request):
    notifications = Notification.objects.for_user(request.user).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).select_related("workspace")
    category = request.GET.get("category", "").strip()
    unread_only = request.GET.get("unread", "") == "1"
    if category:
        notifications = notifications.filter(category=category)
    if unread_only:
        notifications = notifications.filter(read_at__isnull=True)

    if request.method == "POST":
        notification_id = request.POST.get("notification_id")
        if request.POST.get("mark_all") == "1":
            notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
            return redirect("notifications")
        if not notification_id:
            return HttpResponseBadRequest("A notification ID is required.")
        try:
            notification_id = UUID(notification_id)
        except (AttributeError, TypeError, ValueError):
            return HttpResponseBadRequest("The notification ID is invalid.")
        notification = get_object_or_404(
            notifications,
            pk=notification_id,
        )
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at", "updated_at"])
        return redirect("notifications")

    return render(
        request,
        "pages/notifications.html",
        {
            "notifications": notifications,
            "unread_count": notifications.filter(read_at__isnull=True).count(),
            "active_page": "notifications",
            "category": category,
            "unread_only": unread_only,
            "categories": Notification.Category.choices,
        },
    )
