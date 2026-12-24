# Bench

Publishable, reproducible Blood benchmark: CRUD/relations/migrations/observability with equivalent
Blood baselines, warmup + N iterations, min / p50 / p95 / max report, and `bench/results.json`.
The human-readable report with the latest run's numbers is [`docs/benchmarks.md`](../docs/benchmarks.md).

## Running

```sh
./bench/run.sh              # release, 200 iterations (default)
./bench/run.sh --quick      # release, 20 iterations (~1 s), for CI / fast iterations
./bench/run.sh --dev        # unoptimized variants, indicative only
CLOT_BENCH_ITERS=500 ./bench/run.sh   # custom N
```

`run.sh` exports `CLOT_BENCH_MODE`, `CLOT_BENCH_OS`, `CLOT_BENCH_ARCH`, and `CLOT_BENCH_CPU`
(`uname`, `sysctl machdep.cpu.brand_string`) then runs `blood test bench --release --show-output`.
Without `run.sh`, `blood test bench --release --show-output` also works, but the environment
fields are `unknown`.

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
| `observe.find_logqueries` | `find` within `clot.LogQueries` + silent sink | `find` without the layer |

Iterations: `CLOT_BENCH_ITERS` (default 200) for lightweight scenarios; 1/4 (min 10 and ≤ N) for
`crud.create_many500` and `relations.load1000`; 10 iterations for the 100-table replay baseline
(it opens a Memory database per iteration). Non-regression caps apply to the p50s.

## `bench/results.json` format

```json
{
  "env": {
    "blood_version": "0.0.21", "date": "2026-12-24", "mode": "release",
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
  }
}
```

`baseline_<j>_ratio_p50_x100` is the scenario p50 / baseline p50 ratio in hundredths (102 = 1.02).
Scenario names and keys are stable; a scenario without a baseline has no `baseline_*`
keys. `env.os/arch/cpu` come from the variables injected by `run.sh` (Blood 0.0.21
does not expose `uname`); without `run.sh` they are `unknown`.

## Limitations

The benchmark only measures single-threaded SQLite Memory in the Blood release binary: it measures
neither disk/WAL/fsync latency, nor PostgreSQL network/pool, nor concurrency, nor any other
language/ORM. See [`docs/benchmarks.md`](../docs/benchmarks.md) for the latest run's numbers,
the honest analysis of the gaps, and detailed limitations.

## Known gap

`bench` is a separate Blood package, a member of `workspace.blood`; its dependencies (`clot`,
`spatter`, `sql`, `sql.sqlite`) are locked by `package.lock`. If `blood test` exceeds its
30 s timeout in dev mode (the unoptimized run is much slower), use `--quick` or
the release mode of `run.sh`.
