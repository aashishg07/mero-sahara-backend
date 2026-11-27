"""One contract, every detail route: `pk` captures digits only.

DRF's SimpleRouter defaults its detail-route capture to `[^/.]+`, so
`/api/v1/provinces/abc/` reached the view and the `int(pk)` every HTTP adapter
performs raised ValueError. ValueError is not handled by
custom_exception_handler (.claude/rules/exceptions.md), so a malformed path
segment answered **500** on public, unauthenticated endpoints.

Asserted here by walking the URLconf rather than per module, so a ViewSet added
later that forgets `lookup_value_regex = NUMERIC_PK` fails this test instead of
shipping the same 500. That is the whole point: the constraint has to be
structural, not something 14 files each remember.
"""

import re

import pytest
from django.urls import Resolver404, URLPattern, URLResolver, get_resolver, resolve

from common.utils import NUMERIC_PK

PK_GROUP = re.compile(r"\(\?P<pk>(?P<capture>[^)]*)\)")


def _api_patterns(resolver=None, prefix=""):
    """Yield (route_string, compiled_regex_source) for every concrete pattern."""
    resolver = resolver or get_resolver()
    for entry in resolver.url_patterns:
        if isinstance(entry, URLResolver):
            yield from _api_patterns(entry, prefix + str(entry.pattern))
        elif isinstance(entry, URLPattern):
            yield prefix + str(entry.pattern), entry.pattern.regex.pattern


def _pk_routes():
    return [
        (route, PK_GROUP.search(regex).group("capture"))
        for route, regex in _api_patterns()
        if PK_GROUP.search(regex)
    ]


def test_urlconf_has_pk_routes():
    """Guard the guard — a walk that finds nothing would pass vacuously.

    Deliberately a low floor, not the current count (25): geodata/ and tenancy/
    are documented as deletable per project, so an exact count would fail the
    fork that follows the checklist. This only needs to catch the walker
    silently matching nothing.
    """
    assert len(_pk_routes()) >= 8


@pytest.mark.parametrize("route,capture", _pk_routes(), ids=lambda v: str(v))
def test_pk_capture_is_numeric(route, capture):
    assert capture == NUMERIC_PK, (
        f"{route} captures pk as {capture!r}; set "
        f"`lookup_value_regex = NUMERIC_PK` on its ViewSet so a non-numeric "
        f"segment 404s at the URL layer instead of reaching int(pk)"
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/provinces/abc/",
        "/api/v1/districts/abc/",
        "/api/v1/municipalities/abc/",
        "/api/v1/wards/abc/",
        "/api/v1/users/abc/",
        "/api/v1/roles/abc/",
        "/api/v1/permissions/abc/",
        "/api/v1/activity-logs/abc/",
        "/api/v1/documents/abc/",
        "/api/v1/files/abc/",
        "/api/v1/organizations/abc/",
        "/api/v1/projects/abc/",
        "/api/v1/tasks/abc/",
    ],
)
def test_non_numeric_detail_path_does_not_resolve(path):
    with pytest.raises(Resolver404):
        resolve(path)


@pytest.mark.parametrize(
    "path,url_name",
    [
        ("/api/v1/provinces/1/", "province-detail"),
        ("/api/v1/users/1/", "user-detail"),
        ("/api/v1/organizations/1/", "organization-detail"),
        ("/api/v1/tasks/1/", "task-detail"),
    ],
)
def test_numeric_detail_path_still_resolves(path, url_name):
    assert resolve(path).url_name == url_name


@pytest.mark.parametrize(
    "path,url_name",
    [
        # Collection-level @action paths share a segment position with the
        # detail route. They resolved before only because SimpleRouter emits
        # them ahead of it; the numeric capture makes it unambiguous.
        ("/api/v1/users/me/", "user-me"),
        ("/api/v1/users/deleted/", "user-deleted-list"),
        ("/api/v1/provinces/lookup/", "province-lookup"),
        ("/api/v1/provinces/centroids/", "province-centroid-list"),
        ("/api/v1/user-roles/scope-users/", "user-role-scope-users"),
    ],
)
def test_collection_actions_unaffected(path, url_name):
    assert resolve(path).url_name == url_name
