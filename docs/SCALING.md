# Scaling Considerations

This boilerplate is tuned for correctness and clean architecture, not for a
specific traffic profile — that tuning is left to whoever forks it. The
patterns below are fine at small/medium scale but become the first things to
fix once a forked project reaches thousands of active users. Each section:
what ships today, why it breaks, what to do instead.

> **Cited by symbol, not by line.** An earlier revision of this file pointed at
> `config/settings.py:373` and friends; every one of those numbers had drifted
> by the next audit, so the references were worse than none. Grep for the
> symbol name instead.

---

## 1. Activity log grows unbounded

`create_log()` (`activity_log/services/activity_logger.py`) is called
synchronously, on the request thread, from ~39 view/usecase call sites —
`ActivityLogRepository.create` does `ActivityLog.objects.create(...)` inline
with every mutation. The table has useful indexes (`user_id`, `-created_at`,
`action+created_at`) but no partitioning, retention, or archival — it is an
append-only table that grows forever, and every write costs one request a
synchronous DB round-trip.

The row *size* matters more than the row count: `before_data` and
`current_data` are `JSONField`s holding the full serialized entity before and
after each change. A wide model means every update stores two near-complete
copies of it, so the table outgrows what its own indexes can keep fast well
before the write rate becomes the problem. Partitioning helps the reads;
narrowing what goes into those two columns is what actually bounds the growth.

`ActivityLogRepository.list_logs` also OR-matches `icontains` across
`action`/`message`/`user_username` with no trigram index on `message`
(a `TextField`) — fine at low volume, but this degrades before anything else
in the schema as row count grows, since it has no index to fall back on. See
`docs/SEARCH_AND_INDEXES.md` for the trigram pattern to apply if
message-search is actually used.

**Fork actions:**
- Move the write off the request path into a Celery task — fire-and-forget,
  tolerate eventual consistency for an audit trail.
- Decide what `before_data`/`current_data` should hold. A diff of changed
  fields, or an allow-list of columns, instead of the whole serialized entity.
- Add monthly/quarterly Postgres partitioning on `created_at`.
- Add a retention/archival job (cold storage, or delete-after-N-days per
  compliance requirements).
- If `message` search is used in production, add a `GinIndex` with
  `gin_trgm_ops` following `docs/SEARCH_AND_INDEXES.md`'s pattern (its own
  migration must call `TrigramExtension()` first).

---

## 2. Permission checks are not cached

`PermissionRepository.user_has_permission` and
`common/decorators/permission_decorator.py::_resource_in_scope` hit the
database fresh on every `@require_permission`-decorated call — despite Redis
already being configured (`CACHES` in `config/settings.py`) and already used
for geodata tiles and the `SiteInfo` singleton. At high QPS with many
permission-gated endpoints per request, this is the hottest uncached path in
the codebase.

The existing `PermissionRepository._clear_perm_cache` invalidation only clears
one Python process's in-memory attribute on the `User` object — it does nothing
for the other workers in a multi-process/multi-pod deployment, so it isn't a
foundation to build on as-is.

**Fork action:** cache resolved permission/role sets in Redis, keyed by
`user_id` (short TTL, e.g. `f"perms:{user_id}"` per the pattern already
documented in `.claude/rules/common-utils.md` → Caching Strategy), invalidated
explicitly on `assign_role_to_user`/`remove_role_from_user` rather than relying
on TTL expiry alone.

---

## 3. No persistent DB connections

`DB_CONN_MAX_AGE` defaults to `0` — every request opens a new TCP connection
and re-authenticates to Postgres. Invisible at low concurrency; at thousands of
concurrent users this connection churn becomes real, measurable overhead.

**Fork action:** set `CONN_MAX_AGE` to a positive value (e.g. 60s) for
production, and/or put PgBouncer in front of Postgres if the app server pool
is large enough that persistent per-process connections would exhaust
Postgres's own connection limit. Work out the arithmetic before raising it:
uWSGI processes × threads is the number of connections this service alone will
hold open once `CONN_MAX_AGE > 0`, and it has to fit inside Postgres's
`max_connections` alongside Celery workers and anything else on the box.

---

## 4. JWT auth hits the database every request

`CustomJWTAuthentication`/`CookieJWTAuthentication`
(`user/adapter/authentication/jwt_authentication.py`) fetch the user row
via simplejwt's `get_user()` on every authenticated request. Combined with
#2, a single request can cost 2+ uncached DB round-trips before it reaches
any business logic. Reasonable at low traffic; worth revisiting once request
volume makes that per-request cost add up (short-TTL cache of the
authenticated user, or accept the trade-off if `CONN_MAX_AGE` from #3 already
makes the round-trip cheap enough).

---

## 5. Redis is one logical database for three jobs

`CACHES["default"]["LOCATION"]`, `CELERY_BROKER_URL` and
`CELERY_RESULT_BACKEND` all default to the same `REDIS_URL`, i.e. the same
Redis **db 1**. DRF's throttle counters live in the cache too, so cache
entries, throttle buckets, queued Celery tasks and task results share one
keyspace.

That is fine until something calls `cache.clear()` — a management command, a
deploy hook, a developer in a shell — at which point queued tasks and pending
results are deleted along with the cache. Flushing the cache is a normal
operational act; losing the queue to it is not.

**Fork action:** separate the databases —
`REDIS_URL=redis://redis:6379/1` for the cache,
`CELERY_BROKER_URL=redis://redis:6379/2`,
`CELERY_RESULT_BACKEND=redis://redis:6379/3`. Both Celery settings already read
their own env var; only the defaults collide. Give the broker
`maxmemory-policy noeviction` if it moves to a dedicated instance — a broker
that evicts keys under memory pressure silently drops tasks.

---

## 6. Pagination: `links` are always null, and OFFSET is linear

Two separate problems in `common/utils/pagination.py::Paginator`.

**`links.next` / `links.previous` are hardcoded `None`.** The envelope has the
shape every client expects (and the ecosystem contract in the parent
`CLAUDE.md` advertises real URLs), but `paginate_queryset` is a static method
with no `request`, so it cannot build them. Every client therefore has to
synthesize paging from `current_page`/`total_pages` instead of following links.

**`LIMIT/OFFSET` plus an unconditional `COUNT(*)`.** Postgres walks and
discards every row before the offset, so `?page=5000` costs 5000 × `page_size`
row visits; and the `count()` on every list request is a full scan on any table
too large for an index-only count. Neither is visible at boilerplate scale;
both are the first thing to hurt on the biggest table (activity_log, then
whatever the project's own high-volume model turns out to be).

**Fork actions:**
- Thread `request` into `paginate_queryset` and emit real `next`/`previous`, or
  state in the API docs that the fields are structural placeholders. Do not
  leave clients guessing which.
- For the tables that actually get large, add keyset (cursor) pagination keyed
  on `(created_at, id)` and keep offset pagination for the admin screens that
  need to jump to an arbitrary page.
- Consider an approximate count (`reltuples` from `pg_class`, or a cached
  count) for endpoints where an exact total is decoration rather than data.

---

## 7. File uploads are synchronous, and every hop buffers them

`DOCUMENT_MAX_FILE_SIZE` defaults to 50 MB. A 60 MB upload's actual path:

```
client
 -> host nginx        client_max_body_size (samples: 100M), buffers body to disk
 -> container nginx   client_max_body_size = NGINX_MAX_BODY_SIZE, buffers again
 -> uWSGI             workers=3, harakiri=60
 -> Django            >2.5 MB spills to a TemporaryUploadedFile on disk
 -> _compute_hash()   reads the temp file end to end
 -> default_storage.save()  reads it again, PUTs it to S3/MinIO
```

Five passes over the bytes and three disk buffers before a row exists.

Two things about that worth being precise on, because both change what you
should fix:

- **A slow client does not hold a worker.** nginx buffers request bodies by
  default (the Django `location /` does not set `proxy_request_buffering off`),
  so uWSGI is only occupied once the full body has arrived. The worker is held
  for hash + bucket PUT, not for the client's upload time. With `workers=3`,
  three concurrent large uploads still stall the API.
- **`harakiri=60` is the real ceiling, not the size cap.** The hash and the PUT
  both run on that clock. A harakiri kill lands mid-`default_storage.save()`,
  which for a large file is inside a multipart upload — leaving an **orphaned
  incomplete multipart in the bucket, with no DB row, billed indefinitely.**
  Nothing reaps it. Add a bucket lifecycle rule for incomplete multipart
  uploads regardless of what else you change here; it is a leak at the shipped
  defaults.

### One number, and the guard rails derived from it

`DOCUMENT_MAX_FILE_SIZE` is the source of truth: it is enforced in
`FileDataViewSet.create` and produces this API's own JSON 413. Django enforces
nothing else on its own — `DATA_UPLOAD_MAX_MEMORY_SIZE` exempts file fields and
`FILE_UPLOAD_MAX_MEMORY_SIZE` only picks the upload handler — so that one check
is the entire policy.

nginx still needs a cap, because that check runs only *after* the body is on
disk, while nginx rejects on `Content-Length` before reading a byte. It is a
guard rail rather than a second policy: `NGINX_MAX_BODY_SIZE` is kept above the
application cap (headroom for multipart overhead — boundary, part headers,
other fields), and `config/settings.py` refuses to boot if it drops below.
Its 413 is an HTML page, so it must only ever fire on the absurd.

This previously drifted three ways at once: 500 MB in code, 100M in the host
nginx samples, and a `FILE_SIZE_LIMIT=50MB` env var nothing read. The effective
cap was 100 MB and the documented one was 500 MB.

**Fork actions:**
- Pick the cap from what the project accepts, then check it against `harakiri`
  in `deploy/uwsgi/uwsgi.prod.ini` — a cap the timeout cannot cover is not a
  cap, it is a worker kill and an orphaned object.
- Raise `client_max_body_size` in `deploy/nginx_host/*.sample` to match. That
  tier lives outside the repo, so nothing checks it for you.
- Add the incomplete-multipart lifecycle rule (above).
- **Under ~20 MB**, stop here. The remaining wins below cost a three-step
  client and bucket CORS, and buy nothing at this size.
- **20-100 MB**: hash incrementally while streaming to the bucket, in one pass,
  instead of hashing the temp file and then re-reading it. No API change, no
  CORS, still works with local storage.
- **Above ~100 MB, or S3 across a WAN**: issue a presigned PUT and let the
  client upload straight to S3/MinIO, then verify and register the object.
  This is a bigger change than it sounds — it moves MIME sniffing and size
  enforcement *after* the object exists (so: a quarantine prefix,
  delete-on-reject, and a lifecycle rule for abandoned uploads), needs a
  `pending -> ready` state on `FileData` that every read path must filter,
  needs bucket CORS for `PUT` signed against the public origin, and gives up
  today's dedup-before-transfer (`check_duplicate` currently short-circuits
  before any bytes reach the bucket). Hash from `HeadObject`'s
  `ChecksumSHA256` where the backend supports it, rather than downloading the
  object back into a Celery worker to hash it.

---

## 8. Vector tiles are generated per request

`FederalVectorTileViewSet` caches rendered tiles in Redis for
`GEODATA_VECTOR_TILE_CACHE_TIMEOUT` (default 1800s), keyed by
layer/z/x/y/filters. Every cache miss runs `ST_AsMVT` over the layer's
geometry. Federal boundaries never change, so on a map-heavy fork the cache
hit rate is high — but a cold cache after a deploy, or a client panning at a
zoom level nobody has visited, still goes to PostGIS.

**Fork actions:** put a CDN in front of the tile route (the payload is
immutable for static geometry, so a long `Cache-Control` is safe), or pre-seed
the cache for the zoom levels the UI actually uses. For a layer whose geometry
users can edit, lower the TTL and invalidate on write instead.

---

## 9. Celery runs one undifferentiated queue

Everything — `user/tasks/email.py`, `user/tasks/images.py`,
`siteinfo/tasks.py`, `document/tasks/thumbnails.py` — goes to the default
queue, worked by one worker pool. A batch of slow thumbnail jobs therefore
delays password-reset mail behind it. There is also no Celery healthcheck in
`docker-compose.yml`, so a dead worker looks exactly like an idle one: tasks
accumulate and nothing reports it.

**Fork actions:**
- Route by kind — `emails` (small, latency-sensitive) separate from `media`
  (slow, CPU-bound) — via `task_routes`, and run a worker per queue with
  `-Q`. Concurrency then follows the work: high for I/O-bound mail, near
  core-count for image processing.
- Set `task_acks_late=True` with `task_reject_on_worker_lost=True` for tasks
  that must survive a worker kill; the shipped tasks are idempotent, which is
  the precondition for it.
- Add a compose healthcheck (`celery -A config inspect ping`) and alert on
  queue depth, not just on worker liveness.

---

## 10. One database, no read/write split

`DATABASES` has a single `default` alias and there is no database router. Every
read and every write goes to the same Postgres instance. That is the right
default — a router is dead weight until there is a replica — but it means the
first replica a project adds requires touching code, not just config.

**Fork action when it comes up:** add a `DATABASE_ROUTERS` entry that sends
reads to a replica alias and everything inside `transaction.atomic()` to the
primary. Expect replication lag to surface as read-after-write bugs; the usual
fix is pinning a request to the primary after it has written, which is why this
is worth designing rather than bolting on.

---

## What's already handled — don't re-solve these

- Celery is fully wired (`config/celery.py`); email (`user/tasks/email.py`)
  and image processing (`user/tasks/images.py`) are already async, not inline
  in request handlers, and enqueued via `transaction.on_commit`.
- File storage already abstracts S3/MinIO vs local disk via `OBJECT_STORAGE` —
  no code change needed to move off local disk in production. Static files
  switch independently via `STATIC_STORAGE`.
- Rate limiting/throttling is already configured and env-overridable
  (`THROTTLE_USER`, `THROTTLE_AUTH`, `THROTTLE_EXPORT`). Note it is
  cache-backed, so #5 applies: throttle state shares Redis with the queue.
- `select_related`/`prefetch_related` usage in the permission repo is already
  deliberate — no N+1 pattern found there.
- The `SiteInfo` singleton is Redis-cached with write-through invalidation
  (`SiteInfo.save`), so per-request branding lookups are not a DB hit.

---

## Checklist

- [ ] Activity log write moved to Celery (or explicitly accepted as
      synchronous for the project's expected volume)
- [ ] `before_data`/`current_data` narrowed to a diff or an allow-list
- [ ] Activity log partitioning/retention policy decided before the table
      grows past a size where a migration on it becomes painful
- [ ] Permission/role lookups cached in Redis with explicit invalidation on
      role assignment
- [ ] `CONN_MAX_AGE` raised for production (or PgBouncer added), and the
      connection arithmetic checked against Postgres `max_connections`
- [ ] Cache, Celery broker and result backend split onto separate Redis DBs
- [ ] Pagination `links` either populated or documented as placeholders
- [ ] Keyset pagination on whichever table gets large first
- [ ] `DOCUMENT_MAX_FILE_SIZE` lowered to what the project accepts, and nginx
      / uWSGI limits reconciled with it
- [ ] Upload cap set once (`DOCUMENT_MAX_FILE_SIZE`), host nginx raised to match,
      and the cap checked against uWSGI `harakiri`
- [ ] Bucket lifecycle rule reaping incomplete multipart uploads
- [ ] Large uploads moved to presigned direct-to-S3 with async hashing
- [ ] CDN or pre-seeding in front of the tile route (map-heavy projects)
- [ ] Celery queues split by kind, worker healthcheck + queue-depth alerting
- [ ] Trigram index added to `activity_log` `message` field if message search
      is actually used in the project
