from rest_framework import serializers

from .models import Task, TaskAttachment, TaskEvent


class AssistantBriefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    full_name = serializers.CharField(source="user.account.full_name")
    phone_number = serializers.CharField(source="user.account.phone_number")
    profile_photo = serializers.SerializerMethodField()
    verification_status = serializers.CharField()
    qualifications = serializers.CharField()
    years_of_experience = serializers.IntegerField()
    specialty_tags = serializers.SerializerMethodField()

    def get_specialty_tags(self, obj):
        from apps.assistants.tags import tag_list

        return tag_list(obj.specialties)

    def get_profile_photo(self, obj):
        return obj.profile_photo.url if obj.profile_photo else None


class TaskSerializer(serializers.ModelSerializer):
    """What family/parent/admin see. The assistant's own view is
    AssistantTaskSerializer, which carries the parent's contact details."""

    service_name = serializers.CharField(source="service.name", read_only=True)
    parent_name = serializers.CharField(source="parent.full_name", read_only=True)
    assistant_info = serializers.SerializerMethodField()
    working_hours = serializers.SerializerMethodField()
    invoice_id = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = (
            "id",
            "request",
            "family",
            "parent",
            "parent_name",
            "service",
            "service_name",
            "status",
            "status_note",
            "assistant",
            "assistant_info",
            "scheduled_start",
            "scheduled_end",
            "actual_start",
            "actual_end",
            "arrived_at",
            "trip_started_at",
            "arrival_confirmed_at",
            "location_address",
            "completion_report",
            "completion_submitted_at",
            "completion_confirmed_at",
            "working_hours",
            "invoice_id",
            "created_at",
        )

    def get_assistant_info(self, obj):
        return AssistantBriefSerializer(obj.assistant).data if obj.assistant else None

    def get_working_hours(self, obj):
        a = getattr(obj, "hours_approval", None)
        if a is None:
            return None
        return {
            "status": a.status,
            "calculated_hours": str(a.calculated_hours),
            "approved_hours": str(a.approved_hours) if a.approved_hours is not None else None,
        }

    def get_invoice_id(self, obj):
        inv = getattr(obj, "invoice", None)
        return inv.pk if inv else None


class AssistantTaskSerializer(TaskSerializer):
    parent_phone = serializers.CharField(source="parent.phone_number", read_only=True)
    parent_address = serializers.CharField(source="parent.address", read_only=True)
    accessibility_needs = serializers.CharField(source="parent.accessibility_needs", read_only=True)
    assistance_notes = serializers.CharField(source="parent.assistance_notes", read_only=True)
    description = serializers.CharField(source="request.description", read_only=True)
    additional_instructions = serializers.CharField(
        source="request.additional_instructions", read_only=True
    )
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    emergency_contacts = serializers.SerializerMethodField()
    pending_assignment = serializers.SerializerMethodField()

    class Meta(TaskSerializer.Meta):
        fields = TaskSerializer.Meta.fields + (
            "parent_phone",
            "parent_address",
            "accessibility_needs",
            "assistance_notes",
            "description",
            "additional_instructions",
            "latitude",
            "longitude",
            "emergency_contacts",
            "pending_assignment",
        )

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None

    def get_emergency_contacts(self, obj):
        return [
            {"name": c.name, "phone_number": c.phone_number, "relationship": c.relationship}
            for c in obj.parent.emergency_contacts.all()
        ]

    def get_pending_assignment(self, obj):
        return obj.status == Task.Status.ASSIGNED


class EventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(
        source="actor.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = TaskEvent
        fields = (
            "id",
            "event_type",
            "actor",
            "actor_name",
            "previous_status",
            "new_status",
            "description",
            "attachment",
            "created_at",
        )


class AttachmentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = TaskAttachment
        fields = ("id", "attachment_type", "description", "url", "uploaded_by", "created_at")

    def get_url(self, obj):
        return obj.file.url


class AttachmentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    attachment_type = serializers.ChoiceField(
        choices=TaskAttachment.Type.choices, default="evidence"
    )
    description = serializers.CharField(
        max_length=300, required=False, allow_blank=True, default=""
    )

    def validate_file(self, f):
        import filetype

        if f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File too large (max 10 MB)")
        kind = filetype.guess(f.read(262))
        f.seek(0)
        if kind is None or kind.mime not in {"image/jpeg", "image/png", "application/pdf"}:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class LocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    source = serializers.CharField(required=False, default="mobile_app")


class PauseSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class CompleteSerializer(serializers.Serializer):
    report = serializers.CharField()
    submit_hours = serializers.BooleanField(default=True)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField()


class ScheduleSerializer(serializers.Serializer):
    scheduled_start = serializers.DateTimeField()
    scheduled_end = serializers.DateTimeField()


class ResolveSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["completed", "cancelled"])
    note = serializers.CharField()
