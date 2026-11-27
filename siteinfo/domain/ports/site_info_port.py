from abc import ABC, abstractmethod
from typing import Any

from siteinfo.domain.entity.site_info_entity import SiteInfoEntity, UpdateSiteInfoEntity


class SiteInfoRepositoryPort(ABC):
    @abstractmethod
    def get(self) -> SiteInfoEntity:
        """Return the SiteInfo singleton, creating it with safe defaults on first access."""
        pass

    @abstractmethod
    def update(self, entity: UpdateSiteInfoEntity) -> SiteInfoEntity:
        """Update only the supplied fields on the singleton."""
        pass

    @abstractmethod
    def upload_logo(self, image_file: Any) -> SiteInfoEntity:
        """Store the uploaded logo and dispatch async EXIF-strip/resize."""
        pass

    @abstractmethod
    def upsert_asset(self, key: str, image_file: Any) -> dict[str, str]:
        """Create or replace the asset stored under `key`; return the full key->url asset map."""
        pass
