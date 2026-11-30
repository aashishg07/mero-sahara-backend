import pytest
from django.urls import reverse

from apps.parents.models import Parent

from .factories import add_member, make_family

pytestmark = pytest.mark.django_db


def test_role_defaults_follow_the_srs_table(make_user, client_for):
    owner, family, parent = make_family(make_user)
    viewer, req_mgr = make_user(), make_user()
    add_member(family, viewer, "viewer")
    add_member(family, req_mgr, "request_manager")
    cat = client_for(viewer).get(reverse("family-permission-catalog")).data["roles"]
    assert "request_services" not in cat["viewer"] and "view_quotations" in cat["viewer"]
    assert (
        "request_services" in cat["request_manager"]
        and "approve_quotations" not in cat["request_manager"]
    )
    mine = client_for(viewer).get(reverse("family-item", kwargs={"pk": family.pk})).data
    assert mine["my_role"] == "viewer" and "make_payments" not in mine["my_permissions"]


def test_overrides_can_grant_configurable_permissions(make_user, client_for):
    owner, family, parent = make_family(make_user)
    rm = make_user()
    m = add_member(family, rm, "request_manager")
    url = reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": m.pk})
    r = client_for(owner).patch(url, {"permissions": {"approve_quotations": True}}, format="json")
    assert r.status_code == 200 and "approve_quotations" in r.data["permissions"]
    r = client_for(owner).patch(url, {"permissions": {"approve_quotations": None}}, format="json")
    assert "approve_quotations" not in r.data["permissions"]


def test_cannot_grant_what_you_do_not_hold_or_edit_yourself_or_owner(make_user, client_for):
    owner, family, parent = make_family(make_user)
    admin_user, rm = make_user(), make_user()
    am = add_member(family, admin_user, "administrator")
    rm_m = add_member(family, rm, "request_manager")
    c = client_for(admin_user)
    # administrator has no manage_permissions by default
    assert (
        c.patch(
            reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": rm_m.pk}),
            {"permissions": {"approve_quotations": True}},
            format="json",
        ).status_code
        == 403
    )
    # owner grants manage_permissions to the administrator; the admin still can't hand out make_payments (not held)
    client_for(owner).patch(
        reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": am.pk}),
        {"permissions": {"manage_permissions": True}},
        format="json",
    )
    url = reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": rm_m.pk})
    assert c.patch(url, {"permissions": {"make_payments": True}}, format="json").status_code == 403
    assert (
        c.patch(
            reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": am.pk}),
            {"permissions": {"make_payments": True}},
            format="json",
        ).status_code
        == 403
    )  # self
    owner_m = family.memberships.get(user=owner)
    assert (
        c.patch(
            reverse("family-member-permissions", kwargs={"pk": family.pk, "member_id": owner_m.pk}),
            {"role": "viewer"},
            format="json",
        ).status_code
        == 403
    )


def test_other_family_cannot_see_parent(make_user, client_for):
    owner, family, parent = make_family(make_user)
    stranger_owner, _, stranger_parent = make_family(make_user, name="Other")
    c = client_for(stranger_owner)
    assert c.get(reverse("parent-item", kwargs={"pk": parent.pk})).status_code == 404
    assert parent.pk not in [p["id"] for p in c.get(reverse("parents")).data["results"]]
    assert c.get(reverse("parent-timeline", kwargs={"pk": parent.pk})).status_code == 404
    assert c.get(reverse("parent-family-members", kwargs={"pk": parent.pk})).status_code == 404


def test_removed_member_loses_access_immediately(make_user, client_for):
    owner, family, parent = make_family(make_user)
    viewer = make_user()
    m = add_member(family, viewer, "viewer")
    assert (
        client_for(viewer).get(reverse("parent-item", kwargs={"pk": parent.pk})).status_code == 200
    )
    assert client_for(owner).delete(
        reverse("family-member-item", kwargs={"pk": family.pk, "member_id": m.pk})
    ).status_code in (200, 204)
    assert (
        client_for(viewer).get(reverse("parent-item", kwargs={"pk": parent.pk})).status_code == 404
    )


def test_register_parent_requires_edit_permission(make_user, client_for):
    owner, family, _ = make_family(make_user)
    viewer = make_user()
    add_member(family, viewer, "viewer")
    body = {
        "family_id": family.pk,
        "full_name": "Father Sharma",
        "latitude": 27.7,
        "longitude": 85.3,
    }
    assert client_for(viewer).post(reverse("parents"), body, format="json").status_code == 403
    r = client_for(owner).post(reverse("parents"), body, format="json")
    assert r.status_code == 201 and r.data["latitude"] == pytest.approx(27.7)
    assert Parent.objects.filter(full_name="Father Sharma").exists()


def test_parent_login_gets_no_financial_rights_by_default(make_user, client_for):
    owner, family, parent = make_family(make_user)
    r = client_for(owner).post(
        reverse("parent-access", kwargs={"pk": parent.pk}),
        {"phone_number": "+9779822222222"},
        format="json",
    )
    assert r.status_code == 201, r.data
    from django.contrib.auth import get_user_model

    parent_user = get_user_model().objects.get(account__phone_number="+9779822222222")
    assert parent_user.account.user_type == "parent"
    mine = (
        client_for(parent_user)
        .get(reverse("parent-item", kwargs={"pk": parent.pk}))
        .data["my_permissions"]
    )
    assert (
        "approve_quotations" not in mine
        and "make_payments" not in mine
        and "request_services" not in mine
    )
    assert "confirm_arrival" in mine
    # explicit grant
    access_id = r.data["id"]
    client_for(owner).patch(
        reverse("parent-access-item", kwargs={"pk": parent.pk, "access_id": access_id}),
        {"can_request_services": True},
        format="json",
    )
    mine = (
        client_for(parent_user)
        .get(reverse("parent-item", kwargs={"pk": parent.pk}))
        .data["my_permissions"]
    )
    assert "request_services" in mine and "approve_quotations" not in mine
    # revoke
    assert client_for(owner).delete(
        reverse("parent-access-item", kwargs={"pk": parent.pk, "access_id": access_id})
    ).status_code in (200, 204)
    assert (
        client_for(parent_user).get(reverse("parent-item", kwargs={"pk": parent.pk})).status_code
        == 404
    )
