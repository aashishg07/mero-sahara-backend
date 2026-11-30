from rest_framework import viewsets

from apps.assistants.tags import tag_list
from apps.tasks.models import Task
from common.drf import HasStaffPermission, get_or_404
from common.utils import APIResponse

from . import usecases
from .serializers import AssignmentSerializer, AssignSerializer, ReassignSerializer


def candidate_payload(a, info):
    """One row of an assistant-suggestion list (shared with request suggestions)."""
    return {
        "id": a.pk,
        "full_name": a.user.account.full_name,
        "phone_number": a.user.account.phone_number,
        "availability_status": a.availability_status,
        "qualifications": a.qualifications,
        "years_of_experience": a.years_of_experience,
        "specialty_tags": tag_list(a.specialties),
        **info,
    }


class AdminAssignmentViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_tasks"

    def eligible(self, request, pk=None):
        task = get_or_404(Task.objects.select_related("service__category"), pk=pk)
        return APIResponse.list(
            [candidate_payload(a, i) for a, i in usecases.eligible_assistants(task)]
        )

    def assign(self, request, pk=None):
        s = AssignSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.assign(
            request.user, pk, s.validated_data["assistant"], s.validated_data["note"]
        )
        return APIResponse.created(AssignmentSerializer(a).data)

    def reassign(self, request, pk=None):
        s = ReassignSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.reassign(
            request.user, pk, s.validated_data["assistant"], s.validated_data["reason"]
        )
        return APIResponse.created(AssignmentSerializer(a).data)
