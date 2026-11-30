"""Small DRF helpers shared by every apps/* module."""

from django.db import models
from rest_framework import permissions, serializers, viewsets

from common.exceptions import ObjectNotFoundException
from common.utils import APIResponse, Paginator


def paginate(request, queryset, serializer_class, context=None) -> dict:
    """Paginate a queryset and serialize only the requested page."""
    page = Paginator.get_page_number(request)
    size = Paginator.get_page_size(request)
    data = Paginator.paginate_queryset(queryset, page, size)
    data["results"] = serializer_class(
        data["results"], many=True, context=context or {"request": request}
    ).data
    return data


def get_or_404(queryset, **kwargs):
    try:
        return queryset.get(**kwargs)
    except queryset.model.DoesNotExist:
        raise ObjectNotFoundException(f"{queryset.model.__name__} not found") from None
    except (ValueError, TypeError):
        raise ObjectNotFoundException(f"{queryset.model.__name__} not found") from None


class HasStaffPermission(permissions.BasePermission):
    """Admin dashboard gate.

    The user must be an active staff-type account AND hold the Django
    permission named by the view's `staff_permission` (or the per-action
    mapping `staff_permissions`). Superusers pass. Roles are Django Groups, so
    the existing role/permission APIs configure them (SRS §2.4: role-based and
    configurable).
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.is_superuser:
            return True
        profile = getattr(user, "account", None)
        if profile is None or profile.user_type != "admin":
            return False
        per_action = getattr(view, "staff_permissions", None) or {}
        code = per_action.get(getattr(view, "action", None)) or getattr(
            view, "staff_permission", None
        )
        if code is None:
            return False
        return user.has_perm(f"accounts.{code}")


class StaffCRUDViewSet(viewsets.ViewSet):
    """Admin CRUD over one model, audited.

    Subclasses set: `model`, `serializer_class`, `staff_permission`, and may set
    `search_fields`, `filter_fields`, `select_related`, `entity_name`.
    DELETE deactivates (`is_active=False`) when the model has that field, since
    catalog rows are referenced by history and must not vanish.
    """

    permission_classes = [HasStaffPermission]
    model = None
    serializer_class = None
    staff_permission = None
    search_fields: tuple = ()
    filter_fields: tuple = ()
    select_related: tuple = ()
    ordering: tuple = ("-id",)

    def get_queryset(self):
        qs = self.model.objects.all()
        if self.select_related:
            qs = qs.select_related(*self.select_related)
        return qs.order_by(*self.ordering)

    def _filtered(self, request):
        from django.db.models import Q

        qs = self.get_queryset()
        for f in self.filter_fields:
            val = request.query_params.get(f)
            if val not in (None, ""):
                if val in ("true", "false") and f.startswith("is_"):
                    val = val == "true"
                qs = qs.filter(**{f: val})
        term = request.query_params.get("search")
        if term and self.search_fields:
            q = Q()
            for f in self.search_fields:
                q |= Q(**{f"{f}__icontains": term})
            qs = qs.filter(q)
        return qs

    def list(self, request):
        return APIResponse.list(paginate(request, self._filtered(request), self.serializer_class))

    def retrieve(self, request, pk=None):
        obj = get_or_404(self.get_queryset(), pk=pk)
        return APIResponse.retrieve(self.serializer_class(obj, context={"request": request}).data)

    def create(self, request):
        from apps.audit import services as audit

        s = self.serializer_class(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        obj = self.perform_create(s, request)
        audit.record(request.user, f"{self.model.__name__.lower()}.created", obj, new=s.data)
        return APIResponse.created(self.serializer_class(obj, context={"request": request}).data)

    def perform_create(self, serializer, request):
        return serializer.save()

    def partial_update(self, request, pk=None):
        from apps.audit import services as audit

        obj = get_or_404(self.get_queryset(), pk=pk)
        old = self.serializer_class(obj, context={"request": request}).data
        s = self.serializer_class(
            obj, data=request.data, partial=True, context={"request": request}
        )
        s.is_valid(raise_exception=True)
        obj = s.save()
        audit.record(
            request.user, f"{self.model.__name__.lower()}.updated", obj, old=old, new=s.data
        )
        return APIResponse.updated(self.serializer_class(obj, context={"request": request}).data)

    def destroy(self, request, pk=None):
        from apps.audit import services as audit

        obj = get_or_404(self.get_queryset(), pk=pk)
        if hasattr(obj, "is_active"):
            obj.is_active = False
            obj.save(update_fields=["is_active"])
            audit.record(request.user, f"{self.model.__name__.lower()}.deactivated", obj)
            return APIResponse.deleted("Deactivated")
        audit.record(request.user, f"{self.model.__name__.lower()}.deleted", obj)
        obj.delete()
        return APIResponse.deleted()


def crud_urls(prefix, viewset, name):
    """Standard collection + detail routes for a StaffCRUDViewSet."""
    from django.urls import path

    return [
        path(
            f"{prefix}/", viewset.as_view({"get": "list", "post": "create"}), name=f"{name}-index"
        ),
        path(
            f"{prefix}/<int:pk>/",
            viewset.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
            name=f"{name}-item",
        ),
    ]


class IsoDateField(serializers.DateField):
    """YYYY-MM-DD in and out.

    The project-wide DATE_FORMAT (%Y/%m/%d) predates Mero Sahara and is kept for
    the template's own modules; the mobile/dashboard API speaks plain ISO 8601.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("format", "iso-8601")
        kwargs.setdefault("input_formats", ["iso-8601"])
        super().__init__(**kwargs)


class IsoDateModelSerializer(serializers.ModelSerializer):
    """ModelSerializer whose model DateFields use IsoDateField."""

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.DateField: IsoDateField,
    }
