"""
Authentication URL Configuration

All authentication-related endpoints:
- Registration
- Login (token-based and cookie-based)
- Token refresh
- Password management (forgot, reset, change)
- Logout
- Email verification
"""

from django.urls import path

from user.adapter.views.auth_viewsets import (
    AuthViewSet,
    CookieTokenRefreshView,
    CustomTokenObtainPairView,
    HardenedTokenRefreshView,
    LogoutView,
)
from user.adapter.views.user_viewsets import UserViewSet

app_name = "auth"

urlpatterns = [
    # ============================================
    # Registration
    # ============================================
    path("register/", UserViewSet.as_view({"post": "register"}), name="register"),
    # ============================================
    # Login
    # ============================================
    path("token/login/", CustomTokenObtainPairView.as_view(), name="token-login"),
    path("cookie/login/", AuthViewSet.as_view({"post": "cookie_login"}), name="cookie-login"),
    # ============================================
    # Token Refresh
    # ============================================
    path("token/refresh/", HardenedTokenRefreshView.as_view(), name="token-refresh"),
    path("cookie/refresh/", CookieTokenRefreshView.as_view(), name="cookie-refresh"),
    # ============================================
    # Password Management
    # ============================================
    path(
        "forgot-password/", AuthViewSet.as_view({"post": "forgot_password"}), name="forgot-password"
    ),
    path(
        "reset-password/<str:uidb64>/<str:token>/",
        AuthViewSet.as_view({"post": "reset_password"}),
        name="reset-password",
    ),
    path(
        "change-password/", AuthViewSet.as_view({"post": "change_password"}), name="change-password"
    ),
    # ============================================
    # Logout
    # ============================================
    path("logout/", LogoutView.as_view(), name="logout"),
    # ============================================
    # Email Verification
    # ============================================
    path(
        "email-verification/<str:uidb64>/<str:token>/",
        AuthViewSet.as_view({"get": "email_verification"}),
        name="email-verification",
    ),
]
