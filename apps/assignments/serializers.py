from rest_framework import serializers

from .models import TaskAssignment


class AssignmentSerializer(serializers.ModelSerializer):
    assistant_name = serializers.CharField(
        source="assistant.user.account.full_name", read_only=True
    )
    assigned_by_name = serializers.CharField(
        source="assigned_by.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = TaskAssignment
        fields = (
            "id",
            "task",
            "assistant",
            "assistant_name",
            "assigned_by",
            "assigned_by_name",
            "assigned_at",
            "acknowledged_at",
            "ended_at",
            "status",
            "assignment_note",
            "reassignment_reason",
        )


class AssignSerializer(serializers.Serializer):
    assistant = serializers.IntegerField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ReassignSerializer(serializers.Serializer):
    assistant = serializers.IntegerField()
    reason = serializers.CharField(max_length=500)
