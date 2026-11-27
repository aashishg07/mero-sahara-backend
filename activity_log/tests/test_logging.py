from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from activity_log.models import ActivityLog


class ActivityLogTests(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="adminpassword"
        )
        self.regular_user = User.objects.create_user(
            username="user1", email="user1@example.com", password="userpassword"
        )
        self.list_logs_url = reverse("activity-log-list")

    def test_log_creation_on_user_registration(self):
        """Test that user registration creates an activity log"""
        register_url = reverse("auth:register")
        data = {
            "username": "loggeduser",
            "email": "logged@example.com",
            "password": "Logged@123",
            "first_name": "Log",
            "last_name": "Me",
        }
        self.client.post(register_url, data)

        # Check if log exists
        new_user = User.objects.get(username="loggeduser")
        log = ActivityLog.objects.filter(action="register_user", user=new_user).first()
        self.assertIsNotNone(log)
        # Check user_username (should be set by service/repo)
        self.assertEqual(log.user_username, "loggeduser")

    def test_list_logs_authenticated(self):
        """Test listing activity logs"""
        # Create a dummy log
        ActivityLog.objects.create(
            user=self.admin_user,
            user_username=self.admin_user.username,
            action="test_action",
            message="Test log message",
        )

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.list_logs_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Paginated results are in 'results' key
        self.assertTrue(len(response.data["results"]) >= 1)

    def test_list_logs_unauthorized(self):
        """Test listing logs without authentication (Edge Case)"""
        response = self.client.get(self.list_logs_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_filter_logs_by_user(self):
        """Test filtering logs by user_id"""
        # Provide user_username as the repo expects it
        ActivityLog.objects.create(
            user=self.regular_user,
            user_username=self.regular_user.username,
            action="user_action",
            message="msg",
        )
        ActivityLog.objects.create(
            user=self.admin_user,
            user_username=self.admin_user.username,
            action="admin_action",
            message="msg",
        )

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.list_logs_url, {"user_id": self.regular_user.id})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"]
        for log in results:
            self.assertEqual(log["user_username"], self.regular_user.username)
