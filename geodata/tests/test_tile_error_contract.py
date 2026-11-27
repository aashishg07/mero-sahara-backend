"""The vector-tile endpoint must answer errors in JSON, not in binary.

`FederalVectorTileViewSet.renderer_classes` is `BinaryRenderer` only, and
`BinaryRenderer.render` returns what it is handed untouched — right for MVT
bytes, wrong for an error body. An error dict reaching Django's HttpResponse is
iterated, so `{"message": ..., "code": ...}` was served as the literal 11 bytes
`messagecode` under `Content-Type: application/octet-stream`. Every 4xx and 5xx
on this route was unreadable by any client.

`test_vector_tile_unsupported_layer` in test_federal_apis.py asserted the status
code only, which is why this went unnoticed. These assert the body.
"""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient


def _tile_url(layer="province", z=1, x=1, y=1):
    return reverse("vector-tile", kwargs={"layer": layer, "z": z, "x": x, "y": y})


@pytest.fixture
def client():
    return APIClient()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url_kwargs,query,expected_fragment",
    [
        ({}, {"foo": "1"}, "Unsupported parameter"),
        ({}, {"limit": "abc"}, "valid positive integer"),
        ({}, {"province_id": "0"}, "valid positive integer"),
        ({"layer": "bogus"}, {}, "Unsupported layer"),
    ],
)
def test_tile_errors_are_json(client, url_kwargs, query, expected_fragment):
    response = client.get(_tile_url(**url_kwargs), query)

    assert response.status_code == 400
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    # Same {message, code} shape as every other error in the project —
    # .claude/rules/api.md. Not DRF's bare field->messages mapping.
    assert set(body) == {"message", "code"}
    assert body["code"] == 400
    assert expected_fragment in body["message"]


@pytest.mark.django_db
def test_empty_tile_is_204_with_no_body(client):
    """A 204 must carry no body.

    BinaryRenderer used to return the `None` of an empty response as-is, and
    Django's content setter coerced it with str(), so an empty tile answered
    204 with the 4-byte body `None`.
    """
    response = client.get(_tile_url())

    assert response.status_code == 204
    assert response.content == b""
