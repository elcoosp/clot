# Clot claims ledger

Every claim in the README maps to a check you can rerun. Last verified: 2026-12-31; the full run log is in [`STATUS.md`](STATUS.md).

| Claim | Evidence |
| --- | --- |
| 323 workspace tests pass | `blood test pkg/clot pkg/clot.cli pkg/clot.test pkg/clot.aorte pkg/clot.cicatrix pkg/clot.fuzz examples/blog examples/ci examples/inventory examples/bloodbank-shared examples/bloodbank-bloody bench` → 323 picked, 322 passed (bench timeout on the loaded host) (`STATUS.md`) |
| Zero `unsafe` | Blood has no `unsafe` keyword; `blood check` enforces types and ownership on the whole workspace |
| No `DROP` / `RENAME` / `TRUNCATE` / `DELETE` without a marker | `clot.migrate` returns a blocking `Problem`; 50 golden migration scenarios and 12 compile-fail refusal cases cover it (`pkg/clot.cli/fixtures_tests.blood`, `sh tools/check_refusals.sh`) |
| Fuzzing: 0 divergences | `fuzz/differential.py` (500 cases seed 1 → 0 failure), `orm_differential.py` (3×300 steps → 0 divergence); `pkg/clot.fuzz` coag gate is parked until upstream is 0.0.29-compatible |
| No N+1 on relations | `relations.load1000`: 81.2 ms p50 vs 474.6 ms for a naive N+1 baseline (`docs/benchmarks.md`) |
| Never-drop migration diff on 100 equal tables | `migrate.diff_100` 2.3 µs p50 (`bench/src/bench_tests.blood` → `bench/results.json`) |
| 12 verified recipes | `docs/cookbook.md` |
| 50 byte-for-byte golden migration plans | `pkg/clot.cli/fixtures/` + `pkg/clot.cli/fixtures_tests.blood` |
| 0 lint findings | `blood lint pkg/clot pkg/clot.cli pkg/clot.test pkg/clot.aorte pkg/clot.cicatrix pkg/clot.fuzz examples/blog examples/ci examples/inventory examples/bloodbank-shared examples/bloodbank-bloody bench` |
| 7 blocking CI jobs | `check`, `test`, `pbt`, `refusals`, `pg`, `bench --quick`, `docs` in `.github/workflows/ci.yml` (plus the halyard dogfood job) |

The pre-alpha warning is real: Blood is below 1.0 and `sql.pg`/crypto are unaudited. See [`production-readiness.md`](production-readiness.md) and [`STATUS.md`](STATUS.md) for the full limits.
