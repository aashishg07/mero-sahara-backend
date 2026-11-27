import dataclasses
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from siteinfo.domain.entity.site_info_entity import SiteInfoEntity, UpdateSiteInfoEntity
from siteinfo.domain.ports.site_info_port import SiteInfoRepositoryPort
from siteinfo.models import CACHE_KEY, CACHE_TTL, SiteInfo, SiteInfoAsset, _bootstrap_defaults
from siteinfo.tasks import process_site_info_asset, process_site_info_logo


class SiteInfoRepository(SiteInfoRepositoryPort):
    @staticmethod
    def load() -> SiteInfo:
        """Cached read of the singleton row, creating it if it is missing.

        Was SiteInfo.load(). A cache lookup plus a get_or_create is data-access
        work, and models here are schema only (rules/architecture.md), so it
        belongs in the repository. SiteInfo.save() still writes the same cache
        key, which is why the constants are shared rather than redeclared.

        The self-heal exists because migrations/0002_seed_site_info.py should
        already have seeded row 1; it guarantees no caller ever sees None
        branding, which is the bug this app was created to close.
        """
        cached = cache.get(CACHE_KEY)
        if cached is not None:
            return cached
        obj, _ = SiteInfo.objects.get_or_create(pk=1, defaults=_bootstrap_defaults())
        cache.set(CACHE_KEY, obj, CACHE_TTL)
        return obj

    def get(self) -> SiteInfoEntity:
        return self._to_entity(self.load())

    def update(self, entity: UpdateSiteInfoEntity) -> SiteInfoEntity:
        """
        Write only the fields that were actually supplied — same pattern as
        DocumentDataRepository.update / UserRepo.update_user_profile. Reads
        via load() (cache-first) then writes through the model
        instance directly, so SiteInfo.save()'s cache invalidation runs.
        """
        obj = self.load()

        update_fields: list[str] = []
        for field in dataclasses.fields(entity):
            value = getattr(entity, field.name)
            if value is not None:
                setattr(obj, field.name, value)
                update_fields.append(field.name)

        if update_fields:
            # +["updated_at"]: DateTimeStamp's auto_now field is only
            # persisted when explicitly listed in update_fields — same gotcha
            # handled the same way in DocumentDataRepository.update.
            obj.save(update_fields=update_fields + ["updated_at"])

        return self._to_entity(obj)

    def upload_logo(self, image_file: Any) -> SiteInfoEntity:
        """
        Store the raw upload immediately (so the API response and next GET
        reflect it right away) and dispatch EXIF-strip/resize to Celery —
        same split as UserRepo.save_profile_image. Dispatched after commit so
        the worker can't read a row this transaction hasn't written yet.
        """
        obj = self.load()
        obj.app_logo = image_file
        obj.save(update_fields=["app_logo", "updated_at"])
        transaction.on_commit(lambda: process_site_info_logo.delay(obj.pk))
        return self._to_entity(obj)

    def upsert_asset(self, key: str, image_file: Any) -> dict[str, str]:
        """Create or replace the asset stored under `key`; return the full key->url asset map."""
        asset, _ = SiteInfoAsset.objects.update_or_create(
            key=key, defaults={"site_info_id": 1, "file": image_file}
        )
        transaction.on_commit(lambda: process_site_info_asset.delay(asset.pk))
        return self._assets_map()

    def _assets_map(self) -> dict[str, str]:
        return {a.key: a.file.url for a in SiteInfoAsset.objects.all()}

    def _to_entity(self, obj: SiteInfo) -> SiteInfoEntity:
        return SiteInfoEntity(
            app_name=obj.app_name,
            org_name=obj.org_name,
            app_logo_url=obj.app_logo.url if obj.app_logo else "",
            primary_color=obj.primary_color,
            button_color=obj.button_color,
            allow_self_signup=obj.allow_self_signup,
            extra=obj.extra,
            assets=self._assets_map(),
            # Read straight from settings, not stored anywhere — see the
            # field's comment on SiteInfoEntity.
            scope_types=sorted(settings.RBAC_SCOPE_MODELS.keys()),
        )
