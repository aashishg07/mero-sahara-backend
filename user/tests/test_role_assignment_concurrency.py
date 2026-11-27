"""Concurrent role assignment must not desync user.groups from UserRole.

That sync is the invariant the whole RBAC engine rests on: Django's has_perm()
reads auth_user_groups and never looks at UserRole, so if the two disagree the
permission check silently reflects a role the system does not think the user
holds.

UserRole.user is a OneToOneField, so the database already guarantees a single
row. What is not guaranteed for free is that the surviving row and the group
membership describe the *same* role after two assignments interleave — the row
is written with update_or_create and the groups with .set([role]), two
statements that can interleave in either order.
"""

import threading

import pytest
from django.contrib.auth.models import Group
from django.db import connection

from user.db.repository.user_role_repo import UserRoleRepository
from user.domain.entity.permission_entity import UserRoleEntity
from user.models import UserRole


@pytest.mark.django_db(transaction=True)
class TestConcurrentAssignment:
    def _assign(self, user_id, role_id, errors):
        try:
            UserRoleRepository().create(
                UserRoleEntity(user_id=user_id, role_id=role_id, scope_type="global", scope_id=None)
            )
        except Exception as exc:  # noqa: BLE001 — recorded, then asserted on
            errors.append(exc)
        finally:
            # Each thread gets its own connection; leaving it open leaks it
            # past the test and can wedge teardown.
            connection.close()

    def test_two_assignments_leave_one_row_consistent_with_groups(self, make_user):
        user = make_user(username="raceuser", email="raceuser@example.com")
        first = Group.objects.create(name="race-role-a")
        second = Group.objects.create(name="race-role-b")
        errors = []

        threads = [
            threading.Thread(target=self._assign, args=(user.id, first.id, errors)),
            threading.Thread(target=self._assign, args=(user.id, second.id, errors)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        # OneToOneField: the database permits exactly one assignment row.
        assert UserRole.objects.filter(user_id=user.id).count() == 1

        row = UserRole.objects.get(user_id=user.id)
        group_ids = list(user.groups.values_list("id", flat=True))

        # The critical invariant: whichever assignment won, has_perm() (which
        # reads groups) must agree with UserRole about the role held.
        assert group_ids == [row.role_id], (
            f"groups {group_ids} disagree with UserRole.role_id {row.role_id}"
        )

    def test_repeated_assignment_of_the_same_role_converges(self, make_user):
        """Same role from several threads — no duplicate group memberships.

        .set() rather than .add() is what makes this hold: .add() would leave a
        stray membership granting permissions UserRole knows nothing about.
        """
        user = make_user(username="raceuser2", email="raceuser2@example.com")
        role = Group.objects.create(name="race-role-same")
        errors = []

        threads = [
            threading.Thread(target=self._assign, args=(user.id, role.id, errors)) for _ in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert UserRole.objects.filter(user_id=user.id).count() == 1
        assert list(user.groups.values_list("id", flat=True)) == [role.id]
