from typing import Any

from siteinfo.domain.entity.site_info_entity import SiteInfoEntity, UpdateSiteInfoEntity
from siteinfo.domain.ports.site_info_port import SiteInfoRepositoryPort


class SiteInfoUseCase:
    """
    Business logic for the SiteInfo singleton. NO framework dependencies
    allowed here — depends on the port, not the concrete repository.
    """

    def __init__(self, repo: SiteInfoRepositoryPort, self_signup_env_override: bool | None = None):
        """
        Args:
            repo: Implementation of SiteInfoRepositoryPort
            self_signup_env_override: The deployment-level ALLOW_SELF_SIGNUP
                setting — None (unset, no opinion), or False (hard-off the
                DB flag cannot override). Passed in from wiring.py rather
                than read from django.conf.settings here, matching how
                AuthUserUseCase receives base_reset_url etc. — usecases take
                config as constructor args, they don't import settings.
        """
        self.repo = repo
        self.self_signup_env_override = self_signup_env_override

    def get_public_info(self) -> SiteInfoEntity:
        """Full current SiteInfo — safe to expose publicly, nothing sensitive in it."""
        return self.repo.get()

    def is_self_signup_enabled(self) -> bool:
        """Whether POST /auth/register/ should accept new registrations."""
        if self.self_signup_env_override is False:
            return False
        return self.repo.get().allow_self_signup

    def update(self, entity: UpdateSiteInfoEntity) -> SiteInfoEntity:
        return self.repo.update(entity)

    def upload_logo(self, image_file: Any) -> SiteInfoEntity:
        return self.repo.upload_logo(image_file)

    def upsert_asset(self, key: str, image_file: Any) -> dict[str, str]:
        return self.repo.upsert_asset(key, image_file)
