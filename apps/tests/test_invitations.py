from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.invitations.models import FamilyInvitation

from .factories import add_member, make_family

pytestmark = pytest.mark.django_db


def _invite(client, family, email, role="viewer", **extra):
    return client.post(
        reverse("family-invitations", kwargs={"family_id": family.pk}),
        {"email": email, "role": role, **extra},
        format="json",
    )


def test_invite_accept_flow_creates_membership_with_role(make_user, client_for):
    owner, family, parent = make_family(make_user)
    invitee = make_user(email="sis@example.com")
    r = _invite(
        client_for(owner),
        family,
        "sis@example.com",
        "request_manager",
        permissions={"approve_quotations": True},
    )
    assert r.status_code == 201, r.data
    token = r.data["token"]
    assert FamilyInvitation.objects.get().token_hash != token  # stored hashed
    acc = client_for(invitee).post(reverse("invitation-accept"), {"token": token}, format="json")
    assert acc.status_code == 200, acc.data
    assert acc.data["role"] == "request_manager" and "approve_quotations" in acc.data["permissions"]
    assert (
        client_for(invitee).get(reverse("parent-item", kwargs={"pk": parent.pk})).status_code == 200
    )
    # single use
    assert (
        client_for(invitee)
        .post(reverse("invitation-accept"), {"token": token}, format="json")
        .status_code
        == 409
    )


def test_wrong_or_unverified_user_cannot_accept(make_user, client_for):
    owner, family, _ = make_family(make_user)
    token = _invite(client_for(owner), family, "real@example.com").data["token"]
    other = make_user(email="other@example.com")
    assert (
        client_for(other)
        .post(reverse("invitation-accept"), {"token": token}, format="json")
        .status_code
        == 403
    )
    unverified = make_user(email="real@example.com", verified=False)
    assert (
        client_for(unverified)
        .post(reverse("invitation-accept"), {"token": token}, format="json")
        .status_code
        == 403
    )


def test_expired_and_revoked_cannot_be_accepted_and_resend_rotates_token(make_user, client_for):
    owner, family, _ = make_family(make_user)
    invitee = make_user(email="late@example.com")
    r = _invite(client_for(owner), family, "late@example.com")
    inv = FamilyInvitation.objects.get()
    FamilyInvitation.objects.filter(pk=inv.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )
    assert (
        client_for(invitee)
        .post(reverse("invitation-accept"), {"token": r.data["token"]}, format="json")
        .status_code
        == 409
    )
    rs = client_for(owner).post(reverse("invitation-resend", kwargs={"pk": inv.pk}))
    assert rs.status_code == 200 and rs.data["token"] != r.data["token"]
    assert (
        client_for(invitee)
        .post(reverse("invitation-accept"), {"token": r.data["token"]}, format="json")
        .status_code
        == 404
    )  # old link dead
    assert (
        client_for(owner).post(reverse("invitation-revoke", kwargs={"pk": inv.pk})).status_code
        == 200
    )
    assert (
        client_for(invitee)
        .post(reverse("invitation-accept"), {"token": rs.data["token"]}, format="json")
        .status_code
        == 409
    )


def test_invite_permissions_and_role_ceiling(make_user, client_for):
    owner, family, _ = make_family(make_user)
    viewer, admin_user = make_user(), make_user()
    add_member(family, viewer, "viewer")
    add_member(family, admin_user, "administrator")
    assert _invite(client_for(viewer), family, "a@example.com").status_code == 403
    assert (
        _invite(client_for(admin_user), family, "a@example.com", "administrator").status_code == 403
    )  # only owner makes admins
    assert _invite(client_for(admin_user), family, "a@example.com", "viewer").status_code == 201
    assert (
        _invite(client_for(admin_user), family, "a@example.com", "viewer").status_code == 409
    )  # duplicate pending
    assert _invite(client_for(owner), family, "b@example.com", "owner").status_code == 400


def test_history_and_my_invitations(make_user, client_for):
    owner, family, _ = make_family(make_user)
    me = make_user(email="me@example.com")
    _invite(client_for(owner), family, "me@example.com")
    assert len(client_for(me).get(reverse("my-invitations")).data["results"]) == 1
    assert (
        len(
            client_for(owner)
            .get(reverse("family-invitations", kwargs={"family_id": family.pk}))
            .data["results"]
        )
        == 1
    )
    assert (
        client_for(me)
        .get(reverse("family-invitations", kwargs={"family_id": family.pk}))
        .status_code
        == 404
    )
