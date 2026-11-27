from django.conf import settings
from django.contrib.auth.models import User
from django.test import RequestFactory
from django.urls import reverse
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from user.adapter.authentication.jwt_authentication import CookieJWTAuthentication
from user.db.repository.user_repo import UserRepo
from user.domain.error.errors import UserInactiveException
from user.models import UserProfile


class UserAPITests(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="adminpassword"
        )
        self.regular_user = User.objects.create_user(
            username="user1", email="user1@example.com", password="userpassword"
        )
        self.user_profile, _ = UserProfile.objects.get_or_create(user=self.regular_user)

        self.user_list_url = reverse("user-list")
        self.register_url = reverse("auth:register")
        self.me_url = reverse("user-me")
        self.update_profile_url = reverse("user-me")

    def test_user_registration_success(self):
        """Test successful user registration"""
        data = {
            "username": "newuser",
            "email": "newuser@example.com",
            "password": "NewUser@123",
            "first_name": "New",
            "last_name": "User",
        }
        response = self.client.post(self.register_url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # APIResponse merges data and message
        self.assertEqual(response.data["username"], "newuser")
        self.assertTrue(User.objects.filter(username="newuser").exists())

    def test_user_registration_duplicate_email(self):
        """Test registration with duplicate email (Edge Case)"""
        data = {
            "username": "newuser2",
            "email": "user1@example.com",  # Duplicate
            "password": "NewUser@123",
            "first_name": "New",
            "last_name": "User",
        }
        response = self.client.post(self.register_url, data)
        # Should return 409 Conflict for existing email/username
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_get_me_unauthorized(self):
        """Test /me/ endpoint without authentication (Edge Case)"""
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_get_me_success(self):
        """Test /me/ endpoint with authentication"""
        self.client.force_authenticate(user=self.regular_user)
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], self.regular_user.username)

    def test_update_profile_success(self):
        """Test partial profile update"""
        self.client.force_authenticate(user=self.regular_user)
        data = {"phone": "9876543210", "address": "New Address"}
        response = self.client.patch(self.update_profile_url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user_profile.refresh_from_db()
        self.assertEqual(self.user_profile.phone, "9876543210")

    def test_user_list_pagination(self):
        """Test paginated user list"""
        # The list endpoint is backed by UserProfile, so each User needs its
        # profile. Profile creation is explicit (UserRepo.create_user) rather
        # than a post_save signal, so raw User.objects.create_user() here must
        # create the profile too.
        for i in range(15):
            u = User.objects.create_user(username=f"testuser{i}", email=f"test{i}@example.com")
            UserProfile.objects.create(user=u, username=u.username, email=u.email)

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.user_list_url, {"page_size": 10})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Paginated results are in 'results' key
        self.assertEqual(len(response.data["results"]), 10)
        self.assertIn("count", response.data)

    def test_user_list_includes_table_fields(self):
        """
        Regression: the list endpoint used to return only user_id/email/username,
        which is what the frontend Users table needs (first_name, last_name,
        phone, gender, thumbnail, role_count) to avoid "undefined" cells.
        """
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.user_list_url, {"page_size": 10})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = next(r for r in response.data["results"] if r["user_id"] == self.regular_user.id)
        for field in ("first_name", "last_name", "phone", "gender", "thumbnail", "role_count"):
            self.assertIn(field, row)
        self.assertEqual(row["role_count"], 0)

    def test_soft_delete_user(self):
        """Test soft deletion of a user"""
        delete_url = reverse("user-detail", kwargs={"pk": self.regular_user.id})
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        # Check if soft deleted
        self.user_profile.refresh_from_db()
        self.assertTrue(self.user_profile.is_deleted)
        self.regular_user.refresh_from_db()
        self.assertFalse(self.regular_user.is_active)

    def test_restore_user_admin_only(self):
        """Test restoring a soft-deleted user (Admin Only Edge Case)"""
        UserRepo().delete_user(self.regular_user.id)
        restore_url = reverse("user-restore", kwargs={"pk": self.regular_user.id})

        # Ensure regular_user is NOT an admin
        self.assertFalse(self.regular_user.is_staff)

        self.client.force_authenticate(user=self.regular_user)
        response = self.client.post(restore_url)
        # If this returns 200, there's a bug in ViewSet permissions
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        # Admin restores
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(restore_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user_profile.refresh_from_db()
        self.assertFalse(self.user_profile.is_deleted)

    def test_get_deleted_users_returns_serializable_rows(self):
        """Deleted-user list must project to dicts, not model instances.

        Regression: get_deleted_users skipped .values(), so Paginator returned
        UserProfile instances and _attach_profile_file_urls called .get() on
        them -> AttributeError -> 500. Only reproducible with at least one
        soft-deleted profile on the page, which is why it went unnoticed.
        """
        UserRepo().delete_user(self.regular_user.id)
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.get(reverse("user-deleted-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for key in ("links", "total_pages", "count", "current_page", "page_size", "results"):
            self.assertIn(key, response.data)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertIsInstance(row, dict)
        self.assertEqual(row["user_id"], self.regular_user.id)
        self.assertTrue(row["is_deleted"])
        # Same projection as the active-user list, so the shapes cannot drift.
        self.assertEqual(set(row), set(UserRepo._LIST_VALUES) | {"is_active", "role_count"})

    def test_get_deleted_users_empty_when_nothing_deleted(self):
        """No soft-deleted profiles -> empty page, still 200."""
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.get(reverse("user-deleted-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])


class CookieAuthenticationTests(APITestCase):
    """
    Regression tests for CookieJWTAuthentication.

    Exercised against the authenticator directly rather than through the HTTP
    stack, because which authentication class DRF uses depends on the AUTH env
    var — these must hold in both jwt and cookie modes.

    Two defects are guarded here:
      1. CookieJWTAuthentication extended JWTAuthentication instead of
         CustomJWTAuthentication, so the is_active check applied to header auth
         but not to cookie auth.
      2. A bare `except Exception` flattened every failure to 401 "Invalid
         token", discarding both the cause and the domain exception.
    """

    def setUp(self):
        self.user = User.objects.create_user(
            username="cookieuser", email="cookie@example.com", password="Cookie@123"
        )
        UserProfile.objects.create(
            user=self.user, username=self.user.username, email=self.user.email
        )
        self.factory = RequestFactory()
        self.auth = CookieJWTAuthentication()

    def _request_with_cookie(self, value):
        request = self.factory.get("/")
        request.COOKIES[settings.ACCESS_TOKEN_COOKIE] = value
        return request

    def test_cookie_auth_accepts_active_user(self):
        token = str(RefreshToken.for_user(self.user).access_token)
        user, _ = self.auth.authenticate(self._request_with_cookie(token))
        self.assertEqual(user.pk, self.user.pk)

    def test_cookie_auth_raises_domain_exception_for_inactive_user(self):
        token = str(RefreshToken.for_user(self.user).access_token)
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        # UserInactiveException (403 + actionable message), NOT a generic 401.
        # This is what fails on the old code, where the inactive case surfaced
        # as AuthenticationFailed("Invalid token").
        with self.assertRaises(UserInactiveException):
            self.auth.authenticate(self._request_with_cookie(token))

    def test_cookie_auth_rejects_malformed_token(self):
        with self.assertRaises(AuthenticationFailed):
            self.auth.authenticate(self._request_with_cookie("not-a-jwt"))

    def test_no_cookie_returns_none(self):
        # Absent cookie is not a failure — it just means this authenticator
        # does not apply, so DRF can fall through to the next one.
        self.assertIsNone(self.auth.authenticate(self.factory.get("/")))
