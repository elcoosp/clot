# Changelog

All notable changes to clot are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versioning
follows [Semantic Versioning](https://semver.org/lang/en/) (0.x: experimental API).

## [0.15.4] — 2027-01-01

### Fixed

- `retry_write_backoff` clamps the millisecond sleep delay to the largest value whose nanosecond
  form fits `i64` before calling `std.time.millis`; huge `max_ms` values no longer trap in
  `Clock.sleep` after an earlier `integer_overflow`.
- `is_destructive` intentionally scans PostgreSQL dollar-quoted bodies as code, so a
  `DO $$ ... DROP ... $$` or `EXECUTE` body cannot hide a destructive statement without the
  marker (false positives remain accepted by design).

### Performance

- Generated `R.load` now pops relation vectors from the end and moves values into the result
  instead of deep-cloning every parent's relation group; `clot.internal.rel_take`,
  `std.Vec.try_pop` and `std.Vec.reverse` are in the deriver allow-list. Relation tests and
  goldens pass; 0.0.29 release bench: `relations.load1000` 11.96 ms p50 vs 59.12 ms N+1 baseline
  (0.20×).

### Changed

- Blood 0.0.29 benchmark run recorded in `docs/benchmarks.md` and README; stale 0.0.23/0.0.25
  numbers replaced. `examples/bloodbank-hyper` remains parked (upstream hyper v0.9.0 shareable
  service wiring is incompatible with Blood 0.0.29), documented in `docs/STATUS.md`.
- Package versions bumped to 0.15.4.

## [0.15.3] — 2026-12-31

### Fixed

- `examples/bloodbank-bloody` `GET /stock` now computes counts and volumes from one
  `list_units("available")` read instead of two independent queries, so concurrent writers
  cannot make units and volume disagree (regression test asserts the route uses one query).

### Changed (contract: toolchain)

- Upgraded to **Blood 0.0.29** (`workspace.blood`, refreshed `package.lock`, README/CI/doc pins,
  doctor/refusal pins, toolchain assertions).
- Added `caps: [.Random]` to every `crypto.awslc` dependency for the OS-seeded DRBG.
- Re-enabled `pkg/clot.aorte` (aorte v0.1.2, 4 tests), `pkg/clot.cicatrix` (cicatrix v0.2.0)
  and `pkg/clot.fuzz` (coag v0.3.3, 5 tests) with refreshed caps/grants.
- Package versions bumped to 0.15.3.

## [0.15.2] — 2026-12-31

### Changed (contract: toolchain)

- Upgraded to **Blood 0.0.28** (`workspace.blood`, `package.lock`, README/CI/doc pins); reviewed
  `UPGRADE.md` and `api-diff.txt` and hand-fixed the migration.
  - SQLite providers now need `std.sys.Random`; non-entry helper functions hold `sql.Db, sql.sqlite.Sqlite`
    and `std.sys.Random` to wire their providers.
  - PostgreSQL paths now need `tls.Tls` and `crypto.Crypto`; tests and example entry points wire
    `crypto.awslc.{Sys,Live}` and `tls.awslc.{Sys,Live}` with `allow_ffi` on their direct and local deps.
  - All workspace `Grant` entries now declare `source:`.
  - `blood-lint.json` allows `unused_needs`: 0.0.28's checker requires provider services in `needs`, while
    the linter reports them as unused.
- **Performance:** `exists` now selects the primary-key scalar instead of decoding the full row
  (`pkg/clot/entity.blood`; golden SQL updated, exists-covered tests pass), index diff dedupe
  uses a `Map` instead of repeated `Vec.contains` (`pkg/clot/migrate/diff.blood`), and PG
  introspection groups constraint counts once and uses a set for table names
  (`pkg/clot/migrate/introspect_pg.blood`), and `belongs_to` / `many_to_many` loaders
  replace repeated linear scans with maps and sets (`pkg/clot/relations.blood`); the
  `observe.find_logqueries` bench now alternates layered/bare finds per iteration on the same
  database to remove order bias.
- Parked from the workspace until upstream is 0.0.28-compatible: `pkg/clot.cicatrix`, `pkg/clot.aorte` and
  `pkg/clot.fuzz` (upstream cicatrix and coag package edges do not propagate the caps 0.0.28 requires).
  `examples/bloodbank-web` and `examples/bloodbank-hyper` remain parked.

## [0.15.1] — 2026-12-29


### Changed (contract: toolchain)

- Upgraded to **Blood 0.0.26** (`workspace.blood`, `package.lock`, README/CI/doc pins); reviewed
  `UPGRADE.md` and `api-diff.txt`, applied the mechanical rewrite, and hand-fixed the wider rules:
  - `pkg/clot/golden_sql_tests.blood` now handles the new `sql.RecordedCall.BeginWithForeignKeys` variant.
  - `examples/bloodbank-bloody` declares its direct `clot` dep; `examples/bloodbank-hyper` declares `http`.
  - `pkg/clot.fuzz` bumps coag to **v0.1.1** (`de60d4c`) and the workspace lock is refreshed.
- Parked from the workspace until upstream is 0.0.26-compatible: `examples/bloodbank-web` (bloodx access
  check) and `examples/bloodbank-hyper` (hyper-blood v0.6.0 access check). `pkg/clot.cicatrix`
  (cicatrix v0.1.1) and `pkg/clot.aorte` (aorte 67ac477b) are re-enabled on 0.0.26.

## [0.15.0] — 2026-12-27

### Added

- **cicatrix adapter** (`pkg/clot.cicatrix`): memoized migration pipeline on cicatrix (`elcoosp/cicatrix` pinned
  by SHA) with `clot.catalog`, `clot.replay` and `clot.dialect` inputs, the `clot.migration.diff`,
  `clot.migration.files` and `clot.migration.report` queries, and `clot.cicatrix.plan(project_dir, tables,
  replay, dialect) -> PlanOutcome { plan, files, blocking, executions, hits, cutoffs }` (3 tests: first run
  executes, second run is a pure memo hit, replay absorbs the files and a model edit re-executes only downstream).

### Fixed (contract: capabilities)

- `pkg/clot/package.blood` declares `caps: [.Clock, .Env, .Fs]` so an external consumer can call
  `clot.migrate.files` (`.Fs`) and `clot.migrate.pg_enabled` (`.Env`); every in-repo consumer grants the same
  caps on its `clot` / `clot.test` dependencies. This unblocks external adapters (fibrine, cicatrix).
- `docs/cookbook.md`: note that a query (`T.query()...all()`) run inside `sql.tx()` fails with
  `sql.Error.Busy`; read before the transaction or use the `_in(tx)` variants.

## [0.14.0] — 2026-12-27

### Added

- **coag dogfooding** (`pkg/clot.fuzz`): three property targets — `clot.scaffold_sqlite`,
  `clot.migrate.diff`, `clot.migrate.verify_files` — with a CI gate (512 execs per campaign plus a
  coverage ratchet against the committed `ledger/clot.jsonl`), env overrides for longer soaks
  (`CLOT_FUZZ_EXECS`, `CLOT_FUZZ_SEED`, `CLOT_FUZZ_SOAK`) and a baseline refresh helper.
  coag is a GitHub dependency pinned by SHA (`elcoosp/coag` 9dfef5a).
- `README.md` "Fuzzing" section.

### Fixed

- `clot migrate scaffold`: `attr_escape` no longer slices a UTF-8 name inside a character (the
  `utf8_boundary` trap found by the first coag campaign); non-ASCII identifiers are preserved,
  with a regression test.
- `tests: 8 scaffold tests.

## [0.13.0] — 2026-12-27

### Changed

- Toolchain upgraded **Blood 0.0.23 → 0.0.25** (`workspace.blood` pin, refreshed `package.lock`,
  toolchain strings in doctor/bench/refusals/CI/deploy, docs and README badges). The 0.0.24
  `blood rewrite` pass reports 0 files to change and 71 advisory notes (http.Pool `send`/`close`,
  `clear`); no source rewrite was required.
- `pkg/clot.aorte` (aorte dogfood) depends on the public aorte repo (`elcoosp/aorte`) at its 0.0.25 commit, so a fresh checkout and CI fetch it without any local path.
- `blood check`, `blood lint` (0 findings) and the workspace suite pass on 0.0.25 (323 tests).
- README refreshed: Blood 0.0.25 badge/install snippet and the pre-alpha notice now names v0.13.0.

## [0.12.3] — 2026-12-26

### Changed

- `examples/bloodbank-hyper` moves to **hyper-blood v0.5.0** and joins the root Blood 0.0.23 workspace:
  the nested 0.0.22 workspace and the `vendor/` copies of `clot`/`bloodbank` are removed, so every
  package builds on one toolchain and CI lints/tests the hyper demo like the other examples.
- The hyper demo uses `bloodbank.transfuse_at` (one transaction) and its tests provide `std.sys.Stdio`
  to the CORS plugin.

## [0.12.2] — 2026-12-26

### Changed (contract)

- `clot.ProblemKind` gains `InvalidMigration`: file-level `verify` problems (bad name, order, empty file,
  unmarked destructive SQL) are now distinguishable from diff `NeedsRewrite` problems in text and `--json`.
  `docs/contracts.md` and `docs/spec.md` updated. Additive variant; all existing matches updated.

## [0.12.1] — 2026-12-26

Remaining wave-20 audit items.

### Fixed

- `clot.migrate.diff`: a `--rename` now rewrites the column references of the target FKs and indexes, so a
  renamed column no longer leaves stale `ForeignKeyChanged` problems or a redundant `CREATE INDEX`.
- `clot plan`, `clot check`, `clot verify`, `clot migrate --dry-run`, `clot generate`, `clot snapshot`,
  `clot introspect`, `clot doctor` and `--help` return exit code 1 when stdout cannot be written (was 0).
- `clot generate` on an up-to-date schema prints `no changes` and exits 0, matching `plan`.
- `clot.migrate.introspect_pg.pg_enabled` reads `PG_URL` through `std.sys.Env` instead of `std.os`.
- DDL parser: a failed `ddl_take_kw` lookahead no longer consumes the following token.
- `bloodbank.transfuse_at(unit_id, patient_id, notes, at)` stamps the transfusion inside the same
  transaction; the hyper API uses it instead of a second `patch` after the commit, and strips any
  `Content-Type` header line when it rebuilds a problem response.

## [0.12.0] — 2026-12-26

Hardening swarm (wave 20): adversarial testing, code audit, performance audit, CI/security.

### Fixed

- `page` with `limit == u64::MAX` no longer overflows `limit + 1` (returned an empty page instead of all rows).
- `@derive(clot.Relations)`: duplicate parents in a load (`R.load([p, p])`) now receive the same relation
  lists for `has_many`, `has_one` and `many_to_many` (the grouping map kept only the first parent index).
- `clot migrate scaffold`: `$` is escaped (`$$`) in every generated string literal, so a hostile
  table/column/default/FK name containing `${...}` can no longer break out of the scaffolded Blood source.
- `clot.migrate.catalog_from_ddl` / `model_catalog_direct` now fail with `sql.Error.Usage` on a table whose
  `create_sql` cannot be parsed instead of silently dropping it (blank/semicolon-only DDL still yields an
  empty catalog); `plan`/`generate` no longer report "no changes" for a table that is never created.
- `clot generate` refuses to produce a version above 9999 (the four-digit file name would wrap around).
- `clot doctor` reports the real package version (`0.12.0`) instead of `0.1.0`.
- SQLite introspection filters `sqlite_%` with an escaped underscore, so a user table named `sqliteX` is no
  longer hidden.
- `bloodbank.expiring_within` clamps its `days` input before the u64→i64 conversion (no negative cutoff).
- `diff` refuses hostile `sql_type`/`default_expr` values as blocking `NeedsRewrite` instead of emitting them.
- The Blood Bank demo APIs and mock validate every filter (`status`, `blood_group`), reject expired units and
  enforce the donor/group rules; the hyper API filters transfusions in SQL instead of in memory.
- Migration parser hardening (BOM, CRLF, nested comments, huge DDL, weird defaults and identifiers).
- CLI error paths hardened (unreadable paths, hostile arguments, orphan `.sql` file removed when the
  `--gen` write fails) with 14 adversarial CLI tests.

### Added

- `pkg/clot/adversarial_tests.blood` (19 tests), `pkg/clot.cli/adversarial_tests.blood` (14 tests),
  `pkg/clot/migrate/parser_hardening_tests.blood` (16 tests), `examples/bloodbank-bloody/src/security_tests.blood`.
- `docs/code-audit.md` (33 findings with file:line and patches) and `docs/performance-audit.md`.
- Zero-allocation table scanner in `clot.Observer`, overflow-checked backoff arithmetic.
- CI: actions pinned to full commit SHAs, `.github/dependabot.yml`, Blood Bank examples linted/tested.

## [0.11.0] — 2026-12-25

### Added

- Blood Bank demo (waves 18–19):
  - `examples/bloodbank-shared` (package `bloodbank`): `Donor`, `BloodUnit`, `Patient`, `Transfusion`
    clot entities (soft delete, timestamps, version CAS), 4 relation derives, standard 64-pair
    compatibility matrix, `stock_by_group`, `expiring_within`, `reserve_unit`, transactional `transfuse`,
    histories, `tables()` + generated migration, 10 tests.
  - `examples/bloodbank-bloody`: complete Blood Bank JSON API on bloodyapi v0.5.0 (Blood 0.0.23), backed
    by the shared layer, serving the frontend from `WEB_DIR`, CORS, error mapping 404/409/422, 7 tests.
  - `examples/bloodbank-hyper`: complete Blood Bank JSON API on hyper-blood v0.4.0 in a self-contained
    Blood 0.0.22 mini-workspace (hyper-blood v0.4.0 cannot compile on 0.0.23 yet — upstream issue #139,
    `http.HtmlBuf` moved to `pkg/html`). Vendored copies of `clot`/`bloodbank` are required because
    0.0.22 refuses workspace members outside the checkout; 5 `hyper.testing` route tests.
  - `examples/bloodbank-web`: shared BloodX single-page UI (Dashboard, Donors, Units, Transfuse,
    History) bundled into one static `dist/index.html`, API base via `?api=`, mock API + headless
    Chrome checks.
  - `examples/bloodbank-deploy`: Vercel prototype — static frontend config, Container Runtime
    `Dockerfile` (Ubuntu + Clang 18 + Blood 0.0.23 → Linux x86_64, SQLite in `/tmp`), tested Node
    wrapper fallback, honest verification notes.
  - `examples/bloodbank/README.md`: overview, API contract, local run recipe, deployment notes.

## [0.10.0] — 2026-12-25

### Added

- `clot introspect --pg URL [--out FILE]` (experimental, dev-only PostgreSQL): opens a pooled PG connection,
  introspects the current schema (`live_catalog_pg`) and scaffolds Blood entities; mutually exclusive with `--db`,
  errors never echo the URL (may carry credentials). `sql.pg` is now a runtime dependency of `clot.cli`;
  `clot.cli.run` requires the PG providers (`Dns`, `Net`, `Poll`, `Random`, `TlsRoots`) in addition to `Clock`,
  `Fs`, `Stdio`. Real integration test gated by `PG_URL` (`pkg/clot.cli/pg_introspect_tests.blood`).
- `clot.retry_write_backoff(attempts, base_ms, max_ms, body)` (experimental): bounded exponential backoff for
  `sql.Error.Busy`/`sql.Error.Timeout` with a thunk that runs one complete write transaction per attempt
  (capped delay, no retry on `Conflict`, `attempts == 0` fails `Usage`); clock-shape tests via `Clock.Test`.
  `sql.tx_retry_write` is unchanged.
- Hardening wave (WP-17):
  - file-backed WAL concurrency suite (`pkg/clot/disk_concurrency_tests.blood`, 6 tests: PoolTasks writers,
    read/write Busy contention, two connections, rollback visibility, concurrent CAS);
  - property tests at production trial counts (150–250 trials: diff reflexivity, plan safety, no destructive
    without marker, missing-table create, catalog canonical rotation invariance, convergence, pagination
    completeness, loader budget incl. 0/1/500/501 parents, entity round-trip + observer counts);
  - ORM-level differential fuzz (`fuzz/orm_differential.py` + `pkg/clot/orm_fuzz_probe_tests.blood`, 4 000 ops
    over 10 seeds, 0 divergences) comparing every ORM operation to a plain sqlite3 reference model;
  - security round 2: relations attributes (`order`, `via`, `from`, `to`) now refused at derive time when not
    identifiers (new refusal cases), `ROW_NUMBER` alias collision-proofed, `hex_digit` JSON escaping bug fixed
    (`\u00XX` control chars), `safe_text` escaping of argv/paths in CLI errors, adversarial tests for
    Observer/LogQueries.

### Changed

- Runtime hot path: direct `spatter.Table`/`Column` construction from metadata in `clot.internal.*` (no extra
  Vec/column clones), redundant clones removed in CAS/soft-delete helpers; generated SQL and binds unchanged
  (goldens byte-identical).
- CI/CD hardening: least-privilege `permissions: contents: read`, concurrency groups (cancel superseded
  branch runs, never `main`/tags), `blood pkg fetch --frozen` + frozen lock verification (`git diff --exit-code`),
  failure artifacts for test/pg/bench logs, and the pinned installer (`raw/v0.0.23/tools/install/install.sh
  --version 0.0.23` + `blood --version` assertion) across all workflows.
- 241 tests green on `main`.

## [0.9.0] — 2026-12-25

### Changed

- Toolchain upgraded **Blood 0.0.21 → 0.0.23** (`workspace.blood` pin + `package.lock` refreshed;
  the obsolete repo-local `.blood/` store removed, 0.0.23 keeps its workspace store in the user cache).
  The whole workspace compiles unchanged on 0.0.23; 209 tests + bench, 10 refusal cases, differential
  fuzz (500 cases) and the real PostgreSQL integration all pass.
- `sql.sqlite` on 0.0.23 requires `.Process` and `.Tty` capabilities: grants added to the package
  capability ceilings (`pkg/clot` `test_caps`, `pkg/clot.cli` `caps`/`test_caps`, `pkg/clot.test`, `bench`)
  and workspace grant.
- `clot doctor` reports `toolchain: 0.0.23`; bench `env.blood_version` is `0.0.23`; refusal harness
  pins 0.0.23; docs (`README`, `AGENTS.md`, `docs/*`) updated to the new toolchain.
- Bench re-run on 0.0.23 (release, 100 iterations, shared loaded host): new verification section in
  `docs/benchmarks.md` and refreshed README headlines — `workload.blog_memory` 1.06 ms/iter, 4 300 ops/s,
  0.96× baseline; `crud.create` min 7.5 µs (vs 9.1 on 0.0.21), `find` min 4.5 µs, `diff_100` 2.3 µs,
  `catalog_direct_100` 0.21 ms vs 261 ms replay, `plan_blog` 28 µs. No performance regression observed
  on `min` values; p50s inflated by host load ≈ 37–55 (caveat documented).

## [0.8.0] — 2026-12-24

### Added

- Realistic workload benchmarks (WP-14.1): a 9-step blog + stock loop (create user + 5 posts, upsert tags +
  10 links, load `has_many`/`belongs_to`/`many_to_many` relations, keyset page, patch, upsert,
  soft-delete/restore, stock transaction) measured in memory and on a file-backed WAL database, against a
  hand-written spatter/SQL baseline; `migrate.plan_blog` (6-table plan). Release, 100 iterations, Mac mini
  Apple M4: `workload.blog_memory` 0.53 ms/iter, 2 453 ops/s, **1.07×** baseline; file/WAL best iter 643 µs
  vs 430 µs in memory; `plan_blog` p50 15.3 µs. `bench/results.json` gains a `workloads` section.
- README "Benchmarks" section with the headline numbers and a methodology caveat; `docs/benchmarks.md`
  "Realistic workloads" section.
- `docs/contracts.md` API tiers (Stable / Experimental / Internal) + Compatibility & versioning policy,
  mirrored in `docs/spec.md` §4 and `docs/architecture.md` (WP-14.3).

### Changed

- CI polish (WP-14.2): `timeout-minutes` on `clot.yml`; new informational `.github/workflows/bench.yml`
  (weekly + `workflow_dispatch`) running the full release bench and uploading `bench/results.json` via
  `actions/upload-artifact@v7`; `docs/contributing.md` updated.

## [0.7.0] — 2026-12-24

### Added

- `has_one` per-parent `LIMIT 1` pushed into SQL with the same portable window query as `has_many`
  (`ROW_NUMBER() OVER (PARTITION BY fk ORDER BY order, pk) <= 1`), SQLite + PostgreSQL, chunk 500,
  golden SQL, tie-breaking/chunking/empty-parent tests and a Postgres recorder test.
- MIT `LICENSE` and `SECURITY.md` (private vulnerability reporting, threat-model pointer).
- WP-13.3 `docs/production-readiness.md` re-audit: 12 axes recomputed against v0.6.0 with verified evidence.

### Changed

- Migration hot-path micro-optimizations (WP-13.2, release bench, 200 iterations, shared host):
  - `parse_sqlite_ddl`: zero-allocation keyword matching, column constraints pushed once, redundant
    `DdlTable`/`TableCat`/column clones removed, FK loop skipped when a table has no FK.
  - `diff`: fast path when `renames` is empty and `model == target`, index-based `topo_order`.
  - `canonical`: renders without cloning the catalog, escapes straight into a pre-sized buffer.
  - Measured (min / p50 ns): `catalog_direct_3` 11.8/12.0 µs → 3.2/6.0 µs; `catalog_direct_100`
    215/421 µs → 102/107 µs; `diff_100` 105/162 µs → 2.2/2.3 µs; `canonical_hash_100` 95/99 µs → 37/40 µs.
    Details and methodology caveat in `docs/benchmarks.md`.
- Docs drift fixed after the re-audit: `docs/spec.md` gates and test counts, `docs/contributing.md` CI table
  (7 blocking jobs, `blood pkg fetch`, `actions/checkout@v7`), `docs/architecture.md`
  (`model_catalog_direct` is the default path), `pkg/clot/package.blood` capability comment, README status.

## [0.6.0] — 2026-12-24

### Added

- `has_many` per-parent SQL `LIMIT` via a portable window function:
  `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY <order>)` subquery with `WHERE "__clot_rn" <= ?`
  (default order by target PK, chunking 500 preserved, SQLite 3.25+ and PostgreSQL; `limit == 0`
  keeps the previous SQL byte-identical). Golden SQL, tie-breaking/chunking/empty-parent tests and a
  Postgres recorder test.
- Migration golden fixtures (`fixtures/`, 50 scenarios with `expected.txt` + `expected.json`
  byte-for-byte, `pkg/clot.cli/fixtures_tests.blood`, `fixtures/regen.sh`) — closes the G3 gap
  of the spec (≥ 40 scenarios).
- `clot.Observer` (Noop / Metrics): per-scope `sql.Db` layer counting observed operations by kind and
  table with `clot.ObserverCtrl` (`total`, `count_kind`, `count_table`, `snapshot`, `reset`), Mutex-protected,
  clockless; tests and `docs/observability.md` / `docs/contracts.md` updates.

### Changed

- `docs/STATUS.md` refreshed to v0.6.0 (CI: 7 blocking jobs, `blood pkg fetch`, `actions/checkout@v7`,
  `postgres:18-alpine`); `docs/spec.md` §4.3 and `docs/cookbook.md` reflect the windowed `has_many` limit.

## [0.5.0] — 2026-12-24

### Added

- Dialect-generic entities: `@derive(clot.Entity, ...)` accepts `dialect: "sqlite"` (default) or
  `dialect: "pg"` on `EntityAttrs`, `SoftDeleteAttrs`, `RelationAttrs`; runtime
  `clot.internal.<op><D, T, …>` parameterized by `D: spatter.Dialect` (SQL `$N`, `RETURNING`, `ON CONFLICT`).
  DDL `pg_create_table_sql`, tests `sql.Recorder(Postgres)` and a real integration test gated by `PG_URL`
  (`pkg/clot/derive/entity_pg_tests.blood`). PG remains dev-only (Blood crypto/TLS unaudited).
- SQL golden tests: 16 tests (`pkg/clot/golden_sql_tests.blood`, `pkg/clot/derive/golden_relations_tests.blood`)
  locking the exact SQL text, typed/ordered binds and neutralization of a hostile value
  `'); DROP TABLE gs_users; --`.
- Extended DDL fuzz (`fuzz/differential.py`): `STRICT`, `WITHOUT ROWID`, `CHECK`, composite PKs,
  `AUTOINCREMENT`, `NOT NULL UNIQUE`, varied defaults, `NUMERIC` outside STRICT, `IF NOT EXISTS`.

### Fixed

- `catalog_from_ddl`: for a `WITHOUT ROWID` table with an `INTEGER` primary key, SQLite numbers the PK index
  after the `UNIQUE` indexes (`_2`, `_3`); the catalog assigned `_1` and the diff drifted wrongly
  (regression tested in `parse_sqlite_ddl_tests.blood`).

## [0.4.0] — 2026-12-24

### Added

- Differential fuzz against `sqlite3`: `fuzz/differential.py` (Python stdlib) + Blood probe
  `differential_probe_tests.blood`; 0 divergence over 1000 cases × 3 seeds and 5000 cases seed 42.
- Real `PoolTasks` concurrency: 4 writers × 25 `create_in` under `tx_retry_write`, concurrent CAS,
  Busy without retry (12 `concurrency` tests); `.Scheduler` added to `test_caps` of `pkg/clot`.
- Full, blocking CI: jobs `check`, `test`, `pbt`, `refusals`, `pg` (postgres:16 service),
  `bench --quick`, `docs` (7 jobs, no more `continue-on-error`).
- `tools/check_docs.sh`: fails if a stale API pattern reappears in the docs or if a cited path
  does not exist.

### Changed

- `docs/spec.md` realigned with the delivered code (revision 2026-12-24); README v0.4.0; `docs/contributing.md`
  and `docs/STATUS.md` up to date.

## [0.3.0] — 2026-12-24

### Added

- Honest and reproducible benchmarks (`bench/`, `docs/benchmarks.md`): 11 scenarios with spatter/sql/N+1
  baselines, warmup, N iterations, min/p50/p95/max, `bench/results.json` (env, version, date);
  `bench/run.sh [--release|--dev] [--quick]`.
- "Production ready" audit across 12 axes with evidence: `docs/production-readiness.md`.
- E2E tests on a real SQLite file (`pkg/clot.cli/e2e_tests.blood`): generate → verify → migrate → check,
  WAL, entities on the file, idempotence, drift; `docs/usage.md` §11.
- Security review (`docs/security.md`) + 17 adversarial tests (`pkg/clot/security_tests.blood`,
  `pkg/clot.cli/security_tests.blood`); `tools/check_refusals.sh` harness (10/10).

### Fixed

- **Security**: `scaffold_sqlite` (`introspect`) neutralizes line breaks in a multi-line `DEFAULT`
  (a SQLite default could inject Blood code lines into the generated source).
- `page(after, 0)` returned 1 row instead of an empty page.
- Bench run directly (`blood test bench`) no longer exceeds the default timeout (5 iterations,
  `bench/run.sh` forces 200).

## [0.2.0] — 2026-12-24

### Added

- `clot introspect --db PATH [--out FILE]`: Blood entity scaffold from an existing SQLite database
  (`clot.migrate.scaffold_sqlite`, types/`Option`/PK/unique/default/FK).
- Model catalog **without DDL replay**: `clot.migrate.catalog_from_ddl` / `model_catalog_direct`
  (parser dedicated to `spatter.sqlite.create_table_sql` DDL, equivalence proven over 64 random
  schemas + edge cases). `diff.plan` and the CLI use it by default: **0.22 ms for 100 tables**
  vs ~36 ms with replay.
- Observability: `clot.LogQueries` layer on top of `sql.Db` (logs `std.Log` target `"clot.query"`,
  kind/table/param_count) + `docs/observability.md`.
- Examples `examples/inventory` (version, soft-delete, keyset pagination, transactions, QueryBudget) and
  `examples/ci` (+ `.github/workflows/clot.yml`).
- Compile-fail harness `refusals/` (9 cases + control) and `tools/check_refusals.sh` (+ CI job `refusals`).
- Concurrency tests (`pkg/clot/concurrency_tests.blood`): tx, Busy retries, CAS Conflict, stress,
  pagination, deterministic scope/fork.
- Docs: `architecture.md`, `contributing.md`, `concurrency.md`, `cookbook.md` (12 recipes),
  `usage.md`, `observability.md`.

### Changed

- `clot.Error` reduced to `Conflict | Usage` (never-raised variants removed), orphans deleted
  (`TableDef.as_table`, `is_rename_step`, `clot.internal.find_by`), `docs/contracts.md` aligned.
- CLI: `--rename <table>.<from>:<to>` (repeatable) for `plan`/`generate`, `pkg/clot.cli` lint at 0 findings.
- `blood lint`: 0 findings across the whole workspace (pkg, examples, bench).

### Fixed

- `bench/run.sh` (duplicate `--release` flag), docs editions conflict, unnecessary clones.

## [0.1.0] — 2026-12-24

First releasable version: **pre-alpha**, SQLite runtime target (`sql.sqlite`), Blood 0.0.21 toolchain.
PostgreSQL is experimental and unaudited.

### Added

- `@derive(clot.Entity)`: `query`, `find`, `find_or_fail`, `exists`, `create`, `create_many`, `save`,
  `patch`, `patch_at`, `upsert`, `destroy`, `page`, `alive`, `soft_delete`, `restore`, `TableDef`,
  `impl clot.InternalPk`, and the `_in(tx)` variants of these functions.
  Attribute opt-ins: `timestamps`, `version` (optimistic CAS), `soft_delete`, `conflict` (upsert target),
  `renamed_from`. Mirror payloads `T.ClotNew` / `T.ClotPatch`.
- `@derive(clot.Relations)`: batched `R.load(parents)` for `has_many`, `has_one`, `belongs_to`,
  `many_to_many`, with chunking by 500 keys, CRUOR-side `order`/`limit`, `Vec<clot.With<M, R>>`,
  mandatory sentinel field `_parent: Option<Parent> = .None`.
- `clot.migrate`: SQLite catalog (`PRAGMA table_info` / `foreign_key_list` / `index_list` /
  `sqlite_master`), canonical catalog + SHA-256 hash, `diff` / `plan` with blocking `Problem`s
  (`MissingInDb`, `MissingInModel`, `TypeChanged`, `NullabilityChanged`, `DefaultChanged`,
  `UniqueChanged`, `ForeignKeyChanged`, `PrimaryKeyChanged`, `NeedsRewrite`), `NNNN_name.sql` files,
  `-- clot: destructive (<reason>)` marker, `migrations.gen.blood` module rendering, `verify_files`,
  `Rename` renames (`--rename <table>.<from>:<to>`), properties P1–P4.
- `clot.cli`: library `clot.cli.run(tables, argv) -> u8` with `plan`, `generate`, `migrate`,
  `check`, `verify`, `snapshot`, `doctor`; flags `--json`, `--dir`, `--db`, `--gen`, `--dry-run`,
  `--allow-destructive`, `--rename`; exit codes 0 (ok), 1 (blocked/drift/problem), 2 (usage).
- `clot.test`: in-memory SQLite harness (`install`, `assert_queries`) and `sql.QueryBudget` budget.
- `examples/blog`: end-to-end example (entities, `has_many`/`belongs_to`/`many_to_many` relations,
  `0001_init.sql` migration, embedded CLI, transaction, in-memory SQLite tests).
- `pkg/clot/migrate/introspect_pg.blood`: PostgreSQL database introspection (`information_schema`,
  `pg_indexes`) into `Catalog`, tested via `sql.Recorder`, plus a real integration test gated by `PG_URL`
  (`pg_integration_tests.blood`, no-op without a server); `pg_enabled()` reflects `PG_URL`.
- `pkg/verify` properties: `P-diff`, `P-safety`, `P-create`, `P-catalog`, `P-pagination`, `P-loader`.
- Migration convergence fuzz (24 LCG seeds) in `pkg/clot/migrate/convergence_tests.blood`
  and script `fuzz/run.sh`.
- Bench `bench/` (catalog 3/100 tables, `diff(cat, cat)` 3/100 tables, CRUD create+find) and
  `bench/run.sh`; reference results in `bench/README.md`.
- Documentation: `docs/contracts.md`, `docs/migrations.md`, `docs/roadmap.md`, `docs/spec.md`,
  `docs/STATUS.md`, `skills/clot/SKILL.md` (8 recipes), `README.md`.
- GitHub Actions CI: `blood check`, lint, tests `pkg/clot`, `pkg/clot.cli`, `pkg/clot.test`,
  `examples/blog`, `bench`, and optional pbt/fuzz job (`-k P-` and `-k convergence`).

### Changed

- Contract revision (2026-12-24): `T.update` / `T.delete` remain `spatter` builders; clot emits
  `T.save(row)` (CAS) and `T.destroy(id)`.
- Write payloads are `T.ClotNew` and `T.ClotPatch` (no `T.New`/`T.Patch` nameable in emitted code).
- No generated `find_by_<field>`: `T.query().filter(T.cols().<field>.eq(x)).opt()?`.
- `@derive(clot.Relations)` now requires the `_parent` sentinel field.
- `soft_delete` is an opt-in and filters nothing automatically (add `.filter(T.alive())`).
- v1.0 runtime target = SQLite; helpers emitted by the deriver target `spatter.sqlite.Sqlite`.
- `examples/*` and `bench` are Blood workspace members; the CLI is a library, not a standalone binary.

### Fixed

- No behavior fixes: first version. (The compiler cache `.blood/` is no longer tracked,
  `bench/results.json` is a generated output ignored by git, and `pkg/clot.cli` has no lint warnings.)

### Known limits (v0.1.0)

- **PostgreSQL**: introspection delivered (`sql.Recorder` tests + real integration gated by `PG_URL`,
  no-op without a server; no PG server in CI). Unaudited, dev-only.
  PG introspection limits: `current_schema()` only, no multiple schemas; simple `indexdef` parsing
  (no expression/partial/include indexes); type precision lost
  (`varchar(255)` → `TEXT`); composite FKs approximated; `unique` = single-column constraints.
- **Soft delete**: `alive`, `soft_delete`, `restore` (and their `_in` variants) are emitted even without
  `soft_delete: true` (WP-1.1c pending); calling them on an entity without `deleted_at` fails.
- **Dialect**: the deriver does not read the dialect of `T.table()`; entity helpers target SQLite.
- **Fuzz**: internal convergence `diff → apply → canonical` over 24 seeds, not a differential fuzz against
  the `sqlite3` CLI (3,000 targeted cases not reached).
- **Bench**: `catalog 100 tables` ≈ 38.5 ms in release (indicative budget 40 ms); in dev mode ≈ 778 ms.
  The `diff` budgets (3 tables ≤ 10 ms, 100 tables ≤ 40 ms) are largely met.
- **Migrations**: no `DROP`, `ALTER COLUMN` or table rebuild generated; any non-automatic
  case remains a blocking `Problem`. No down-migrations. No MySQL.
- **Observability**: no dedicated `clot.Observer` option (`sql.SlowLog` / `QueryBudget` /
  `Recorder` layers remain usable); `examples/inventory` and `examples/ci` not delivered.
