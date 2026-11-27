"""activity_log coverage: retrieve_log had none, list_logs had no 403.

Also unit-tests ActivityLogUseCase and the entity. The entity's validate()
raised bare ValueError, which the exception handler could only render as a 500 —
the tests below pin the ValidationException that replaced it.
"""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from activity_log.domain.entity.activity_log_entity import ActivityLogEntity
from activity_log.domain.error.errors import ActivityLogNotFoundException
from activity_log.domain.usecase.activity_log_usecase import ActivityLogUseCase
from activity_log.services.activity_logger import create_log
from common.exceptions import ValidationException
from user.models import UserProfile


@pytest.fixture
def actor(db):
    user = User.objects.create_user(username="alogger", email="alogger@example.com", password="x")
    UserProfile.objects.create(user=user, username=user.username, email=user.email)
    return user


@pytest.fixture
def viewer(db):
    user = User.objects.create_user(username="aviewer", email="aviewer@example.com", password="x")
    UserProfile.objects.create(user=user, username=user.username, email=user.email)
    permission, _ = Permission.objects.get_or_create(
        codename="activity_log_can_view",
        content_type=ContentType.objects.get_for_model(UserProfile),
        defaults={"name": "Can view activity logs"},
    )
    user.user_permissions.add(permission)
    return user


@pytest.fixture
def a_log(actor):
    return create_log(user=actor, action="login_user", current_data={"id": actor.id})


@pytest.mark.django_db
class TestListLogsAuthorization:
    def test_unauthenticated_returns_401(self, api_client):
        assert api_client.get(reverse("activity-log-list")).status_code == 401

    def test_without_permission_returns_403(self, api_client, actor):
        api_client.force_authenticate(user=actor)

        assert api_client.get(reverse("activity-log-list")).status_code == 403

    def test_with_permission_returns_paginated_envelope(self, api_client, viewer, a_log):
        api_client.force_authenticate(user=viewer)

        response = api_client.get(reverse("activity-log-list"))

        assert response.status_code == 200
        for key in ("links", "total_pages", "count", "current_page", "page_size", "results"):
            assert key in response.data


@pytest.mark.django_db
class TestRetrieveLog:
    def test_unauthenticated_returns_401(self, api_client, a_log):
        response = api_client.get(reverse("activity-log-detail", kwargs={"pk": a_log.id}))

        assert response.status_code == 401

    def test_without_permission_returns_403(self, api_client, actor, a_log):
        api_client.force_authenticate(user=actor)

        response = api_client.get(reverse("activity-log-detail", kwargs={"pk": a_log.id}))

        assert response.status_code == 403

    def test_with_permission_returns_the_entry(self, api_client, viewer, a_log):
        api_client.force_authenticate(user=viewer)

        response = api_client.get(reverse("activity-log-detail", kwargs={"pk": a_log.id}))

        assert response.status_code == 200
        assert response.data["action"] == "login_user"

    def test_missing_log_returns_404(self, api_client, viewer):
        api_client.force_authenticate(user=viewer)

        response = api_client.get(reverse("activity-log-detail", kwargs={"pk": 999999}))

        assert response.status_code == 404

    def test_detail_includes_before_and_current_data(self, api_client, viewer, actor):
        """The detail endpoint exists precisely to expose the diff payloads."""
        log = create_log(
            user=actor,
            action="update_user",
            before_data={"phone": "old"},
            current_data={"phone": "new"},
        )
        api_client.force_authenticate(user=viewer)

        response = api_client.get(reverse("activity-log-detail", kwargs={"pk": log.id}))

        assert response.data["before_data"] == {"phone": "old"}
        assert response.data["current_data"] == {"phone": "new"}


class TestActivityLogEntity:
    def test_blank_action_raises_validation_not_valueerror(self):
        with pytest.raises(ValidationException):
            ActivityLogEntity(action="   ")

    def test_overlong_action_raises_validation(self):
        with pytest.raises(ValidationException):
            ActivityLogEntity(action="a" * 101)

    def test_action_at_the_limit_is_accepted(self):
        assert ActivityLogEntity(action="a" * 100).action

    def test_optional_payloads_default_to_none(self):
        entity = ActivityLogEntity(action="login_user")
        assert entity.before_data is None and entity.current_data is None


class TestActivityLogUseCase:
    def test_get_log_raises_when_absent(self):
        repo = Mock()
        repo.get_log.return_value = None

        with pytest.raises(ActivityLogNotFoundException):
            ActivityLogUseCase(repo).get_log(1)

    def test_get_log_returns_the_entity(self):
        repo = Mock()
        sentinel = ActivityLogEntity(action="login_user")
        repo.get_log.return_value = sentinel

        assert ActivityLogUseCase(repo).get_log(1) is sentinel

    def test_message_is_auto_generated_when_omitted(self):
        repo = Mock()

        ActivityLogUseCase(repo).create_log(user_id=1, user_username="bob", action="login_user")

        assert repo.create_log.call_args.args[0].message

    def test_supplied_message_is_kept_verbatim(self):
        repo = Mock()

        ActivityLogUseCase(repo).create_log(
            user_id=1, user_username="bob", action="login_user", message="custom"
        )

        assert repo.create_log.call_args.args[0].message == "custom"

    def test_generated_message_names_the_actor(self):
        message = ActivityLogUseCase.generate_message(
            action="login_user",
            user_username="bob",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

        assert "bob" in message

    def test_invalid_action_is_rejected_before_reaching_the_repository(self):
        repo = Mock()

        with pytest.raises(ValidationException):
            ActivityLogUseCase(repo).create_log(user_id=1, user_username="bob", action="")

        repo.create_log.assert_not_called()
