from django.db.models import Count, Q
from rest_framework import viewsets

from common.drf import paginate
from common.utils import APIResponse

from . import permissions as perms
from . import usecases
from .models import Family, FamilyMembership
from .serializers import FamilySerializer, MemberSerializer, MemberUpdateSerializer


class FamilyViewSet(viewsets.ViewSet):
    def _qs(self, user):
        return Family.objects.filter(
            memberships__user=user, memberships__status=FamilyMembership.Status.ACTIVE
        ).annotate(
            member_count=Count("memberships", filter=Q(memberships__status="active"), distinct=True)
        )

    def list(self, request):
        return APIResponse.list(
            paginate(request, self._qs(request.user).order_by("-created_at"), FamilySerializer)
        )

    def create(self, request):
        s = FamilySerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        family = usecases.create_family(request.user, s.validated_data["name"])
        return APIResponse.created(FamilySerializer(family, context={"request": request}).data)

    def retrieve(self, request, pk=None):
        usecases.require_permission(request.user, pk, perms.VIEW_PARENT)
        family = self._qs(request.user).get(pk=pk)
        return APIResponse.retrieve(FamilySerializer(family, context={"request": request}).data)

    def partial_update(self, request, pk=None):
        m = usecases.require_permission(request.user, pk, perms.EDIT_PARENT)
        name = (request.data.get("name") or "").strip()
        if not name:
            return APIResponse.bad_request("name is required")
        Family.objects.filter(pk=m.family_id).update(name=name)
        family = self._qs(request.user).get(pk=pk)
        return APIResponse.updated(FamilySerializer(family, context={"request": request}).data)

    def members(self, request, pk=None):
        usecases.require_permission(request.user, pk, perms.VIEW_PARENT)
        qs = (
            FamilyMembership.objects.filter(family_id=pk, status="active")
            .select_related("user__account")
            .prefetch_related("permission_overrides")
            .order_by("joined_at")
        )
        return APIResponse.list(paginate(request, qs, MemberSerializer))

    def member_update(self, request, pk=None, member_id=None):
        s = MemberUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        m = usecases.update_member(
            request.user,
            pk,
            member_id,
            s.validated_data.get("role"),
            s.validated_data.get("permissions"),
        )
        return APIResponse.updated(MemberSerializer(m).data)

    def member_remove(self, request, pk=None, member_id=None):
        usecases.remove_member(request.user, pk, member_id)
        return APIResponse.deleted("Member removed")

    def permission_catalog(self, request):
        """Static catalog so the UI can render role defaults and toggles."""
        return APIResponse.retrieve(
            {
                "permissions": perms.FAMILY_PERMISSION_CODES,
                "roles": {r: sorted(perms.role_defaults(r)) for r in perms.ROLE_ORDER},
                "assignable_by_owner": perms.ASSIGNABLE_BY_OWNER,
                "assignable_by_others": perms.ASSIGNABLE_BY_OTHERS,
            }
        )
