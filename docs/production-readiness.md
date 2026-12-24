# "Production ready" status — WP-13.3 re-audit

> Audit dated 2026-12-24, base `main` = `4efb429` (tag `v0.6.0`), Blood toolchain **0.0.21**,
> work done on branch `w13-audit`. Supersedes the WP-9.2 audit (v0.2). Each status points to
> verifiable evidence: file + line, or command + exact output. No number is estimated.

Overall verdict: **good for SQLite use in pre-alpha (0.x)** — the v0.2 blockers around CI,
golden fixtures and observability are closed. Still not for 1.0 while the "top risks" below
remain open: no `LICENSE` file, PostgreSQL dev-only on unaudited crypto/TLS, and documentation
drift in `README.md`/`docs/spec.md`/`docs/contributing.md`/`docs/architecture.md`.
No SQL injection, no trap/assert in library code, no destructive migration generated.

## Summary

| # | Area | Status | Short evidence |
|---|---|---|---|
| 1 | SQL safety | PASS | spatter validates + quotes; `sql.ident` for PRAGMAs; `quote_ident` for emitted DDL; `security_tests` 9 + 8 |
| 2 | Error handling | PASS | 4 `catch` in lib, all documented; 0 `??`; 78 `pub fn`, `fails` enforced |
| 3 | Traps/asserts (lib) | PASS | 0 occurrences; `blood lint` = 0 findings |
| 4 | Migrations | PASS | no DROP/RENAME outside marked `--rename`; 50 byte-for-byte fixtures (G3 closed); checksum via `sql.migrate` |
| 5 | Concurrency / ownership | PASS | 0 `static`/`global`/`Shared`; `.Scheduler` in `test_caps`; 12 concurrency tests incl. 4 `PoolTasks` contention tests |
| 6 | Observability | PASS | `clot.LogQueries` (2 tests) + `clot.Observer` Noop/Metrics (4 tests); `observer_tests` / `observe_tests` |
| 7 | Tests | PASS | 205 listed (`pkg/clot` 145, `clot.cli` 45, `clot.test` 5, `blog` 7, `inventory` 2, `bench` 1); 204 in CI `test` job + 1 in `bench` job; differential fuzz, 6 PBT, 10 refusals |
| 8 | CI | PASS (caveats) | 7 blocking jobs (`check`, `test`, `pbt`, `refusals`, `pg`, `bench`, `docs`), `blood pkg fetch`, `actions/checkout@v7`, `postgres:18-alpine`; installer still unpinned, release bench outside CI |
| 9 | Dependencies & crypto | PARTIAL | toolchain 0.0.21, spatter pinned rev, `sql.pg` test-only; **no LICENSE / SECURITY.md**; PG crypto unaudited |
| 10 | Compatibility & versioning | PARTIAL | tags v0.1.0→v0.6.0 + CHANGELOG + packages 0.6.0; README/spec still announce v0.3.0; API tiers untyped |
| 11 | Docs | PARTIAL | `sh tools/check_docs.sh` ok; examples in CI; known drift in README/spec/contributing/architecture |
| 12 | Known limitations | PASS | documented in `docs/status.md`, `docs/security.md`, `docs/concurrency.md`, `docs/observability.md`, `docs/benchmarks.md` |

Commands executed (in this worktree, `export PATH="$HOME/.blood/bin:$PATH"`):

```text
blood --version                                                   -> blood 0.0.21 (#6a1e4800, store vintage #84dcf744)
blood check                                                       -> ok: check (22.5 s)
blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench
                                                                  -> ok: 0 lint findings (6.2 s)
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory
    -> ok listed=0 picked=204 executed=204 passed=204 failed=0 skipped=0 refused=0 (357.9 s)
blood test --list <pkg>                                            -> 145 / 45 / 5 / 7 / 2 / 1 = 205 listed
sh tools/check_refusals.sh                                        -> 10 OK lines (9 cases + control), exit 0 (48.7 s)
sh tools/check_docs.sh                                            -> ok: docs conformant (stale patterns: 0, cited paths: all present)
./bench/run.sh --quick                                            -> bench test 1 passed; quick-run p50s load-affected (see §7)
```

## 1. SQL safety — PASS

- Runtime queries: 100% through spatter (`spatter.select/insert/update/delete`), which **validates**
  identifiers (`validate_ident`) and quotes them on render; values go through bound parameters
  (`spatter.Column.eq`, `in_array`, etc., in `pkg/clot/entity.blood` and `pkg/clot/relations.blood`).
- SQLite introspection: only `sql"…"` literals with identifier interpolated by `sql.ident`, which
  validates and quotes: `pkg/clot/migrate/introspect_sqlite.blood:93,96,97,103`; parameterless query
  at line 155.
- PG introspection: constant queries with no interpolation (`pkg/clot/migrate/introspect_pg.blood`).
- DDL emitted by `diff`: identifiers passed through `quote_ident` (doubles `"`), used for
  `ALTER TABLE … ADD COLUMN`, `ALTER TABLE … RENAME COLUMN`, `CREATE [UNIQUE] INDEX`
  (`pkg/clot/migrate/diff.blood:269-280` area). This is a local escaping function, but names come
  from the compiled model or from introspection, never from runtime input. A form gap, not a security one.
- Adversarial tests: `pkg/clot/security_tests.blood` (9 tests) and
  `pkg/clot.cli/security_tests.blood` (8 tests); threat model and guarantees in `docs/security.md`.
- Golden SQL tests lock the emitted SQL text and typed/ordered binds:
  `pkg/clot/golden_sql_tests.blood` (13) + `pkg/clot/derive/golden_relations_tests.blood` (3).

## 2. Error handling — PASS

- `catch` in `pkg/clot/**` outside tests: **4 occurrences**, all legitimate:
  - `pkg/clot/migrate/files.blood:32`: `read_text` → `Malformed` becomes `clot.Error.Usage`, the rest
    is re-propagated (`?`).
  - `pkg/clot/derive/entity.blood:681`, `derive/relations.blood:512`,
    `derive/soft_delete.blood:160`: compile-time conversion `std.meta.Refused` →
    `DerivePlan.Refuse` (a derive refusal, not a swallowed error).
- `??`: 0 occurrences in `pkg/clot/**` outside tests.
- Signatures: 78 `pub fn` in `pkg/clot` outside tests; the Blood compiler enforces `fails` on every
  fallible function; the only functions without `fails` are pure or build plans.
- Errors are unwrapped `sql.Error` (mapping table in `docs/contracts.md`); `clot.Error` carries only
  `Conflict { expected, actual }` and `Usage`.

## 3. Traps / asserts in library code — PASS

- `rg -n '\b(assert|trap|unreachable|panic)\b' pkg/clot --glob '!**/*_tests.blood'` → **0** occurrences.
- `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench` →
  `ok: 0 lint findings`.
- The only possible implicit panics remain indexed accesses (reviewed: `entity.blood` `page`,
  `relations.blood`, `diff.blood` — bounded by `Vec` lengths).

## 4. Migrations — PASS

- No generated `DROP`/`TRUNCATE`/`ALTER COLUMN`/rebuild: `pkg/clot/migrate/diff.blood`
  only emits `CREATE TABLE` (spatter DDL), `ALTER TABLE … ADD COLUMN`, and
  `CREATE [UNIQUE] INDEX`; `RENAME COLUMN` only via explicit `renames`, marked
  `destructive: true`. Everything else is a blocking `Problem`, and a `Problem` forbids any
  destructive step (`props_tests.blood`, P1/P-safety).
- Marker + flag: `verify_files` requires `-- clot: destructive` on destructive SQL
  (`pkg/clot/migrate/verify.blood:28-31`), and the CLI requires `--allow-destructive`.
- Checksum & atomicity: `sql.migrate` (toolchain 0.0.21) checks SHA-256, `MigrationMismatch`,
  applies each migration in a `tx_write`; called by `pkg/clot.cli/cmd_migrate.blood`.
- `--dry-run`: JSON, no write; tested in `cli_tests.blood`.
- Rollback: `sql.tx`/`sql.tx_write` (transactional); tested in `concurrency_tests.blood`.
- Down-migrations: absent by design (`docs/migrations.md`).
- **G3 closed (v0.6.0)**: `fixtures/` holds 50 scenarios (`model.sql`/`target.sql`/optional
  `renames.txt`/`model_indexes.txt`/`target_indexes.txt` + `expected.txt` + `expected.json`),
  asserted byte-for-byte by `pkg/clot.cli/fixtures_tests.blood` (also P1/P2 on every plan);
  `fixtures/regen.sh` regenerates them. `fixtures/README.md` lists all 50.

## 5. Concurrency / ownership — PASS

- `rg '\b(static|global|Shared)\b' pkg/clot` outside tests → **0** occurrences. No cache, no
  singleton, no global clock (`clot.now_ms` goes through `std.sys.Clock`, `stamp.blood`).
- Scoped linear transactions: `sql.tx` / `sql.tx_write` / `sql.tx_retry_write`; `_in(tx)` variants
  via `provide { sql.InTx(tx.id()) }`; CAS via `WHERE pk = ? AND version = ?`.
- Bounded transient maps in `relations.blood` (`rel_group` / `rel_many_to_many`); no state kept
  between calls.
- `pkg/clot/package.blood` now declares `.Scheduler` in `test_caps`, and `concurrency_tests.blood`
  has **12 tests** including real OS-task contention with `std.tasks.PoolTasks`:
  4 writers × 25 rows (100 rows, 0 failures), concurrent CAS (1 winner + 1 Conflict), CAS with
  re-read (version 2), and `Busy` not retried with `MemoryWith(busy_ms: 0)`.
- Remaining limits (documented in `docs/concurrency.md` and `docs/status.md`): SQLite Memory only
  (no WAL/disk contention test here), immediate retries without backoff.

## 6. Observability — PASS

- `clot.LogQueries` (`pkg/clot/observe.blood`): stateless `sql.Db` layer, target `"clot.query"`,
  fields `kind`, `table` (if detectable), `param_count` — never a value or SQL text.
  `std.Log.enabled(.Info, "clot.query")` short-circuits. Tests: `pkg/clot/observe_tests.blood` (2).
- `clot.Observer` (`pkg/clot/observer.blood`, shipped v0.6.0): `ObserverMode.Noop` (pass-through,
  no state) and `ObserverMode.Metrics` (counts by kind and table, Mutex-protected, per-scope,
  clockless) with `clot.ObserverCtrl` (`total`, `count_kind`, `count_table`, `snapshot`, `reset`).
  Tests: `pkg/clot/observer_tests.blood` (4: Noop, Metrics, nesting with `QueryBudget`/`ReadOnly`,
  scope isolation).
- `docs/observability.md` documents both layers plus `sql.SlowLog`, `sql.QueryBudget`,
  `sql.ReadOnly`, `sql.Recorder`; `docs/contracts.md` freezes the `Observer` surface.
- Bench (`docs/benchmarks.md`): `LogQueries` with a silent sink adds <1 µs to `find`.
- Limitations: no timing in `clot.query` (use `sql.SlowLog`); simple 1-token table detection;
  counters per-scope only.

## 7. Tests — PASS

`blood test --list <pkg>` (count of listed tests):

| Module | Listed tests |
|---|---:|
| `pkg/clot` | 145 |
| `pkg/clot.cli` | 45 |
| `pkg/clot.test` | 5 |
| `examples/blog` | 7 |
| `examples/inventory` | 2 |
| `bench` | 1 |
| **Total** | **205** (204 in the CI `test` job, 1 in the CI `bench` job) |

- `pkg/clot` coverage: `diff_tests` 16, `golden_sql_tests` 13, `concurrency_tests` 12,
  `relations_tests` 10, `files_tests` 10, `pkg/clot.cli/cli_tests` 19 + `args_tests` 10,
  `security_tests` 9 (+ 8 CLI), `entity_pg_tests` 8, `entity_tests` 6, `props_tests` 6,
  `parse_sqlite_ddl_tests` 5, `catalog_tests` 5, `pg_tests` 5, `entity_tx_tests` 5,
  `entity_version_tests` 4, `observer_tests` 4, `scaffold_tests` 4, `migrate/pbt_tests` 4,
  `entity_save_tests` 3, `entity_upsert_tests` 3, `golden_relations_tests` 3, etc.;
  `observe_tests`, `gen_tests`, `pbt_tests` 2 each; `fixtures_tests`, `e2e_tests`,
  `convergence_tests`, `differential_probe_tests`, `entity_tests` (top) 1 each.
- Full suite executed in this audit (dev, 357.9 s): `ok listed=0 picked=204 executed=204
  passed=204 failed=0 skipped=0 refused=0` — `pkg/clot pkg/clot.cli pkg/clot.test examples/blog
  examples/inventory`.
- PBT (`pkg/verify`): 6 `P-*` tests: `P-diff`, `P-safety`, `P-create`, `P-catalog`,
  `P-pagination`, `P-loader`. Blocking in CI (`pbt` job).
- Convergence fuzz: `convergence_tests` (24 LCG seeds), included in the `pbt` job.
- Differential fuzz against `sqlite3`: `fuzz/differential.py` + probe
  `pkg/clot/migrate/differential_probe_tests.blood`; documented passes 500 / 2,000 / 5,000 cases
  with 0 failures (`fuzz/README.md`, `docs/status.md`). Run manually (needs Python `sqlite3`).
- Compile-fail refusals: `sh tools/check_refusals.sh` → 10 `OK` lines (9 cases + `control_ok`),
  exit 0. Blocking in CI (`refusals` job).
- Golden migration fixtures: 50 scenarios via `pkg/clot.cli/fixtures_tests.blood` (G3).
- Bench: `./bench/run.sh --quick` passed (1 test). This quick run was executed on a loaded machine
  (shared Mac mini): its p50s are noise-affected (e.g. `relations.load1000` 91 ms vs 10.8 ms
  reference) and must not be cited as performance evidence; the reference 200-iteration numbers
  are in `docs/benchmarks.md` (Mac mini M4, release).

## 8. CI — PASS (with caveats)

`.github/workflows/ci.yml` now runs **7 blocking jobs**, all with `timeout-minutes`, all starting
with `actions/checkout@v7` and (where Blood runs) `blood pkg fetch` after installing the toolchain:

- `check` (10 min): `blood check`, `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog
  examples/inventory bench`.
- `test` (20 min): `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory`
  (the bench has its own job).
- `pbt` (15 min): `blood test pkg/clot -k "P-"` then `blood test pkg/clot -k convergence`
  (`-k` does not accept alternation: two steps). **Blocking** (no `continue-on-error`).
- `refusals` (10 min): `sh tools/check_refusals.sh`.
- `pg` (10 min): `postgres:18-alpine` service (port 5432, `pg_isready` healthcheck), `PG_URL` on
  `127.0.0.1:5432` with `sslmode=disable`, `blood test pkg/clot -k "pg integration"`.
- `bench` (10 min): `./bench/run.sh --quick` (20 iterations).
- `docs` (5 min): `sh tools/check_docs.sh`.

`.github/workflows/clot.yml` covers the `examples/ci` example (generate + drift diff, verify,
migrate, check) on `ubuntu-latest` (it has no `timeout-minutes`).

Remaining caveats:

- The Blood installer is still downloaded from `install.sh` at HEAD in every workflow (not pinned
  by checksum); only `workspace.blood` (`toolchain: "0.0.21"`) and `tools/check_refusals.sh` pin it.
- The `bench` job runs `--quick` (20 iterations), not the 200-iteration release report; the
  `bench/results.json` reference numbers are not regenerated in CI.
- The `pg` job uses `sslmode=disable` (dev-only posture); the PG crypto/TLS path is not exercised.

## 9. Dependencies & crypto — PARTIAL

- Toolchain: `workspace.blood:4` `toolchain: "0.0.21"`; documented installer (README).
- spatter: pinned by rev `b8f8e0887ccedbe675e6743bdd0e703091c1d7c8` in `pkg/clot/package.blood`,
  `pkg/clot.cli/package.blood` and `pkg/clot.test/package.blood`, locked in `package.lock`
  (with blake3 hash).
- `sql`, `sql.sqlite`, `sql.pg`, `verify`: `.Blood` source from the toolchain.
- `sql.pg`/`pg`/`pool`/`tls`/`tls.io`: declared in `test_deps` only, never in runtime
  dependencies of `pkg/clot`.
- Capabilities: `pkg/clot` has `caps: [.Clock]`; `pkg/clot.cli` has `[.Clock, .Fs, .Stdio]` — no
  network in the core.
- Caveats: (a) no crypto or TLS is used by the core; `sql.pg`/`pg` bundle unaudited crypto →
  PG is **dev-only**; (b) **no `LICENSE` file** and **no `SECURITY.md`** in the repository at
  `v0.6.0` (verified: `test ! -e LICENSE`, `test ! -e SECURITY.md`).

## 10. Compatibility & versioning — PARTIAL

- `CHANGELOG.md` up to date through 0.6.0 (Keep a Changelog); annotated tags `v0.1.0` → `v0.6.0`
  (verified `git tag`); all three `package.blood` are at `version: "0.6.0"` and
  `docs/status.md` is headed v0.6.0.
- Drift: `README.md:3,10` still announces **v0.3.0**; `docs/spec.md:4` and its §2 architecture block
  cite v0.3.0.
- No formal per-symbol API tiers: `docs/contracts.md` §"Stable public surface (v0.1)" still uses the
  v0.1 heading; `docs/spec.md` §6 mentions stable/experimental tiers but `contracts.md` does not
  mark any symbol experimental.
- Already logged breaking changes (0.1.0 "contract revision", 0.2.0 reduced `clot.Error`, etc.).

## 11. Docs vs code — PARTIAL

Verification tools and examples:

- `sh tools/check_docs.sh` → `ok: docs conformant (stale patterns: 0, cited paths: all present)`
  on `README.md`, `docs/spec.md`, `docs/usage.md`, `docs/cookbook.md`, `skills/clot/SKILL.md`.
- `examples/blog` (7 tests) and `examples/inventory` (2 tests) run in the CI `test` job;
  `examples/ci` runs in `clot.yml`; `bench` runs in its own CI job.
- `docs/status.md` matches the verified counts (204 CI tests + 1 bench, 7 CI jobs, 50 fixtures).

Documentation drift still present (outside this WP's editing scope):

- `README.md:3,10`: still v0.3.0; the "Not delivered / partial" list still says `clot.Observer`,
  differential fuzz and `fixtures/` goldens are not delivered — all three shipped since v0.6.0.
- `docs/spec.md:524-525`: still says **167 tests** (`pkg/clot` 98, `pkg/clot.cli` 35, CI 165) —
  actual is 205 listed / 204 in CI; `docs/spec.md:541-557` still describes G1/G7/G9 with the old
  `pbt-fuzz` non-blocking job and "no live PG / no release bench", whereas 7 blocking jobs now exist.
- `docs/architecture.md:174`: says `model_catalog_direct` is "not yet wired into `diff`/`plan`" —
  false since WP-8.1 (default path of `diff.plan` and CLI).
- `docs/contributing.md:43`: says "A `docs` job does not exist as long as `tools/check_docs.sh` is
  not present" — the script exists and the job exists in `ci.yml`; §8 "Test capabilities" still says
  `pkg/clot` does not have `.Scheduler` in `test_caps` — it does (`pkg/clot/package.blood:6`).
- `pkg/clot/package.blood:2` comment says `caps: []` while it is `caps: [.Clock]` (line 5).

## 12. Known limitations — PASS (documented)

- Generated helpers (`@derive(clot.Entity)`, `clot.SoftDelete`, `clot.Relations`): dialect
  `sqlite` (default) or `pg` via the `dialect` attribute; `has_many` per-parent `limit` pushed into
  SQL via `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY ...)`, `has_one` still fetches then keeps
  the first row.
- PostgreSQL: introspection + entity/relations SQL, **dev-only**, unaudited, unaudited TLS crypto;
  real integration runs in CI (`pg` job, `postgres:18-alpine`) and is gated by `PG_URL` locally.
- No generated `DROP`/`ALTER COLUMN`/rebuild; any non-automatic case is a blocking `Problem`.
- No down-migrations; no lazy loading / identity map / dirty checking / second-level cache.
- No pool in `clot` (provided by the host app via `sql.pg`/`pool` in dev); runtime dependency = `sql.Db`.
- `soft_delete` never filters automatically; `alive()` must be added explicitly.
- Fuzzing: internal convergence 24 seeds + differential `sqlite3` fuzzer (500/2,000/5,000 cases
  documented, 0 failures; restricted change subset, no `RENAME`/data/FK change).
- Concurrency: in-memory SQLite only; immediate retries without backoff (real `PoolTasks`
  contention tests exist).
- Observability: no timing in `clot.query` (use `sql.SlowLog`); simple table detection;
  `Observer` counters are per-scope only.
- Tests: `examples/ci` has no Blood test (covered by `clot.yml`); release bench not run in CI.

## Top risks

1. **No license** (`LICENSE` missing) and no `SECURITY.md`: blocking for distributing/consuming
   the package, unchanged from v0.2.
2. **PostgreSQL dev-only + crypto/TLS unaudited**: blocking for a prod PG target. CI now exercises
   PG integration against `postgres:18-alpine` (with `sslmode=disable`), but the engine and the
   `sql.pg` crypto/TLS stack remain unaudited; keep PG off the production path.
3. **Docs drift on the headline version**: `README.md`, `docs/spec.md`, `docs/architecture.md` and
   `docs/contributing.md` still describe v0.2/v0.3 state (167 tests, non-blocking pbt, no PG/bench
   in CI, `model_catalog_direct` not wired, no `.Scheduler`). `check_docs.sh` passes because none
   of these are in its stale-pattern list; a human reader gets the wrong picture.
4. **CI polish remaining**: the Blood installer is unpinned (HEAD), and the release bench report is
   not regenerated in CI (only `--quick`). `clot.yml` lacks `timeout-minutes`.
5. **Writer contention is tested in-memory only**: `PoolTasks` tests prove the retry/CAS logic and
   `Busy` path, but there is no WAL/disk contention or backoff; SQLite single-writer remains a
   deployment constraint.

## Nice-to-have

- Add `LICENSE` + `SECURITY.md`; mark API tiers (stable/experimental) in `docs/contracts.md`.
- Docs: align `README.md` (v0.6.0, move `clot.Observer`, differential fuzz and `fixtures/` to
  delivered), `docs/spec.md` §7 (test counts, 7 blocking jobs, G3 closed, PG/bench in CI),
  `docs/architecture.md:174`, `docs/contributing.md` (docs job, `.Scheduler`), and the
  `caps: []` comment in `pkg/clot/package.blood:2`.
- CI: pin the Blood 0.0.21 installer (or assert `blood --version`), run the 200-iteration bench on
  `main`/tags, add `timeout-minutes` to `clot.yml`.
- Differential fuzz in CI on a small case count; WAL/on-disk contention test; backoff option in
  `tx_retry_write`.
- `diff.blood`: use `sql.validate_ident`/`sql.ident` instead of the local `quote_ident` (already safe).
- CLI: surface the SQL error detail from `sql.migrate` in `cmd_migrate` (today
  "SQL failure on <db>" only); distinguish `MigrationMismatch`/`Usage`.
