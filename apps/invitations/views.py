from rest_framework import viewsets

from apps.families import permissions as fp
from apps.families import usecases as family_uc
from apps.families.serializers import MemberSerializer
from common.drf import paginate
from common.utils import APIResponse

from . import usecases
from .models import FamilyInvitation
from .serializers import InvitationSerializer, InviteCreateSerializer, TokenSerializer


class InvitationViewSet(viewsets.ViewSet):
    def create(self, request, family_id=None):
        """POST /families/{id}/invitations/ — the raw token/link is returned once."""
        s = InviteCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        inv, token = usecases.create_invitation(
            request.user, family_id, d["role"], d["email"], d["phone_number"], d["permissions"]
        )
        data = InvitationSerializer(inv).data
        data.update(token=token, link=usecases.link_for(token))
        return APIResponse.created(data)

    def family_history(self, request, family_id=None):
        """GET /families/{id}/invitations/ — full history, newest first."""
        family_uc.require_permission(request.user, family_id, fp.INVITE_MEMBERS)
        qs = FamilyInvitation.objects.filter(family_id=family_id).select_related(
            "family", "invited_by__account"
        )
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, InvitationSerializer))

    def mine(self, request):
        """GET /families/invitations/ — pending invitations addressed to me."""
        return APIResponse.list(
            paginate(request, usecases.my_invitations(request.user), InvitationSerializer)
        )

    def preview(self, request):
        s = TokenSerializer(data=request.query_params)
        s.is_valid(raise_exception=True)
        inv = usecases.preview(request.user, s.validated_data["token"])
        return APIResponse.retrieve(InvitationSerializer(inv).data)

    def accept(self, request):
        s = TokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        m = usecases.accept_invitation(request.user, s.validated_data["token"])
        return APIResponse.success(MemberSerializer(m).data, message="Invitation accepted")

    def reject(self, request):
        s = TokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        inv = usecases.reject_invitation(request.user, s.validated_data["token"])
        return APIResponse.success(InvitationSerializer(inv).data, message="Invitation rejected")

    def revoke(self, request, pk=None):
        inv = usecases.revoke_invitation(request.user, pk)
        return APIResponse.success(InvitationSerializer(inv).data, message="Invitation revoked")

    def resend(self, request, pk=None):
        inv, token = usecases.resend_invitation(request.user, pk)
        data = InvitationSerializer(inv).data
        data.update(token=token, link=usecases.link_for(token))
        return APIResponse.success(data, message="Invitation resent")
