# clot Architecture

> Companion to [`docs/spec.md`](spec.md) (the law) and [`docs/contracts.md`](contracts.md) (the signatures).
> Describes the layers, invariants, module map and extension points. Verified against
> Blood 0.0.21 and the state of the repository as of 2026-12-24.

## 1. Overview

clot rewrites neither `sql` nor `spatter`: it composes their public building blocks into an ORM where the
struct is the schema.

```
struct Blood (@derive(spatter.<dialect>.Table, clot.Entity, clot.SoftDelete, ...))
        │
        ├─ @derive(clot.Entity)        → T.query/find/create/save/patch/patch_at/upsert/destroy/page
        ├─ @derive(clot.SoftDelete)    → T.alive/soft_delete/restore
        └─ @derive(clot.Relations)     → R.load(parents)   (companion type, no virtual field)
                │
                ▼
        clot.internal.*                (runtime helpers, non-contractual: table, col, *_with, rel_*)
                │
                ▼
        spatter                        (typed Select/Insert/Update/Delete, Table/Column, DDL per dialect)
                │
                ▼
        sql                            (sql.Db, linear sql.Tx, sql.InTx/savepoints, sql.migrate, QueryBudget)
                │
                ▼
        adapters                       sql.sqlite (bsqlite) · sql.pg (pg, dev-only, unaudited)
```

Migrations (outside runtime queries):

```
clot.Table { name, create_sql }        (DDL rendered at compile time by spatter)
        │
        ├─ model_catalog / model_catalog_direct   → model Catalog (canonical + hash)
        ├─ live_catalog / live_catalog_pg         → live Catalog (introspection)
        └─ migrations/NNNN_name.sql (replay)      → target Catalog (in-memory SQLite database)
                │
                ▼
        clot.migrate.diff(tables, model, target, renames) → clot.Plan { steps, problems, notes }
                │
                ▼
        clot.cli.run(...)              (plan/generate/migrate/check/verify/snapshot/introspect/doctor)
                │
                ▼
        sql.migrate([sql.Migration])   (schema_migrations ledger, SHA-256 checksum, forward-only)
```

### Who calls what

| Caller | Callee | Never |
|---|---|---|
| user code | generated functions (`T.create`, `R.load`, `T.alive`, …), `T.query()` → spatter | `clot.internal.*` directly |
| generated functions (compile time, derivers) | `clot.internal.*` (runtime) | hand-written SQL |
| `clot.internal.*` | `spatter.select/insert/update/delete`, `spatter.Table/Column`, `sql.Db` | `sql.internal.*`, `spatter.internal.*` outside `uses` |
| `clot.migrate.*` | `spatter`, `sql.Db`, `std.sys.Fs` (files), `std.text`, `std.crypto` (hash) | `sql.migrate` for the diff |
| `clot.cli.*` | `clot.migrate.*`, `clot.cli.*`, `sql.sqlite` (plan/check), `sql.migrate` (apply) | a user's tables |
| `clot.test` | `sql.Db`, `sql.QueryBudgetCtrl` | clot runtime helpers |

### API tiers

Full definitions and per-symbol annotations in [`docs/contracts.md`](contracts.md).

- **Stable**: entity/relation API (`@clot.Entity`, `@clot.SoftDelete`, `@clot.Relations` and their generated
  functions), `clot.migrate.*` (SQLite), `clot.LogQueries`, core CLI (`plan`, `generate`, `migrate`, `check`,
  `verify`, exit codes), `clot.cli.run`.
- **Experimental**: PostgreSQL dialect and `introspect_pg` (`pg_enabled`, `canon_pg_type`, `live_catalog_pg` —
  dev-only), `clot.Observer*`, CLI extras (`--json`, `doctor`, `snapshot`, `introspect`).
- **Internal**: `clot.internal.*`, `clot.InternalPk`, the compiler entry points `clot.derive_*`, CLI helper modules.

Post-1.0, semver follows the tier: a breaking change to **Stable** needs a major bump, to **Experimental** a
minor bump, and **Internal** is outside semver. Before 1.0 (0.x), a breaking change is a minor bump plus a
migration note in `CHANGELOG.md`.

## 2. Invariants

1. **No lazy loading, no hidden queries.** No identity map, no change tracking, no automatic
   soft-delete filtering. The query count is testable: one loader = 1 query per
   relation (2 for `many_to_many`, 0 if `parents` is empty), chunk of 500 keys (`REL_CHUNK` is private).
   `T.query()` returns a `spatter.Select`: the user sees and composes the query.
2. **No generated `DROP`/`RENAME`/`TRUNCATE`/`DELETE`.** `clot.migrate.diff` emits a blocking `clot.Problem`
   for any change it cannot automate; a rename exists only when declared
   (`--rename` / `renamed_from`) and is marked `destructive`; applying it requires the
   `-- clot: destructive` marker **and** `--allow-destructive`.
3. **SQL errors stay `sql.Error`, never wrapped.** `NotFound`, `UniqueViolation`,
   `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`, `Usage` pass through as-is. `clot.Error` carries
   only `Conflict { expected, actual }` (version CAS) and `Usage` (invalid input/files).
4. **Linear, scoped transactions.** No stored handle, no global state. `sql.tx`/`sql.tx_write`/
   `sql.tx_retry_write` open a closure; in the `_in(tx, …)` variant or via `provide { sql.InTx(tx.id()) }`.
   A `fail`/`?` aborts everything; nesting becomes a savepoint.
5. **No hand-written SQL when spatter produces it.** Generated code goes through
   `spatter.select/insert/update/delete`; `sql.exec`/`sql.scalar` remain a documented escape hatch
   for users, never an internal migration path.
6. **Public API only.** `rg 'sql\.internal\.' pkg/clot` = 0; `clot.internal.*` is a non-contractual internal
   namespace (no stability guarantee).
7. **The struct is the schema.** DDL comes from `T.create_sql()` (spatter). The model catalog is
   introspected (or parsed) from that DDL; the ledger is `sql.migrate`'s.
8. **No capability of clot's own.** The runtime effect is `sql.Db` (plus `std.sys.Clock` when
   `timestamps: true`); the CLI adds `.Clock`, `.Fs`, `.Stdio`.

## 3. Module map

### `pkg/clot` (`Package caps: [.Clock]`; deps `spatter`, `sql`)

| File | Role |
|---|---|
| `package.blood` | Manifest: pinned deps (spatter `b8f8e088`, `sql`), `test_deps` (`sql.sqlite`, `sql.pg`, `verify`), batches `clot`/`tests` |
| `entity.blood` | Public types (`Error`, `Page`, `With`, `Table`, `TableDef`, `InternalPk`, `Step`, `Problem`, `ProblemKind`, `Plan`, attributes), marker traits `@deriver` (`Entity`, `SoftDelete`, `Relations`) and runtime helpers `clot.internal.*` (CRUD, CAS, upsert, pagination, soft delete, `_in` variants) |
| `stamp.blood` | `clot.now_ms()` via `std.sys.Clock.wall().ns / 1_000_000` |
| `relations.blood` | Batched loaders `clot.internal.rel_children`, `rel_group`, `rel_first`, `rel_belongs_to`, `rel_many_to_many`; `REL_CHUNK = 500` |
| `derive/entity.blood` | `@derive(clot.Entity)` deriver: validates attributes (refusals via `std.meta.Refused`), emits `ClotNew`/`ClotPatch`, `impl spatter.InsertRow`/`PatchRow`, the CRUD functions + `_in`, `impl clot.TableDef` and `clot.InternalPk` |
| `derive/soft_delete.blood` | `@derive(clot.SoftDelete)` deriver: requires `deleted_at: Option<i64>`, emits `alive`, `soft_delete`, `restore`, `soft_delete_in`, `restore_in` |
| `derive/relations.blood` | `@derive(clot.Relations)` deriver: requires the `_parent` sentinel, resolves target types from fields, emits `R.load(parents)` |
| `*_tests.blood`, `derive/*_tests.blood` | Sibling tests: `entity_tests`, `derive/entity_{save,version,upsert,tx}_tests`, `relations_tests`, `concurrency_tests`, `pbt_tests` |

### `pkg/clot/migrate` (namespace `clot.migrate`)

| File | Role |
|---|---|
| `catalog.blood` | Catalog model (`Catalog`, `TableCat`, `ColCat`, `FkCat`, `IdxCat`), `model_catalog` (in-memory SQLite replay), `model_catalog_direct` (DDL parse), `canonical`, `hash` (SHA-256) |
| `introspect_sqlite.blood` | Introspection of a SQLite database via `sql.Db` (`PRAGMA table_info` / `index_list` / `index_info` / `foreign_key_list`, `sqlite_master`), `canon_type`, `norm_default`, `live_catalog` |
| `introspect_pg.blood` | PostgreSQL introspection (`information_schema`, `pg_indexes`) — dev-only, enabled by `PG_URL`, unaudited |
| `parse_sqlite_ddl.blood` | spatter DDL parser → `Catalog` with no database (`catalog_from_ddl`); used by `model_catalog_direct` |
| `diff.blood` | `diff(tables, model, target, renames) -> clot.Plan` (spec §5.3 rules) and `plan(tables, dialect)` (scratch database); no silent destruction |
| `props.blood` | Pure plan properties: `is_create_step`, `is_add_column_step`, `p1..p4`, `check_plan` |
| `files.blood` | Reading `migrations/NNNN_name.sql` (`files`), `file_name`, `next_version`, `migration_name_valid`, `is_destructive`, `has_marker`, type `clot.MigrationFile` |
| `gen.blood` | `render_gen(module, files)` → embedded Blood source `Vec<sql.Migration>` (`migrations.gen.blood`) |
| `verify.blood` | `verify_files(files)`: order, duplicates, names, empty `up`, destructive marker |
| `scaffold.blood` | `scaffold_sqlite(cat)` → Blood entity source from an existing database (`clot introspect`) |
| `*_tests.blood` | `catalog_tests`, `diff_tests`, `props_tests`, `files_tests`, `gen_tests`, `verify` (covered by `files_tests`), `scaffold_tests`, `parse_sqlite_ddl_tests`, `pg_tests`, `pg_integration_tests` (gated by `PG_URL`), `pbt_tests` (`P-diff/safety/create/catalog`), `convergence_tests` (fuzz, 24 seeds) |

### `pkg/clot.cli` (`Package caps: [.Clock, .Fs, .Stdio]`, a library — no standalone binary)

| File | Role |
|---|---|
| `main.blood` | `clot.cli.run(tables, argv) -> u8`: command dispatch, `help_text` |
| `args.blood` | Pure `parse_args` → `Command` (Help, Plan, Generate, Migrate, Check, Verify, Snapshot, Introspect, Doctor, Invalid) + `parse_rename_spec` |
| `ctx.blood` | Catalog loading: `load_files`, `model_catalog_of`, `replay_catalog`, `live_catalog_of`, `plan_against_replay` |
| `format.blood` | Deterministic renderings: `json_report`, `text_plan`, `text_problems`, `migration_sql`, `json_migrations`, `snapshot_json` |
| `cmd_plan.blood` | `plan`: model × replay diff, exit 0/1 |
| `cmd_generate.blood` | `generate NAME`: writes `NNNN_NAME.sql` + `migrations.gen.blood`, never partially |
| `cmd_migrate.blood` | `migrate`: verifies, rejects unauthorized destructive SQL, `--dry-run` JSON, applies via `sql.migrate` |
| `cmd_check.blood` | `check`: live drift / pending migrations / migrations to generate |
| `cmd_verify.blood` | `verify` (files) and `snapshot` (`schema.lock.json`) |
| `cmd_introspect.blood` | `introspect --db PATH [--out FILE]`: scaffold from a SQLite database |
| `cmd_doctor.blood` | `doctor`: version, toolchain, dialect, presence of paths |
| `*_tests.blood` | `args_tests`, `format_tests`, `cli_tests` (end to end under `Clock.Fixed`, `MemFs`, `Stdio.Capture`) |

### Annexes

| Path | Role |
|---|---|
| `pkg/clot.test/test.blood` | Harness: `install(tables)`, `queries_used()`, `assert_queries(n)` (pattern `sql.QueryBudget(N)`) |
| `examples/blog`, `examples/inventory`, `examples/ci` | Examples compiled as tests; `ci` carries `.github/workflows/clot.yml` |
| `bench/src/bench_tests.blood` + `bench/run.sh` | Release/dev bench, non-regression guards, `bench/results.json` |
| `fuzz/run.sh` → `convergence_tests.blood` | Internal convergence fuzz (`diff → apply → canonical`) |
| `refusals/*` + `tools/check_refusals.sh` | Compile-fail harness for derive refusals (9 cases + positive control) |
| `docs/contracts.md`, `docs/status.md`, `docs/usage.md`, `docs/cookbook.md`, `docs/concurrency.md` | Frozen contracts, status, CLI guide, recipes, concurrency |
| `skills/clot/SKILL.md` | Agent recipes |

## 4. Structural decisions

### ADRs (condensed from `docs/spec.md` Annex A)

| # | Decision | Consequence |
|---|---|---|
| ADR-01 | Foundation = `spatter`, no competing builder | Coupling: spatter is pinned by commit in `package.blood`/`package.lock`; any gap is proposed upstream, no fork |
| ADR-02 | No ActiveRecord | No mutable state, no `row.save()`: static functions on the entity, Blood values |
| ADR-03 | Relations as a companion type | The entity struct stays an exact `sql.Row`; the target type is carried by the field (`Vec<Post>`), `parent` is resolved by the compiler |
| ADR-04 | Migrations via cross-introspection + replay database | No mandatory DDL parsing; `schema.lock.json` optional (human review) |
| ADR-05 | Ledger = `sql.migrate` | SHA-256 checksum, order, `MigrationMismatch` provided by `sql` |
| ADR-06 | No generated `DROP`/`RENAME` | A destructive change is a `Problem`, manual migration marked + flag |
| ADR-07 | `fails { sql.Error }` directly | Typed errors preserved; `clot.Error` only for `Conflict`/`Usage` |
| ADR-08 | Timestamps/version/soft delete = separate derive opt-ins | Explicit fields in the struct; `soft_delete` never filters automatically |
| ADR-09 | CLI = separate package | bloodborm constraint (two `main` + `sql.sqlite` → `unsupported generics` in 0.0.21) |
| ADR-10 | No `clot.Db` capability | The effect is `sql.Db` (+ `std.sys.Clock` if timestamps), provided by the adapters |

### Contract revisions of 2026-12-24 (detailed in `docs/contracts.md`)

- **`update`/`delete` → `save`/`destroy`**: spatter already emits `T.update()`/`T.delete()` (builders).
- **`T.ClotNew`/`T.ClotPatch`**: `std.meta` cannot name `T.New`/`T.Patch` in generated code.
- **No `find_by_<field>`**: `outputs` only accepts `{T}`.
- **Emitted helpers target SQLite** (`spatter.sqlite.Sqlite`): the deriver cannot read the dialect of `T.table()`.
- **`_parent: Option<Parent> = .None` is mandatory** in `@derive(clot.Relations)` structs: the deriver cannot resolve `parent: "…"` on its own.
- **Separate `@derive(clot.SoftDelete)`**: `soft_delete: true` on `@clot.Entity` is refused with a migration message.
- **`clot.Error` reduced to `Conflict | Usage`** (WP-7.3); `plan`/`generate` express blockers via `Plan.problems` and the exit code.
- **`model_catalog_direct`** (WP-7.1): database-free model catalog via DDL parsing; equivalence proven and wired as the default path of `diff`/`plan` and the CLI.

## 5. Extension points

- **Direct spatter**: `T.query()` returns `spatter.Select<D, T>`; `T.cols().<field>` exposes typed `Expr`/`Column` (filters, `order`, `limit`, joins, CTE, aggregates). Everything spatter accepts remains available without a clot wrapper.
- **Typed projections**: `@derive(spatter.Projection, Eq, Show)` on a DTO, then `Dto.select(.{ title: c.title.pick(), … }).from(T.table()).all()?` (verified example: `docs/cookbook.md` §12).
- **Custom types / newtypes**: for a type `sql.Row` refuses (refined types), use a newtype + `FromVal`/`ToVal` (v1 track, see `docs/roadmap.md` §9); clot columns remain `sql.Row` scalars (`i64`, `str`, `bool`, `Option<T>`).
- **SQL escape hatch**: `sql.exec`, `sql.scalar`, `sql.query_opt<T>`, `sql.query_as<T>` remain accessible; the reference DDL is still the entities' (`clot.Table`).
- **Another dialect**: add a deriver/parser (`introspect_pg` is the precedent); clot v1 runtime helpers target SQLite.
- **New CLI command**: a variant in `Command` (`args.blood`) + a `cmd_*.blood` module + rendering in `format.blood` + `args_tests`/`cli_tests` tests.
- **Properties**: the pure predicates in `pkg/clot/migrate/props.blood` and the `verify.property` harness (the toolchain's `pkg/verify`, a test_dep) are the entry point for new properties.

What clot **is not**: ActiveRecord, lazy loading, dirty checking, identity map, second-level cache,
down-migrations, proprietary DSL, automatic soft-delete filtering, guaranteed MySQL.
