from django.contrib.gis.geos import Point
from django.db import transaction
from django.db.models import Q
from rest_framework import viewsets
from rest_framework.permissions import BasePermission

from apps.audit import services as audit
from common.drf import HasStaffPermission, get_or_404, paginate
from common.exceptions import InvalidInputException
from common.utils import APIResponse

from . import usecases
from .models import (
    Assistant,
    AssistantDocument,
    AssistantRate,
    AssistantSkill,
    AvailabilitySlot,
)
from .serializers import (
    AssistantRateSerializer,
    AssistantSerializer,
    AvailabilityUpdateSerializer,
    DocumentReviewSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    ProfileUpdateSerializer,
    SlotSerializer,
    VerificationEventSerializer,
    VerifyDecisionSerializer,
)


class IsAssistantAccount(BasePermission):
    message = "Assistant account required"

    def has_permission(self, request, view):
        u = request.user
        return bool(
            u
            and u.is_authenticated
            and getattr(getattr(u, "account", None), "user_type", None) == "assistant"
        )


def _qs():
    return Assistant.objects.select_related("user__account").prefetch_related(
        "skills__category", "slots", "service_areas"
    )


def _apply_profile(assistant, d):
    for field in (
        "bio",
        "qualifications",
        "years_of_experience",
        "specialties",
        "address",
        "profile_photo",
        "emergency_contact_name",
        "emergency_contact_phone",
        "emergency_contact_relationship",
        "payout_method",
        "payout_account_name",
        "payout_account_number",
        "payout_bank_name",
    ):
        if field in d:
            setattr(assistant, field, d[field])
    if "latitude" in d or "longitude" in d:
        lat, lng = d.get("latitude"), d.get("longitude")
        if lat is None or lng is None:
            assistant.location = None
        else:
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise InvalidInputException("Invalid coordinates")
            assistant.location = Point(lng, lat, srid=4326)
    assistant.save()
    if "service_areas" in d:
        assistant.service_areas.set(d["service_areas"])
    if "skills" in d:
        assistant.skills.all().delete()
        AssistantSkill.objects.bulk_create(
            [
                AssistantSkill(assistant=assistant, category=c, proficiency_level=lvl)
                for c, lvl in d["skills"]
            ]
        )


class AssistantSelfViewSet(viewsets.ViewSet):
    permission_classes = [IsAssistantAccount]

    def register(self, request):
        """POST /assistants/register/ — creates the (draft) assistant profile for this account."""
        a = usecases.register_assistant_profile(request.user)
        return APIResponse.created(AssistantSerializer(_qs().get(pk=a.pk)).data)

    def profile(self, request):
        a = usecases.get_for_user(request.user)
        if request.method == "PATCH":
            s = ProfileUpdateSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            with transaction.atomic():
                a = Assistant.objects.select_for_update(of=("self",)).get(pk=a.pk)
                _apply_profile(a, s.validated_data)
                audit.record(request.user, "assistant.profile_updated", a)
            return APIResponse.updated(AssistantSerializer(_qs().get(pk=a.pk)).data)
        return APIResponse.retrieve(AssistantSerializer(_qs().get(pk=a.pk)).data)

    def submit(self, request):
        a = usecases.submit_for_verification(request.user)
        return APIResponse.success(
            AssistantSerializer(_qs().get(pk=a.pk)).data, message="Submitted for verification"
        )

    def verification(self, request):
        a = usecases.get_for_user(request.user)
        events = a.verification_events.select_related("actor__account")[:50]
        docs = a.documents.all()
        return APIResponse.retrieve(
            {
                "verification_status": a.verification_status,
                "status_note": a.status_note,
                "documents": DocumentSerializer(docs, many=True).data,
                "history": VerificationEventSerializer(events, many=True).data,
                "missing_for_submission": usecases.readiness_problems(a),
            }
        )

    def documents(self, request):
        a = usecases.get_for_user(request.user)
        if request.method == "POST":
            s = DocumentUploadSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            if a.verification_status not in (
                "draft",
                "additional_info_required",
                "submitted",
                "verified",
            ):
                raise InvalidInputException("Documents cannot be uploaded in the current state")
            doc = AssistantDocument.objects.create(assistant=a, **s.validated_data)
            audit.record(
                request.user, "assistant.document_uploaded", doc, new={"type": doc.document_type}
            )
            return APIResponse.created(DocumentSerializer(doc).data)
        return APIResponse.list(paginate(request, a.documents.all(), DocumentSerializer))

    def document_delete(self, request, pk=None):
        a = usecases.get_for_user(request.user)
        doc = get_or_404(a.documents.all(), pk=pk)
        if doc.verification_status == "approved":
            raise InvalidInputException("Approved documents cannot be removed")
        doc.file.delete(save=False)
        doc.delete()
        return APIResponse.deleted()

    def document_url(self, request, pk=None):
        a = usecases.get_for_user(request.user)
        doc = get_or_404(a.documents.all(), pk=pk)
        return APIResponse.retrieve({"url": doc.file.url})

    def availability(self, request):
        a = usecases.get_for_user(request.user)
        if request.method == "PATCH":
            s = AvailabilityUpdateSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            if "status" in s.validated_data:
                a = usecases.set_availability(request.user, s.validated_data["status"])
            if "slots" in s.validated_data:
                with transaction.atomic():
                    a.slots.all().delete()
                    AvailabilitySlot.objects.bulk_create(
                        [
                            AvailabilitySlot(assistant=a, **slot)
                            for slot in s.validated_data["slots"]
                        ]
                    )
        slots = SlotSerializer(a.slots.all(), many=True).data
        return APIResponse.success({"status": a.availability_status, "slots": slots})


class AdminAssistantViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {
        "list": "manage_assistants",
        "retrieve": "manage_assistants",
        "verify": "manage_assistants",
        "partial_update": "manage_assistants",
        "review_document": "manage_assistants",
        "document_url": "manage_assistants",
        "rates": "manage_assistant_rates",
        "rate_create": "manage_assistant_rates",
    }

    def list(self, request):
        qs = _qs().order_by("-created_at")
        p = request.query_params
        if p.get("verification_status"):
            qs = qs.filter(verification_status=p["verification_status"])
        if p.get("availability_status"):
            qs = qs.filter(availability_status=p["availability_status"])
        if p.get("specialty"):
            from .tags import normalize_tags

            for tag in normalize_tags(p["specialty"]).split(", "):
                qs = qs.filter(specialties__icontains=tag)
        if p.get("service_area"):
            qs = qs.filter(service_areas=p["service_area"])
        if p.get("search"):
            t = p["search"]
            qs = qs.filter(
                Q(user__account__full_name__icontains=t)
                | Q(user__account__phone_number__icontains=t)
                | Q(user__email__icontains=t)
            )
        return APIResponse.list(paginate(request, qs, AssistantSerializer))

    def retrieve(self, request, pk=None):
        a = get_or_404(_qs(), pk=pk)
        data = AssistantSerializer(a).data
        data["documents"] = DocumentSerializer(a.documents.all(), many=True).data
        data["history"] = VerificationEventSerializer(
            a.verification_events.select_related("actor__account")[:100], many=True
        ).data
        data["current_hourly_rate"] = str(AssistantRate.rate_for(a) or "") or None
        return APIResponse.retrieve(data)

    def partial_update(self, request, pk=None):
        """Admin edits skills / service areas / profile (SRS §5.3)."""
        a = get_or_404(_qs(), pk=pk)
        s = ProfileUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            _apply_profile(
                Assistant.objects.select_for_update(of=("self",)).get(pk=a.pk), s.validated_data
            )
            audit.record(request.user, "assistant.admin_updated", a, new=list(request.data.keys()))
        return APIResponse.updated(AssistantSerializer(_qs().get(pk=pk)).data)

    def verify(self, request, pk=None):
        s = VerifyDecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.decide_verification(
            request.user, pk, s.validated_data["decision"], s.validated_data["note"]
        )
        return APIResponse.success(AssistantSerializer(_qs().get(pk=a.pk)).data)

    def review_document(self, request, pk=None, doc_id=None):
        s = DocumentReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        doc = usecases.review_document(
            request.user,
            pk,
            doc_id,
            s.validated_data["status"],
            s.validated_data["rejection_reason"],
        )
        return APIResponse.success(DocumentSerializer(doc).data)

    def document_url(self, request, pk=None, doc_id=None):
        """Short-lived signed URL; every access is audit-logged (SRS §10.3)."""
        doc = get_or_404(AssistantDocument.objects.filter(assistant_id=pk), pk=doc_id)
        audit.record(request.user, "assistant.document_accessed", doc)
        return APIResponse.retrieve({"url": doc.file.url})

    def rates(self, request, pk=None):
        a = get_or_404(Assistant.objects.all(), pk=pk)
        return APIResponse.list(paginate(request, a.rates.all(), AssistantRateSerializer))

    @transaction.atomic
    def rate_create(self, request, pk=None):
        a = get_or_404(Assistant.objects.select_for_update(of=("self",)), pk=pk)
        s = AssistantRateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["hourly_rate"] <= 0:
            raise InvalidInputException("Rate must be positive")
        rate = AssistantRate.set_rate(
            a, s.validated_data["hourly_rate"], s.validated_data.get("effective_from"), request.user
        )
        audit.record(
            request.user,
            "assistantrate.created",
            rate,
            new={"assistant": a.pk, "hourly_rate": str(rate.hourly_rate)},
        )
        return APIResponse.created(AssistantRateSerializer(rate).data)
