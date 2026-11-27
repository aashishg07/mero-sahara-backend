"""Router lookup constraints shared by every module's ViewSets."""

# DRF's SimpleRouter defaults its detail-route capture to `[^/.]+`, so
# `/api/v1/provinces/abc/` reaches the view and the `int(pk)` every adapter
# performs raises ValueError. ValueError is not handled by
# custom_exception_handler (see .claude/rules/exceptions.md), so a malformed
# path segment became a 500 on public endpoints instead of a 404.
#
# Constraining the capture rejects it at the URL layer: no route matches, so
# Django 404s — the same answer `/api/v1/nonexistent/` already gives. That is
# preferable to translating the error in 48 view methods, and it also removes
# the latent ambiguity between a detail route and a collection-level @action
# sharing a path segment (`/users/me/` vs `/users/{pk}/`).
#
# Set `lookup_value_regex = NUMERIC_PK` on every ViewSet whose detail route
# takes an integer id. geodata's district/municipality detail routes take a CBS
# code, which is also numeric.
NUMERIC_PK = r"[0-9]+"
