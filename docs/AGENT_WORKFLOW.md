# Agent Workflow Guide

How to use the `.claude/` ecosystem for AI-assisted backend development.

---

## Quick Reference

| What | Where | Loaded When | Purpose |
|------|-------|-------------|---------|
| `CLAUDE.md` | `.claude/CLAUDE.md` | Every conversation | Project context — stack, modules, env vars |
| Rules (11 files) | `.claude/rules/` | Every conversation | Architecture + performance + security enforcement |
| Commands (5 files) | `.claude/commands/` | On `/command` invoke | Structured workflows |
| Agents (4 files) | `.claude/agents/` | When commands read them | Specialist prompt templates |
| Memory | Auto-memory dir | Every conversation (200 lines) | Persistent knowledge across sessions |

**Token cost:** ~13,200 tokens auto-loaded per conversation (6.6% of 200k budget).

---

## The .claude/ Directory

```
.claude/
├── CLAUDE.md                      # Always loaded — project identity
│
├── rules/                         # Always loaded — every conversation
│   ├── architecture.md            # Clean architecture layers, ViewSet/Repo patterns
│   ├── performance.md             # 10 mandatory query rules, pagination, bulk ops
│   ├── rbac.md                    # Permission codes, scopes, 4 decorators
│   ├── security.md                # Auth, secrets, config validation, logging
│   ├── api.md                     # APIResponse (13 methods), Paginator (5 methods)
│   ├── exceptions.md              # 23 exception classes, domain inheritance
│   ├── geospatial.md              # GeoJSON + vector tiles + tile caching
│   ├── common-utils.md            # Charts, soft delete, celery, email branding
│   ├── testing.md                 # Unit/integration/permission test patterns
│   ├── concurrency.md             # select_for_update, F(), race condition prevention
│   └── migrations.md              # Zero-downtime migration strategy
│
├── commands/                      # On-demand — invoke with /command-name
│   ├── design-feature.md          # Full feature design (12-step workflow)
│   ├── scaffold-module.md         # Module skeleton generator
│   ├── local-review.md          # Pre-PR single-feature audit
│   ├── check-migration.md         # Migration safety review
│   └── pr-review.md               # Full PR checklist (60+ items)
│
├── agents/                        # Reference templates — read by commands
│   ├── architecture-reviewer.md   # Clean Architecture layer-violation auditor
│   ├── data-layer-auditor.md      # Schema design AND N+1/query-pattern auditor
│   ├── security-reviewer.md       # OWASP Django security audit
│   └── test-engineer.md           # Test generation patterns
│
└── memory/                        # Auto-managed persistent knowledge
    ├── MEMORY.md                  # Auto-loaded (200 line cap)
    └── decisions.md               # ADR journal (read on demand)
```

---

## Rules — Always Active

Rules auto-load into every Claude conversation. No action needed.

**What they do:** Prevent Claude from generating wrong patterns. Without rules, Claude:
- Uses `Response()` instead of `APIResponse.created()`
- Puts validation in serializers instead of entity `__post_init__`
- Misses `select_related()` on FK access (N+1)
- Uses `.save()` without `update_fields`
- Generates insecure auth flows

**When to reference them manually:** When discussing architecture decisions or reviewing why Claude made a specific choice. Rules are the "why" behind generated code.

### Rule Files by Concern

| Concern | Rule File | Key Content |
|---------|-----------|-------------|
| Code structure | `architecture.md` | Layer deps, ViewSet 4-step, entity validation, repo pattern |
| Query performance | `performance.md` | 10 mandatory rules, pagination, bulk, indexes, caching |
| Access control | `rbac.md` | Permission codes, scope hierarchy, 4 decorators |
| Security | `security.md` | Auth patterns, secrets, enumeration protection, logging |
| Response format | `api.md` | 13 APIResponse methods, 5 Paginator methods, health checks |
| Error handling | `exceptions.md` | 23 exception classes, domain inheritance, handler flow |
| Spatial data | `geospatial.md` | GeoJSON, vector tiles, tile caching, PostGIS models |
| Shared utilities | `common-utils.md` | Charts, soft delete, celery, email, activity logging |
| Testing | `testing.md` | Unit/integration/permission tests, fixtures, naming |
| Race conditions | `concurrency.md` | Row locks, F() expressions, idempotency, upserts |
| Deployments | `migrations.md` | Safe/unsafe ops, multi-step pattern, concurrent indexes |

---

## Commands — Structured Workflows

Invoke with `/command-name` in Claude Code. Each triggers a multi-step workflow.

### `/design-feature` — Design Before You Build

**When:** Starting a new feature. Before writing any code.

**What it does:** 12-step senior engineer design workflow:
1. Requirement analysis (entities, use cases, endpoints)
2. Domain design (dataclass entities, ports, usecases)
3. Database design (models, indexes, constraints)
4. Query strategy (select/prefetch plan)
5. API design (endpoints, permissions, response methods)
6. GIS check (if spatial data)
7. Chart check (if analytics)
8. Concurrency review (race conditions)
9. Security review (permissions, exposure)
10. Migration plan (zero-downtime)
11. Test plan (unit + integration)
12. Implementation order (file creation sequence)

**Example:**
```
/design-feature Create a notification system with email, in-app, and push channels
```

**Output:** Complete design document covering all 12 sections. Use as blueprint for implementation.

---

### `/scaffold-module` — Generate Module Skeleton

**When:** After design is approved. Ready to create files.

**What it does:** Creates full clean architecture directory structure with boilerplate code for every layer.

**Example:**
```
/scaffold-module notification
/scaffold-module inventory item,category --soft-delete --celery
```

**Flags:**
- `--soft-delete` — adds SoftDeleteManager + is_deleted
- `--geo` — adds GeometryField + GIST index
- `--celery` — adds task boilerplate
- `--no-model` — entity-only module (no Django model)

**Output:** Complete module skeleton:
```
notification/
├── models.py
├── domain/entity/notification_entity.py
├── domain/ports/notification_port.py
├── domain/usecase/notification_usecase.py
├── domain/error/errors.py
├── db/repository/notification_repo.py
├── adapter/serializers/notification_serializers.py
├── adapter/views/notification_viewsets.py
├── adapter/urls/notification_urls.py
├── tests/test_notification_domain.py
├── tests/test_notification_apis.py
└── ... (services/, tasks/, migrations/)
```

**Next step:** Customize entity fields, model fields, serializers, then implement business logic.

---

### `/local-review` — Pre-PR Feature Audit

**When:** Feature implemented, before creating PR. Single-module review.

**What it does:** Audits one module against all 11 rule files. Checks:
- Architecture layer violations
- Performance anti-patterns (N+1, missing update_fields)
- Security gaps (missing permissions, data exposure)
- Exception usage correctness
- Concurrency safety
- API response format compliance
- Test coverage
- Migration safety

**Example:**
```
/local-review notification
/local-review user
```

**Output:** Structured report with BLOCK/WARN/SUGGESTION findings and fix instructions.

**Use this before `/pr-review`** — catch issues at module level, fix them, then submit PR.

---

### `/check-migration` — Migration Safety Review

**When:** After `makemigrations`, before applying to staging/production.

**What it does:** Classifies every migration operation as SAFE or UNSAFE:
- Detects column renames, NOT NULL without default, type changes
- Checks index creation method (concurrent vs locking)
- Verifies FK cascade choices
- Checks data migration reversibility and batching
- Provides deployment sequence for multi-step changes

**Example:**
```
/check-migration user
/check-migration user/migrations/0005_userrole.py
/check-migration all
```

**Output:** Operation-by-operation classification with deployment order.

---

### `/pr-review` — Full PR Review

**When:** PR ready for review. Can review own PR or others'.

**What it does:** 60+ item checklist across all concerns:
- Clean architecture compliance
- Query optimization (N+1, indexes, pagination)
- Concurrency safety
- Migration safety
- Security audit
- Exception handling
- API response format
- Test coverage
- Dead code detection
- Python best practices

**Example:**
```
/pr-review https://github.com/org/repo/pull/42
/pr-review 42
/pr-review          # falls back to git diff develop...HEAD
```

**Output:** Marked checklist + issues table with severity. Posts as GitHub PR comment if URL provided.

---

## Agents — Specialist Templates

Agent files in `.claude/agents/` are **not auto-loaded**. They serve as reference prompts that commands can read when specialized depth is needed.

### When to Use Agents Directly

Use the Agent tool with these templates when you need focused specialist analysis:

| Agent | Use When |
|-------|----------|
| `architecture-reviewer.md` | Checking Clean Architecture compliance — layer violations, missing DI, business logic in ViewSets |
| `data-layer-auditor.md` | Designing complex schema, choosing indexes, planning migrations, debugging slow queries, reducing query count |
| `security-reviewer.md` | Pre-deployment security audit, handling sensitive data |
| `test-engineer.md` | Generating comprehensive test suites, improving coverage |

**How to invoke manually:**
```
Read .claude/agents/data-layer-auditor.md then analyze the user module's repository layer
```

Commands like `/design-feature` and `/local-review` implicitly draw on agent knowledge through the rules they reference.

---

## Memory — Persistent Knowledge

### MEMORY.md (auto-loaded)

Auto-loaded every conversation (200 line cap). Contains:
- Architecture decisions summary
- Key patterns and conventions
- Performance wins and gotchas
- Module structure overview

**Updates automatically** as Claude learns project patterns across sessions.

### decisions.md (on-demand)

Architectural Decision Records (ADRs). Not auto-loaded — read when you need the "why" behind a decision.

Contains ADRs for: clean architecture, exception handling, RBAC, soft delete, APIResponse, migrations, celery, PostGIS, .claude ecosystem.

---

## Typical Workflows

### New Feature (Full Cycle)

```
1. /design-feature Build inventory management with categories and stock tracking
   → Produces 12-section design document

2. Review design, adjust requirements

3. /scaffold-module inventory item,category --soft-delete
   → Creates module skeleton with all layers

4. Implement business logic (entity validation, usecase methods, repo queries)

5. /local-review inventory
   → Catches violations before PR

6. Fix any BLOCK findings

7. /check-migration inventory
   → Verifies migration safety

8. Create PR

9. /pr-review
   → Full 60+ item checklist, posts to GitHub
```

### Quick Bug Fix

```
1. Describe the bug
2. Claude reads relevant code (rules auto-loaded, knows patterns)
3. Fix applied following architecture/performance rules
4. /local-review {module}   (optional, for confidence)
5. Commit
```

### Schema Change

```
1. Describe the change needed
2. Claude designs migration following rules/migrations.md
3. /check-migration {module}
   → Verifies zero-downtime safety
4. Apply migration
```

### Code Review (Incoming PR)

```
/pr-review https://github.com/org/repo/pull/42
→ Posts structured review with inline comments on BLOCK/WARN items
```

---

## For Forked Projects

This `.claude/` ships with the template. When you fork:

1. **Update `.claude/CLAUDE.md`** — change module table, env vars, stack specifics
2. **Rules work as-is** — architecture patterns are universal to this stack
3. **Commands work as-is** — workflows are project-agnostic
4. **Agents work as-is** — specialist knowledge is stack-level
5. **Memory resets** — new project builds its own session memory

**Customize only what's project-specific.** The architecture, performance, and security rules apply to every Django + DRF + Clean Architecture project.

---

## Cost-Benefit

| What You Pay | What You Get |
|-------------|-------------|
| ~13,200 tokens/conversation (6.6%) | Every response uses correct patterns |
| 0 tokens for commands (until invoked) | Structured workflows on demand |
| 0 tokens for agents (until read) | Specialist depth when needed |

**Without rules:** Claude asks questions, generates wrong patterns, you spend tokens on corrections.
**With rules:** Claude generates production-correct code from first response.

One wrong `Response()` instead of `APIResponse.created()` costs more tokens to debug than all 11 rule files combined.
