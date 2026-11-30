from rest_framework import serializers

from common.drf import IsoDateField, IsoDateModelSerializer

from .models import (
    Quotation,
    QuotationApproval,
    RequestAttachment,
    RequestEvent,
    RequestOffer,
    ServiceRequest,
)


class EventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(
        source="actor.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = RequestEvent
        fields = ("id", "actor", "actor_name", "from_status", "to_status", "note", "created_at")


class ApprovalSerializer(serializers.ModelSerializer):
    decided_by_name = serializers.CharField(source="decided_by.account.full_name", read_only=True)

    class Meta:
        model = QuotationApproval
        fields = (
            "id",
            "decided_by",
            "decided_by_name",
            "decided_as_parent",
            "decision",
            "comments",
            "quotation_version",
            "approved_amount",
            "decided_at",
        )


class QuotationSerializer(serializers.ModelSerializer):
    approvals = ApprovalSerializer(many=True, read_only=True)

    class Meta:
        model = Quotation
        fields = (
            "id",
            "version",
            "estimated_hours",
            "hourly_service_rate",
            "estimated_service_amount",
            "estimated_expenses",
            "additional_charges",
            "additional_charges_note",
            "estimated_tax",
            "estimated_total",
            "status",
            "valid_until",
            "conditions",
            "notes",
            "sent_at",
            "approved_at",
            "approvals",
            "created_at",
        )


class AttachmentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = RequestAttachment
        fields = ("id", "original_name", "url", "uploaded_by", "uploaded_at")

    def get_url(self, obj):
        return obj.file.url


class AttachmentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def validate_file(self, f):
        import filetype

        if f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File too large (max 10 MB)")
        kind = filetype.guess(f.read(262))
        f.seek(0)
        if kind is None or kind.mime not in {"image/jpeg", "image/png", "application/pdf"}:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class RequestSerializer(IsoDateModelSerializer):
    service_name = serializers.CharField(source="service.name", read_only=True)
    parent_name = serializers.CharField(source="parent.full_name", read_only=True)
    requested_by_name = serializers.CharField(
        source="requested_by.account.full_name", read_only=True
    )
    current_quotation = serializers.SerializerMethodField()
    task_id = serializers.SerializerMethodField()
    offers = serializers.SerializerMethodField()
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRequest
        fields = (
            "id",
            "family",
            "parent",
            "parent_name",
            "service",
            "service_name",
            "requested_by",
            "requested_by_name",
            "description",
            "preferred_date",
            "preferred_time",
            "expected_duration_minutes",
            "location_address",
            "latitude",
            "longitude",
            "additional_instructions",
            "emergency_contact_name",
            "emergency_contact_phone",
            "status",
            "status_note",
            "submitted_at",
            "current_quotation",
            "task_id",
            "suggested_amount",
            "offered_amount",
            "agreed_amount",
            "offers",
            "created_at",
        )

    def get_offers(self, obj):
        offers = getattr(obj, "prefetched_offers", None)
        if offers is None:
            offers = obj.offers.select_related("assistant__user__account")
        return OfferSerializer(offers, many=True).data

    def get_current_quotation(self, obj):
        # Prefetched as `live_quotations` by the views to avoid N+1.
        live = getattr(obj, "live_quotations", None)
        q = live[0] if live else None
        if q is None and live is None:
            q = obj.quotations.filter(status__in=Quotation.LIVE).first()
        return QuotationSerializer(q).data if q else None

    def get_task_id(self, obj):
        task = getattr(obj, "task", None)
        return task.pk if task else None

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None


class OfferSerializer(serializers.ModelSerializer):
    assistant_name = serializers.CharField(
        source="assistant.user.account.full_name", read_only=True
    )
    assistant_experience = serializers.IntegerField(
        source="assistant.years_of_experience", read_only=True, default=None
    )

    class Meta:
        model = RequestOffer
        fields = (
            "id",
            "assistant",
            "assistant_name",
            "assistant_experience",
            "amount",
            "note",
            "status",
            "decided_at",
            "created_at",
        )


class OpenJobSerializer(serializers.ModelSerializer):
    """What an assistant sees on the job board: the work, not the family."""

    service_name = serializers.CharField(source="service.name", read_only=True)
    category_name = serializers.CharField(source="service.category.name", read_only=True)
    max_counter_amount = serializers.SerializerMethodField()
    my_offer = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRequest
        fields = (
            "id",
            "service",
            "service_name",
            "category_name",
            "description",
            "additional_instructions",
            "preferred_date",
            "preferred_time",
            "expected_duration_minutes",
            "location_address",
            "offered_amount",
            "max_counter_amount",
            "my_offer",
            "created_at",
        )

    def get_max_counter_amount(self, obj):
        from .marketplace import max_counter

        return str(max_counter(obj.offered_amount)) if obj.offered_amount is not None else None

    def get_my_offer(self, obj):
        assistant = self.context.get("assistant")
        if assistant is None:
            return None
        from .marketplace import my_pending_offer

        o = my_pending_offer(assistant, obj)
        return OfferSerializer(o).data if o else None


class OfferAmountSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class EstimateQuerySerializer(serializers.Serializer):
    service = serializers.IntegerField()
    minutes = serializers.IntegerField(min_value=15, max_value=1440, default=60)


class RequestWriteSerializer(serializers.Serializer):
    parent = serializers.IntegerField()
    family = serializers.IntegerField(required=False)
    service = serializers.IntegerField()
    description = serializers.CharField()
    preferred_date = IsoDateField()
    preferred_time = serializers.TimeField(required=False, allow_null=True)
    expected_duration_minutes = serializers.IntegerField(min_value=15, max_value=1440, default=60)
    location_address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    additional_instructions = serializers.CharField(required=False, allow_blank=True)
    emergency_contact_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    emergency_contact_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    # Price put on the open job board (service amount before tax/expenses).
    # Omit to use the suggested catalog price.
    offered_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True
    )
    submit = serializers.BooleanField(required=False, default=False)


class RequestUpdateSerializer(RequestWriteSerializer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("parent", "service", "description", "preferred_date"):
            self.fields[name].required = False


class DecisionSerializer(serializers.Serializer):
    comments = serializers.CharField(required=False, allow_blank=True, default="")


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField()


class QuoteSerializer(serializers.Serializer):
    estimated_hours = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0)
    hourly_service_rate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    estimated_expenses = serializers.DecimalField(
        max_digits=12, decimal_places=2, default=0, min_value=0
    )
    additional_charges = serializers.DecimalField(
        max_digits=12, decimal_places=2, default=0, min_value=0
    )
    additional_charges_note = serializers.CharField(
        max_length=300, required=False, allow_blank=True, default=""
    )
    valid_days = serializers.IntegerField(required=False, min_value=1, max_value=60)
    conditions = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    send = serializers.BooleanField(default=True)


class ClarifySerializer(serializers.Serializer):
    message = serializers.CharField()


class ConvertSerializer(serializers.Serializer):
    scheduled_start = serializers.DateTimeField(required=False)
    scheduled_end = serializers.DateTimeField(required=False)
