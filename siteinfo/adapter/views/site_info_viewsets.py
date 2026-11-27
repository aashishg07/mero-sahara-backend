from rest_framework import viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.utils import APIResponse, absolute_storage_url, ensure_image_within_limit
from siteinfo.adapter.serializers.site_info_serializers import (
    SiteInfoResponseSerializer,
    UpdateSiteInfoSerializer,
)
from siteinfo.db.repository.site_info_repo import SiteInfoRepository
from siteinfo.domain.usecase.site_info_usecase import SiteInfoUseCase


class SiteInfoViewSet(viewsets.ViewSet):
    """
    Single fixed-path resource — there is exactly one SiteInfo row, so no
    `pk` in the URL. One GET serves the pre-login branding header, the
    register-link visibility check, and the admin edit form; nothing in the
    payload is sensitive, so a second authed-only GET would just duplicate it.
    """

    parser_classes = (MultiPartParser, JSONParser, FormParser)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Fresh repo/usecase per request (matches every other ViewSet in this
        # repo) — get_site_info_usecase() (used by the signup gate in
        # UserViewSet.create) is the one place that needs the shared, cached
        # wiring instance; this view doesn't need to share it.
        self.usecase = SiteInfoUseCase(SiteInfoRepository())

    def get_permissions(self):
        if self.action == "public_info":
            return [AllowAny()]
        return super().get_permissions()

    def _response_data(self, entity, request):
        data = SiteInfoResponseSerializer(entity).data
        data["app_logo_url"] = absolute_storage_url(data["app_logo_url"], request)
        data["assets"] = {k: absolute_storage_url(v, request) for k, v in data["assets"].items()}
        return data

    def public_info(self, request):
        """GET /api/v1/site-info/ — AllowAny."""
        result = self.usecase.get_public_info()
        return APIResponse.retrieve(self._response_data(result, request))

    @require_permission("siteinfo_can_update")
    def update_info(self, request):
        """
        PATCH /api/v1/site-info/ — requires siteinfo_can_update. Ordinary
        admin configuration (branding + the self-signup toggle + freeform
        `extra` scalars), grantable to a system-admin role — not
        superuser-only, per the plan's audience model (see
        local_docs/plan_v3.md).
        """
        serializer = UpdateSiteInfoSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        updated = self.usecase.update(serializer.validated_data)

        create_log(
            user=request.user,
            action="update_site_info",
            current_data=self._response_data(updated, request),
        )

        return APIResponse.updated(self._response_data(updated, request))

    @require_permission("siteinfo_can_update")
    def upload_logo(self, request):
        """
        POST /api/v1/site-info/logo/ — multipart, requires siteinfo_can_update.

        Stores the raw upload immediately and returns it as-is; EXIF-strip +
        resize happen asynchronously (see siteinfo/tasks.py), so the response
        reflects the pre-processed image for a moment — same trade-off as
        profile-photo upload elsewhere in this codebase.
        """
        image_file = request.FILES.get("file")
        if not image_file:
            return APIResponse.bad_request("file is required")
        # This path never went through SafeImageField, so until now nothing
        # capped the size of a logo at all.
        ensure_image_within_limit(image_file)

        updated = self.usecase.upload_logo(image_file)

        create_log(
            user=request.user,
            action="update_site_info_logo",
            current_data=self._response_data(updated, request),
        )

        return APIResponse.updated(self._response_data(updated, request))

    @require_permission("siteinfo_can_update")
    def upload_asset(self, request):
        """
        POST /api/v1/site-info/assets/ — multipart, body: key + file.
        Upsert-by-key: re-posting an existing key replaces that asset.
        """
        key = (request.data.get("key") or "").strip()
        image_file = request.FILES.get("file")
        if not key:
            return APIResponse.bad_request("key is required")
        if not image_file:
            return APIResponse.bad_request("file is required")
        ensure_image_within_limit(image_file)

        self.usecase.upsert_asset(key, image_file)
        updated = self.usecase.get_public_info()

        create_log(user=request.user, action="update_site_info_asset", current_data={"key": key})

        return APIResponse.updated(self._response_data(updated, request))
