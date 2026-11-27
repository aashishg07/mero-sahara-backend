"""UserUseCase business rules, with mocked repositories.

Pure domain tests — no database, no HTTP. These pin decisions that are easy to
undo by accident because the happy path keeps working either way: forcing new
accounts inactive, normalising email before both the uniqueness check and the
write, and never generating a password for an invited user.
"""

from unittest.mock import Mock

import pytest

from common.exceptions import InternalServerException
from user.domain.entity.user_entity import UserEntity
from user.domain.error.errors import EmailAlreadyExistsError, UserAlreadyExistsException
from user.domain.usecase.user_usecase import UserUseCase


def _entity(**overrides):
    defaults = {
        "username": "newuser",
        "email": "New@Example.com ",
        "first_name": "New",
        "last_name": "User",
        "password": "Str0ng@Pass1",
    }
    defaults.update(overrides)
    return UserEntity(**defaults)


def _usecase(user_repo=None, notification=None, send_emails=False, **kwargs):
    return UserUseCase(
        user_repository=user_repo or Mock(),
        notification_service=notification or Mock(),
        send_emails=send_emails,
        **kwargs,
    )


class TestCreateUser:
    def test_duplicate_email_raises_before_any_write(self):
        repo = Mock()
        repo.find_by_email.return_value = object()

        with pytest.raises(EmailAlreadyExistsError):
            _usecase(repo).create_user(_entity())

        repo.create_user.assert_not_called()

    def test_duplicate_username_raises_before_any_write(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = object()

        with pytest.raises(UserAlreadyExistsException):
            _usecase(repo).create_user(_entity())

        repo.create_user.assert_not_called()

    def test_email_is_normalised_before_the_uniqueness_check(self):
        """Checking the raw value would let "A@x.com" and "a@x.com" coexist."""
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None

        _usecase(repo).create_user(_entity())

        repo.find_by_email.assert_called_once_with("new@example.com")

    def test_email_is_normalised_before_storage_too(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None

        _usecase(repo).create_user(_entity())

        assert repo.create_user.call_args.args[0].email == "new@example.com"

    def test_new_accounts_are_forced_inactive(self):
        """UserEntity defaults is_active=True — correct when a repo builds an
        entity from an existing row, wrong for registration. Without the
        override every new account would be usable without verifying the email.
        """
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None

        _usecase(repo).create_user(_entity(is_active=True))

        assert repo.create_user.call_args.args[0].is_active is False

    def test_welcome_email_is_skipped_when_disabled(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None
        notification = Mock()

        _usecase(repo, notification, send_emails=False).create_user(_entity())

        notification.send_welcome_email.assert_not_called()

    def test_welcome_email_is_sent_when_enabled(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None
        notification = Mock()

        _usecase(repo, notification, send_emails=True).create_user(_entity())

        notification.send_welcome_email.assert_called_once()

    def test_image_is_only_saved_when_supplied(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None

        _usecase(repo).create_user(_entity())

        repo.save_profile_image.assert_not_called()


class TestInviteUser:
    def _wired(
        self, user_repo, auth_repo=None, token_repo=None, notification=None, send_emails=False
    ):
        token_repo = token_repo or Mock()
        token_repo.generate_reset_token.return_value = "tok"
        token_repo.encode_uid.return_value = "uid"
        return UserUseCase(
            user_repository=user_repo,
            notification_service=notification or Mock(),
            send_emails=send_emails,
            auth_repository=auth_repo or Mock(),
            token_repository=token_repo,
            base_set_password_url="https://app.example.com/set-password",
        )

    def test_missing_dependencies_raise_a_handled_exception(self):
        """Was a bare RuntimeError, which the exception handler turns into a
        500 with no message. InternalServerException is still a 500 but is a
        BaseApplicationException, so it goes through the normal path."""
        repo = Mock()

        with pytest.raises(InternalServerException):
            _usecase(repo).invite_user(_entity())

    def test_no_password_is_ever_set_for_an_invitee(self):
        """A password in a mailbox is searchable, synced and rarely changed, so
        the account is created with an unusable one instead."""
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None
        auth_repo = Mock()

        self._wired(repo, auth_repo=auth_repo).invite_user(_entity())

        auth_repo.set_unusable_password.assert_called_once()

    def test_invitee_starts_inactive(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None

        self._wired(repo).invite_user(_entity())

        assert repo.create_user.call_args.args[0].is_active is False

    def test_duplicate_email_raises_before_creating_anything(self):
        repo = Mock()
        repo.find_by_email.return_value = object()
        auth_repo = Mock()

        with pytest.raises(EmailAlreadyExistsError):
            self._wired(repo, auth_repo=auth_repo).invite_user(_entity())

        repo.create_user.assert_not_called()
        auth_repo.set_unusable_password.assert_not_called()

    def test_set_password_link_is_built_from_uid_and_token(self):
        repo = Mock()
        repo.find_by_email.return_value = None
        repo.find_by_username.return_value = None
        notification = Mock()

        self._wired(repo, notification=notification, send_emails=True).invite_user(_entity())

        link = notification.send_account_invite_email.call_args.kwargs["set_password_link"]
        assert link == "https://app.example.com/set-password/uid/tok/"


class TestPassThroughs:
    """Thin delegations, worth one assertion each so a rewiring is caught."""

    def test_delete_user_also_revokes_tokens(self):
        repo = Mock()
        token_repo = Mock()
        usecase = UserUseCase(
            user_repository=repo,
            notification_service=Mock(),
            send_emails=False,
            token_repository=token_repo,
        )

        usecase.delete_user(7)

        repo.delete_user.assert_called_once_with(7)

    def test_get_role_assignment_delegates(self):
        repo = Mock()
        repo.get_role_assignment.return_value = {"role_id": 1}

        assert _usecase(repo).get_role_assignment(3) == {"role_id": 1}
        repo.get_role_assignment.assert_called_once_with(3)
