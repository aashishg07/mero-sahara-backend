"""Dashboard user management (SRS §5.2, §2.4): customers, families, parents,
and administrative staff with their configurable roles (Django Groups)."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Count, Q
from rest_framework import serializers, viewsets

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.families.models import Family, FamilyMembership
from apps.parents.models import Parent
from common.drf import HasStaffPermission, get_or_404, paginate
from common.exceptions import ConflictException, InvalidInputException
from common.utils import APIResponse

from .models import AccountProfile
from .phone import normalize_phone
from .roles import STAFF_PERMISSIONS
from .usecases import _revoke_all_sessions, _validate_password

User = get_user_model()


class AccountListSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="user_id")
    email = serializers.CharField(source="user.email")
    is_active = serializers.BooleanField(source="user.is_active")
    last_login = serializers.DateTimeField(source="user.last_login")
    roles = serializers.SerializerMethodField()

    class Meta:
        model = AccountProfile
        fields = (
            "id",
            "user_type",
            "full_name",
            "email",
            "phone_number",
            "is_phone_verified",
            "is_email_verified",
            "is_active",
            "last_login",
            "roles",
            "created_at",
        )

    def get_roles(self, obj):
        return [g.name for g in obj.user.groups.all()] if obj.user_type == "admin" else []


class StatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class StaffCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=25, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=10)
    roles = serializers.ListField(child=serializers.CharField(), allow_empty=False)


class StaffUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False)
    roles = serializers.ListField(child=serializers.CharField(), required=False)
    is_active = serializers.BooleanField(required=False)


def _accounts():
    return AccountProfile.objects.select_related("user").prefetch_related("user__groups")


class AdminAccountViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {
        "customers": "manage_customers",
        "customer": "manage_customers",
        "set_status": "manage_customers",
        "families": "manage_customers",
        "family": "manage_customers",
        "parents": "manage_customers",
        "parent": "manage_customers",
    }

    def customers(self, request):
        """Customers, parents' logins and assistants' accounts: filter with ?user_type=."""
        qs = _accounts().exclude(user_type="admin").order_by("-created_at")
        p = request.query_params
        if p.get("user_type"):
            qs = qs.filter(user_type=p["user_type"])
        if p.get("is_active") in ("true", "false"):
            qs = qs.filter(user__is_active=p["is_active"] == "true")
        if p.get("search"):
            t = p["search"]
            qs = qs.filter(
                Q(full_name__icontains=t)
                | Q(phone_number__icontains=t)
                | Q(user__email__icontains=t)
            )
        return APIResponse.list(paginate(request, qs, AccountListSerializer))

    def customer(self, request, pk=None):
        acct = get_or_404(_accounts().exclude(user_type="admin"), user_id=pk)
        data = AccountListSerializer(acct).data
        data["families"] = list(
            Family.objects.filter(memberships__user_id=pk, memberships__status="active").values(
                "id", "name"
            )
        )
        data["recent_audit"] = list(
            AuditLog.objects.filter(actor_id=pk)[:20].values(
                "action", "entity_type", "entity_id", "created_at"
            )
        )
        return APIResponse.retrieve(data)

    @transaction.atomic
    def set_status(self, request, pk=None):
        s = StatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        acct = get_or_404(
            _accounts().exclude(user_type="admin").select_for_update(of=("self",)), user_id=pk
        )
        active = s.validated_data["is_active"]
        if not active and not s.validated_data["reason"].strip():
            raise InvalidInputException("A reason is required to suspend an account")
        acct.user.is_active = active
        acct.user.save(update_fields=["is_active"])
        if not active:
            _revoke_all_sessions(acct.user)
        audit.record(
            request.user,
            "account.suspended" if not active else "account.reactivated",
            acct,
            new={"reason": s.validated_data["reason"]},
        )
        return APIResponse.updated(AccountListSerializer(acct).data)

    def families(self, request):
        qs = (
            Family.objects.select_related("owner__account")
            .annotate(
                member_count=Count(
                    "memberships", filter=Q(memberships__status="active"), distinct=True
                ),
                parent_count=Count(
                    "parent_links", filter=Q(parent_links__status="active"), distinct=True
                ),
            )
            .order_by("-created_at")
        )
        if request.query_params.get("search"):
            qs = qs.filter(name__icontains=request.query_params["search"])

        class S(serializers.ModelSerializer):
            owner_name = serializers.CharField(source="owner.account.full_name")
            member_count = serializers.IntegerField()
            parent_count = serializers.IntegerField()

            class Meta:
                model = Family
                fields = (
                    "id",
                    "name",
                    "owner",
                    "owner_name",
                    "member_count",
                    "parent_count",
                    "created_at",
                )

        return APIResponse.list(paginate(request, qs, S))

    def family(self, request, pk=None):
        from apps.families.serializers import MemberSerializer
        from apps.invitations.models import FamilyInvitation
        from apps.invitations.serializers import InvitationSerializer

        fam = get_or_404(Family.objects.select_related("owner__account"), pk=pk)
        members = (
            FamilyMembership.objects.filter(family=fam)
            .select_related("user__account")
            .prefetch_related("permission_overrides")
        )
        parents = Parent.objects.filter(family_links__family=fam, family_links__status="active")
        invites = FamilyInvitation.objects.filter(family=fam).select_related(
            "family", "invited_by__account"
        )[:50]
        return APIResponse.retrieve(
            {
                "id": fam.pk,
                "name": fam.name,
                "owner": fam.owner_id,
                "created_at": fam.created_at,
                "members": MemberSerializer(members, many=True).data,
                "parents": [
                    {"id": p.pk, "full_name": p.full_name, "is_active": p.is_active}
                    for p in parents
                ],
                "invitations": InvitationSerializer(invites, many=True).data,
            }
        )

    def parents(self, request):
        qs = Parent.objects.order_by("-created_at")
        if request.query_params.get("search"):
            qs = qs.filter(full_name__icontains=request.query_params["search"])

        class S(serializers.ModelSerializer):
            class Meta:
                model = Parent
                fields = (
                    "id",
                    "full_name",
                    "phone_number",
                    "address",
                    "preferred_language",
                    "is_active",
                    "created_at",
                )

        return APIResponse.list(paginate(request, qs, S))

    def parent(self, request, pk=None):
        from apps.parents.serializers import ParentAccessSerializer, ParentSerializer

        parent = get_or_404(Parent.objects.prefetch_related("emergency_contacts"), pk=pk)

        class Ctx:  # admin sees the parent regardless of family permissions
            user = request.user

        data = ParentSerializer(parent, context={"request": Ctx}).data
        data["families"] = list(
            parent.family_links.values("family_id", "family__name", "relationship", "status")
        )
        data["login_access"] = ParentAccessSerializer(
            parent.user_access.filter(revoked_at__isnull=True).select_related("user__account"),
            many=True,
        ).data
        return APIResponse.retrieve(data)


class AdminStaffViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_staff"

    def roles(self, request):
        groups = Group.objects.prefetch_related("permissions").order_by("name")
        return APIResponse.list(
            [
                {
                    "name": g.name,
                    "permissions": sorted(
                        p.codename for p in g.permissions.all() if p.codename in STAFF_PERMISSIONS
                    ),
                }
                for g in groups
            ]
        )

    def list(self, request):
        qs = _accounts().filter(user_type="admin").order_by("full_name")
        return APIResponse.list(paginate(request, qs, AccountListSerializer))

    @transaction.atomic
    def create(self, request):
        s = StaffCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        groups = list(Group.objects.filter(name__in=d["roles"]))
        if len(groups) != len(set(d["roles"])):
            raise InvalidInputException("Unknown role name")
        if User.objects.filter(email__iexact=d["email"]).exists():
            raise ConflictException("An account with this email already exists")
        phone = normalize_phone(d["phone_number"]) if d.get("phone_number") else None
        if phone and AccountProfile.objects.filter(phone_number=phone).exists():
            raise ConflictException("This phone number is already in use")
        _validate_password(d["password"])
        user = User.objects.create_user(
            username=d["email"].lower()[:150], email=d["email"].lower(), password=d["password"]
        )
        AccountProfile.objects.create(
            user=user,
            user_type="admin",
            full_name=d["full_name"],
            phone_number=phone,
            is_email_verified=True,
        )
        user.groups.set(groups)
        audit.record(request.user, "staff.created", ("User", user.pk), new={"roles": d["roles"]})
        return APIResponse.created(AccountListSerializer(_accounts().get(user=user)).data)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        s = StaffUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        acct = get_or_404(_accounts().filter(user_type="admin"), user_id=pk)
        if (
            int(pk) == request.user.pk
            and (d.get("is_active") is False or "roles" in d)
            and not request.user.is_superuser
        ):
            raise ConflictException("You cannot change your own roles or deactivate yourself")
        old = {"roles": [g.name for g in acct.user.groups.all()], "is_active": acct.user.is_active}
        if "roles" in d:
            groups = list(Group.objects.filter(name__in=d["roles"]))
            if len(groups) != len(set(d["roles"])):
                raise InvalidInputException("Unknown role name")
            acct.user.groups.set(groups)
        if "is_active" in d:
            acct.user.is_active = d["is_active"]
            acct.user.save(update_fields=["is_active"])
            if not d["is_active"]:
                _revoke_all_sessions(acct.user)
        if "full_name" in d:
            acct.full_name = d["full_name"]
            acct.save(update_fields=["full_name", "updated_at"])
        audit.record(request.user, "staff.updated", acct, old=old, new=d)
        return APIResponse.updated(AccountListSerializer(_accounts().get(pk=acct.pk)).data)
