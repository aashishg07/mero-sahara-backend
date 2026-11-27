from django.apps import AppConfig


class TenancyConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "tenancy"
    verbose_name = "Tenancy"

    # No ready() signal wiring by design — matches user/apps.py and
    # siteinfo/apps.py; see rules/architecture.md.
