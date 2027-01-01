# clot status — v0.15.4 (pre-alpha, 2027-01-01)

Base: `docs/roadmap.md` §0, `docs/contracts.md`, `bench/README.md`, `fuzz/README.md` and the WP reports.
Toolchain: Blood **0.0.30** (upgraded from 0.0.29 on 2027-01-01).
Verified on 2026-12-27 on Blood 0.0.25 (waves 20–23): `blood check` ok; `blood lint` 0 findings; `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory examples/bloodbank-shared examples/bloodbank-bloody`
→ 328 tests passed in the workspace (aorte dogfood, hyper demo and the coag gate `pkg/clot.fuzz` included); `sh tools/check_docs.sh` → ok (exit 0); `sh tools/check_refusals.sh` → 12/12 + control;
differential fuzz 500 cases seed 1 → 0 failure; ORM differential fuzz 3×300 steps → 0 divergence; hyper demo (root workspace, hyper-blood v0.5.0) 5/5 tests. `PG_URL` integration against `postgres:18-alpine` → 3/3 passed.
Release bench on 0.0.25 (100 iters, Mac mini Apple M4, host load 37–55): `workload.blog_memory` 1.06 ms/iter
(4 300 ops/s, 0.96× baseline), `workload.blog_file_wal` p50 635 µs, `migrate.plan_blog` p50 28 µs; `min` values
close to or better than 0.0.21 (no regression).


2026-12-28/29 Blood 0.0.26 upgrade: `blood check` ok, `blood lint` 0 findings, `sh tools/check_docs.sh` ok,
`blood test` 322 picked, 321 passed (the release bench hit its 30 s timeout on the loaded host; 5 cached), differential fuzz 1 000 cases seed 1 →
0 failure, ORM differential 3×300 steps → 0 failure, coag soak 50 000 execs seed 7 → 0 failure.

2026-12-31 Blood 0.0.29 upgrade: `blood pkg update` refreshed the lock to 0.0.29; `blood check` ok;
`blood lint` 0 findings; `blood test` 313 picked / 312 passed (bench timeout on the loaded host);
`sh tools/check_docs.sh` ok; `sh tools/check_refusals.sh` 12/12.

2027-01-01 Blood 0.0.30 upgrade: `blood pkg update` + `blood rewrite --to 0.0.30 --from 0.0.29 --apply`
refreshed `package.lock` and the toolchain pins; `blood load .` ok; `blood check` ok; `blood lint` 0 findings;
`blood test` 323 picked / 322 passed (bench timed out at 30 s on the loaded host); `sh tools/check_docs.sh` ok;
`sh tools/check_refusals.sh` 12/12; `blood pkg lock --frozen` ok (34 verified dependencies).
Post-upgrade waves: the workspace now lists **326 tests** (CLI migration error-detail, SQL error-label and version-limit tests added), the
`fuzz` CI job gates the differential fuzzers, and `bench/run.sh` records the toolchain from `workspace.blood`
and defaults `BLOOD_TEST_TIMEOUT_MS=600000`.

2026-12-31 Blood 0.0.28 upgrade: `blood check` ok, `blood lint` 0 findings, `sh tools/check_docs.sh` ok,
`sh tools/check_refusals.sh` 12/12, `blood test` 313 picked / 312 passed (the release bench hit its 600 s timeout
on the loaded host), `blood pkg lock --frozen` ok.

Re-enabled on 0.0.29: `pkg/clot.aorte` (aorte **v0.1.2**, `67ac477b`, 4 tests),
`pkg/clot.cicatrix` (cicatrix **v0.2.0**, `cf6e9ce1`) and `pkg/clot.fuzz`
(coag **v0.3.3**, `dd6fe326`, 5 tests). `examples/bloodbank-web` and
`examples/bloodbank-hyper` remain parked until upstream is 0.0.30-compatible.

Parked from the workspace until upstream is 0.0.30-compatible:
- `examples/bloodbank-web` — upstream `bloodx` still fails the stricter access check (`bloodx.view:150`).
- `examples/bloodbank-hyper` — upstream hyper-blood v0.9.0 cannot be wired under Blood 0.0.30:
  `hyper.App` requires a `shareable service` for the API, whose live layer cannot need the
  non-shareable `sql.Db`/`sql.sqlite.Sqlite`, while `provide { sql.sqlite.Open }` is rejected
  inside non-entry functions (`service_wiring`, `layer_service_mismatch`). This is an upstream
  hyper service-shareability gap, not a clot regression; the example remains out of `workspace.blood`.

Re-enabled on 0.0.26 after upstream fixes: `pkg/clot.cicatrix` (cicatrix **v0.1.1**, `d2d6d9ae`, facade moved to
`facade/`) and `pkg/clot.aorte` (aorte `67ac477b`, multicall no longer needs `.Process`).


"Production ready" audit (12 axes, status + evidence): [`docs/production-readiness.md`](production-readiness.md).

Usage documentation: step-by-step guide [`docs/usage.md`](usage.md) (CLI, codes 0/1/2, `--rename`,
`--allow-destructive`, `introspect`) · 12 verified recipes [`docs/cookbook.md`](cookbook.md).

| Component | Status | Tests | Limitations / gaps |
| --- | --- | --- | --- |
| `@derive(clot.Entity)` — CRUD, timestamps, version CAS, upsert, pagination, `_in(tx)` | Shipped (WP-1.1, WP-1.1b, WP-11.1) | `entity_tests`, `entity_save_tests`, `entity_version_tests`, `entity_upsert_tests`, `entity_tx_tests`, `entity_pg_tests` (PG Recorder + `PG_URL` integration) | `alive`/`soft_delete`/`restore` come from `@derive(clot.SoftDelete)` (WP-5.4); dialect `sqlite` (default) or `pg` via the `dialect` attribute; no `find_by_<field>`; `T.ClotNew`/`T.ClotPatch` payloads; PG engine dev-only |
| `@derive(clot.Relations)` — `has_many`, `has_one`, `belongs_to`, `many_to_many`, chunk 500 | Shipped (WP-3.1, WP-11.1, WP-12.1) | `relations_tests`, `golden_relations_tests`, `entity_pg_tests` (pg has_many) + `P-loader` | `_parent` sentinel field mandatory; `belongs_to`/`many_to_many` targets must derive `clot.Entity`; dialect `sqlite`/`pg`; `has_many` per-parent `LIMIT` is pushed into SQL with `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY ...)` (`__clot_rn`); `has_one` uses the same window with `<= 1` (WP-13.1) |
| `clot.test` — in-memory SQLite harness, `QueryBudget` | Shipped (WP-1.3) | `harness_tests` | In-memory SQLite only |
| `clot.migrate` SQLite — catalog, hash, diff, plan, properties P1–P4 | Shipped (WP-2.1/2.2, WP-7.1, WP-8.1) | `catalog_tests`, `parse_sqlite_ddl_tests` (DDL parse ↔ replay equivalence, 64 schemas), `diff_tests`, `props_tests`, `pbt_tests` (`P-diff`, `P-safety`, `P-create`, `P-catalog`) | No `DROP`/`ALTER COLUMN`/rebuild; every non-automatic case is a blocking `Problem`; `model_catalog_direct` (spatter DDL parse, no database) is the default path of `diff.plan` and the CLI; `model_catalog` (SQLite replay) remains the equivalence reference for tests |
| `clot.migrate` files — `NNNN_name.sql`, destructive marker, `gen`, `verify` | Shipped (WP-2.3) | `files_tests`, `gen_tests` | Forward-only, no down-migrations |
| `clot.cli` — `plan`, `generate`, `migrate`, `check`, `verify`, `snapshot`, `doctor`, `--rename` | Shipped (WP-2.4/2.5/2.6, WP-9.3) | `cli_tests`, `args_tests`, `format_tests`, `e2e_tests` (production walkthrough on a temporary SQLite file: generate/verify/migrate/check, WAL, entities, idempotence, drift) | Library (`clot.cli.run`); no standalone binary; lint 0 warnings; `e2e_tests` writes to real disk (`TempDir` directory cleaned by `defer`) |
| `introspect_pg` — PostgreSQL catalog | Shipped, dev-only (WP-4.1/4.1b) | `pg_tests` via `sql.Recorder`; real `pg_integration_tests` (`pg integration`) gated by `PG_URL`, no-op without a server | No PG server in CI (gated test); unaudited; `current_schema()` only; simple `indexdef`; type precision lost; composite FKs approximated |
| `pkg/verify` properties | Shipped (WP-4.5a) | `P-diff`, `P-safety`, `P-create`, `P-catalog` (`migrate/pbt_tests`), `P-pagination`, `P-loader` (`pbt_tests`) | Modest number of trials (fast tests, not ≥ 200 trials) |
| Concurrency, transactions, retries (`docs/concurrency.md`) | Shipped (WP-7.2, WP-10.4) | `concurrency_tests` (12): multi-op tx commit/rollback, `tx_retry_write` scripted Busy/success/exhaustion, CAS `Conflict { expected, actual }`, 500 `create_in`, 200/25 pagination, deterministic `scope`/`fork`, real PoolTasks: 4 writers × 25 (100 rows), concurrent CAS (1 winner + 1 Conflict), CAS with re-read (version 2), Busy not retried (`MemoryWith(busy_ms: 0)`); `disk_concurrency_tests` (6): WAL file reopen, PoolTasks 4×25 on a WAL file, read/write Busy contention, two `Open` connections write-lock contention, rollback visibility and concurrent CAS | In-memory and WAL-file SQLite (`busy_ms` 5000 by default); `.Scheduler` in `test_caps`; immediate retries without backoff |
| Convergence fuzz | Shipped (WP-4.5b) | `convergence_tests` (24 LCG seeds; ~46 s in dev) | Internal convergence `diff → apply → canonical`, not differential against the `sqlite3` CLI; 3000 cases target not reached |
| Differential fuzz `sqlite3` | Shipped (WP-10.3, WP-11.3) | `fuzz/differential.py` + probe `differential_probe_tests.blood`: 500 cases seed 1, 2000 cases seeds 1–3, 5000 cases seed 42 → 0 failures; problem-free plans applied and verified | `catalog_from_ddl` == `sqlite3` introspection; problem-free plans verified by real application; problems verified against real differences; generated DDL aligned with spatter (`STRICT`, `WITHOUT ROWID`, `CHECK`, composite PKs, `AUTOINCREMENT`, NULL/boolean defaults); no `GENERATED` (not producible by spatter), restricted evolutions (no `RENAME`/data) |
| Bench | Shipped (WP-4.5b, WP-7.1, WP-8.1, WP-9.1, WP-13.2) | `bench/src/bench_tests.blood` | Release 200 iters, SQLite Memory, Mac mini M4 ([`docs/benchmarks.md`](benchmarks.md)): p50 `crud.create` 9.3 µs, `find` 7.2 µs, `patch` 9.2 µs, `page(25)` 12.4 µs, `create_many(500)` 0.52 ms, `R.load(1000)` 10.8 ms vs N+1 61.9 ms (0.17×), direct catalog 100 tables 0.107 ms vs replay 36.5 ms, `diff` 100 tables 2.3 µs (equal-catalog fast path, WP-13.2), `LogQueries` ~+0 µs; spatter/sql baselines in `bench/results.json`; limits: single-threaded Memory, no disk/PG/inter-ORM |
| `examples/blog` | Shipped (WP-4.3/4.4) | `examples/blog/src/blog_tests.blood` (7 tests) | `examples/inventory` (2 tests, outside CI) and `examples/ci` (`clot.yml` workflow, 0 Blood tests) shipped in 0.2.0 |
| Golden SQL | Shipped (WP-11.2) | `golden_sql_tests` (13) + `derive/golden_relations_tests` (3): capture via `sql.Recorder`, compare the exact text (columns, WHERE, ORDER BY, LIMIT, `?`) and the type/order/number of binds for create, find, find_or_fail, exists, patch, save CAS, patch_at, destroy, page, upsert, soft_delete, restore, has_many/belongs_to/many_to_many; hostile value proven to appear in binds only | SQLite (v1 helpers); goldens lock the shape emitted by spatter/sql — any intentional shape evolution requires updating the goldens |
| Observability (`clot.LogQueries`, `clot.Observer`, [`docs/observability.md`](observability.md)) | Shipped (WP-8.3, WP-12.3) | `observe_tests` (2): `create`/`find` + DML/batch/transactions/savepoint, target `clot.query`, no leak outside the layer; `observer_tests` (4): Noop pass-through, Metrics by kind/table, nesting with `QueryBudget`/`ReadOnly`, scope isolation | No timing in `clot.query` (use `sql.SlowLog`); counters are per-scope (`ObserverCtrl::snapshot/reset`), no global counter; simple table detection (1 token) |
| Migration golden fixtures (G3) | Shipped (WP-12.2) | `fixtures/` 50 scenarios (model/target DDL, renames, indexes, `expected.txt` + `expected.json`), `pkg/clot.cli/fixtures_tests.blood` byte-for-byte + P1/P2 properties | Pure `catalog_from_ddl` path (no DB replay/apply); explicit indexes come from `model_indexes.txt`/`target_indexes.txt` |
| Security ([`docs/security.md`](security.md)) | Shipped (WP-9.4) | `pkg/clot/security_tests` (9): hostile identifiers quoted by diff, bound values, scaffold, destructive marker, `LogQueries` without values; `pkg/clot.cli/security_tests` (8): `--rename`, migration names, paths, `migrate --allow-destructive` | Lexical destructive detection (false positives accepted, PG dollar-quoting not recognized); `--allow-destructive` = conscious choice; `create_sql` DDL and `.sql` files executed as-is |

## Dialect-generic entities (WP-11.1, 2026-12-24)

- Runtime `pkg/clot/entity.blood` and `pkg/clot/relations.blood` parameterized by `D: spatter.Dialect`:
  the helpers `clot.internal.*<D, T, …>` target SQLite (`spatter.sqlite.Sqlite`) or PostgreSQL
  (`spatter.pg.Pg`) without duplication.
- New attribute key `dialect: "sqlite" | "pg"` on `@clot.Entity`, `@clot.SoftDelete` and
  `@clot.Relations` (default `"sqlite"`, unknown value = clear refusal). Public API of the generated functions
  unchanged; `TableDef.create_sql()` emits the DDL of the declared dialect.
- Tests: unchanged SQLite suite + `pkg/clot/derive/entity_pg_tests.blood` (Postgres Recorder: `$N`,
  quoted identifiers, decoding, CRUD/CAS/upsert/page/soft-delete/relations; real integration
  `if clot.migrate.pg_enabled()` = no-op without `PG_URL`).
- **The PG engine remains dev-only** (Blood crypto/TLS unaudited); the production core remains SQLite.

## Security hardening (WP-9.4, 2026-12-24)

- Threat model, guarantees and limits: [`docs/security.md`](security.md).
- Fix: the `// default …` comment of the `introspect` scaffold now goes through `attr_escape`
  (newline neutralized); a multi-line `DEFAULT` coming from a SQLite database can no longer inject
  lines of Blood code into the generated source.
- Adversarial tests: `pkg/clot/security_tests.blood` (9) and `pkg/clot.cli/security_tests.blood` (8).

## Public API audit (WP-7.3, 2026-12-24)

- Inventory `rg '^pub ' pkg/clot`: every remaining public symbol is either used (code/tests), or documented
  as an entry point (derivers, attributes, PG dev-only), or explicitly internal `clot.internal.*`.
- Removed: `clot.Error.NotFound`/`Blocked`/`Destructive`/`Drift` (never raised), `TableDef.as_table`,
  `clot.migrate.is_rename_step`, `clot.internal.find_by`, `clot.REL_CHUNK` (private).
- `docs/contracts.md` rewritten: exact public types, error mapping, complete `clot.migrate` API,
  "Stable public surface" section; `clot.migrate.apply` (wrongly cited) replaced by `sql.migrate`.
- Verified (WP-9.2): `docs/spec.md` no longer cites the removed error variants nor `clot.migrate.apply`;
  it was still stale on §4.2 (`New`/`Patch`/`update`/`delete` names, unique-field finder, MySQL) — resolved
  by WP-10.1 below.

## Docs ↔ code convergence (WP-10.1, 2026-12-24)

- `docs/spec.md` §1–§7 realigned on the shipped code (v0.3.0): attributes (`soft_delete: true` refused,
  `renamed_from` inactive, `find_by` refused), generated functions (`save`/`destroy`, `ClotNew`/`ClotPatch`,
  SQLite dialect, `_in(tx)`), relations (`_parent`, chunk 500), `clot.Error` = `Conflict | Usage` + unwrapped
  `sql.Error`, modules (`model_catalog_direct`/`catalog_from_ddl`, `scaffold_sqlite`, `LogQueries`, no
  `clot.migrate.apply`), migrations (DDL parse by default, SQLite replay, PG dev-only) and real gates
  (G1–G10, real CI, known gaps).
- `tools/check_docs.sh`: fails (exit 1) if a stale API pattern remains in `README.md`, `docs/spec.md`,
  `docs/usage.md`, `docs/cookbook.md` or `skills/clot/SKILL.md`, or if a cited path does not exist.
  Run on the docs: `ok: docs conformant`, exit 0.
- `README.md` updated to v0.3.0: `examples/inventory` and `examples/ci` marked as shipped, obsolete limitation
  `alive`/`soft_delete`/`restore` removed, `pkg/sql`/`pkg/verify` mentions replaced by package names.

## Gates and CI

- Main CI (`.github/workflows/ci.yml`): 9 **blocking** jobs, all with `timeout-minutes`; every job starts with
  `actions/checkout@v7` and (where Blood runs) `blood pkg fetch` after installing the toolchain.
  - `check` (10 min): `blood check`, `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench`.
  - `test` (20 min): `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory`
    (the bench has its own job).
  - `pbt` (15 min): `blood test pkg/clot -k "P-"` then `blood test pkg/clot -k convergence`
    (`-k` does not accept the alternation `P-|convergence`: two steps). Blocking.
  - `refusals` (10 min): compile-fail harness `tools/check_refusals.sh` (11 cases in `refusals/*` expected to fail with `rejected derive_attr` + reason, 1 positive control).
  - `pg` (10 min): `postgres:18-alpine` service (port 5432, `pg_isready` healthcheck), `PG_URL` on
    `127.0.0.1:5432`, `blood test pkg/clot -k "pg integration"`. The test creates a temporary schema,
    introspects it and drops it. Verified locally (Mac mini, Docker) with the same URL.
  - `bench` (10 min): `./bench/run.sh --quick` (20 iterations).
  - `docs` (5 min): `sh tools/check_docs.sh` (stale API patterns + cited paths).
  - `fuzz` (15 min): `python3 fuzz/differential.py --cases 500 --seed 1` and
    `python3 fuzz/orm_differential.py --steps 300 --seed 1,2,3` (differential gates).
  - `halyard` (10 min): `halyard plan --format json` (dogfood plan, uploaded artifact).
- `blood pkg fetch` is mandatory on a fresh checkout: without the package provenance receipts Blood refuses
  every command (`missing or invalid package provenance receipt for bsqlite`).
- The `pg integration` test (`pg_integration_tests.blood`) remains a no-op locally without `PG_URL`.
  Local recipe (Docker):
  `docker run --rm -d --name clot-pg -p 5433:5432 -e POSTGRES_PASSWORD=postgres postgres:18-alpine`,
  then `PG_URL='postgres://postgres:postgres@127.0.0.1:5433/postgres?sslmode=disable' blood test pkg/clot -k "pg integration"`,
  then `docker rm -f clot-pg`.
