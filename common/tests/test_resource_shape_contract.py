"""Every router-registered resource exposes the same verbs.

`CLAUDE.md` promises `GET/POST /api/v1/{resource}/` and
`GET/PATCH/DELETE /api/v1/{resource}/{id}/`. Two resources quietly did not:
`PATCH /api/v1/documents/{id}/` and `PATCH /api/v1/permissions/{id}/` both
answered **405**, because each viewset defined `update` (which the router maps
to PUT alone) and no `partial_update`. Nothing caught it —
`document/tests/test_document_partial_update.py` exercises the *usecase*, not
the HTTP verb.

Checked by introspecting the URLconf, so a viewset added later inherits the
same guarantee. Deliberate omissions are listed explicitly below: the point of
an allow-list is that leaving a verb out becomes a decision someone wrote down,
rather than an oversight nobody can distinguish from one.
"""

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

# url_name -> why that resource has no collection POST.
NO_CREATE = {
    "user-list": (
        "POST /users/ is unmapped on purpose: public self-registration is "
        "/auth/register/ (AllowAny) and admin creation is /users/invite/, which "
        "never sets a password. Mapping registration onto POST /users/ would "
        "have made an admin-looking collection write anonymous."
    ),
    "activity-log-list": "Audit entries are written by create_log(), never by a client.",
    "province-list": "geodata is read-only reference data.",
    "district-list": "geodata is read-only reference data.",
    "municipality-list": "geodata is read-only reference data.",
    "ward-list": "geodata is read-only reference data.",
    "province-centroid-list": "A read-only GeoJSON projection, not a writable collection.",
}


def _viewset_routes():
    """(url_name, method -> action) for every route a router generated."""
    routes = []

    def walk(resolver):
        for entry in resolver.url_patterns:
            if isinstance(entry, URLResolver):
                walk(entry)
            elif isinstance(entry, URLPattern):
                actions = getattr(entry.callback, "actions", None)
                if actions:
                    routes.append((entry.name, actions))

    walk(get_resolver())
    return routes


# The standard collection actions a router generates. Matching on these rather
# than on a "-list" url_name suffix keeps @action routes out: `user-deleted-list`
# (url_name="deleted-list") and the nested `task-list`
# (/projects/{id}/tasks/, actions task_list/task_add) are not collection routes
# and must not be held to the collection contract.
COLLECTION_ACTIONS = {"list", "create"}


def _collection_routes():
    return [
        (name, a) for name, a in _viewset_routes() if name and set(a.values()) <= COLLECTION_ACTIONS
    ]


def _detail_routes():
    return [(name, a) for name, a in _viewset_routes() if name and name.endswith("-detail")]


def test_urlconf_exposes_router_routes():
    """Guard the guard — introspection that finds nothing would pass vacuously."""
    assert len(_detail_routes()) >= 8


@pytest.mark.parametrize("url_name,actions", _detail_routes(), ids=lambda v: str(v))
def test_detail_route_accepts_patch_if_it_accepts_put(url_name, actions):
    """A PUT-only detail route means PATCH answers 405.

    Define `partial_update`; add `update` as an explicit alias if the PUT verb
    also has to keep working. Never `update` alone.
    """
    if "put" in actions:
        assert "patch" in actions, (
            f"{url_name} maps PUT to {actions['put']!r} but has no PATCH — define "
            f"partial_update. See .claude/rules/api.md."
        )


@pytest.mark.parametrize("url_name,actions", _detail_routes(), ids=lambda v: str(v))
def test_detail_route_is_readable(url_name, actions):
    assert "get" in actions, f"{url_name} has no GET"


@pytest.mark.parametrize("url_name,actions", _collection_routes(), ids=lambda v: str(v))
def test_collection_route_is_listable(url_name, actions):
    """`GET /api/v1/files/` used to 405 — create/retrieve/destroy but no list."""
    assert "get" in actions, f"{url_name} has no collection GET — define `list`"


@pytest.mark.parametrize("url_name,actions", _collection_routes(), ids=lambda v: str(v))
def test_collection_route_is_writable_or_documented(url_name, actions):
    if url_name in NO_CREATE:
        assert "post" not in actions, (
            f"{url_name} is in NO_CREATE but now has a POST; remove the exemption."
        )
        return
    assert "post" in actions, (
        f"{url_name} has no collection POST, and no NO_CREATE entry saying why"
    )
