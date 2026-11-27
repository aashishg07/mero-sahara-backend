from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from user.models import UserProfile


class RolePermissionTests(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="adminpassword"
        )
        self.regular_user = User.objects.create_user(
            username="user1", email="user1@example.com", password="userpassword"
        )

        # Create some permissions using the correct ContentType (UserProfile as per Clean Architecture rules)
        self.permission_code = "role_can_create"
        content_type = ContentType.objects.get_for_model(UserProfile)
        self.permission, _ = Permission.objects.get_or_create(
            codename=self.permission_code,
            content_type=content_type,
            defaults={"name": "Can create roles"},
        )

        self.role_list_url = reverse("role-list")
        self.add_role_url = reverse("role-list")
        self.permission_list_url = reverse("permission-list")
        self.add_permission_url = reverse("permission-list")
        self.assign_user_url = reverse("role-assign-user")

    def test_create_role_admin_success(self):
        """Test admin can create a role"""
        self.client.force_authenticate(user=self.admin_user)
        data = {"name": "New Manager", "description": "Managerial role"}
        response = self.client.post(self.add_role_url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Group.objects.filter(name="New Manager").exists())

    def test_create_role_duplicate_name(self):
        """Test creating role with existing name (Edge Case)"""
        Group.objects.create(name="ExistingRole")
        self.client.force_authenticate(user=self.admin_user)
        data = {"name": "ExistingRole", "description": "Duplicate"}
        response = self.client.post(self.add_role_url, data)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_assign_permissions_to_role(self):
        """Test assigning permissions to a role"""
        role = Group.objects.create(name="Editor")
        url = reverse("role-assign-permissions", kwargs={"pk": role.id})
        self.client.force_authenticate(user=self.admin_user)

        data = {"permission_codes": [self.permission_code]}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(role.permissions.filter(codename=self.permission_code).exists())

    def test_assign_role_to_user(self):
        """Test assigning a role to a user"""
        role = Group.objects.create(name="Staff")
        self.client.force_authenticate(user=self.admin_user)

        data = {"user_id": self.regular_user.id, "role_id": role.id}
        response = self.client.post(self.assign_user_url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Verify assignment in Group (as implemented in PermissionRepository)
        self.assertTrue(self.regular_user.groups.filter(id=role.id).exists())

    def test_create_permission_success(self):
        """Test creating a new permission"""
        self.client.force_authenticate(user=self.admin_user)
        data = {"code": "new_feature_access", "description": "Can access new feature"}
        response = self.client.post(self.add_permission_url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Permission.objects.filter(codename="new_feature_access").exists())

    def test_list_permissions_success(self):
        """
        Regression: list_permissions crashed with a 500 (TypeError: 'Permission'
        object is not subscriptable) — the repo queried full model instances but
        then indexed the results like dicts, e.g. perm["codename"].
        """
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.permission_list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("results", response.data)
        codes = [p["code"] for p in response.data["results"]]
        self.assertIn(self.permission_code, codes)

    def test_create_permission_invalid_format(self):
        """Test creating permission with invalid code format (Edge Case)"""
        self.client.force_authenticate(user=self.admin_user)
        data = {
            "code": "Invalid Code",  # Should be underscored and lowercase
            "description": "Invalid",
        }
        response = self.client.post(self.add_permission_url, data)
        # Entity validation raises ValidationException, which the exception
        # handler renders as 400. A 500 here means a raw ValueError leaked again.
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_permission_not_found_returns_404(self):
        """Regression: repo raised a bare ValueError -> unhandled 500.

        A missing row is ObjectNotFoundException, so the client sees 404.
        """
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("permission-detail", kwargs={"pk": 999999})
        response = self.client.put(url, {"description": "Anything"})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_update_permission_empty_description_returns_400(self):
        """PermissionUpdateEntity validation ran inside serializer.is_valid()
        and raised a bare ValueError, which no layer caught -> 500."""
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("permission-detail", kwargs={"pk": self.permission.id})
        response = self.client.put(url, {"description": "   "})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_role_not_found_returns_404(self):
        """Regression: update_role raised a bare ValueError -> 500 instead of 404."""
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("role-detail", kwargs={"pk": 999999})
        response = self.client.patch(url, {"description": "Anything"})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_assign_unknown_permission_code_returns_400(self):
        """Unknown permission codes are a client error, not a 500."""
        role = Group.objects.create(name="Reviewer")
        url = reverse("role-assign-permissions", kwargs={"pk": role.id})
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(url, {"permission_codes": ["does_not_exist_can_view"]})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
