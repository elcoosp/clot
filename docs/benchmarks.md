# clot benchmarks — honest and reproducible report

Execution report for the `bench` benchmark (WP-9.1). The numbers below come from
`bench/results.json` after a real run; they are not estimates. To re-measure:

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
| Toolchain | Blood `0.0.21` (`blood test bench --release`) |
| Backing store | SQLite **Memory** (no disk I/O, no WAL, no fsync) |
| Concurrency | single-threaded, one fresh Memory database per scenario |
| Iterations | 200 for lightweight scenarios; 50 for `create_many500` and `relations.load1000`; 10 for the 100-table replay baseline |
| Warmup | 5 iterations (not recorded) before each series |
| Clock | `std.sys.Clock.now()` (monotonic ns) |
| Run date | 2026-12-24 |

Method: each sample times **one** operation; no state is reused between iterations
(unique emails/ids for writes, dataset seeded once for reads). Percentiles use the nearest-rank
method: `p95 = sorted[ceil(0.95 * n) - 1]`; `p50` is the median. Baselines are measured in the same
binary, on the same machine, in a separate Memory database, with the same warmup + iterations loop.

## Results (release, 2026-12-24)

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
| `migrate.catalog_direct_3` (parse+canonical+hash) | 200 | 6 291 | 6 500 | 6 792 | 13 833 | SQLite replay of `model_catalog` | 160 500 | 0.04 |
| `migrate.catalog_direct_100` (parse+canonical+hash) | 200 | 212 250 | 217 209 | 260 125 | 533 541 | SQLite replay of `model_catalog` (10 iters) | 36 450 791 | 0.01 |
| `migrate.diff_100` (`diff(cat, cat)`, empty plan) | 200 | 104 834 | 112 875 | 192 292 | 242 208 | — (no equivalent baseline) | — | — |
| `migrate.canonical_hash_100` | 200 | 94 250 | 98 542 | 167 709 | 194 125 | `canonical` alone (component, not an ORM) | 45 167 | 2.18 |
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
- **Migrations**: `model_catalog_direct` (parse DDL, default path) is ~25× faster than
  SQLite replay for 3 tables and ~168× for 100 tables (36.5 ms → 0.217 ms). `canonical` +
  `hash` on a pre-built 100-table catalog costs ~99 µs; the hash alone (difference with
  `canonical` alone) accounts for ~53 µs. `diff(cat, cat)` on 100 tables remains ~0.11 ms.
- **Observability**: `clot.LogQueries` with a silent sink adds less than 1 µs to `find`
  (~-0.2 µs here, within noise); the real cost depends on the configured `std.Log` sink.

## Explicit limitations

- **No disk latency**: everything is SQLite Memory. No figure covers WAL, fsync, cold cache,
  or an on-disk database. In production SQLite-on-disk or PostgreSQL, network/disk latency
  dominates and these ratios do not apply.
- **No PG network**: no PostgreSQL scenario; no pool, no TLS, no contention.
- **No cross-ORM comparison**: baselines are Blood spatter/sql in the same binary.
  No figures from another ORM (another language, another engine) were re-measured here.
- **Single-threaded**: no measurement of concurrency, writer contention, or scheduling.
- **Micro-benchmarks**: clock resolution ~ns, shared machine, variable OS load. The `max` and
  sometimes `p95` values carry spikes (e.g. `crud.create` max 29.7 µs, `diff_100` p95 192 µs vs
  p50 113 µs); `p50` is the stable metric, `min` the optimistic lower bound. On an earlier
  control run (5 iterations) the p50s were in the same range.
- **Iterations per scenario**: 200/50/10 are not homogeneous (expensive scenarios are
  reduced to stay under 30 s); the actual count is in `bench/results.json`.
- **Environment metadata**: Blood 0.0.21 does not expose `uname`; `bench/run.sh` injects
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
