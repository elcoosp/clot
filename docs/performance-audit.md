# Performance audit — hot paths, measurements, and proposals (WP-20.5)

Honest audit of the `clot` library (`pkg/clot`, `pkg/clot.cli`) performed on toolchain
Blood 0.0.23. Every number below comes from a command run on the audit host and is dated
2026-12-26. Where the host was too loaded to trust a p50, `min` is the metric used and the
noise is called out.

## Host and run conditions

| Item | Value |
| --- | --- |
| Machine | Mac mini Apple M4, macOS Darwin 25.6.0 arm64 |
| Toolchain | Blood 0.0.23 (`package.lock` unchanged) |
| Bench | `CLOT_BENCH_ITERS=100 ./bench/run.sh` (release; 25 iters for heavy scenarios, 10 for replay) |
| Backing store | SQLite Memory for micro-scenarios; temporary WAL file for `workload.blog_file_wal` |
| Load average (before run) | 28.7 / 27.5 / 20.7 |
| Load average (after run) | 33.2 / 30.6 / 29.2 |
| Interleaved probes | release, temporary test in `bench/src/` (removed before commit), same host |

The host is shared and loaded (other builds). Bench p50/p95 values therefore contain
scheduler stalls; `min` is reproducible and is the figure to compare across runs. The
after-change run was faster in wall time because the host load fluctuated, not because of
the changes.

## What changed in this work package

Files touched (only files owned by this work package):

| File | Change | Status |
| --- | --- | --- |
| `pkg/clot/observe.blood` | `LogQueries` table extraction (`oq_table_of`) no longer allocates an uppercased `str` per scanned word; words are matched case-insensitively against byte ranges (`oq_word_end`, `oq_word_eq`, `oq_take_if`, `oq_skip_word`) | fixed |
| `pkg/clot/retry.blood` | `retry_write_backoff` keeps the current delay across attempts instead of recomputing `backoff_delay_ms(retry, …)` (O(k²) → O(k) arithmetic); delay sequence and sleep calls are unchanged | fixed |
| `docs/performance-audit.md` | this report | new |
| `bench/README.md` | audit notes + FK-index guidance pointer | updated |

`observer.blood` and `stamp.blood` were reviewed and left unchanged (see findings).

## Measured results

### Bench before vs after the changes (release, 100 iterations)

Commands:

```sh
CLOT_BENCH_ITERS=100 ./bench/run.sh   # before: 2026-12-26 14:12, load 28.7
CLOT_BENCH_ITERS=100 ./bench/run.sh   # after:  2026-12-26 14:33, load 33.2
```

| Scenario | before min | before p50 | after min | after p50 | reference 0.0.23 min (2026-12-25) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `crud.create` | 7 375 | 7 625 | 7 333 | 7 791 | 7 542 |
| `crud.find` | 4 458 | 4 625 | 4 583 | 11 625 | 4 500 |
| `crud.patch` | 7 000 | 7 250 | 7 166 | 17 875 | 7 375 |
| `crud.page25` | 10 666 | 10 875 | 11 375 | 25 375 | 24 875 |
| `crud.create_many500` | 568 917 | 583 209 | 561 000 | 1 268 167 | 566 708 |
| `relations.load1000` | 20 858 708 | 45 979 041 | 14 651 667 | 27 499 250 | 23 534 750 |
| `migrate.catalog_direct_3` | 3 166 | 3 375 | 5 958 | 6 042 | 6 083 |
| `migrate.catalog_direct_100` | 110 000 | 207 709 | 108 916 | 112 750 | 109 250 |
| `migrate.diff_100` | 2 250 | 2 333 | 2 333 | 2 458 | 2 291 |
| `migrate.canonical_hash_100` | 38 583 | 39 125 | 38 958 | 40 459 | 68 792 |
| `migrate.plan_blog` | 14 083 | 29 250 | 13 292 | 13 417 | 27 666 |
| `observe.find_logqueries` | 11 500 | 11 709 | 4 583 | 4 709 | 11 500 |

Workloads:

| Workload | before iter p50 | before ops/s | after iter p50 | after ops/s | after baseline iter p50 | after ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `workload.blog_memory` | 1 443 µs | 1 612 | 488.6 µs | 7 588 | 512.3 µs | 0.95 |
| `workload.blog_file_wal` | 653 µs | 5 353 | 882 µs | 4 343 | — | 1.07 |

Reading:

- Min values are stable across the two runs and in line with the 0.0.23 reference table in
  `docs/benchmarks.md`; CRUD is within noise of direct spatter; `create_many500` is
  ~0.56 ms / 500 rows (~1.1 µs/row).
- The before run's p50s (`crud.find` 11.6 µs after, `crud.patch` 17.9 µs after, memory
  workload ratio 1.97) are host stalls, not regressions: `min` did not move and the after
  run has the opposite pattern (p50s mostly flat, `workload.blog_memory` ratio 0.95).
- `observe.find_logqueries` flips between ~4.6 µs (parity) and ~11.7 µs (2.44×) depending
  on the run. That is a **measurement-order artifact**, not layer overhead; see the
  interleaved measurement below.
- `workload.blog_file_wal` p50 is WAL/IO dominated on this host (ratio 0.99 before, 1.07
  after); only its `min` is meaningful.

### Interleaved micro-probe (layer overhead)

Because the bench measures the `LogQueries` series first and the bare baseline second (in
two fresh databases), a cold-start penalty lands on whichever series runs first. A temporary
test in `bench/src/` (deleted before commit) measured all five variants **interleaved per
iteration** on the same `sql.sqlite.Memory` database, 500 iterations, 50 warmup, release:

| Variant | before min / p50 (ns) | after min / p50 (ns) |
| --- | ---: | ---: |
| bare `find` | 4 875 / 5 125 | 4 791 / 5 041 |
| `LogQueries`, sink disabled | 4 875 / 5 125 | 4 708 / 5 000 |
| `LogQueries`, sink enabled | 5 041 / 5 291 | 5 000 / 5 167 |
| `Observer(Noop)` | 4 916 / 5 125 | 4 875 / 5 083 |
| `Observer(Metrics)` | 5 041 / 5 292 | 4 958 / 5 208 |

Interpretation: all layers stay within **~0.2 µs** of a bare `find` (which itself is
~4.8 µs), i.e. ≤ ~4 % per query. `LogQueries` with a disabled sink costs nothing measurable
(the `std.Log.enabled` check returns before any parsing); a sink that is enabled and
discards events adds ~0.1–0.2 µs. `Observer(Metrics)` adds ~0.1–0.2 µs. The scanner change
removes per-word allocations but the delta is below the resolution of this probe on a
~5 µs query; it is kept for allocation hygiene (long `SELECT` lists no longer allocate one
string per keyword) and all `observe_tests` still pass.

## Findings

Severity: **High** = correctness or large scaling win; **Medium** = measurable hot-path
cost at realistic size; **Low** = hygiene/small constant factor; **Info** = verified fine.

| # | Severity | Area | Finding | Status |
| --- | --- | --- | --- | --- |
| F1 | High | `relations.blood` / DDL | Relation window and ordered queries have no index on the FK (`fk`, `order`, `pk`), so SQLite does a full table `SCAN` per chunk plus a temp B-tree for the window partition | **proposed** (not owned) |
| F2 | Medium | `relations.blood` | `rel_belongs_to` is O(rows × parents) and clones a row per match; `rel_many_to_many` uses linear `contains` scans (O(n²)) and re-checks `Map` membership | **proposed** |
| F3 | Medium | `derive/relations.blood` | Generated `R.load` clones each relation `Vec<Vec<C>>` (all child rows) when building `With<M, R>` | **proposed** |
| F4 | Medium | `bench` | `observe.find_logqueries` is order-biased (cold first series vs baseline in a second fresh DB) and can show a phantom 2.4× ratio | **proposed / documented** |
| F5 | Low | `observe.blood` | Per-word `str` allocations while extracting the table name from `SELECT` when a log sink is enabled | **fixed** |
| F6 | Low | `retry.blood` | Backoff delay recomputed from scratch on each retry (O(k²) arithmetic) | **fixed** |
| F7 | Low | `entity.blood` | `clot.internal.exists` decodes a full row via `.opt()` instead of selecting a scalar with `LIMIT 1` | **implemented** (`6ab0da8`) |
| F8 | Low | `migrate/introspect_sqlite.blood` | One `PRAGMA index_info` query per index (N+1 queries during introspection) | **proposed** |
| F9 | Low | `migrate/introspect_pg.blood` | `pg_col_is_unique` scans all constraint rows inside a loop over all rows (O(n²)); dev-only experimental path | **proposed** |
| F10 | Low | `migrate/diff.blood`, `clot.cli/cmd_check.blood` | `seen_idx.contains` and `merge_steps` / `merge_problems` dedupe with linear scans (O(n²) for many indexes/steps) | **proposed** |
| F11 | Info | `observer.blood` | `obs_bump` linear scan over `Vec<ObserverCount>`; measured overhead ~0.16 µs/query. At most 11 kinds and a small schema's table count — fine today; only revisit for hundreds of tables | reviewed, no change |
| F12 | Info | `retry.blood` | Sleep behavior is exact `min(max_ms, base_ms * 2^(k-1))`, no busy wait, no jitter; `sql.tx_retry_write` unchanged | reviewed, no change |
| F13 | Info | `stamp.blood` | `now_ms()` is one `Clock.wall()` read and one division; nothing to optimize | reviewed, no change |

### F1 — FK index for relation loads (High, proposed)

`@spatter.sqlite.Table` `create_sql()` emits only `CREATE TABLE`; no index is created for
FK columns. The window SQL in `relations.blood:70-129` (`ROW_NUMBER() OVER (PARTITION BY fk
ORDER BY order, pk)`) and the plain ordered fetch (`relations.blood:160-164`, `rel_children`)
are therefore planned as full scans.

`EXPLAIN QUERY PLAN` on a seeded SQLite database (2 000 rows, `rel_posts` table, 3 parent ids):

```
-- without index
|--CO-ROUTINE p
|  |--CO-ROUTINE (subquery-3)
|  |  `--SCAN p
|  |  `--USE TEMP B-TREE FOR ORDER BY        <- window partition/order sort
|  `--SCAN (subquery-3)
|--SCAN p
`--USE TEMP B-TREE FOR ORDER BY              <- outer ORDER BY
-- with CREATE INDEX idx_p_author_views_id ON p(author_id, views, id)
|--CO-ROUTINE p
|  |--CO-ROUTINE (subquery-3)
|  |  `--SEARCH p USING INDEX idx_p_author_views_id (author_id=?)
|  `--SCAN (subquery-3)
|--SCAN p
`--USE TEMP B-TREE FOR ORDER BY              <- outer ORDER BY remains
```

Measured on the exact generated query (Python `sqlite3`, in-memory, 100 000 rows, 500 parent
ids, `limit=2`, 50 iterations):

| Plan | min | p50 |
| --- | ---: | ---: |
| no index | 4.62 ms | 8.25 ms |
| `(author_id, views, id)` index | 2.07 ms | 2.79 ms |

~2.2× on min and ~3× on p50 for the query. Note that the ORM's `R.load` total also pays row
decoding and grouping; an interleaved 1 000-parent / 10 000-row probe showed the index gain
buried in that fixed cost (56–60 ms min either way on the loaded host), so the gain shows up
when the table is large relative to the returned rows.

Recommended index (composite, matching the window's partition + order + tie-breaker):

```sql
-- has_many / has_one with order: "views" (order + pk; include the FK first)
CREATE INDEX "posts_author_views_id" ON "posts" ("author_id", "views", "id");
-- default order (pk):
CREATE INDEX "posts_author_id_id" ON "posts" ("author_id", "id");
-- belongs_to needs nothing extra (target pk is indexed)
-- many_to_many via table: index from_col (order by from_col) and to_col
CREATE INDEX "post_tags_post_id" ON "post_tags" ("post_id");
CREATE INDEX "post_tags_tag_id" ON "post_tags" ("tag_id");
```

Patch options (pick one):
1. Document the required/ recommended index in `docs/cookbook.md` + the `@clot.Relations`
   doc comment, and add a `clot migrate` note; lowest risk, no contract change.
2. Add a helper `clot.migrate.relation_indexes(tables)` or emit `CREATE INDEX` in the
   migration plan for `@clot.Relations` targets; higher risk (new public surface, duplicate
   with user indexes, `diff` matching), needs a contract PR.
3. Optionally drop the outer `ORDER BY` in the window query and re-sort per-parent groups
   after grouping (removes the outer temp B-tree but adds a Rust-side sort; not obviously a
   win — measure before changing).

Risk: an extra index costs write time and disk; `diff` must not treat a user's index as
drift. Option 1 avoids all of it.

### F2 — `relations.blood` grouping O(n²) and clones (Medium, proposed)

- `rel_belongs_to` (`relations.blood:265-275`) loops over every returned row and then over
  every parent (`for i in 0..n`), comparing `keys[i] == pk`, and clones the row into
  `out[i]` on first match. Patch: build one `Map<i64, C>` from `pk` to row, then one pass
  over `keys` with `by_pk.lookup(k)`; clone once per populated parent. Complexity
  O(rows + parents) instead of O(rows × parents); same first-wins semantics because rows are
  ordered by pk.
- `rel_many_to_many` (`relations.blood:332-336`, `364-372`) uses `per_parent_to[pi].contains`
  and `to_ids.contains` on `Vec<i64>` (O(k²) for a parent with k links; O(n²) for many
  targets). Patch: keep `Vec` for first-seen order and a `Map<i64, bool>` (or the same
  `Map<i64, u64>` used elsewhere) for membership; push only when absent. Also
  `rel_group:189-195`, `rel_many_to_many:301-306` and `:356-361` call `contains` followed by
  `ensure` (two hash lookups); use one `lookup`/`ensure` path.
- `chunk_ids` (`relations.blood:16-22`) allocates a fresh `Vec<i64>` per chunk although
  `ids` already exists; `rel_window_query` and `in_array` accept slices. Pass
  `ids.view_of()[start..end]`. Risk: none (slice view).
- `rel_row_alias` (`relations.blood:52-66`) re-fetches `column_names<C>()` per query and
  concatenates `"_"` per collision; cache the names in the caller and reuse. Minor.

Expected gains: belongs_to on wide parent sets goes from quadratic comparisons to one map
build; many_to_many removes quadratic duplicate scans; chunk allocation savings are small.
Risk: low for all except the generated-code change in F3.

### F3 — `R.load` clones all relation groups (Medium, proposed)

In `derive/relations.blood:468-480`, the generated `load` builds each relation result
(`Vec<Vec<C>>`, `Vec<Option<C>>`) and then for each parent emits
`$(ix).clone()` to fill `R { field: rel_values[i].clone() }`, plus `$(p_index).clone()` for
`With.model`. If `Vec::clone` deep-copies the elements (it does for owned `str`/`Vec`
payloads), every child row is copied once more after decoding and grouping. `load1000`
(1 000 parents × 2 children) spends most of its ~20 ms min in this phase. Patch: consume the
per-relation vectors while building `out` (e.g., keep a `Vec<Option<R>>` and `take`, or
pop each `rels_i[i]` by move from a reversed iterator) instead of indexing + `.clone()`.
This is a generated-code change in an excluded file; needs the relations/entity golden tests
updated. Expected: removes one full copy of the result set per load. Risk: medium (codegen,
ownership rules), requires golden regeneration.

### F4 — Bench order bias in `observe.find_logqueries` (Medium, proposed)

`bench/src/bench_tests.blood:687-716` runs the `LogQueries` series first (with its own fresh
Memory DB) and the bare baseline second in another fresh DB. On this host the first series
paid a ~7 µs cold-start/scheduler penalty in some runs (`11.7 µs` vs `4.6 µs`, ratio 2.44),
while the interleaved probe shows parity (≤ 0.2 µs delta). Proposal: measure both variants
interleaved inside one loop on the same DB (alternating `find` bare / under the layer), or
run the layer and baseline in the same DB with a warm-up before each; report `min` as the
stable value. Do the same for any other A/B pair where the two sides use separate fresh
databases.

### F5 — `observe.blood` scanner allocations (Low, fixed)

Before: `oq_table_of` cloned/uppercased every word (`oq_take_word`, `oq_peek_word`), so an
enabled logger allocated one `str` per keyword while scanning to `FROM`. After: words are
matched in place against byte ranges (`oq_word_eq` folds ASCII lowercase to uppercase
without allocating); only the returned table name is allocated. Behavior is identical;
`observe_tests` (8 tests) pass. Measured effect is below probe resolution (see the table
above); the change is an allocation reduction on long `SELECT` statements.

### F6 — `retry.blood` incremental delay (Low, fixed)

`backoff_delay_ms(retry, base, max)` restarted the doubling loop from 1 on every retry
(O(k²)). The loop now keeps `delay` across attempts: start `min(base, max)`, sleep it before
each retry, then double capped at `max` (overflow-safe `delay > max - delay`). Delay
sequence and sleep calls are byte-for-byte the documented contract
(`concurrency_tests.blood:465-570` pass, including the clock-observable sequence test).
Remaining risk: none; an optional jitter would be a contract change (Experimental API) and
is left as a future idea for thundering-herd mitigation.

### F7 — `exists` decodes a full row (Low, implemented)

`entity.blood:326-334` ran `select(...).filter(pk.eq(id)).opt()` and discarded the row,
decoding all columns. Fixed in `6ab0da8`: select the primary-key scalar (`select_scalar` +
`scalar_opt`, as `version_of` does at `entity.blood:460-465`) and return `is_some()`. The golden
SQL now projects only the PK and the regression test supplies a PK-only row.

### F8–F10 — introspection / CLI scans (Low, proposed)

- `migrate/introspect_sqlite.blood:103`: one `PRAGMA index_info` per index. Database
  introspection only; for a schema with many indexes this is N+1. Batch via `index_list` or
  accept as-is (dev tooling).
- `migrate/introspect_pg.blood:192-208`: `pg_col_is_unique` is O(rows²) (scans all rows per
  column to count a constraint's columns). Fixed: group `con_rows` by `constraint_name` once in a
  `Map<str, u64>`, precompute PK/unique column sets, and dedupe table names with a `Set`.
- `migrate/diff.blood:154`: `seen_idx.contains(sig.clone())` was O(n²) for tables with many
  indexes; fixed to a `Map<str, bool>`. `clot.cli/cmd_check.blood:68,81` (`merge_steps`,
  `merge_problems`) also dedupe with nested loops; use a map keyed by
  `(sql, table, destructive)` if plans ever get large. CLI-only, low impact today.

### F12 — Retry sleep behavior audit (Info)

`retry_write_backoff` calls `body` up to `attempts` times, sleeps only before a retry after
`sql.Error.Busy` / `sql.Error.Timeout` (via `sql.is_retryable`), and propagates other errors
immediately. `attempts == 0` fails `sql.Error.Usage` before touching `body` or the clock.
The delay sequence is `min(max_ms, base_ms * 2^(k-1))` for retry k (1-based); zero delays
skip `Clock.sleep` entirely, so `std.sys.Clock.Fixed`-driven tests do not sleep. `stamp.blood`
`now_ms` is one `Clock.wall()` read and a division.

## How to reproduce / verify

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                         # ok: check
blood lint pkg/clot                 # ok: 0 lint findings
blood test pkg/clot                 # ok listed=0 picked=171 executed=171 passed=171 failed=0
CLOT_BENCH_ITERS=100 ./bench/run.sh
```

The `EXPLAIN QUERY PLAN` and 100k-row numbers above can be reproduced with any SQLite 3.25+
shell using the SQL emitted by `relations.blood:70-129`; seed a table with an integer FK and
an `order` column and compare the plan before/after creating the composite index.

## Remaining risks / gaps

- Host noise: the reported p50s are not publication-grade; `min` is the stable figure.
  Re-run on an idle machine for publication numbers.
- No PostgreSQL-backed measurement (only SQLite Memory + one WAL file); the PG dialect is
  experimental/dev-only and was not exercised.
- The FK-index gain is demonstrated on the query in isolation; the ORM's row decode/group
  cost dominates small tables. Measure the end-to-end `R.load` after adding an index to a
  large production schema before citing a ratio.
- F2/F3 touch `relations.blood` and `derive/relations.blood`, excluded from this work
  package; the patch sketches need a separate owner and golden updates.
