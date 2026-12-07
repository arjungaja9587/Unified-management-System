from django.contrib import admin
from django.urls import path

from accounts.views import (
    authorized_module_selection,
    dashboard,
    dashboard_preview,
    landing,
    login_view,
    logout_view,
    module_dashboard,
    module_search,
    module_selection,
    module_workspace,
    pending_activation,
    profile_settings,
    register,
    system_selection,
)
from core.admin_dashboard import (
    admin_audit_center,
    admin_application_center,
    admin_application_detail,
    admin_dashboard,
    admin_set_user_status,
    admin_user_center,
)
from core.record_management import (
    module_record_center,
    module_record_create,
    module_record_delete,
    module_record_detail,
    module_record_edit,
    module_record_list,
)
from notifications.views import notification_inbox


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", landing, name="landing"),
    path("about/", landing, name="about"),
    path("systems/", system_selection, name="system_selection"),
    path("login/", login_view, name="login"),
    path("logout/", logout_view, name="logout"),
    path("register/<slug:module_key>/", register, name="register"),
    path(
        "registration/pending/<uuid:request_id>/",
        pending_activation,
        name="pending_activation",
    ),
    path("dashboard/", dashboard, name="dashboard"),
    path("admin-dashboard/", admin_dashboard, name="admin_dashboard"),
    path("admin-dashboard/applications/", admin_application_center, name="admin_application_center"),
    path(
        "admin-dashboard/applications/<uuid:application_id>/",
        admin_application_detail,
        name="admin_application_detail",
    ),
    path("admin-dashboard/users/", admin_user_center, name="admin_user_center"),
    path("admin-dashboard/audit/", admin_audit_center, name="admin_audit_center"),
    path(
        "admin-dashboard/users/<int:user_id>/status/",
        admin_set_user_status,
        name="admin_set_user_status",
    ),
    path("search/", module_search, name="module_search"),
    path("notifications/", notification_inbox, name="notifications"),
    path("account/settings/", profile_settings, name="profile_settings"),
    path("preview/", dashboard_preview, name="dashboard_preview"),
    path("modules/", module_selection, name="module_selection"),
    path(
        "modules/select/",
        authorized_module_selection,
        name="authorized_module_selection",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/",
        module_dashboard,
        name="module_dashboard",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/",
        module_record_center,
        name="module_record_center",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/<slug:resource_key>/",
        module_record_list,
        name="module_record_list",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/<slug:resource_key>/new/",
        module_record_create,
        name="module_record_create",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/<slug:resource_key>/<uuid:record_id>/",
        module_record_detail,
        name="module_record_detail",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/<slug:resource_key>/<uuid:record_id>/edit/",
        module_record_edit,
        name="module_record_edit",
    ),
    path(
        "workspaces/<uuid:workspace_id>/modules/<slug:module_key>/records/<slug:resource_key>/<uuid:record_id>/delete/",
        module_record_delete,
        name="module_record_delete",
    ),
    path("modules/<slug:module_slug>/", module_workspace, name="module_workspace"),
]
