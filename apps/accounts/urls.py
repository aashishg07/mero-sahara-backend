from django.urls import path

from .admin_views import AdminAccountViewSet, AdminStaffViewSet
from .views import AccountViewSet, PublicAuthViewSet

urlpatterns = [
    path("auth/signup/", PublicAuthViewSet.as_view({"post": "signup"}), name="auth-signup"),
    path("auth/login/", PublicAuthViewSet.as_view({"post": "login"}), name="auth-login"),
    path("auth/otp/send/", PublicAuthViewSet.as_view({"post": "otp_send"}), name="auth-otp-send"),
    path(
        "auth/otp/verify/",
        PublicAuthViewSet.as_view({"post": "otp_verify"}),
        name="auth-otp-verify",
    ),
    path(
        "auth/password/reset/",
        PublicAuthViewSet.as_view({"post": "password_reset"}),
        name="auth-password-reset",
    ),
    path(
        "auth/password/reset/confirm/",
        PublicAuthViewSet.as_view({"post": "password_reset_confirm"}),
        name="auth-password-reset-confirm",
    ),
    path(
        "auth/parent/activate/",
        PublicAuthViewSet.as_view({"post": "parent_activate"}),
        name="auth-parent-activate",
    ),
    path("auth/me/", AccountViewSet.as_view({"get": "me", "patch": "me"}), name="auth-me"),
    path(
        "auth/session/logout/",
        AccountViewSet.as_view({"post": "logout"}),
        name="auth-session-logout",
    ),
    path(
        "auth/password/change/",
        AccountViewSet.as_view({"post": "change_password"}),
        name="auth-password-change",
    ),
    path(
        "auth/deactivate/", AccountViewSet.as_view({"post": "deactivate"}), name="auth-deactivate"
    ),
    path("auth/sessions/", AccountViewSet.as_view({"get": "sessions"}), name="auth-sessions"),
    path(
        "auth/sessions/<int:pk>/",
        AccountViewSet.as_view({"delete": "revoke_session"}),
        name="auth-session-revoke",
    ),
    path(
        "admin/accounts/", AdminAccountViewSet.as_view({"get": "customers"}), name="admin-accounts"
    ),
    path(
        "admin/accounts/<int:pk>/",
        AdminAccountViewSet.as_view({"get": "customer"}),
        name="admin-account-item",
    ),
    path(
        "admin/accounts/<int:pk>/status/",
        AdminAccountViewSet.as_view({"post": "set_status"}),
        name="admin-account-status",
    ),
    path(
        "admin/families/", AdminAccountViewSet.as_view({"get": "families"}), name="admin-families"
    ),
    path(
        "admin/families/<int:pk>/",
        AdminAccountViewSet.as_view({"get": "family"}),
        name="admin-family-item",
    ),
    path("admin/parents/", AdminAccountViewSet.as_view({"get": "parents"}), name="admin-parents"),
    path(
        "admin/parents/<int:pk>/",
        AdminAccountViewSet.as_view({"get": "parent"}),
        name="admin-parent-item",
    ),
    path(
        "admin/staff/",
        AdminStaffViewSet.as_view({"get": "list", "post": "create"}),
        name="admin-staff",
    ),
    path(
        "admin/staff/roles/", AdminStaffViewSet.as_view({"get": "roles"}), name="admin-staff-roles"
    ),
    path(
        "admin/staff/<int:pk>/",
        AdminStaffViewSet.as_view({"patch": "partial_update"}),
        name="admin-staff-item",
    ),
]
