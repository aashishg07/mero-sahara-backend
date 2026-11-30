from rest_framework import viewsets

from apps.families import permissions as fp
from apps.families.models import FamilyMembership
from common.drf import get_or_404, paginate
from common.exceptions import InvalidInputException
from common.utils import APIResponse

from . import usecases
from .access import accessible_parents, require_parent_permission
from .models import EmergencyContact, ParentFamily, ParentUserAccess
from .serializers import (
    EmergencyContactSerializer,
    GrantAccessSerializer,
    LinkFamilySerializer,
    ParentAccessSerializer,
    ParentSerializer,
    ParentWriteSerializer,
    UpdateAccessSerializer,
)


def _ctx(request):
    return {"request": request}


class ParentViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = (
            accessible_parents(request.user)
            .prefetch_related("emergency_contacts")
            .order_by("full_name")
        )
        if request.query_params.get("family"):
            qs = qs.filter(
                family_links__family_id=request.query_params["family"],
                family_links__status="active",
            )
        if request.query_params.get("search"):
            qs = qs.filter(full_name__icontains=request.query_params["search"])
        return APIResponse.list(paginate(request, qs, ParentSerializer, _ctx(request)))

    def create(self, request):
        s = ParentWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        d.pop("clear_location", None)
        family_id = d.pop("family_id", None)
        if family_id is None:
            raise InvalidInputException("family_id is required")
        parent = usecases.register_parent(request.user, family_id, **d)
        return APIResponse.created(ParentSerializer(parent, context=_ctx(request)).data)

    def retrieve(self, request, pk=None):
        parent = require_parent_permission(request.user, pk, fp.VIEW_PARENT)
        return APIResponse.retrieve(ParentSerializer(parent, context=_ctx(request)).data)

    def partial_update(self, request, pk=None):
        s = ParentWriteSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        d.pop("family_id", None)
        d.pop("relationship", None)
        parent = usecases.update_parent(request.user, pk, **d)
        return APIResponse.updated(ParentSerializer(parent, context=_ctx(request)).data)

    def family_members(self, request, pk=None):
        require_parent_permission(request.user, pk, fp.VIEW_PARENT)
        from apps.families.serializers import MemberSerializer

        family_ids = ParentFamily.objects.filter(parent_id=pk, status="active").values_list(
            "family_id", flat=True
        )
        qs = (
            FamilyMembership.objects.filter(family_id__in=list(family_ids), status="active")
            .select_related("user__account")
            .prefetch_related("permission_overrides")
        )
        return APIResponse.list(paginate(request, qs, MemberSerializer))

    def link_family(self, request, pk=None):
        s = LinkFamilySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.link_parent_to_family(
            request.user, pk, s.validated_data["family_id"], s.validated_data["relationship"]
        )
        return APIResponse.created({"parent": int(pk), "family": s.validated_data["family_id"]})

    # ---- parent login access
    def access_list(self, request, pk=None):
        require_parent_permission(request.user, pk, fp.MANAGE_PARENT_ACCESS)
        qs = ParentUserAccess.objects.filter(parent_id=pk, revoked_at__isnull=True).select_related(
            "user__account"
        )
        return APIResponse.list(paginate(request, qs, ParentAccessSerializer))

    def access_grant(self, request, pk=None):
        s = GrantAccessSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        phone, name = d.pop("phone_number"), d.pop("full_name", "")
        access = usecases.grant_parent_access(request.user, pk, phone, d, name)
        return APIResponse.created(ParentAccessSerializer(access).data)

    def access_update(self, request, pk=None, access_id=None):
        s = UpdateAccessSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        access = usecases.update_parent_access(request.user, pk, access_id, dict(s.validated_data))
        return APIResponse.updated(ParentAccessSerializer(access).data)

    def access_revoke(self, request, pk=None, access_id=None):
        usecases.revoke_parent_access(request.user, pk, access_id)
        return APIResponse.deleted("Access revoked")

    # ---- emergency contacts
    def contacts(self, request, pk=None):
        require_parent_permission(request.user, pk, fp.VIEW_PARENT)
        return APIResponse.list(
            paginate(
                request, EmergencyContact.objects.filter(parent_id=pk), EmergencyContactSerializer
            )
        )

    def contact_add(self, request, pk=None):
        s = EmergencyContactSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        c = usecases.add_emergency_contact(request.user, pk, **s.validated_data)
        return APIResponse.created(EmergencyContactSerializer(c).data)

    def contact_update(self, request, pk=None, contact_id=None):
        require_parent_permission(request.user, pk, fp.EDIT_PARENT)
        c = get_or_404(EmergencyContact.objects.filter(parent_id=pk), pk=contact_id)
        s = EmergencyContactSerializer(c, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return APIResponse.updated(s.data)

    def contact_delete(self, request, pk=None, contact_id=None):
        require_parent_permission(request.user, pk, fp.EDIT_PARENT)
        get_or_404(EmergencyContact.objects.filter(parent_id=pk), pk=contact_id).delete()
        return APIResponse.deleted()
