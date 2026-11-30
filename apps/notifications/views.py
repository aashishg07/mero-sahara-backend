from django.utils import timezone
from rest_framework import viewsets

from common.drf import get_or_404, paginate
from common.utils import APIResponse

from . import types
from .models import DeviceToken, Notification, NotificationPreference
from .serializers import (
    DeviceTokenSerializer,
    NotificationSerializer,
    PreferenceSerializer,
)


class NotificationViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = Notification.objects.filter(recipient=request.user)
        if request.query_params.get("unread") in ("1", "true"):
            qs = qs.filter(read_at__isnull=True)
        data = paginate(request, qs, NotificationSerializer)
        data["unread_count"] = Notification.objects.filter(
            recipient=request.user, read_at__isnull=True
        ).count()
        return APIResponse.list(data)

    def mark_read(self, request, pk=None):
        n = get_or_404(Notification.objects.filter(recipient=request.user), pk=pk)
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return APIResponse.updated(NotificationSerializer(n).data)

    def mark_all_read(self, request):
        updated = Notification.objects.filter(recipient=request.user, read_at__isnull=True).update(
            read_at=timezone.now()
        )
        return APIResponse.success({"updated": updated})


class PreferenceViewSet(viewsets.ViewSet):
    def list(self, request):
        stored = {
            p.notification_type: p for p in NotificationPreference.objects.filter(user=request.user)
        }
        out = []
        for t in types.ALL_TYPES:
            p = stored.get(t)
            out.append(
                {
                    "notification_type": t,
                    "essential": t in types.ESSENTIAL,
                    "push_enabled": True if t in types.ESSENTIAL or p is None else p.push_enabled,
                    "email_enabled": True if t in types.ESSENTIAL or p is None else p.email_enabled,
                    "sms_enabled": False if p is None else p.sms_enabled,
                }
            )
        return APIResponse.list(out)

    def update_preference(self, request):
        s = PreferenceSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        NotificationPreference.objects.update_or_create(
            user=request.user, notification_type=d["notification_type"], defaults=d
        )
        return APIResponse.updated(s.data)


class DeviceTokenViewSet(viewsets.ViewSet):
    def register(self, request):
        s = DeviceTokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        DeviceToken.objects.update_or_create(
            token=s.validated_data["token"],
            defaults={
                "user": request.user,
                "platform": s.validated_data.get("platform", ""),
                "is_active": True,
            },
        )
        return APIResponse.created(s.data)

    def unregister(self, request):
        DeviceToken.objects.filter(user=request.user, token=request.data.get("token", "")).update(
            is_active=False
        )
        return APIResponse.deleted()
