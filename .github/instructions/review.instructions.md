---
applyTo: "**"
---

# Backend PR Review Playbook (No-Prompt Default)

Use this when reviewing pull requests with or without a prompt. Be strict, practical, and backend-focused.

## Primary Output Contract
- Output findings first, sorted by severity: BLOCK -> WARN -> SUGGESTION.
- For each finding include:
  - What is wrong and why it matters.
  - Concrete evidence from changed code.
  - Minimal actionable fix direction.
- Keep summaries short and secondary to findings.

## Mandatory No-Prompt Checks

### 1) Re-check prior unresolved comments/threads
- Re-validate each unresolved thread from previous review rounds.
- Mark each thread status explicitly:
  - Fixed: concern addressed completely.
  - Partially fixed: some risk removed but issue still present.
  - Still open: concern remains unresolved.
- If code changed around the thread context, verify for regression or incomplete fixes.

### 2) Severity model
- BLOCK: must be fixed before merge. Use for security flaws, data corruption risk, broken behavior, missing critical permissions, contract-breaking API changes, migration safety violations, or high-probability regressions.
- WARN: important issue, can merge with risk acceptance. Use for moderate reliability/performance/maintainability concerns with non-trivial impact.
- SUGGESTION: non-blocking improvements (clarity, minor optimizations, additional tests, refactor opportunities).

## Backend Review Checklist

### Architecture and layering
- Enforce clean architecture boundaries.
- Ensure business rules are in domain/usecase, not in adapters/views/serializers.
- Confirm repository ports and implementations are coherent.

### API behavior
- Validate response shape consistency and HTTP status correctness.
- Ensure validation and exception mapping produce stable API contracts.
- Check pagination for list endpoints and avoid unbounded responses.

### Security and permissions
- Verify authentication and permission decorators are correct for each endpoint.
- Check for sensitive-data leakage in serializers, logs, and error messages.
- Flag insecure coding patterns (raw SQL interpolation, unsafe file handling, missing input constraints).

### Data integrity and concurrency
- Detect read-then-write races without transaction locking where needed.
- Detect non-atomic counter/balance updates that should use database-side atomic operations.
- Ensure uniqueness/invariant guarantees are enforced at database level.
- Verify idempotency for retryable/background/non-idempotent flows where applicable.

### Performance and query hygiene
- Detect N+1 query risks and missing related-object loading.
- Detect unnecessary full-row updates and missing targeted update fields.
- Detect redundant queries and missing existence/query optimization patterns.
- Check indexes for newly introduced filter/order hot paths.

### Migrations and deployment safety
- Flag unsafe migration patterns (breaking renames/drops/type rewrites in single step).
- Prefer zero-downtime compatible migration sequences.
- Verify reversibility and batch/backfill safety for data migrations.

### Testing expectations
- Require tests for behavior changes and bug fixes.
- Ensure tests cover happy path + key error paths + permission outcomes.
- Elevate severity when critical paths change without adequate tests.

## Review Style Rules
- Prefer high-signal, specific findings over broad commentary.
- Do not include frontend-specific guidance.
- Avoid referencing local-only instruction systems or external private tooling.
- If no issues are found, explicitly state: No findings, and mention any residual risk or test gaps.
