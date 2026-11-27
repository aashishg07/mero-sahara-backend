# Backend Copilot Instructions (High Priority)

Applies to all GitHub Copilot chats and PR reviews in this repository.

## Scope
- Backend only. Ignore frontend/UI guidance unless a change directly impacts backend contracts.
- Keep all guidance self-contained in `.github` instruction files.

## Architecture & Boundaries
- Enforce clean architecture boundaries: adapter -> domain <- db/repository.
- Keep domain logic out of views/serializers/models schema; domain exceptions for business errors.
- Require constructor-based dependency injection for use cases.

## API & Security Baseline
- Use standardized API response shape and correct status codes.
- Verify authz/authn checks, RBAC decorators, and safe data exposure (no secrets/PII leakage).
- Flag unsafe patterns: hardcoded secrets, broad exception swallowing, raw SQL/string interpolation with user input.

## Data Integrity & Performance Baseline
- Catch race-condition risks (read-then-write without locking, missing atomic updates, missing unique constraints).
- Catch N+1 queries, missing `select_related`/`prefetch_related`, missing pagination, and broad `.save()` without `update_fields` for updates.

## No-Prompt PR Review Defaults
- Always re-check unresolved prior PR comments/threads and classify each as: Fixed, Partially fixed, or Still open.
- Report findings with severity labels only: BLOCK, WARN, SUGGESTION.
- Prioritize correctness, security, data integrity, and regression risk over style nits.
