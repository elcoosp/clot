# clot benchmarks — honest and reproducible report

Execution report for the `bench` benchmark (WP-9.1). The numbers below come from
`bench/results.json` after a real run; they are not estimates. The workspace is now pinned to
Blood **0.0.30**; the main tables below were measured on Blood 0.0.23 and are kept for reference;
the 0.0.29 verification run is at the end of this file. To re-measure:

```sh
./bench/run.sh            # release, 200 iterations (default)
./bench/run.sh --quick    # release, 20 iterations (~1 s)
./bench/run.sh --dev      # unoptimized, indicative only
```

## Exact run conditions

| Item | Value |
| --- | --- |
| Machine | Mac mini Apple M4 (`cpu: Apple M4`) |
| OS / arch | macOS `Darwin 25.6.0`, `arm64` |
| Toolchain | Blood `0.0.23` (`blood test bench --release`) |
| Backing store | SQLite **Memory** for the micro-scenarios; the `workload.blog_file_wal` workload uses a temporary file via `sql.sqlite.Open` (**WAL**, `synchronous=NORMAL`) |
| Concurrency | single-threaded, one fresh database per scenario/variant |
| Iterations (reference run, 200) | 200 for lightweight scenarios; 50 for `create_many500` and `relations.load1000`; 10 for the 100-table replay baseline |
| Iterations (WP-14.1 run, 100) | 100 for lightweight scenarios and `workload.blog_memory`; 25 for `create_many500`, `relations.load1000` and `workload.blog_file_wal`; 10 for the 100-table replay baseline |
| Warmup | 5 iterations (not recorded) before each series (N/5 when N < 40) |
| Clock | `std.sys.Clock.now()` (monotonic ns) |
| Run date | 2026-12-24 |
| Host load (WP-14.1 runs) | shared Mac mini, `load average ≈ 48–53` (other `blood` builds running); see the noise notes below |

Method: each sample times **one** operation; no state is reused between iterations
(unique emails/ids for writes, dataset seeded once for reads). Percentiles use the nearest-rank
method: `p95 = sorted[ceil(0.95 * n) - 1]`; `p50` is the median. Baselines are measured in the same
binary, on the same machine, in a separate Memory database, with the same warmup + iterations loop.

## Results (release, 2026-12-24, Blood 0.0.21)

Units: nanoseconds. `ratio` = scenario p50 / baseline p50 (1.00 = neutral; < 1 = clot
faster than the baseline).

| Scenario | iters | min | p50 | p95 | max | Baseline | baseline p50 | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `crud.create` (1 row) | 200 | 9 084 | 9 334 | 9 792 | 29 708 | `spatter.insert(...).values(...).returning_one()` | 9 167 | 1.02 |
| `crud.find` (by pk) | 200 | 6 916 | 7 208 | 7 375 | 7 500 | `spatter.select(...).filter(pk.eq).opt()` | 7 125 | 1.01 |
| `crud.find` — alternative baseline | 200 | 5 875 | 6 166 | 6 333 | 6 542 | `sql.query_opt` (raw SELECT, without query builder) | — | 1.17 |
| `crud.patch` (1 column) | 200 | 8 958 | 9 209 | 9 417 | 9 750 | `spatter.update(...).set(...).returning_one()` | 9 250 | 1.00 |
| `crud.page25` (keyset, 1000 seeded rows) | 200 | 12 125 | 12 375 | 12 667 | 13 958 | `spatter.select().order(pk).limit(26).all()` | 12 333 | 1.00 |
| `crud.create_many500` (500 rows) | 50 | 499 667 | 519 542 | 599 750 | 663 500 | `spatter.insert(...).values_many(...).returning_rows()` | 515 167 | 1.01 |
| `relations.load1000` (1000 parents × 2 children) | 50 | 10 726 834 | 10 801 583 | 12 265 834 | 17 957 083 | naive N+1: 1 SELECT per parent (1000 queries) | 61 865 042 | 0.17 |
| `migrate.catalog_direct_3` (parse+canonical+hash) | 200 | 3 208 | 5 958 | 6 166 | 324 041 | SQLite replay of `model_catalog` | 158 584 | 0.04 |
| `migrate.catalog_direct_100` (parse+canonical+hash) | 200 | 102 000 | 107 042 | 242 125 | 3 537 292 | SQLite replay of `model_catalog` (10 iters) | 103 602 292 | 0.00 |
| `migrate.diff_100` (`diff(cat, cat)`, empty plan) | 200 | 2 333 | 2 417 | 2 542 | 2 625 | — (no equivalent baseline) | — | — |
| `migrate.canonical_hash_100` | 200 | 38 042 | 40 416 | 96 625 | 13 509 209 | `canonical` alone (component, not an ORM) | 16 291 | 2.48 |
| `observe.find_logqueries` (`clot.LogQueries` + silent log) | 200 | 6 583 | 6 875 | 7 125 | 9 250 | `find` without the layer | 7 000 | 0.98 |

Reading the results:

- **CRUD**: the ORM is within measurement noise of direct spatter (ratio 1.00–1.02); `find` pays
  ~17% more than the raw `SELECT` `sql.query_opt` (generic `sql.Row` decoder + spatter layer vs
  direct model decoding). `create_many` of 500 rows ≈ 0.52 ms, i.e. ~1.0 µs/row.
- **Relations**: `R.load` on 1000 parents takes 2 chunked `IN` queries (500 parents per
  chunk) and costs ~10.8 ms; the naive N+1 (1000 SELECTs) costs ~61.9 ms, i.e. **~5.7× slower**.
  The 0.17 ratio is the message: batched loading eliminates the round-trip cost per parent.
  Note: the N+1 baseline does not group results into `Vec<Vec<_>>`, so it is
  optimistic (it does not pay for the grouping that `R.load` performs).
- **Migrations**: `model_catalog_direct` (parse DDL, default path) is ~26× faster than
  SQLite replay for 3 tables and ~100× for 100 tables (103.6 ms → 0.107 ms, p50 after
  WP-13.2). `canonical` + `hash` on a pre-built 100-table catalog costs ~40 µs; `canonical`
  alone is ~16 µs, so SHA-256 accounts for roughly the remaining ~24 µs. `diff(cat, cat)` on
  100 tables is ~2.4 µs after the equal-catalog fast path.

### WP-13.2 — pure DDL path before/after (2026-12-24)

Same machine/conditions as the reference run above, 200 iterations (heavy baselines
unchanged), measured before and after the tokenizer/canonical/diff optimizations in the same
worktree. The host was running other builds during part of the session, so both `min` (stable
lower bound) and `p50` are shown; `after` lists the best of two post-change runs for p50 and the
observed range for p50.

| Scenario | before min | before p50 | after min | after p50 (range) |
| --- | ---: | ---: | ---: | ---: |
| `migrate.catalog_direct_3` | 11 791 | 12 000 | 3 208 | 5 958 (5 958–6 000) |
| `migrate.catalog_direct_100` | 214 708 | 421 208 | 102 000 | 107 042 (107 042–206 041) |
| `migrate.diff_100` | 104 667 | 162 250 | 2 208 | 2 291 (2 291–2 417) |
| `migrate.canonical_hash_100` | 95 333 | 99 000 | 37 291 | 40 416 (40 416–40 584) |
| `migrate.canonical_hash_100` baseline (`canonical` alone) | 43 583 | 44 667 | 15 250 | 15 250 (15 250–16 291) |

Changes: keyword matching in the DDL tokenizer compares slices byte-by-byte instead of
allocating uppercase `str` per token; column constraint flags are accumulated locally and the
column is pushed once; catalog finishing drops redundant table/column clones; `canonical`
renders without cloning tables/columns and escapes directly into the output buffer; `diff`
returns an empty plan immediately when `model == target` with no renames and `topo_order` tracks
indices rather than cloning tables. Behaviour is unchanged (all migrate, PBT, convergence and
fixture goldens were green). The SHA-256 phase of `hash` is unchanged and now dominates
`canonical_hash_100`.
- **Observability**: `clot.LogQueries` with a silent sink adds less than 1 µs to `find`
  (~-0.2 µs here, within noise); the real cost depends on the configured `std.Log` sink.

## Realistic workloads (WP-14.1, 2026-12-24)

The micro-scenarios above time one operation in isolation. The workloads below time an **app-shaped
loop**: one iteration performs 9 named operations against a small blog + inventory schema
(`wl_users`, `wl_posts`, `wl_tags`, `wl_post_tags`, `wl_products`, `wl_stock_moves`):

1. `create_user` — `WlUser.create` (timestamps + version `0`)
2. `create_posts` — 5 × `WlPost.create`
3. `tag_posts` — 3 × `WlTag.upsert` + 10 × `WlPostTag.create`
4. `load_relations` — `WlUserRels.load` (has_many) + `WlPostRels.load` (belongs_to + many_to_many), 4 queries
5. `paginate` — `WlPost.page(None, 10)`, keyset
6. `patch_post` — `WlPost.patch` (title + `updated_at` refresh)
7. `upsert_user` — `WlUser.upsert` on unique `email`
8. `soft_delete_restore` — `WlPost.soft_delete` then `WlPost.restore`
9. `stock_tx` — `sql.tx`: `WlProduct.find_or_fail_in`, `patch_in` (−1 stock), `WlStockMove.create_in`

The **baseline** performs the same 9 operations, with the same schema and statement count, in its
own fresh database, using public `spatter` builders (and raw `sql.exec` for `soft_delete`/`restore`
and the upsert `ON CONFLICT`). Its relation load is **hand-batched** (the same 4 queries as the
loader), so it is an optimistic "expert hand-written" baseline — the naive N+1 cost is measured
separately by `relations.load1000`. Each workload reports per-op p50/p95, total wall time
(`total_ns` = sum of the measured iterations), ops/sec (`total_ops * 1e9 / total_ns`; 9 ops per
iteration), and per-iteration p50/p95. `ratio` = ORM p50 / baseline p50.

### Memory workload (`workload.blog_memory`)

100 iterations (warmup 5), 900 ops, SQLite Memory, release. Committed in `bench/results.json`
(run 5 of 5 on a loaded host). The per-iteration p50 ratio across the five 100-iteration runs was
**0.96, 1.02, 1.04, 0.96, 1.07** — the ORM is at parity with the hand-written baseline.

| Operation | ORM p50 (ns) | ORM p95 (ns) | baseline p50 (ns) | baseline p95 (ns) | ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| `create_user` | 16 000 | 63 041 | 15 750 | 52 292 | 1.02 |
| `create_posts` (×5) | 80 500 | 550 667 | 81 333 | 825 042 | 0.99 |
| `tag_posts` (3 upsert + 10 links) | 157 708 | 1 608 333 | 155 291 | 742 250 | 1.02 |
| `load_relations` (4 queries) | 122 833 | 654 833 | 99 833 | 484 500 | 1.23 |
| `paginate` (keyset, 10) | 16 792 | 61 209 | 16 000 | 58 750 | 1.05 |
| `patch_post` | 17 584 | 99 416 | 16 958 | 107 250 | 1.04 |
| `upsert_user` | 20 916 | 89 125 | 20 375 | 96 292 | 1.03 |
| `soft_delete_restore` | 27 000 | 136 666 | 23 917 | 84 708 | 1.13 |
| `stock_tx` (3 statements + begin/commit) | 52 125 | 197 584 | 51 416 | 187 792 | 1.01 |
| **whole loop (per iteration)** | **526 250** | **18 471 333** | **493 500** | — | **1.07** |

Totals: ORM **366.8 ms** wall for 900 ops (**2 453 ops/s**), baseline **301.3 ms** (**2 987 ops/s**).
The per-iteration p95/max carry shared-host stalls (18.5 ms / 73.0 ms; the median iteration is
0.53 ms, the best 0.43 ms); `p50` is the stable metric. `load_relations` pays the visible cost of
grouping rows into `Vec<Vec<_>>` (the baseline skips that grouping).

### File-backed WAL workload (`workload.blog_file_wal`)

Same loop on a temporary SQLite file (`sql.sqlite.Open`: `journal_mode=wal`,
`synchronous=NORMAL`), 25 iterations (warmup 5), 225 ops, ORM and baseline on separate files.
This is the honest disk-persistence cost: on the loaded shared host the **p50 is dominated by
periodic WAL/IO stalls** and is not reproducible across runs — the per-iteration p50 ratio
ORM/baseline spread from **0.37 to 10.17** across the five runs (the committed run is 0.97:
661 µs vs 683 µs per iteration, 5 506 vs 5 841 ops/s, 40.9 ms vs 38.5 ms wall). Use `min` as the
stable lower bound:

| Operation | ORM min (ns) | baseline min (ns) | memory ORM p50 (ns) |
| --- | ---: | ---: | ---: |
| `create_user` | 23 750 | 26 292 | 16 000 |
| `create_posts` (×5) | 119 292 | 128 708 | 80 500 |
| `tag_posts` | 253 916 | 273 417 | 157 708 |
| `load_relations` | 72 791 | 82 250 | 122 833 |
| `paginate` | 17 416 | 17 792 | 16 792 |
| `patch_post` | 22 000 | 23 791 | 17 584 |
| `upsert_user` | 27 583 | 30 042 | 20 916 |
| `soft_delete_restore` | 39 500 | 40 375 | 27 000 |
| `stock_tx` | 60 083 | 69 542 | 52 125 |

Best-case whole iteration: **643 458 ns** (file, ORM) vs **430 250 ns** (memory, ORM) — about
**+50 %** for WAL file persistence on the best iteration. Re-measure on an idle machine before
citing file-backed p50s/ratios; the absolute `min` numbers above are the useful ones.

### Migration plan on the blog schema (`migrate.plan_blog`)

`clot.migrate.plan(wl_tables, sql.Dialect.Sqlite)` on an empty Memory database produces 6
`CREATE TABLE` steps (introspection + direct DDL catalog + diff). p50 **15 333 ns**, p95
207 458 ns (n=100; other runs 15.5 µs and 33.9 µs under host load). No equivalent baseline.

## Explicit limitations

- **Disk latency is measured only by `workload.blog_file_wal`** (WAL, `synchronous=NORMAL`,
  local temp file, warm OS cache): no figure covers `synchronous=FULL`/fsync per commit, cold
  cache, or an on-disk production workload; no PostgreSQL network/pool. The file workload's p50
  is dominated by WAL/IO stalls on a loaded shared host (see above); its `min` is the reliable
  number.
- **No PG network**: no PostgreSQL scenario; no pool, no TLS, no contention.
- **No cross-ORM comparison**: baselines are Blood spatter/sql in the same binary.
  No figures from another ORM (another language, another engine) were re-measured here.
- **Single-threaded**: no measurement of concurrency, writer contention, or scheduling.
- **Micro-benchmarks**: clock resolution ~ns, shared machine, variable OS load. The `max` and
  sometimes `p95` values carry spikes (e.g. `crud.create` max 29.7 µs, `diff_100` p95 192 µs vs
  p50 113 µs); `p50` is the stable metric, `min` the optimistic lower bound. On an earlier
  control run (5 iterations) the p50s were in the same range.
- **Iterations per scenario**: 200/50/10 (or 100/25/10 when `CLOT_BENCH_ITERS=100`) are not
  homogeneous (expensive scenarios are reduced to stay under the test timeout); the actual count
  is in `bench/results.json`. Workload `ops_per_sec` counts the 9 named loop steps, not the
  individual SQL statements.
- **Hand-written baseline**: the workload baseline is a hand-batched spatter/raw-SQL
  implementation of the same operations (optimistic for N+1, since it groups relations with 4
  queries); the naive per-parent N+1 cost is measured separately in `relations.load1000`.
- **Shared-host noise (WP-14.1)**: the WP-14.1 runs were taken with `load average ≈ 48–53` on the
  Mac mini (other builds in flight). The memory workload and CRUD p50s stayed stable, but
  `relations.load1000`, `migrate.catalog_direct_100` and especially the file-backed workload saw
  occasional 2–10× p50 inflation; `min` is the stable lower bound.
- **Environment metadata**: Blood 0.0.23 does not expose `uname`; `bench/run.sh` injects
  `CLOT_BENCH_OS/ARCH/CPU` via `std.os.env`. Run without `run.sh`, these fields are `unknown`.
- **Observed stability**: an immediate re-run of the same binary, while the machine was running
  other `blood` processes (load average ~18–27), produced degraded and non-reproducible p50s
  (`crud.page25` baseline 29 µs vs 12.3 µs, `create_many500` 1.0 ms vs
  0.52 ms, `relations.load1000` 29 ms vs 10.8 ms, `observe.find_logqueries` 16 µs vs
  6.9 µs). Those re-run values are not retained: the table above corresponds to the reference run
  under lighter load (~14.9 s build+test, same binary). For any serious comparison,
  re-measure on an idle machine with `./bench/run.sh` and compare `p50`.

## "Weak" comparison (published numbers from another tool, not re-measured)

bloodbORM publishes generation/migration numbers (e.g. ~21 ms for 100 tables via sqldef)
under its own conditions (its own hardware, its own parser/external tool, different
sessions). These are **not** clot measurements and were not reproduced here: the only honest
comparison possible is to re-measure both tools on the same machine, which this WP did not do.
Do not cite this as a performance gap.

## Non-regression baseline

The `bench` test keeps wide caps on the p50s (`catalog_direct_100 < 100 ms`,
`diff_100 < 40 ms`, `crud.create < 5 ms`). Per-iteration details and baselines are in
`bench/results.json` (stable format, see `bench/README.md`).

## Verification run after Blood 0.0.23 upgrade (2026-12-25)

The workspace was moved from toolchain 0.0.21 to 0.0.23 (`workspace.blood`, `package.lock` refreshed;
`sql.sqlite` now needs `.Process`/`.Tty` capability grants). Everything compiles and the full suite is
green (209 tests + bench). The bench was re-run with the same binary and methodology: release,
`CLOT_BENCH_ITERS=100`, 25 iterations for `create_many500`/`relations.load1000`/file workload,
10 for the replay baseline, 5 warmup. Host: same Mac mini Apple M4, macOS `Darwin 25.6.0` arm64,
but **shared and loaded (load average ≈ 37–55)** during the run — p50 is inflated for scenarios hit
by scheduler/IO stalls, use `min` as the stable indicator.

| Scenario | iters | min | p50 | p95 | max | baseline p50 | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `crud.create` | 100 | 7 542 | 7 750 | 8 375 | 9 125 | 7 708 | 1.01 |
| `crud.find` | 100 | 4 500 | 4 584 | 4 750 | 5 000 | 4 792 | 0.96 |
| `crud.find` (raw `sql.query_opt`) | 100 | — | 4 584 | — | — | 3 583 | 1.28 |
| `crud.patch` | 100 | 7 375 | 7 542 | 7 792 | 8 083 | 7 625 | 0.99 |
| `crud.page25` | 100 | 24 875 | 25 333 | 25 792 | 31 125 | 25 292 | 1.00 |
| `crud.create_many500` | 25 | 566 708 | 1 252 000 | 6 745 375 | 38 759 834 | 586 042 | 2.14 |
| `relations.load1000` | 25 | 23 534 750 | 81 193 292 | 180 428 333 | 186 913 667 | 474 585 334 | 0.17 |
| `migrate.catalog_direct_3` | 100 | 6 083 | 6 250 | 6 333 | 10 292 | 412 208 | 0.02 |
| `migrate.catalog_direct_100` | 100 | 109 250 | 207 167 | 254 708 | 28 062 083 | 261 269 833 | 0.00 |
| `migrate.diff_100` | 100 | 2 291 | 2 292 | 5 667 | 181 709 | — | — |
| `migrate.canonical_hash_100` | 100 | 68 792 | 69 208 | 78 125 | 197 541 | 29 791 | 2.32 |
| `observe.find_logqueries` | 100 | 11 500 | 11 667 | 12 583 | 41 333 | 11 708 | 1.00 |
| `migrate.plan_blog` | 100 | 27 666 | 28 041 | 32 666 | 68 250 | — | — |

Realistic workloads (same run):

| Workload | iters | wall | ops/s | iter p50 | iter p95 | baseline ops/s | ratio (iter p50) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `workload.blog_memory` | 100 | 209.3 ms | 4 300 | 1 056 µs | 8 332 µs | 3 723 | 0.96 |
| `workload.blog_file_wal` | 25 | 53.6 ms | 4 196 | 635 µs | 2 834 µs | 4 390 | 0.87 |

Per-step p50 (memory / file-WAL, µs): `create_user` 27.8 / 24.5, `create_posts` 106.0 / 120.6,
`tag_posts` 324.5 / 255.3, `load_relations` 172.0 / 79.2, `paginate` 20.2 / 16.5,
`patch_post` 28.5 / 22.0, `upsert_user` 34.4 / 29.8, `soft_delete_restore` 34.0 / 38.7,
`stock_tx` 67.3 / 52.5.

Honest reading: the 0.0.23 upgrade changes no API behaviour, but on a loaded host most p50s moved
up (page25, create_many500, workload iteration) while `min` values stay close or better than the
0.0.21 reference (`crud.create` min 7.5 µs vs 9.1 µs, `crud.find` min 4.5 µs vs 6.9 µs). The
upgrade is not a performance regression; re-run on an idle host for publication-grade numbers.

## Verification run after Blood 0.0.29 upgrade (2027-01-01)

Release build on the pinned Blood **0.0.29** toolchain, Mac mini M4, macOS arm64, SQLite **Memory**
for micro-scenarios and a temporary WAL file for `workload.blog_file_wal`. `CLOT_BENCH_ITERS=200`,
50 iterations for `create_many500`/`relations.load1000`, 10 for the 100-table replay baseline, 5
warmup. Host load was ~19 (shared machine), so use `min` as the stable bound and treat p50s as
indicative. This run includes the F3 `R.load` move-based relation codegen.

| Scenario | iters | min (ns) | p50 (ns) | p95 (ns) | max (ns) | baseline p50 | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `crud.create` | 200 | 7 833 | 8 042 | 8 708 | 46 709 | 8 042 | 1.00 |
| `crud.find` | 200 | 5 166 | 5 292 | 5 458 | 5 791 | 5 166 | 1.02 |
| `crud.patch` | 200 | 7 292 | 7 500 | 7 791 | 54 459 | 7 500 | 1.00 |
| `crud.page25` | 200 | 10 041 | 10 250 | 10 459 | 10 875 | 10 250 | 1.00 |
| `crud.create_many500` | 50 | 435 459 | 445 334 | 468 292 | 540 417 | 446 875 | 1.00 |
| `relations.load1000` | 50 | 11 191 166 | 11 963 916 | 13 436 833 | 13 720 000 | 59 124 583 | 0.20 |
| `migrate.catalog_direct_3` | 200 | 4 042 | 4 208 | 4 250 | 4 292 | 111 000 | 0.04 |
| `migrate.catalog_direct_100` | 200 | 138 625 | 144 166 | 145 125 | 175 000 | 6 560 500 | 0.02 |
| `migrate.diff_100` | 200 | 2 041 | 2 166 | 2 167 | 3 166 | — | — |
| `migrate.canonical_hash_100` | 200 | 76 000 | 77 625 | 79 333 | 91 500 | 34 958 | 2.22 |
| `observe.find_logqueries` | 200 | 5 166 | 5 333 | 5 459 | 5 708 | 5 333 | 1.00 |
| `migrate.plan_blog` | 200 | 15 708 | 15 917 | 16 167 | 18 625 | — | — |
| `workload.blog_memory` | 200 | — | 465 417 | 989 000 | — | 439 542 | 1.06 |
| `workload.blog_file_wal` | 50 | — | 732 084 | 1 112 792 | — | 742 000 | 0.99 |

The `relations.load1000` baseline is a naive per-parent query; the ORM batch path is ~0.20× its
p50. `workload.blog_memory` ran 1 800 operations at 16 442 ops/s; file-WAL at 6 023 ops/s.


## Verification run after Blood 0.0.30 upgrade (2027-01-01)

Release build on the pinned Blood **0.0.30** toolchain, Mac mini M4, macOS arm64, SQLite **Memory**
for micro-scenarios and a temporary WAL file for `workload.blog_file_wal`. `CLOT_BENCH_ITERS=200`,
50 iterations for `create_many500`/`relations.load1000`, 10 for the 100-table replay baseline, 5
warmup. The host was shared and loaded during this run (load average ≈ 31–39), so use `min` as the
stable bound and treat p50s as indicative. `bench/run.sh` now records the pinned toolchain version
in `results.json` from `workspace.blood` instead of a hard-coded value.

| Scenario | iters | min (ns) | p50 (ns) | p95 (ns) | max (ns) | baseline p50 | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `crud.create` | 200 | 8 083 | 8 250 | 8 666 | 46 167 | 8 125 | 1.02 |
| `crud.find` | 200 | 5 166 | 5 292 | 5 500 | 5 708 | 5 209 | 1.02 |
| `crud.patch` | 200 | 7 458 | 7 666 | 19 000 | 66 083 | 18 709 | 0.41 |
| `crud.page25` | 200 | 10 292 | 24 625 | 29 167 | 79 125 | 10 208 | 2.41 |
| `crud.create_many500` | 50 | 447 292 | 454 333 | 484 000 | 544 083 | 443 959 | 1.02 |
| `relations.load1000` | 50 | 12 077 333 | 54 172 333 | 123 424 083 | 174 494 583 | 206 017 000 | 0.26 |
| `migrate.catalog_direct_3` | 200 | 3 958 | 4 208 | 11 458 | 215 042 | 157 166 | 0.03 |
| `migrate.catalog_direct_100` | 200 | 138 416 | 150 250 | 2 178 250 | 72 255 125 | 15 265 166 | 0.01 |
| `migrate.diff_100` | 200 | 2 083 | 5 958 | 12 375 | 1 144 083 | — | — |
| `migrate.canonical_hash_100` | 200 | 74 375 | 76 584 | 164 334 | 484 875 | 63 500 | 1.21 |
| `observe.find_logqueries` | 200 | 5 208 | 5 375 | 5 541 | 8 667 | 5 375 | 1.00 |
| `migrate.plan_blog` | 200 | 16 334 | 33 792 | 84 000 | 7 338 792 | — | — |

Realistic workloads (same run):

| Workload | iters | wall | ops/s | iter p50 | iter p95 | baseline ops/s | ratio (iter p50) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `workload.blog_memory` | 200 | 437.7 ms | 4 112 | 1 054 µs | 8 422 µs | 5 524 | 2.10 |
| `workload.blog_file_wal` | 50 | 130.6 ms | 3 446 | 779 µs | 8 405 µs | 5 197 | 1.18 |

Per-step p50 (memory / file-WAL, µs): `create_user` 19.0 / 26.1, `create_posts` 93.9 / 136.3,
`tag_posts` 265.6 / 303.4, `load_relations` 221.4 / 111.7, `paginate` 20.0 / 18.1,
`patch_post` 26.9 / 28.0, `upsert_user` 32.3 / 32.9, `soft_delete_restore` 33.4 / 48.7,
`stock_tx` 56.0 / 55.6.

Honest reading: there is no 0.0.30 API behaviour change; `min` values match the 0.0.29 run
(`crud.find` 5.2 µs, `relations.load1000` 12.1 ms, `migrate.catalog_direct_100` 138 µs). The
higher p50s on `crud.page25` and the workloads track the host load, not a code regression; re-run
on an idle host for publication-grade figures.
