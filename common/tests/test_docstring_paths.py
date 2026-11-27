"""Every endpoint path written in a ViewSet docstring must actually resolve.

Commit 6203b1e moved every module onto a DRF router and updated `docs/`. It did
not update the docstrings, so 38 of them went on documenting paths that 404 —
`/api/v1/roles/roles-list/`, `/api/v1/organizations/organization-detail/{id}/`,
the whole singular `/api/v1/user/...` family. drf-yasg reads these docstrings
into the generated schema, so a stale one misinforms both the next reader and
every client generated from the schema.

Hand-fixing that is a one-off; this makes it stay fixed. Nothing else in the
repo guards prose against the URLconf.

Scope is deliberately narrow — ViewSet modules and `admin.py`, the places whose
whole job is to describe HTTP routes. Generic templates elsewhere
(`common/utils/lookup.py`'s `/api/v1/{resource}/lookup/`) are documentation of a
convention, not of a route, and are not checked.
"""

import pathlib
import re

import pytest
from django.urls import Resolver404, resolve

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

# Grab paths out of comments and docstrings alike; both mislead equally.
PATH_RE = re.compile(r"/api/v1/[A-Za-z0-9\-_/{}<>:?&=.]*")

# Placeholders authors actually write, mapped to something resolvable.
PLACEHOLDERS = {
    "{id}": "1",
    "{pk}": "1",
    "{user_id}": "1",
    "{project_id}": "1",
    "{role_id}": "1",
    "{permission_id}": "1",
    "<id>": "1",
}


def _source_files():
    files = sorted(REPO_ROOT.glob("*/adapter/views/*.py"))
    files += sorted(REPO_ROOT.glob("*/admin.py"))
    return [f for f in files if f.name != "__init__.py"]


def _normalise(raw: str) -> str | None:
    """Turn a documented path into something resolve() can be handed."""
    path = raw.split("?")[0].rstrip("`.,;)\"'")
    for placeholder, value in PLACEHOLDERS.items():
        path = path.replace(placeholder, value)
    # An unresolved placeholder means the docstring uses a name this test does
    # not know; skip rather than fail on a naming difference.
    if "{" in path or "<" in path:
        return None
    if not path.endswith("/"):
        path += "/"
    return path


def _documented_paths():
    found = []
    for file in _source_files():
        for lineno, line in enumerate(file.read_text().splitlines(), start=1):
            for match in PATH_RE.findall(line):
                path = _normalise(match)
                if path:
                    rel = file.relative_to(REPO_ROOT)
                    found.append((f"{rel}:{lineno}", path))
    return found


def test_docstrings_document_some_paths():
    """Guard the guard — a scan that finds nothing would pass vacuously."""
    assert len(_documented_paths()) >= 20


@pytest.mark.parametrize("location,path", _documented_paths(), ids=lambda v: str(v))
def test_documented_path_resolves(location, path):
    try:
        resolve(path)
    except Resolver404:
        pytest.fail(
            f"{location} documents {path}, which no route matches. "
            f"Update the docstring to the path the router actually publishes."
        )
