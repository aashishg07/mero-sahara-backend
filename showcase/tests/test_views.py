"""The showcase module had no tests at all, and was not in pytest testpaths.

Four public, unauthenticated routes went uncovered: the landing page, the sample
payload, the markdown doc server and the email-template previews. The one that
matters is `MarkdownDocView` — it takes a client-supplied path and reads it off
disk, so its containment check is the only thing standing between
`/docs/<anything>` and the filesystem. That check is correct today; these tests
are what keep it correct.

`docs/NEW_PROJECT_CHECKLIST.md` §2 covers the separate question of whether a
fork should serve these routes at all.
"""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient


@pytest.fixture
def client():
    return APIClient()


class TestMarkdownDocView:
    """Only README.md / SETUP.md at the root, and *.md inside docs/."""

    @pytest.mark.parametrize("path", ["README.md", "SETUP.md", "docs/ARCHITECTURE.md"])
    def test_allowed_documents_are_served(self, client, path):
        response = client.get(f"/docs/{path}")

        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/html")

    @pytest.mark.parametrize(
        "path",
        [
            # Traversal, in the two shapes that actually reach the view.
            "docs/../config/settings.py",
            "docs/../../etc/passwd",
            "docs/../.env",
            # Right directory, wrong extension.
            "docs/../config/settings.py.md",
            # Root, but not one of the two allowed files.
            ".env",
            "manage.py",
            "docker-compose.yml",
            # Inside docs/ but not markdown.
            "docs/nonexistent.md",
        ],
    )
    def test_everything_else_is_404(self, client, path):
        assert client.get(f"/docs/{path}").status_code == 404

    def test_secrets_never_leak_through_a_permitted_prefix(self, client):
        """A resolvable path that escapes `docs/` must not be read.

        `.resolve()` collapses the `..` before the containment check, so a path
        that *exists* but sits outside the allowed root still 404s — the check is
        on where the file ends up, not on how the string looked.
        """
        response = client.get("/docs/docs/../.env")

        assert response.status_code == 404
        assert b"SECRET_KEY" not in response.content


class TestSamplePayload:
    def test_returns_every_section_by_default(self, client):
        response = client.get(reverse("project-sample"))

        assert response.status_code == 200
        assert set(response.data) >= {
            "stats",
            "emissions_trend",
            "top_organizations",
            "sector_allocations",
            "rankings",
            "revenue",
        }

    def test_filter_returns_only_that_section(self, client):
        response = client.get(reverse("project-sample"), {"dashboard_type": "stats"})

        assert response.status_code == 200
        # A bare list, not the pagination envelope — see the view's docstring.
        assert isinstance(response.data, list)
        assert response.data[0]["label"] == "Programmes"

    def test_unknown_filter_falls_back_to_everything(self, client):
        response = client.get(reverse("project-sample"), {"dashboard_type": "nope"})

        assert response.status_code == 200
        assert "stats" in response.data

    def test_is_public(self, client):
        """AllowAny — a fork's first frontend screen calls this before login."""
        assert client.get(reverse("project-sample")).status_code == 200


@pytest.mark.django_db
class TestLandingAndEmailPreviews:
    def test_landing_page_renders(self, client):
        response = client.get("/")

        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/html")

    @pytest.mark.parametrize(
        "template_key", ["account-activation", "password-reset", "account-invite"]
    )
    def test_each_previewable_template_renders(self, client, template_key):
        """Renders with real SiteInfo branding and fabricated sample data."""
        response = client.get(
            reverse("email-template-preview", kwargs={"template_key": template_key})
        )

        assert response.status_code == 200

    def test_unknown_template_key_is_404(self, client):
        """The key is looked up in a fixed allow-list, never used as a path."""
        response = client.get(
            reverse("email-template-preview", kwargs={"template_key": "no-such-template"})
        )

        assert response.status_code == 404

    def test_a_template_path_cannot_be_smuggled_through_the_key(self, client):
        """Two independent guards, so assert against the raw path.

        The route captures `[^/]+`, so a key containing a slash never reaches the
        view (reverse() cannot even build such a URL). Anything that does reach
        it is looked up in EMAIL_TEMPLATE_SAMPLES rather than interpolated into a
        template path.
        """
        assert client.get("/showcase/emails/..%2F..%2Fabout/").status_code == 404
        assert client.get("/showcase/emails/../../about/").status_code == 404
