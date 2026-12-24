# "Production ready" status — WP-9.2 audit

> Audit dated 2026-12-24, base `main` = `0d85a27` (tag `v0.2.0`), Blood toolchain **0.0.21**,
> work done on branch `w9-prodready`. Each status points to verifiable evidence:
> file + line, or command + exact output. No number is estimated.

Overall verdict: **good for SQLite use in pre-alpha (0.x)** — not for 1.0 while the
"blocker" items below remain open. No SQL injection, no trap/assert in library code,
no destructive migration generated; the gaps are mostly CI, stale docs,
and the missing license.

## Summary

| # | Area | Status | Short evidence |
|---|---|---|---|
| 1 | SQL safety | PASS | spatter validates + quotes; `sql.ident` for PRAGMAs; `quote_ident` for emitted DDL |
| 2 | Error handling | PASS | 4 `catch` in lib, all documented; 0 `??`; `fails { sql.Error[, clot.Error] }` |
| 3 | Traps/asserts (lib) | PASS | 0 occurrences; `blood lint` = 0 findings |
| 4 | Migrations | PASS | no DROP/RENAME outside marked `--rename`; `sql.migrate` checksum; `--dry-run` |
| 5 | Concurrency / ownership | PASS | 0 `static`/`global`/`Shared`; linear tx; bounded local maps; 8 tests |
| 6 | Observability | PASS | `clot.LogQueries`: kind/table/param_count, never values; 2 tests |
| 7 | Tests | PASS | 146 green tests (CI) + 2 `examples/inventory` = 148; pbt, fuzz, 10 refusals |
| 8 | CI | PARTIAL | no PG, pbt/fuzz `continue-on-error`, no release bench, `inventory` missing |
| 9 | Dependencies & crypto | PASS* | toolchain 0.0.21, spatter pinned rev, `sql.pg` test-only; *no LICENSE; PG unaudited |
| 10 | Compatibility & versioning | PARTIAL | tags v0.1.0/v0.2.0 + CHANGELOG, but README/status still say v0.1.0; API tiers untyped |
| 11 | Docs | PARTIAL | 5 examples checked (2 recompiled); known drift in README/status/architecture/spec |
| 12 | Known limitations | PASS | documented (SQLite-only, PG dev-only, no down/lazy/pool, etc.) |

Commands executed (in this worktree, `export PATH="$HOME/.blood/bin:$PATH"`):

```text
blood check                                                       -> ok: check
blood lint pkg/clot pkg/clot.cli pkg/clot.test                    -> ok: 0 lint findings
blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/* bench   -> ok: 0 lint findings
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench
    -> ok listed=0 picked=146 executed=146 passed=146 failed=0 skipped=0 refused=0 (91,7 s)
blood test examples/inventory                                     -> picked=2 executed=2 passed=2
sh tools/check_refusals.sh                                        -> 10 OK lines (9 cases + control), exit 0 (27,6 s)
```

## 1. SQL safety — PASS

- Runtime queries: 100% through spatter (`spatter.select/insert/update/delete`), which **validates**
  identifiers (`validate_ident`) and quotes them on render — `.blood/pkgs/ed8b304…/src/sql_ast.blood:187-189`
  (`SqlWriter.ident`); values go through bound parameters (`spatter.Column.eq`, `in_array`, etc.,
  `pkg/clot/entity.blood:285-339`, `pkg/clot/relations.blood:50-53,150-152,241-243`).
- SQLite introspection: only `sql"…"` literals with identifier interpolated by `sql.ident`, which
  validates (`validate_ident`) and quotes: `pkg/clot/migrate/introspect_sqlite.blood:93,96,97,103`;
  parameterless query: line 155.
- PG introspection: 4 constant queries with no interpolation (`pkg/clot/migrate/introspect_pg.blood:224-227`).
- DDL emitted by `diff`: identifiers passed through `quote_ident` (doubles `"`) —
  `pkg/clot/migrate/diff.blood:255-265`, used lines 270-313. This is not `sql.validate_ident`
  (local function), but escaping is correct and names come from the compiled model or from
  introspection, never from runtime input. A form gap, not a security one.
- `rg 'concat'|'format'` on SQL: no value concatenation into an executed SQL string.
- Tests: `pkg/clot/migrate/diff_tests.blood` (16), `props_tests.blood` (P1–P4, P-safety),
  `files_tests.blood` (`is_destructive` outside comments/literals).

## 2. Error handling — PASS

- `catch` in `pkg/clot/**` outside tests: **4 occurrences**, all legitimate:
  - `pkg/clot/migrate/files.blood:32`: `read_text` → `Malformed` becomes `clot.Error.Usage`, the rest
    is re-propagated (`?`).
  - `pkg/clot/derive/entity.blood:668-671`, `derive/relations.blood:499-502`,
    `derive/soft_delete.blood:150-153`: compile-time conversion `std.meta.Refused` →
    `DerivePlan.Refuse` (a derive refusal, not a swallowed error).
- `??`: 0 occurrences in `pkg/clot/**`.
- Signatures: 78 `pub fn` in `pkg/clot` outside tests; fallible functions declare
  `fails { sql.Error }` or `{ sql.Error, clot.Error }` (`entity.blood:449-520,614-639` for CAS) — the
  Blood compiler enforces `fails`. The only functions without `fails` are pure (`from {}`,
  `now_ms`, `pg_enabled`, `now_assign`) or build plans (`diff`, `verify_files`).
- Only remaining "swallow": `pkg/clot/entity.blood:336` `let _ = (try out.pop()).ok()` in `page`
  (guaranteed non-empty when `has_more`) — no effect, left as-is.
- CLI (out of modification scope): `pkg/clot.cli/cmd_migrate.blood:37-44` converts **every** SQL error
  to `SQL failure on <db>` and loses the detail (`MigrationMismatch { version }`, `Usage`…). Worth
  considering (nice-to-have): display the error.

## 3. Traps / asserts in library code — PASS

- `rg -n '\b(assert|trap|unreachable|panic)\b' pkg/clot --glob '!*_tests.blood'` → **0** occurrences.
- `blood lint pkg/clot pkg/clot.cli pkg/clot.test` → `ok: 0 lint findings`; extended to the examples and
  `bench` → same.
- The only possible implicit panics remain indexed accesses (reviewed: `entity.blood` `page`,
  `relations.blood`, `diff.blood` — bounded by `Vec` lengths).

## 4. Migrations — PASS

- No generated `DROP`/`TRUNCATE`/`ALTER COLUMN`/rebuild: `pkg/clot/migrate/diff.blood`
  only emits `CREATE TABLE` (spatter DDL), `ALTER TABLE … ADD COLUMN` (267-295), and
  `CREATE [UNIQUE] INDEX` (297-317); `RENAME COLUMN` only via explicit `renames`, marked
  `destructive: true` (60-65, 267-276). Everything else is a blocking `Problem` (92-143), and a
  `Problem` forbids any destructive step (163-179; test `props_tests.blood`, P1/P-safety).
- Marker + flag: `verify_files` requires `-- clot: destructive` on destructive SQL
  (`pkg/clot/migrate/verify.blood:32-38`), `cmd_migrate.blood:20-23` requires `--allow-destructive`.
- Checksum & atomicity: `sql.migrate` (toolchain 0.0.21) checks SHA-256, `MigrationMismatch`,
  applies each migration in a `tx_write` (`blood show sql.migrate`: doc lines 18-25); called
  by `pkg/clot.cli/cmd_migrate.blood:33-35`.
- `--dry-run`: `cmd_migrate.blood:28-31` (JSON, no write); test `cli_tests.blood:125-140`.
- Rollback: `sql.tx`/`sql.tx_write` (transactional); test `concurrency_tests.blood:51-67`.
- Down-migrations: absent by design (`docs/migrations.md`).

## 5. Concurrency / ownership — PASS

- `rg '\b(static|global|Shared)\b' pkg/clot` outside tests → **0** occurrences. No cache, no
  singleton, no global clock (`clot.now_ms` goes through `std.sys.Clock`, `stamp.blood:5`).
- Scoped linear transactions: `sql.tx` / `sql.tx_write` / `sql.tx_retry_write`; `_in(tx)` variants
  via `provide { sql.InTx(tx.id()) }` (`entity.blood:541-648`). CAS via `WHERE pk = ? AND version = ?`
  (`entity.blood:449-520`).
- Bounded transient maps: `rel_group` / `rel_many_to_many` size on `parents` and `to_ids`
  (`relations.blood:70-106, 179-243`); no state kept between calls.
- `docs/concurrency.md` + 8 tests (`concurrency_tests.blood:26-225`: commit/rollback, Busy retry,
  exhaustion, CAS `Conflict { expected, actual }`, 500 `create_in` stress, 200/25 pagination, tasks/scope).
- Limitation: `pkg/clot` does not have `.Scheduler` in `test_caps` → `Tasks.Deterministic`; no real
  contention of concurrent writers (documented in `docs/status.md`).

## 6. Observability — PASS

- `clot.LogQueries` (`pkg/clot/observe.blood:164-205`): stateless `sql.Db` layer, target
  `"clot.query"`, fields `kind`, `table` (if detectable), `param_count` — **never** a value or
  SQL text (`oq_emit`, lines 152-162). `run_batch` emits one event per op then delegates once.
- `std.Log.enabled(.Info, "clot.query")` short-circuits (`observe.blood:153`).
- Tests: `pkg/clot/observe_tests.blood` (2 tests: `create`/`find`, DML/batch/transactions/savepoint).
- `docs/observability.md` also describes the `sql.SlowLog`, `sql.QueryBudget`, `sql.ReadOnly`,
  `sql.Recorder` layers. Limitations: no timing in `clot.query`; 1-token table detection.

## 7. Tests — PASS

`blood test --list <pkg>` (count of listed tests):

| Module | Listed tests |
|---|---:|
| `pkg/clot` | 98 |
| `pkg/clot.cli` | 35 |
| `pkg/clot.test` | 5 |
| `examples/blog` | 7 |
| `examples/inventory` | 2 |
| `bench` | 1 |
| **Total** | **148** (146 in the CI command, without `inventory`) |

- `pkg/clot` breakdown (`test "` declarations per file): `diff_tests` 16, `files_tests` 10,
  `concurrency_tests` 8, `relations_tests` 7, `entity_tests` 6, `props_tests` 6, then
  `catalog_tests`/`entity_tx_tests`/`pg_tests` 5 each, `entity_version_tests`/`parse_sqlite_ddl_tests`/`scaffold_tests` 4,
  `entity_save_tests`/`entity_upsert_tests` 3, `gen_tests`/`observe_tests`/`pbt_tests`/`pg_integration_tests` 2,
  `entity_tests` (top) 1, `convergence_tests` 1, `migrate/pbt_tests` 4.
- Error cases: 33 references to `sql.Error.*`/`clot.Error.*` across 7 test files
  (`files_tests`, `diff_tests`, `concurrency_tests`, `entity_upsert_tests`, `entity_version_tests`,
  `entity_tx_tests`, `pbt_tests`) — NotFound, Conflict, Usage, Busy, UniqueViolation.
- PBT (`pkg/verify`): 6 `P-*` tests: `P-diff`, `P-safety`, `P-create`, `P-catalog`, `P-pagination`,
  `P-loader` (200 trials each).
- Convergence fuzzing: 1 `convergence` test (24 LCG seeds, `convergence_tests.blood:134-139`), included
  in the full suite; not a `sqlite3` differential fuzzer (documented limitation).
- Compile-fail refusals: `sh tools/check_refusals.sh` → 10 `OK` lines (9 cases + `control_ok`), exit 0.
- `examples/ci` has **no** Blood test (`blood test examples/ci` → `refused : no matching tests`);
  it is covered by the `clot.yml` workflow (`blood run ci.main -- …`).

## 8. CI — PARTIAL

`.github/workflows/ci.yml` actually does (jobs on `ubuntu-latest`):

- `blood`: installs Blood via `install.sh` (HEAD), then `blood check`,
  `blood lint pkg/clot pkg/clot.cli pkg/clot.test`, `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench`.
- `refusals`: `sh tools/check_refusals.sh`.
- `pbt-fuzz`: `continue-on-error: true` → `blood test pkg/clot -k P-` then `-k convergence`.
- `.github/workflows/clot.yml`: `examples/ci` example (generate+diff, verify, migrate, check).

What it does **not** do:

- No PostgreSQL service: `pg integration` is a no-op without `PG_URL` (gated test).
- pbt and fuzz are not blocking (`continue-on-error: true`).
- No release bench (`./bench/run.sh`): the non-regression guards (G9) do not run in CI.
- `blood test` does not run `examples/inventory` (2 tests) nor lint the examples/`bench`; yet
  `CHANGELOG` 0.2.0 says "lint 0 finding across the whole workspace".
- The Blood installer is not pinned in the workflow (`install.sh` HEAD); only `workspace.blood`
  (`toolchain: "0.0.21"`) and `tools/check_refusals.sh` are.

## 9. Dependencies & crypto — PASS (with caveats)

- Toolchain: `workspace.blood:4` `toolchain: "0.0.21"`; documented installer (README).
- spatter: pinned by rev `b8f8e0887ccedbe675e6743bdd0e703091c1d7c8` in `pkg/clot/package.blood:8`
  and `pkg/clot.test/package.blood:13`, locked in `package.lock` (with blake3 hash).
- `sql`, `sql.sqlite`, `sql.pg`, `verify`: `.Blood` source (toolchain tag `v0.0.21`).
- `sql.pg`/`pg`/`pool`/`tls`/`tls.io`: `test_only: true` in `package.lock`, and `sql.pg` declared in
  `test_deps` of `pkg/clot` — never in runtime dependencies.
- Capabilities: `pkg/clot` has `caps: [.Clock]` (no `.Net`, `.Fs`, `.Random`); `pkg/clot.cli` has
  `[.Clock, .Fs, .Stdio]` — no network in the core.
- Caveats: (a) no crypto or TLS is used by the core; `sql.pg`/`pg` bundle unaudited
  crypto → PG is **dev-only**; (b) **no `LICENSE` file** in the repository (nor `SECURITY.md`).

## 10. Compatibility & versioning — PARTIAL

- `CHANGELOG.md` up to date (0.1.0, 0.2.0, Keep a Changelog); annotated tags `v0.1.0`, `v0.2.0` on
  `main` commits; all three `package.blood` are at `version: "0.2.0"`.
- Drift: `README.md:3,10` still announces **v0.1.0** (`docs/status.md:1` fixed to v0.2.0 in this WP).
- No formal API tiers ("stable / experimental"): `docs/contracts.md` §"Surface publique
  stable (v0.1)" lists the symbols but no tier is marked `experimental`; in 0.x SemVer
  allows breaking changes (recalled in `CHANGELOG.md:4-5`).
- Already logged breaking changes (0.1.0/0.1.0 "contract revision", 0.2.0 reduced `clot.Error`, etc.).

## 11. Docs vs code — PARTIAL

Spot-check of 5 examples (chosen at random):

1. **README §Minimal example + CRUD** (`README.md:60-138`) → matches `examples/blog/src/blog.blood`
   and `examples/blog/src/blog_tests.blood:13,19,22,33,46-48,100` (compiled/executed in a test). OK.
2. **Cookbook §1 entities + variants** (`docs/cookbook.md:10-95`) → consistent with `docs/contracts.md`
   and the `Tag`/`User` structs in `examples/blog/src/blog.blood:38-64`. OK.
3. **Cookbook §11 `QueryBudget` + `clot.test.install`** (`docs/cookbook.md:339-368`) → consistent with
   `pkg/clot.test/test.blood` and `examples/inventory/src/inventory_tests.blood:83-109`. OK.
4. **Usage §8 `--rename` / `--dry-run` / `introspect`** (`docs/usage.md:195-355`) → covered by
   `pkg/clot.cli/cli_tests.blood:125-140,237-336`. OK.
5. **Cookbook §12 `PostTitleViews` projection + SQL escape hatch + §10 `tx_retry_write`** →
   **recompiled and executed** during the audit on `examples/blog` (temporary test, since removed):
   1 test executed, 1 passed. OK (but not maintained in CI).

Documentation drift noted (outside this WP's editing scope except `docs/status.md`):

- `README.md:3,10`: version v0.1.0 (package 0.2.0; `docs/status.md` fixed in this WP).
- `README.md:178-180`: "Not shipped: `examples/inventory` and `examples/ci`" while they exist
  and the 0.2.0 CHANGELOG lists them as shipped; line 180 repeats the obsolete limitation
  `alive`/`soft_delete`/`restore` "always emitted by the deriver".
- `docs/architecture.md:174`: says `model_catalog_direct` "not yet wired into `diff`/`plan`" —
  false since WP-8.1 (`catalog.blood:75-77`, `diff.blood:189`).
- `docs/spec.md:229-238`: names `T.find_by_<field>`, `T.New`, `T.Patch`, `T.update`, `T.delete`,
  `MySQL` — replaced by the contract revision (`T.save`/`T.destroy`, `ClotNew`/`ClotPatch`, SQLite).
- `docs/status.md` notes "spec still cites the removed variants / `clot.migrate.apply`":
  `rg` on `docs/spec.md` = 0 occurrences (the note is stale, fixed in this WP).
- `pkg/clot/package.blood:2` comment "`caps: []`" while it is `caps: [.Clock]` (line 5).

## 12. Known limitations — PASS (documented)

- Generated helpers (`@derive(clot.Entity)`, `clot.SoftDelete`, `clot.Relations`): target **SQLite**
  only (`spatter.sqlite.Sqlite`); the dialect is not readable by the deriver.
- PostgreSQL: introspection only, **dev-only**, unaudited, unaudited TLS crypto; `current_schema()`
  only, simple `indexdef`, approximate types, approximated composite FKs; real test gated on `PG_URL`, not in CI.
- No generated `DROP`/`ALTER COLUMN`/rebuild; any non-automatic case is a blocking `Problem`.
- No down-migrations; no lazy loading / identity map / dirty checking / second-level cache.
- No pool in `clot` (provided by the host app via `sql.pg`/`pool` in dev); runtime dependency = `sql.Db`.
- `soft_delete` never filters automatically; `alive()` must be added explicitly.
- `docs/status.md` used to say "`alive`/`soft_delete`/`restore` always emitted even without `soft_delete: true`"
  — no longer true since `@derive(clot.SoftDelete)` (emitted only with the derive; see
  `derive/soft_delete.blood` and `examples/blog`); fixed in this WP.
- Fuzzing: internal convergence 24 seeds (no `sqlite3` differential, 3,000 cases not reached).
- Concurrency: no real writer contention (`Tasks.Deterministic`); immediate retries without backoff.
- Observability: no timing in `clot.query` (use `sql.SlowLog`); simple table detection.
- Tests: `examples/ci` has no Blood test; bench not measured in CI.

## Fixes applied

1. **`clot.internal.page` with `limit == 0` returned 1 row** (`pkg/clot/entity.blood:313-339`).
   Before: `page(None, 0)` requested `LIMIT 1` and returned that item (`has_more` false because
   `limit > 0`). Reproduced by a failing test (`1 != 0`), fixed by an early return
   `Page { items: [], next_after: .None }` and `has_more = n > limit`. Test added:
   `pkg/clot/derive/entity_tests.blood` "page avec limit 0 renvoie une page vide".
   `page` suite: 5 tests executed, 5 passed.

No other real defect fixable in < 30 lines was found in `pkg/clot/**`.

2. **`docs/status.md`**: link to this audit, v0.2.0 header, real counts (146 CI / 148 total),
   `inventory`/`ci` examples marked shipped, obsolete `alive` limitation removed, spec note fixed.

## Prod blockers

1. **No license** (`LICENSE` missing): blocking for distributing/consuming the package.
2. **PostgreSQL unaudited + crypto/TLS unaudited**: blocking for a prod PG target (mitigated
   today by "PG dev-only", provided it is kept off the production path).
3. **Writer contention not really tested** (no `.Scheduler` in `pkg/clot`, `Tasks.Deterministic`,
   SQLite single writer): risk of `Busy`/retry behavior in prod not measured.
4. **Incomplete CI on the guards**: pbt/fuzz non-blocking, release bench absent, PG absent,
   `examples/inventory` outside the CI suite → regressions possible without a red signal.

## Nice-to-have

- CI: `continue-on-error: false` (or a dedicated gate) for pbt/fuzz; add `examples/inventory` to the
  `blood test` command; run `./bench/run.sh` (release) on `main`/tag; pin the Blood 0.0.21 installer
  in the workflows (or check `blood --version`).
- Docs: align README/status with v0.2.0; fix `architecture.md` ("not yet wired"),
  `spec.md` §4.2 (`save`/`destroy` names, `ClotNew`/`ClotPatch`, no `find_by_`, SQLite), the
  `status.md` note on the spec, the `alive` limitation (obsolete), and the `caps: []` comment in
  `pkg/clot/package.blood:2`.
- CLI: surface the SQL error detail from `sql.migrate` in `cmd_migrate` (today
  "SQL failure on <db>" only); distinguish `MigrationMismatch`/`Usage`.
- `diff.blood`: use `sql.validate_ident`/`sql.ident` instead of the local `quote_ident` (already safe).
- `relations.rel_belongs_to`: `rows × parents` O(n·m) loop → index by pk.
- `pkg/clot/entity.blood:336`: simplify the remaining `try out.pop()`.
- Add `LICENSE` + possibly `SECURITY.md`; document API tiers (stable/experimental).
- Differential fuzz harness (`sqlite3` CLI) and target of 3,000 cases; backoff in `tx_retry_write`.
