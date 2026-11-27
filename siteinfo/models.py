from django.core.cache import cache
from django.db import models

from common.utils import DateTimeStamp

CACHE_KEY = "siteinfo:singleton"
CACHE_TTL = 300  # seconds


def _bootstrap_defaults() -> dict:
    """
    Non-None fallbacks used only if the singleton row is ever missing when
    load() is called (self-heal — should not normally happen, since
    migrations/0002_seed_site_info.py seeds row 1 from the env-configured
    values at migrate time). Closes the bug this app exists to close: an
    unset branding var used to render the literal string "None" in a live
    email, because settings.APP_NAME etc. had no code default and weren't in
    REQUIRED_ENV_VARS. There is now no path where a branding field can be
    None.
    """
    from django.conf import settings

    return {
        "app_name": settings.APP_NAME or "My Project",
        "org_name": settings.ORG_NAME or "My Organization",
        "primary_color": settings.PRIMARY_COLOR,
        "button_color": settings.BUTTON_COLOR,
        "allow_self_signup": True,
        # app_logo has no env-var equivalent — a real file upload, not a
        # string. Deliberately absent from bootstrap defaults; the model
        # field's own null=True, blank=True is the "no logo yet" state.
    }


class SiteInfo(DateTimeStamp):
    """
    Per-project branding + a few simple runtime-editable flags, as a DB
    singleton (always pk=1) rather than env-only settings — lets a fork
    rebrand or flip self-signup without a redeploy.

    Singleton enforced structurally: save() below forces pk=1 regardless of
    how the instance was constructed, so a second row cannot be created from
    any call site (admin, API, shell, tests, a future migration) — stronger
    than a bare get_or_create(), which only holds if every caller remembers
    to pass pk=1 itself.

    Cache correctness depends on CACHES["default"] being Redis (it is, see
    config/settings.py CACHES) — shared across every gunicorn/Celery worker,
    so save()'s cache.set() invalidates everywhere at once. A fork that
    swaps to a per-process cache backend (e.g. LocMemCache for local dev)
    gets a per-process cache instead; CACHE_TTL bounds staleness there, not
    the write.
    """

    app_name = models.CharField(max_length=150)
    org_name = models.CharField(max_length=150)
    app_logo = models.ImageField(upload_to="siteinfo/logo/", null=True, blank=True)
    primary_color = models.CharField(max_length=7, default="#0b1e51")
    button_color = models.CharField(max_length=7, default="#003266")
    allow_self_signup = models.BooleanField(default=True)
    extra = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Freeform per-project scalar settings (strings/numbers/bools/small "
            "nested config) a fork can add at runtime with zero migration. "
            "Anything that needs a real file (a second logo variant, a "
            "favicon, an og:image) can't live here — JSON has no binary type — "
            "use SiteInfoAsset instead."
        ),
    )

    class Meta:
        db_table = "siteinfo_siteinfo"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.set(CACHE_KEY, self, CACHE_TTL)

    def delete(self, *args, **kwargs):
        raise NotImplementedError("SiteInfo is a singleton and cannot be deleted")

    def __str__(self):
        return self.app_name


class SiteInfoAsset(DateTimeStamp):
    """
    Narrow extension table for anything siteinfo needs that JSON can't hold —
    a real file. `extra` (above) covers scalars with zero migration; this
    covers the one case it structurally can't (favicon, og:image, a second
    logo variant, etc.) without adding another one-off ImageField to the core
    model for every new binary need a fork comes up with.

    Not a full hexagonal domain slice of its own — folded into siteinfo's
    existing usecase/repo (upload_logo/upsert_asset) rather than a second
    entity/port/repo trio, since it's this thin: one FK, one unique key,
    one file, upserted by key.
    """

    site_info = models.ForeignKey(SiteInfo, on_delete=models.CASCADE, related_name="assets")
    key = models.CharField(max_length=100, unique=True)
    file = models.ImageField(upload_to="siteinfo/assets/")

    class Meta:
        db_table = "siteinfo_siteinfoasset"

    def __str__(self):
        return self.key
