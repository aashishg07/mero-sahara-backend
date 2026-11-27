---
applyTo: "**/*.py"
---

# Backend Code Review Rules (Python)

This file defines strict review criteria for backend Python changes.

## 1) Architecture and layer boundaries
- Enforce strict dependency direction: adapter -> domain <- db/repository.
- Domain code must not import Django/DRF/ORM concerns.
- Business validation belongs in entities/usecases, not views/serializers.
- Use usecases with constructor-based dependency injection.

## 2) API contract and response conventions
- Prefer standardized API responses via APIResponse helpers; avoid raw ad-hoc response shapes.
- Verify status codes: create=201, retrieve/list/update=200, delete/no-content=204, accepted async=202.
- Validate serializer input with raise-on-invalid flow.
- Enforce pagination on list endpoints and avoid unbounded payloads.
- Check response structure stability for backward compatibility.

## 3) Exception model and error hygiene
- Require domain-specific exceptions for business failures.
- Avoid raw generic exceptions for expected domain paths.
- Verify not-found/conflict/validation/auth/authz errors map to correct HTTP families.
- Flag swallowed exceptions, bare except blocks, or leaked internals in error messages.

## 4) RBAC, authentication, and authorization
- Verify mutating/admin endpoints have explicit permission checks.
- Favor project permission decorators (single/any/all/in-scope checks) over manual ad-hoc checks.
- Ensure scoped permission checks use correct scope resolution and identifiers.
- Flag missing permission checks as BLOCK on sensitive actions.

## 5) Security and sensitive data handling
- Flag hardcoded secrets; require environment-based configuration.
- Prevent exposure of passwords/tokens/secrets/internal flags in serializers or logs.
- Flag SQL injection risk (string-interpolated SQL) and unsafe file/network input handling.
- Require generic credential failure messages to avoid account enumeration.
- Ensure production-safe auth/cookie settings and no debug leakage patterns.

## 6) Concurrency, consistency, and idempotency
- For read-then-write flows with race risk, require transactional locking (select_for_update).
- For counter/balance increments, require database-side atomic updates (F expressions).
- Require database unique constraints for true invariants (app-level checks alone are insufficient).
- Prefer get_or_create/update_or_create for upsert semantics.
- For retryable or non-idempotent operations, verify idempotency-key/task idempotency safeguards.

## 7) ORM performance and query quality
- Flag N+1 query patterns; require select_related for FK/OneToOne and prefetch_related for M2M/reverse.
- On updates to existing rows, prefer save(update_fields=[...]) when fields are known.
- Prefer exists/first/values/values_list where appropriate over exception-driven query flow.
- Avoid redundant re-fetches and query-in-loop patterns.
- Check new filter/order hot paths for indexing strategy.

## 8) Geospatial and tile/geojson rules
- For GeoJSON endpoints, use shared geojson utilities rather than hand-rolled serialization.
- For vector tiles, use shared tile utilities and correct binary response content type.
- Verify geometry field names and SRID assumptions are consistent and explicit.

## 9) Migration and deployment safety
- Flag unsafe one-step breaking migrations (rename/drop/type rewrite without phased rollout).
- Prefer add/backfill/read-switch/drop migration sequencing.
- For large-table indexes, prefer concurrent index operations when supported.
- Keep schema and data migrations separated for safer deploys.
- Data migrations should be idempotent and batched when large.

## 10) Testing bar
- Require tests for behavior changes and bug fixes.
- Ensure coverage includes success paths, error paths, and permission outcomes (401/403/404/409 where relevant).
- For concurrency-sensitive changes, expect concurrency/race tests.
- Raise severity for critical changes with insufficient tests.

## 11) Severity rubric
- BLOCK: correctness/security/data-loss/concurrency/migration-safety/critical contract or permission issues.
- WARN: significant reliability/performance/maintainability risks.
- SUGGESTION: optional improvements with low immediate risk.

## 12) No-prompt PR review defaults
- Re-check unresolved prior review comments/threads by default.
- For each unresolved thread, report: Fixed, Partially fixed, or Still open, with brief rationale.
- Output findings in strict order: BLOCK -> WARN -> SUGGESTION.
- Keep findings concrete: issue, impact, and minimal fix direction.
