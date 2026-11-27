from django.apps import AppConfig


class SiteinfoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "siteinfo"
    verbose_name = "Site Info"

    # No ready() signal wiring by design — matches user/apps.py; see
    # rules/architecture.md.
