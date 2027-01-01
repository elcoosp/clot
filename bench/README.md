# Bench

Publishable, reproducible Blood benchmark: CRUD/relations/migrations/observability, a realistic
blog + stock-transaction **workload** (in-memory and file-backed WAL) with an equivalent hand-written
spatter/raw-SQL baseline, warmup + N iterations, per-op min / p50 / p95 / max, total wall time +
ops/sec, and `bench/results.json`.
The human-readable report with the latest run's numbers is [`docs/benchmarks.md`](../docs/benchmarks.md).

## Running

```sh
./bench/run.sh              # release, 200 iterations (default)
./bench/run.sh --quick      # release, 20 iterations (~1 s), for CI / fast iterations
./bench/run.sh --dev        # unoptimized variants, indicative only
./bench/quiet.sh            # load < 8 guard, 5 samples per scenario (for the 03:00 quiet window)
CLOT_BENCH_ITERS=500 ./bench/run.sh   # custom N
```

`run.sh` exports `CLOT_BENCH_MODE`, `CLOT_BENCH_OS`, `CLOT_BENCH_ARCH`, `CLOT_BENCH_CPU`
(`uname`, `sysctl machdep.cpu.brand_string`) and `CLOT_BENCH_BLOOD_VERSION` (parsed from
`workspace.blood`), then runs `blood test bench --release --show-output`. It also defaults
`BLOOD_TEST_TIMEOUT_MS` to 600000 so a full 200-iteration run does not hit the test runner's
30 s default on a loaded host. Without `run.sh`, `blood test bench --release --show-output` also
works, but the environment fields are `unknown`.

The single test `bench/src/bench_tests.blood` (package `bench`, release) writes
`bench/results.json` and prints the table. The full release run (200 iterations) takes ~5 s of
test time (compilation included ~15 s on a Mac mini M4); the benchmark is not run by the main CI
(`blood test ... bench` stays in the job; `--quick` mode is recommended for a dedicated bench job).

## Scenarios and baselines

Each scenario has its own fresh `sql.sqlite.Memory` database, a 5-iteration warmup (not
recorded), unique ids/emails (no reset), and times one operation per sample
with `std.sys.Clock.now()` (monotonic ns). p95 = nearest rank (`ceil(0.95 * n)`).

| Scenario | clot measurement | Blood baseline |
| --- | --- | --- |
| `crud.create` | `T.create(.{ ... })` | `spatter.insert(T.table()).values(.{ ... }).returning_one()` |
| `crud.find` | `T.find(id)` | `spatter.select(T.table()).filter(pk.eq(id)).opt()`; `baseline_1` = `sql.query_opt` (raw SELECT) |
| `crud.patch` | `T.patch(id, .{ name: .Set(...) })` | `spatter.update(T.table()).set(...).filter(pk.eq(id)).returning_one()` |
| `crud.page25` | `T.page(.None, 25)` (1000 seeded rows) | `spatter.select(...).order(pk.asc()).limit(26).all()` |
| `crud.create_many500` | `T.create_many(500 rows)` | `spatter.insert(...).values_many(...).returning_rows()` |
| `relations.load1000` | `R.load(1000 parents)` (`has_many`, 2 posts/parent) | N+1: 1 SELECT per parent (1000 queries) |
| `migrate.catalog_direct_3` / `_100` | `model_catalog_direct` + `canonical` + `hash` | SQLite replay of `model_catalog` + `canonical` + `hash` |
| `migrate.diff_100` | `diff(tables, cat, cat, [])` (empty plan) | — (no equivalent baseline) |
| `migrate.canonical_hash_100` | `canonical(cat)` + `hash(cat)` | `canonical(cat)` alone |
| `migrate.plan_blog` | `clot.migrate.plan(6 tables, Sqlite)` on an empty DB (6 CREATE steps) | — |
| `observe.find_logqueries` | `find` within `clot.LogQueries` + silent sink | `find` without the layer |

### Realistic workloads

`workload.blog_memory` (SQLite Memory) and `workload.blog_file_wal` (temporary file via
`sql.sqlite.Open`: WAL, `synchronous=NORMAL`) each time **one app-shaped loop per iteration** on
their own database (the ORM and the baseline each get a fresh DB). One iteration performs 9 named
operations against a small blog + inventory schema (`wl_users`, `wl_posts`, `wl_tags`,
`wl_post_tags`, `wl_products`, `wl_stock_moves`):

1. `create_user` — `WlUser.create` (timestamps + version `0`)
2. `create_posts` — 5 × `WlPost.create`
3. `tag_posts` — 3 × `WlTag.upsert` + 10 × `WlPostTag.create`
4. `load_relations` — `WlUserRels.load` (has_many) + `WlPostRels.load` (belongs_to + many_to_many)
5. `paginate` — `WlPost.page(None, 10)` (keyset)
6. `patch_post` — `WlPost.patch` (one title column + `updated_at`)
7. `upsert_user` — `WlUser.upsert` on unique `email`
8. `soft_delete_restore` — `WlPost.soft_delete` + `WlPost.restore`
9. `stock_tx` — `sql.tx` with `WlProduct.find_or_fail_in`, `patch_in` (−1 stock), `WlStockMove.create_in`

The baseline performs the same 9 operations with the same schema, statement count and semantics
using public `spatter` builders and raw `sql.exec` where the ORM emits specific SQL
(`soft_delete`/`restore`, upsert `ON CONFLICT`). Its relation load is hand-batched (the same 4
queries as the loader), so it is an optimistic "expert hand-written" baseline; the naive N+1
cost is measured separately by `relations.load1000`.

Per operation the report gives min / p50 / p95 / max ns; per workload it gives total ops, total
wall time (sum of the measured iterations), ops/sec, per-iteration min / p50 / p95 / max, and the
p50 ratio ORM / baseline. `ops_per_sec` counts the 9 named operations (not individual statements).
Iterations: `CLOT_BENCH_ITERS` for `workload.blog_memory`; heavy count (1/4, min 10 and ≤ N) for
`workload.blog_file_wal`. The file-backed workload is dominated by WAL/disk stalls on a loaded
host: use `min` for a stable lower bound and treat its p50/ratio with caution (see
`docs/benchmarks.md`).

Iterations: `CLOT_BENCH_ITERS` (default 200) for lightweight scenarios; 1/4 (min 10 and ≤ N) for
`crud.create_many500`, `relations.load1000` and `workload.blog_file_wal`; 10 iterations for the
100-table replay baseline (it opens a Memory database per iteration). Non-regression caps apply to
the p50s (`migrate.catalog_direct_100`, `migrate.diff_100`, `migrate.plan_blog`, `crud.create`).

## `bench/results.json` format

```json
{
  "env": {
    "blood_version": "0.0.23", "date": "2026-12-24", "mode": "release",
    "os": "Darwin 25.6.0", "arch": "arm64", "cpu": "Apple M4",
    "iterations_default": 200, "warmup": 5,
    "heavy_iterations": 50, "warmup_heavy": 5,
    "backing_store": "sqlite.Memory", "threads": 1
  },
  "scenarios": {
    "crud.create": {
      "iterations": 200, "min_ns": 9084, "p50_ns": 9334, "p95_ns": 9792, "max_ns": 29708,
      "baseline_0_name": "spatter.insert.returning_one",
      "baseline_0_iterations": 200,
      "baseline_0_min_ns": 8900, "baseline_0_p50_ns": 9167,
      "baseline_0_p95_ns": 9500, "baseline_0_max_ns": 12000,
      "baseline_0_ratio_p50_x100": 102
    }
  },
  "workloads": {
    "workload.blog_memory": {
      "iterations": 100, "warmup": 5, "ops_per_iteration": 9, "total_ops": 900,
      "total_ns": 233238960, "ops_per_sec": 3858,
      "iter_min_ns": 430333, "iter_p50_ns": 488500, "iter_p95_ns": 17473083,
      "iter_max_ns": 50118041, "backing_store": "sqlite.Memory",
      "baseline_name": "hand_written_spatter_sql",
      "baseline_total_ops": 900, "baseline_total_ns": 282630125,
      "baseline_ops_per_sec": 3184, "baseline_iter_min_ns": 0,
      "baseline_iter_p50_ns": 508125, "baseline_iter_p95_ns": 0,
      "baseline_iter_max_ns": 0, "ratio_p50_x100": 96,
      "ops": {
        "create_user": {
          "iterations": 100, "min_ns": 14667, "p50_ns": 15292, "p95_ns": 47375,
          "max_ns": 56916, "baseline_p50_ns": 16042, "baseline_p95_ns": 51750,
          "ratio_p50_x100": 95
        }
      }
    }
  }
}
```

`baseline_<j>_ratio_p50_x100` is the scenario p50 / baseline p50 ratio in hundredths (102 = 1.02).
Scenario names and keys are stable; a scenario without a baseline has no `baseline_*`
keys. `workloads.<name>` carries the per-workload totals (`total_ns` = sum of the measured
iterations, `ops_per_sec` = `total_ops * 1e9 / total_ns`, per-iteration percentiles) and an `ops`
object with one entry per loop step (same stat keys plus `baseline_p50_ns`, `baseline_p95_ns`,
`ratio_p50_x100`). `env.file_backing_store` names the file-backed engine used by
`workload.blog_file_wal`. `env.os/arch/cpu` come from the variables injected by `run.sh` (Blood 0.0.23
does not expose `uname`); without `run.sh` they are `unknown`.

## Performance audit notes (WP-20.5)

See [`docs/performance-audit.md`](../docs/performance-audit.md) for the full audit.

- **Use `min` on loaded hosts.** On a shared machine the p50/p95 carry scheduler stalls; an
  immediate re-run can show 2–4× p50 inflation with unchanged `min`.
- **`observe.find_logqueries` is now interleaved**: both variants run alternately on the
  same fresh database (per-iteration ABBA), so a ~7 µs cold-start penalty can no longer look
  like a 2.4× layer cost. Keep interleaving A/B on the same database for future scenarios.
- **Relation loads need an FK index.** `create_table_sql()` emits no index, so the window
  query (`ROW_NUMBER() OVER (PARTITION BY fk ORDER BY order, pk)`) scans the target table.
  For `has_many`/`has_one`, create a composite index `(fk, order, pk)` (default order:
  `(fk, pk)`); for a `many_to_many` via table, index `from_col` and `to_col`. On a 100k-row
  SQLite table the index cuts the generated query from ~4.6 ms to ~2.1 ms min (plan: `SCAN`
  + temp B-tree → `SEARCH USING INDEX`).
- `retry_write_backoff` now updates its backoff delay incrementally (same delay sequence,
  no arithmetic loop); sleep behavior is unchanged.

## Limitations

The benchmark only measures single-threaded SQLite in the Blood release binary: in-memory for the
micro-scenarios, plus one file-backed WAL workload (`synchronous=NORMAL`, local disk). It measures
neither PostgreSQL network/pool, nor concurrency, nor any other language/ORM. File-backed p50s are
unstable on a loaded shared host (WAL checkpoints/IO stalls); `min` is the reliable lower bound.
See [`docs/benchmarks.md`](../docs/benchmarks.md) for the latest run's numbers, the honest analysis
of the gaps, and detailed limitations.

## Known gap

`bench` is a separate Blood package, a member of `workspace.blood`; its dependencies (`clot`,
`spatter`, `sql`, `sql.sqlite`) are locked by `package.lock`. If `blood test` exceeds its
30 s timeout in dev mode (the unoptimized run is much slower), use `--quick` or
the release mode of `run.sh`.
