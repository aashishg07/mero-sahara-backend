"""
Dependency wiring for the siteinfo module.

Composition root: the only place that knows both a use case and its concrete
repository, plus the one settings value (ALLOW_SELF_SIGNUP) the usecase needs
but must not import directly. Keeping this out of ``siteinfo/domain/`` is
what lets the domain layer stay free of db-layer and Django imports
(rules/architecture.md).

Deliberately NOT cached at module scope, unlike user/wiring.py's
get_permission_check_usecase(). That one caches safely because it takes no
settings-derived constructor arg. This one bakes settings.ALLOW_SELF_SIGNUP
into the instance at build time — caching it would mean a later change to
that setting (e.g. pytest-django's `settings` fixture overriding it per
test, or, in principle, an env change) never takes effect for the life of
the process. Both SiteInfoUseCase and SiteInfoRepository are stateless and
cheap to construct — the only real work (SiteInfoRepository.load()) is Redis-cached
already, so there is no meaningful cost to rebuilding this on every call.
"""

from django.conf import settings

from siteinfo.db.repository.site_info_repo import SiteInfoRepository
from siteinfo.domain.usecase.site_info_usecase import SiteInfoUseCase


def get_site_info_usecase() -> SiteInfoUseCase:
    """Return a fresh SiteInfoUseCase, reading the current env override each call."""
    return SiteInfoUseCase(
        SiteInfoRepository(),
        self_signup_env_override=settings.ALLOW_SELF_SIGNUP,
    )
