import pytest
from django.contrib.auth.models import User

from user.models import UserProfile


@pytest.fixture
def make_user(db):
    """
    Create a Django User + UserProfile.

    Same shape as user/tests/conftest.py's fixture — pytest does not share
    conftest fixtures across sibling app directories, and profile creation is
    explicit here because this project uses no post_save signal
    (rules/architecture.md).
    """

    def _make_user(
        username="orguser", email="orguser@example.com", password="Auth@1234", is_active=True
    ):
        user = User.objects.create_user(
            username=username, email=email, password=password, is_active=is_active
        )
        UserProfile.objects.create(user=user, username=user.username, email=user.email)
        return user

    return _make_user
