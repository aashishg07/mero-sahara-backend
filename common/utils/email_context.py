from django.utils import timezone


def get_email_branding_context():
    """
    Per-project branding injected into every transactional email.

    Reads the SiteInfo DB singleton (siteinfo app), not settings.APP_NAME
    etc. directly — this is the point of SiteInfo being DB-backed rather
    than env-only: a runtime PATCH /site-info/ would otherwise have zero
    effect on emails. SiteInfoRepository.load() guarantees non-None values (see
    siteinfo/db/repository/site_info_repo.py), which is what actually closes the bug where an
    unset branding var rendered the literal string "None" in a live email —
    settings.APP_NAME/etc. still exist, but only as one-time bootstrap
    values for the migration that seeds the SiteInfo row.

    Function-local import: common/ is imported very early (before Django's
    app registry is necessarily ready for a model import at module scope),
    so importing the siteinfo repository at the top of this module would risk a
    load-order dependency on an installed app that hasn't loaded yet.

    `current_year` is supplied here because templates render via
    render_to_string() with a plain dict: no request, so no context
    processors run and there is no ambient `now` variable. The footers used
    `{{ now|date:"Y" }}` and silently rendered an empty year.
    """
    from django.conf import settings

    from siteinfo.db.repository.site_info_repo import SiteInfoRepository

    info = SiteInfoRepository.load()

    logo_url = None
    if info.app_logo:
        raw = info.app_logo.url
        # An email has no request to build an absolute URL from (unlike the
        # API response — see siteinfo/adapter/views/site_info_viewsets.py's
        # _absolute_url) — settings.BACKEND_URL is the only base available
        # here. S3/MinIO storage already returns a fully-qualified URL, so
        # leave anything already absolute alone.
        logo_url = (
            raw if raw.startswith(("http://", "https://")) else f"{settings.BACKEND_URL}{raw}"
        )

    return {
        "app_name": info.app_name,
        "org_name": info.org_name,
        "logo_url": logo_url,
        "primary_color": info.primary_color,
        "button_color": info.button_color,
        "current_year": timezone.now().year,
    }
