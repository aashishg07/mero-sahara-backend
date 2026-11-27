"""Query-level guarantees in UserRepo that are easy to regress silently.

Both fixes here are invisible in a response body, so only a query-count or a
timestamp assertion can catch them coming back.
"""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from user.db.repository.user_repo import UserRepo
from user.models import UserProfile


def _image(name="avatar.png"):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (9, 9, 9)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


@pytest.fixture
def profile(make_user):
    user = make_user(username="qh1", email="qh1@example.com")
    return UserProfile.objects.get(user=user)


@pytest.mark.django_db
class TestUpdatedAtIsBumped:
    """auto_now only fires for fields listed in update_fields.

    Saving image/thumbnail without naming updated_at left the row's
    modification time stuck at whatever the previous write set.
    """

    def test_saving_profile_image_bumps_updated_at(self, profile):
        before = profile.updated_at

        UserRepo().save_profile_image(profile.user_id, _image())

        profile.refresh_from_db()
        assert profile.updated_at > before

    def test_deleting_profile_image_bumps_updated_at(self, profile):
        repo = UserRepo()
        repo.save_profile_image(profile.user_id, _image())
        profile.refresh_from_db()
        before = profile.updated_at

        repo.delete_profile_image(profile.user_id)

        profile.refresh_from_db()
        assert profile.updated_at > before


@pytest.mark.django_db
class TestNoExtraUserQuery:
    """soft_delete/restore/deactivate/activate all dereference self.user.

    Without select_related that is a second SELECT on auth_user every time.
    The counts below are the whole operation: fetch the profile joined to its
    user, then the two UPDATEs (or one, where only auth_user changes).
    """

    def test_deactivate_does_not_lazy_load_user(self, profile, django_assert_num_queries):
        with django_assert_num_queries(2):
            UserRepo().deactivate_user(profile.user_id)

    def test_activate_does_not_lazy_load_user(self, profile, django_assert_num_queries):
        repo = UserRepo()
        repo.deactivate_user(profile.user_id)

        with django_assert_num_queries(2):
            repo.activate_user(profile.user_id)

    def test_delete_user_does_not_lazy_load_user(self, profile, django_assert_num_queries):
        # SELECT profile+user, UPDATE profile, UPDATE user, wrapped in the
        # SAVEPOINT/RELEASE pair that @transaction.atomic adds inside the
        # test's own transaction.
        with django_assert_num_queries(5):
            UserRepo().delete_user(profile.user_id)


@pytest.mark.django_db
class TestRoleAssignmentIsOneQuery:
    """The user detail response needs both the role and its scope.

    Those were two separate UserRole queries issued from the ViewSet, which
    also put ORM access in the adapter layer. One row answers both.
    """

    def test_returns_none_without_a_role(self, profile, django_assert_num_queries):
        with django_assert_num_queries(1):
            assert UserRepo().get_role_assignment(profile.user_id) is None

    def test_role_and_scope_come_from_one_query(self, profile, django_assert_num_queries):
        from django.contrib.auth.models import Group

        from user.db.repository.permission_repo import PermissionRepository

        role = Group.objects.create(name="OneQueryRole")
        PermissionRepository().assign_role_to_user(profile.user_id, role.id)

        # Includes role__name, so a missing select_related would show up here.
        with django_assert_num_queries(1):
            assignment = UserRepo().get_role_assignment(profile.user_id)

        assert assignment["role_name"] == "OneQueryRole"
        assert assignment["is_global"] is True
