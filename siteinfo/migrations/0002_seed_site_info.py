import os

from django.db import migrations


def seed(apps, schema_editor):
    """
    Idempotent — safe to re-run, and never clobbers an edit made through the
    API after the row exists. Reads os.environ directly (not
    django.conf.settings) so the values captured are exactly what an
    existing fork's .env already had configured, independent of whatever
    fallback logic settings.py applies on top.
    """
    SiteInfo = apps.get_model("siteinfo", "SiteInfo")
    if SiteInfo.objects.filter(pk=1).exists():
        return
    SiteInfo.objects.create(
        pk=1,
        app_name=os.environ.get("APP_NAME") or "My Project",
        org_name=os.environ.get("ORG_NAME") or "My Organization",
        app_logo_url=os.environ.get("APP_LOGO_URL") or "",
        primary_color=os.environ.get("PRIMARY_COLOR", "#0b1e51"),
        button_color=os.environ.get("BUTTON_COLOR", "#003266"),
        # True preserves current behavior for every existing fork — no fork
        # gets a surprise 404 on /auth/register/ just from upgrading.
        allow_self_signup=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("siteinfo", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, reverse_code=migrations.RunPython.noop),
    ]
