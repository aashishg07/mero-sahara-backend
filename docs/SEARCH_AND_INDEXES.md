# Trigram Search and Indexes

Postgres trigram search is the default text-search tool in this boilerplate:
typo-tolerant, relevance-ranked, and backed by a GIN index. It also has three
sharp edges that have each cost real debugging time. This page is the short
version of what to do and why.

---

## 1. Every app with a trigram index must create the extension itself

`gin_trgm_ops` comes from the `pg_trgm` extension. If you declare an index like

```python
class Meta:
    indexes = [
        GinIndex(name="client_name_trgm", fields=["name"], opclasses=["gin_trgm_ops"]),
    ]
```

then that app's migration **must** create the extension before the index:

```python
import django.contrib.postgres.operations


class Migration(migrations.Migration):
    operations = [
        django.contrib.postgres.operations.TrigramExtension(),
        migrations.CreateModel(...),
        migrations.AddIndex(...),
    ]
```

### Why not rely on another app's migration?

Because it works right up until it doesn't. `user/migrations/0003_..._trgm_...`
already runs `TrigramExtension()`, so on a long-lived database the extension is
present and a second app's index builds fine. But Django is free to order
independent apps however it likes, and a database built from scratch — exactly
what `pytest --create-db` and a fresh deploy do — can apply the other app first:

```
django.db.utils.ProgrammingError: operator class "gin_trgm_ops" does not exist
for access method "gin"
```

`TrigramExtension()` issues `CREATE EXTENSION IF NOT EXISTS`, so running it from
several apps is harmless and is the Django-recommended handling for an extension
that more than one app's indexes depend on. Declare it in every app that needs
it; do not add a cross-app migration dependency just for this.

> Do **not** create the extension from a shell script or an entrypoint. A step
> like `psql -d postgres -c "CREATE EXTENSION pg_trgm"` targets the maintenance
> database, not `POSTGRES_DB`, and is a silent no-op. The migration is the only
> correct place.

---

## 2. Pick the right similarity function for the shape of the field

| Function | Compares | Use for |
|---|---|---|
| `TrigramSimilarity` | whole value ↔ whole value | single-token fields: `username`, `email`, `first_name` |
| `TrigramWordSimilarity` | query ↔ best-matching word/substring | multi-word fields: organisation names, titles, addresses |

Whole-value similarity collapses on multi-word text, because the query is a tiny
fraction of the whole string. Measured in Postgres:

```sql
SELECT similarity('nep', 'Nepal Investment Bank'),
       word_similarity('nep', 'Nepal Investment Bank');
-- 0.130434…            0.75
```

An obviously-correct match scores 0.13 under `similarity()` — below any usable
threshold — and 0.75 under `word_similarity()`.

`user_repo` uses `TrigramSimilarity` and is correct to: its three fields are all
single tokens. Copying that pattern onto a `name` column holding
"Nepal Investment Bank" is the mistake.

---

## 3. Fuzzy-match identity fields only

It is tempting to sum similarity across every searchable column. Only do that
when the columns are the *same kind of thing*. `user_repo` sums across
`username`/`email`/`first_name` — three ways of naming the same person — which
is sound.

Adding a supplementary field such as `address` to that sum is not:

```sql
SELECT word_similarity('bank', 'Baneshwor, Kathmandu');  -- 0.6
```

That is a high, entirely reproducible score from the shared `ban` trigram, and
it means searching for "bank" returns a person whose only "bank"-ish text is
their street address. The score is real; the semantics are wrong. Nobody expects
typo tolerance on an address.

Rule: fuzzy-match the fields that identify the record. Give everything else a
plain `icontains` OR at every query length.

---

## 4. Thresholds: `word_similarity` returns `float4`

Do not set the fuzzy threshold at `0.3`. Measured:

```sql
SELECT word_similarity('baneshwor', 'Nepal Investment Bank'),
       word_similarity('baneshwor', 'Standard Chartered Bank');
-- 0.300000                          0.300000
```

Two unrelated records tie at exactly 0.3 (both names end in "Bank") — and both
still pass `similarity__gt=0.3`. Postgres returns `real`/float4 (~7 significant
digits) while the filter parameter round-trips as float8: float4 `0.3` is
≈0.300000011920929, float8 `0.3` is ≈0.29999999999999999, so a value that
*displays* as 0.3 compares as greater than "the same" 0.3.

Use **≥ 0.4** for a single `word_similarity` score — comfortably above the
observed ties and below every genuine match measured (0.5 for a typo, 0.6 for a
partial name, 0.75–1.0 for a clean match).

When summing N scores the usable range shifts; `user_repo` sums three and uses
0.6. Measure against real data rather than porting a number between shapes.

---

## 5. Tier the search by query length

Trigram indexes need three characters to be useful. The established shape, in
`UserRepo._apply_search`:

```python
if search.isdigit():  # exact id
    ...
elif len(search) < 3:  # plain substring
    ...
else:  # trigram, ranked by similarity
    ...
```

Drop the numeric tier when there is no reason to search that table by id.

---

## 6. Adding an index to a table that already has rows

`migrations.AddIndex` takes an `ACCESS EXCLUSIVE` lock and holds it for the
whole build. On an empty table that is free, which is why every index in this
repo's initial migrations uses it and should keep using it — those run once, at
first `migrate`, against nothing.

It stops being free the moment the table has rows. A GIN trigram index over a
few hundred thousand rows takes long enough that every read and write on the
table blocks until it finishes. Use `AddIndexConcurrently`, which builds
without blocking writes:

```python
from django.contrib.postgres.operations import AddIndexConcurrently
from django.contrib.postgres.indexes import GinIndex
from django.db import migrations


class Migration(migrations.Migration):
    # REQUIRED: CREATE INDEX CONCURRENTLY cannot run inside a transaction, and
    # Django wraps migrations in one by default.
    atomic = False

    dependencies = [("user", "0007_roleprofile")]

    operations = [
        AddIndexConcurrently(
            model_name="userprofile",
            index=GinIndex(
                fields=["last_name"],
                name="userprofile_lastname_trgm",
                opclasses=["gin_trgm_ops"],
            ),
        ),
    ]
```

Two consequences of `atomic = False` worth knowing before you rely on it:

- The migration is **not** rolled back on failure. A concurrent build that
  fails leaves an `INVALID` index behind, which Postgres will not use and which
  must be dropped by hand (`DROP INDEX CONCURRENTLY`) before retrying. Check
  `pg_index.indisvalid` if a build was interrupted.
- Put the operation in its own migration. Anything else in the same file also
  loses transactional safety.

Rule of thumb: **> 100k rows, or any table taking live traffic → concurrent.**
Initial-schema migrations → plain `AddIndex`.

The same distinction applies to removing one: `RemoveIndex` locks, and there is
a matching `RemoveIndexConcurrently`.

---

## Checklist

- [ ] `TrigramExtension()` in *this* app's migration, before the index
- [ ] `TrigramWordSimilarity` for multi-word fields, `TrigramSimilarity` for single tokens
- [ ] Fuzzy matching limited to identity fields; supplementary fields get `icontains`
- [ ] Threshold ≥ 0.4 for a single `word_similarity`; re-measure if summing
- [ ] Short queries (< 3 chars) fall back to `icontains`
- [ ] Index exists on every field being matched (see `.claude/rules/performance.md`)
- [ ] Index on an already-populated table uses `AddIndexConcurrently` + `atomic = False`
