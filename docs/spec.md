# clot — Definitive specification (v1.0)

> Production-grade Blood ORM. Status: **specification frozen for implementation by an agent swarm**.
> Date: December 24, 2026. **Revision 2026-12-24 (WP-10.1)**: §1–§7 realigned on the shipped code (v0.3.0,
> Blood 0.0.25, SQLite); exact signatures and the public surface are authoritative in
> [`docs/contracts.md`](contracts.md). Verified against `anomalyco/blood` @ `20743377` (toolchain **0.0.21**),
> `rvcas/spatter` @ `b8f8e088` and `pabloprx/bloodborm` @ HEAD. Any API cited without an "ASSUMPTION" note
> is verified in the code or compiled in a local probe (see Annex C).

---

## 0. TL;DR

**clot** is the missing ORM layer of Blood. It rewrites neither `sql` nor `spatter`: it composes them into a workflow
with verified invariants.

```
struct Blood ──derive──► spatter (Table/Cols/New/Patch, typed SQL, DDL per dialect)
                          │
              clot.Entity ──► CRUD, timestamps, optimistic version, soft-delete, pagination, upsert
              clot.Relations ──► explicit loaders (1 query per relation, never lazy)
              clot.migrate  ──► catalog → non-destructive diff → files + embedded migrate() → check/verify
                          │
                          ▼
                   sql (Db, Tx/InTx, savepoints, migrate/checksums, pool, middlewares, Recorder)
                          │
                 sql.sqlite / sql.pg
```

Three production promises:
1. **No accidental data loss** — the migration diff never emits `DROP`/`RENAME`/type change without an explicit
   `-- clot: destructive` marker **and** the CLI `--allow-destructive` flag.
2. **No hidden queries** — no lazy loading, no identity map, no change tracking. The number of
   queries is a testable property (`sql.QueryBudget`), and each loader is batched (1 query / relation).
3. **No global state** — the only capability is `sql.Db`; transactions are scoped closures (linear `sql.Tx`).

---

## 1. Positioning & non-goals

| | |
|---|---|
| Name | **clot** (clot: blood coagulates around the lesion; clot binds structs to tables). Package `clot`, CLI `clot`, skill `skills/clot`. |
| Tagline | *"The struct is the schema. Migrations never drop. The query is typed."* |
| Style | **DataMapper codegen + schema-as-code**, built on `spatter` (which sits on `sql`). |
| Differentiators | never-drop migrations + `verify` + hashed snapshot; explicit relations without N+1; optimistic version by default; effects `needs { sql.Db }`; tx linearity; property tests + fuzz in the language. |
| v1 non-goals | ActiveRecord (`user.save()`), lazy loading, dirty checking, identity map, second-level cache, down-migrations, proprietary DSL, runtime schema sync, automatic soft-delete filtering, guaranteed MySQL (experimental via spatter). |

### Why on spatter and not directly on `sql`

Spatter already provides — and we compiled it on Blood 0.0.21:

- `@derive(spatter.sqlite.Table | spatter.pg.Table | spatter.mysql.Table)` → `{T}.cols()` (typed columns),
  `{T}.New`, `{T}.Patch` (`spatter.Field<T>` / `NullableField<T>` with `.Set/.Clear/.Default/.Unchanged`),
  `{T}.table()`, `{T}.create_table_sql()`, `{T}.to_values(row)`, `impl sql.Row`, `impl spatter.TableMeta`,
  dialect-specific DDL negotiated at compile time (attributes `pk, auto_increment, serial, identity, unique,
  col_type, default_sql, references, on_delete, on_update, check, strict, without_rowid, schema`).
- Typed fluent builder: `.filter(u.id.eq(x).and(...))`, `in_array`, capability-gated operators (`ilike`, `jsonb_*`,
  `regex_*`, `nulls_last`), `LIKE`, aggregates, `GROUP BY/HAVING`, `JOIN` (5 types), CTE, `FOR UPDATE` (gated),
  `ON CONFLICT` / `ON DUPLICATE KEY`, `RETURNING`, `.one/.opt/.all/.first/.to_sql()/.to_query()`.
- `@derive(spatter.Projection)` + `select_from(..., .{ ... })` for typed projections.

What spatter **does not have** (clot's exact scope): ergonomic entity CRUD, timestamps, optimistic version,
soft delete, relations/loaders, keyset pagination, typed upsert, migrations (diff + files + lock +
verify), CLI, test harness, observability bridge, safety properties.

**Golden rule**: clot duplicates no building block of `spatter` or `sql`; when a capability is missing in
spatter, it is first proposed as an upstream PR (`spatter` is active: commit on 2026-12-23).

---

## 2. Package architecture

```
pkg/clot/                    name "clot", version 0.3.0, caps: [.Clock], deps: [spatter (Clock), sql (Clock)]
  entity.blood                clot.Entity (attribute-bearing trait) + public types (Page, With, Error, Table, Plan, …)
                              + clot.internal.* (runtime helpers for the derivers)
  derive/entity.blood         @derive(clot.Entity) → ClotNew/ClotPatch + CRUD + _in(tx) variants
  relations.blood             clot.Relations (trait) + internal loaders (rel_children, rel_group, …)
  derive/relations.blood      @derive(clot.Relations)
  derive/soft_delete.blood    @derive(clot.SoftDelete)
  stamp.blood                 clot.now_ms() needs { std.sys.Clock }
  observe.blood               clot.LogQueries (layer sql.Db → std.Log, target "clot.query")
  migrate/
    catalog.blood             Catalog { tables: [TableCat] } + canonicalization + hash ;
                              model_catalog (SQLite replay) and model_catalog_direct (DDL parse)
    parse_sqlite_ddl.blood    parse create_sql → Catalog (catalog_from_ddl), no database
    introspect_sqlite.blood   introspection of a SQLite database via sql.Db (pragma/sqlite_master)
    introspect_pg.blood       information_schema introspection (dev-only, WP-4.1)
    diff.blood                Catalog × Catalog → Plan { steps, problems, notes } ; plan(tables, dialect)
    props.blood               pure properties (plan invariants) tested via the verify package
    files.blood               NNNN_name.sql ↔ clot.MigrationFile, destructive marker
    gen.blood                 rendering of migrations.gen.blood (embedded Blood source)
    verify.blood              verify rules (order, checksum, marker, drift)
    scaffold.blood            scaffold Blood from a Catalog (for introspect)
  sqlite.blood?              NO: dialects come from spatter.*.Table
pkg/clot.cli/               name "clot.cli", caps: [.Clock, .Fs, .Stdio] (library, no standalone binary)
  main.blood  args.blood  ctx.blood  format.blood
  cmd_plan.blood  cmd_generate.blood  cmd_migrate.blood  cmd_check.blood  cmd_verify.blood  cmd_doctor.blood  cmd_introspect.blood
pkg/clot.test/              in-memory harness: clot.test.install / assert_queries / queries_used
skills/clot/SKILL.md        agent recipes (9 sections)
docs/contracts.md           frozen signatures (reference for agents)
docs/migrations.md          format and policy
```

**Why `clot.cli` is a separate package**: bloodborm documents that a package containing a `main` plus
another `main` using `sql.sqlite` fails with `unsupported generics` ("If your app already has a `main`").
The CLI is therefore a separate binary that imports the app's entity package.

**Capabilities / needs**

| Object | Declaration |
|---|---|
| `clot` (package) | `caps: [.Clock]`, deps `spatter` (caps `[.Clock]`), `sql` (caps `[.Clock]`) |
| entities without timestamps | `needs { sql.Db } fails { sql.Error }` |
| entities with `timestamps: true` | `needs { sql.Db, std.sys.Clock } fails { sql.Error }` |
| `save`/`patch_at` with `version: true` | `fails { sql.Error, clot.Error }` (Conflict) |
| `clot.cli` | `caps: [.Clock, .Fs, .Stdio]`, `clot.cli.run(tables, argv) -> u8 needs { std.sys.Clock, std.sys.Fs, std.sys.Stdio }` |
| app | `main() -> u8 needs { std.sys.Host }` ; `grants: [Grant { via: ["sql.sqlite", "bsqlite"], caps: [.Clock, .Fs, .Stdio] }]` |

---

## 3. The mental model (compilable reference example)

```blood
namespace blog

@derive(spatter.sqlite.Table, clot.Entity, clot.SoftDelete, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true)
@clot.SoftDelete()
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0")
    pub created_at: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub updated_at: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub version: i64,
    pub deleted_at: Option<i64>,
}

@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "posts", strict: true)
@clot.Entity(timestamps: true)
pub struct Post {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(references: "users.id", on_delete: "CASCADE")
    pub author_id: i64,
    pub title: str,
    @spatter.sqlite.Table(default_sql: "0")
    pub views: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub created_at: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub updated_at: i64,
}

@derive(clot.Relations)
@clot.Relations(parent: "User")
pub struct UserRels {
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id", limit: 5)
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,      // mandatory sentinel: resolves the parent type
}

/// Source of truth for migrations (read by the CLI).
pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
        clot.Table { name: "posts", create_sql: clot.TableDef.create_sql<Post>().clone() },
    ]
    list
}
```

Usage:

```blood
pub fn signup(email: str, name: str) -> User needs { sql.Db, std.sys.Clock } fails { sql.Error } {
    User.create(.{ email: email.clone(), name: name.clone() })?   // stamps created_at/updated_at, version=0
}

pub fn rename(id: i64, expected_version: i64, name: str)
    -> User needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error } {
    User.patch_at(id, expected_version, .{ name: .Set(name.clone()) })?   // bump version, Conflict if stale
}

pub fn feed(limit: u64) -> Vec<clot.With<User, UserRels>> needs { sql.Db } fails { sql.Error } {
    let users = User.query().filter(User.alive()).order(User.cols().id.desc()).limit(limit).all()?
    UserRels.load(users)?       // 1 SELECT on posts, WHERE author_id IN (...) ; never N+1
}
```

---

## 4. Public surface (frozen contracts)

**API tiers** — every symbol is **Stable**, **Experimental** or **Internal** (full definitions and per-symbol
annotations in [`docs/contracts.md`](contracts.md)):

| Tier | Surface | After 1.0 |
|---|---|---|
| **Stable** | entity/relation API, migrations, SQLite dialect, core CLI (`plan`, `generate`, `migrate`, `check`, `verify`) and exit codes | breaking change = major bump |
| **Experimental** | PostgreSQL dialect + introspection (dev-only), `clot.Observer*`, CLI extras (`--json`, `doctor`, `snapshot`, `introspect`) | breaking change = minor bump |
| **Internal** | `clot.internal.*`, `clot.InternalPk`, `clot.derive_*` | outside semver, no guarantee |

### 4.1 Attributes

**Revision 2026-12-24** — runtime source: `pkg/clot/entity.blood` (`EntityAttrs`, `SoftDeleteAttrs`,
`RelationAttrs`) and `pkg/clot/derive/*`.

**`@clot.Entity(...)`** (header) — on a struct that already derives a `spatter.<dialect>.Table`:

| Key | Type | Default | Effect |
|---|---|---|---|
| `dialect` | str | `"sqlite"` | `"sqlite"` or `"pg"`; maps the runtime helpers to `spatter.sqlite.Sqlite` / `spatter.pg.Pg` (must match the `@derive(spatter.<dialect>.Table)`) ; unknown value = clear refusal |
| `timestamps` | bool | false | requires the fields `created_at: i64`, `updated_at: i64`; `create`, `save`, `patch`, `patch_at`, `upsert` fill them (`needs std.sys.Clock`) |
| `version` | bool | false | requires `version: i64`; `save` and `patch_at` do compare-and-swap |
| `conflict` | str | `""` | unique column(s) targeted by `upsert` (comma-separated), otherwise inferred from `unique` |
| `renamed_from` | str | `""` | accepted but **inactive**: no rename is inferred; go through `clot.migrate.Rename` / `--rename` |
| `find_by: true` | field | — | **refused** at compile time (no generated unique-field accessor) |

`soft_delete: true` on `@clot.Entity(...)` is **refused at compile time** with a message pointing to
`@derive(clot.SoftDelete)`.

**`@clot.SoftDelete(...)`** (header) — on a struct that also derives `clot.Entity`:

| Key | Type | Default | Effect |
|---|---|---|---|
| `dialect` | str | `"sqlite"` | `"sqlite"` or `"pg"`; dialect of the `alive`/`soft_delete`/`restore` helpers |
| — | — | — | requires `deleted_at: Option<i64>`; emits `alive()`, `soft_delete`, `restore` and their `_in(tx, …)` variants |

**`@clot.Relations(...)`**: header `parent: "User"` and `dialect: "sqlite" | "pg"` (default `"sqlite"`,
Blood identifier for `parent`, doubled by the sentinel field
`pub _parent: Option<User> = .None` — the deriver does not resolve a type name from a string).
Fields: `kind` ∈ `has_many | has_one | belongs_to | many_to_many`, `fk` (child-side column for
`has_many/has_one`; parent-side for `belongs_to`), `order` (column, default = target pk), `limit: N`,
`via`, `from`, `to` for `many_to_many`.
The **target type is the field's type** (`Vec<Post>` / `Option<Org>`): no type reference in the attributes
(`AttrValue` only carries `Bool | Int | Str | Fn | Variant` — verified in `std/meta.blood`).

**Derivations refused at compile time** (`std.meta.Refused { field, reason }`), never warnings:
unknown key, `timestamps` without the fields, `version` without the field, `soft_delete` on `clot.Entity`
(replaced by `@derive(clot.SoftDelete)`), `find_by: true`, `clot.SoftDelete` without `deleted_at: Option<i64>`,
`clot.Relations` without the `_parent` sentinel field, `has_many` on `Option<T>`, `belongs_to` on `Vec<T>`,
`many_to_many` without `via/from/to`, non-struct target, plus the refusals inherited from spatter. The refusals live
in `refusals/` and are checked by `sh tools/check_refusals.sh`.

### 4.2 Functions generated by `@derive(clot.Entity)` (all on `T`)

**Revision 2026-12-24** — source: `pkg/clot/derive/entity.blood`, frozen signatures in
[`docs/contracts.md`](contracts.md). Toolchain 0.0.21 constraints:

- spatter already emits `T.update()` and `T.delete()` (builders) → clot emits **`T.save(row)`** and **`T.destroy(id)`**.
- `std.meta` cannot name spatter's `New`/`Patch` types in the emitted code → clot emits its
  mirrors **`T.ClotNew`** and **`T.ClotPatch`** (same fields; `create(.{ … })` and `patch(id, .{ … })` remain
  unchanged at the call site).
- No generated unique-field accessor (`find_by` refused): use
  `T.query().filter(T.cols().email.eq(x)).opt()?`.
- The dialect is declared on the attributes (`dialect: "sqlite" | "pg"`); the runtime helpers are generic
  `clot.internal.<op><D, T, …>` and the emitted code targets `spatter.sqlite.Sqlite` (default) or `spatter.pg.Pg`.
  The generated signatures do not change; `TableDef.create_sql()` emits the DDL of the chosen dialect
  (`sqlite_create_table_sql` / `pg_create_table_sql`). **The PG engine remains dev-only** (Blood crypto/TLS not
  audited): SQLite is the v1.0 production core.

With `D` the dialect of `T.table()` (inferred, never named in the generated signatures):

```blood
pub fn T.query() -> spatter.Select<D, T> from {}
pub fn T.find(id: i64) -> Option<T> needs { sql.Db } fails { sql.Error }
pub fn T.find_or_fail(id: i64) -> T needs { sql.Db } fails { sql.Error }      // sql.Error.NotFound
pub fn T.exists(id: i64) -> bool needs { sql.Db } fails { sql.Error }
pub fn T.create(new: T.ClotNew) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.create_many(rows: Vec<T.ClotNew>) -> Vec<T> needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.save(row: T) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error[, clot.Error] }
pub fn T.patch(id: i64, patch: T.ClotPatch) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.patch_at(id: i64, expected_version: i64, patch: T.ClotPatch) -> T   // if version: true
      needs { sql.Db[, std.sys.Clock] } fails { sql.Error, clot.Error }
pub fn T.upsert(new: T.ClotNew) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }   // if conflict target
pub fn T.destroy(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
pub fn T.page(after: Option<i64>, limit: u64) -> clot.Page<T> needs { sql.Db } fails { sql.Error }
// Transactional variants for each `needs { sql.Db }` function above:
pub fn T.<fn>_in(tx: sql.Tx, ...) -> ...   // wrapper: provide { sql.InTx(tx.id()) } { ... }
// find_in, find_or_fail_in, exists_in, page_in, create_in, create_many_in, patch_in,
// save_in, patch_at_in, upsert_in, destroy_in (plus soft_delete_in/restore_in, see below)
```

Functions generated by `@derive(clot.SoftDelete)` (`@clot.SoftDelete()`, requires `deleted_at: Option<i64>`):

```blood
pub fn T.alive() -> spatter.Expr<D, bool> from {}
pub fn T.soft_delete(id: i64) -> i64 needs { sql.Db, std.sys.Clock } fails { sql.Error }
pub fn T.restore(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
// _in(tx, ...) variants: soft_delete_in, restore_in
```

Semantics:

- `create`: `spatter.insert(T.table()).values(new).returning_one()?`; with `timestamps`, injects
  `created_at = updated_at = clot.now_ms()` into `ClotNew`; with `version`, `version = 0` (SQL default);
  with `clot.SoftDelete`, `deleted_at` stays absent (NULL).
- `create_many`: `.values_many(rows)` (1 multi-row statement while `len ≤ max_bind_params`; spatter chunk).
- `save(row)`: `spatter.update(T.table()).set_all(T.to_values(row))` filtered by pk; with `version`,
  `WHERE pk = ? AND version = ?` + `SET version = version + 1` (CAS) → 0 rows ⇒ `fail clot.Error.Conflict`.
  Returns the row read back via `RETURNING`, otherwise a re-read.
- `patch(id, patch)`: `spatter.update(T.table()).set(patch).filter(pk.eq(id)).returning_one()`
  (`ClotPatch` already guarantees no non-nullable column is cleared).
- `patch_at`: like `patch` + `WHERE version = expected` + bump; 0 rows ⇒ `Conflict { expected, actual }`.
- `upsert`: `ON CONFLICT (<target>) DO UPDATE SET col = excluded.col` for every non-pk, non-conflict,
  non-generated column (+ `created_at` preserved, `updated_at` refreshed if timestamps); target = `unique` column or
  `conflict:`. Without a deducible conflict target, the call fails with `sql.Error.Usage`.
- `destroy(id)`: real `DELETE` (`spatter.delete`) — not to be confused with `soft_delete`.
- `page`: `WHERE pk > after` (if `Some`) `ORDER BY pk LIMIT n+1`; `next_after = items.pop()` if n+1 > n;
  `limit == 0` ⇒ empty page.
- `soft_delete` (generated by `clot.SoftDelete`): `UPDATE … SET deleted_at = now_ms() WHERE pk = ? AND deleted_at IS NULL`;
  `restore`: `SET deleted_at = NULL WHERE pk = ?`. **No other function filters `deleted_at`**.
- Any first-class derived function returns `fails { sql.Error }` or `{ sql.Error, clot.Error }` — never a
  wrapped error: `NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`
  are `sql`'s.

### 4.3 `@derive(clot.Relations)` on `R` (`@clot.Relations(parent: "M")`)

**Revision 2026-12-24** — source: `pkg/clot/derive/relations.blood`, `pkg/clot/relations.blood`.

```blood
pub fn R.load(parents: [M]) -> Vec<clot.With<M, R>> needs { sql.Db } fails { sql.Error }
```

The struct `R` declares `pub _parent: Option<M> = .None` (a **mandatory sentinel** field: the deriver does not
resolve `parent: "M"` into a type). `belongs_to` and `many_to_many` targets must derive `clot.Entity`.

| kind | Queries | Implementation |
|---|---|---|
| `has_many` | 1 (chunked) | `SELECT <cols C> FROM child WHERE fk IN (ids) [ORDER BY order, pk]`; `limit N` computed in SQL with a portable window: `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY order, pk) <= N` (SQLite 3.25+ / PostgreSQL) |
| `has_one` | 1 (chunked) | `SELECT <cols C> FROM child WHERE fk IN (ids)` with the first row per parent computed in SQL: `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY order, pk) <= 1` |
| `belongs_to` | 1 | `SELECT <cols Target> FROM target WHERE pk IN (distinct fk of the parent)` |
| `many_to_many` | 2 | (1) `SELECT from, to FROM via WHERE from IN (ids)` (2) `SELECT <cols Target> FROM target WHERE pk IN (to_ids)` |

Rules:
- Chunking: **500 keys per query** (`clot.REL_CHUNK`, private); stable, deterministic order.
- Combination `order` + `limit N` on `has_many`: SQL-side per-parent `limit` via a window function (default order = target pk, ties broken by pk); output stays globally ordered by `order`, pk. No limit ⇒ plain ordered `SELECT` (SQL unchanged).
- `has_one`: per-parent `LIMIT 1` via the same window function (`ROW_NUMBER() ... <= 1`, default order = target pk, ties broken by pk); rows for parents without a match are absent → `None`.
- Parent keys not found → empty `Vec` / `None`.
- `With<M, R> { pub model: M, pub rels: R }` aligned 1:1 with `parents`.
- **Guaranteed cost**: `parents.len() == 0` ⇒ 0 queries; otherwise exactly 1 (or 2 for M2M) per chunk.
- Parent keys are assumed trustworthy (they come from the DB); `spatter.select` is used directly,
  `sql.load_many_with_key` is not used.

### 4.4 Types & errors

**Revision WP-7.3** — source: `pkg/clot/entity.blood`, exhaustive list in [`docs/contracts.md`](contracts.md).

```blood
pub enum clot.Error { Conflict { expected: i64, actual: i64 }, Usage }
pub struct clot.Page<T> { pub items: Vec<T>, pub next_after: Option<i64> }
pub struct clot.With<M, R> { pub model: M, pub rels: R }
pub struct clot.Table { pub name: str, pub create_sql: str }
pub struct clot.Plan { pub steps: Vec<clot.Step>, pub problems: Vec<clot.Problem>, pub notes: Vec<str> }
pub struct clot.Step { pub sql: str, pub destructive: bool, pub table: str }
pub struct clot.Problem { pub table: str, pub column: str, pub kind: clot.ProblemKind, pub message: str }
pub enum clot.ProblemKind { MissingInDb, MissingInModel, TypeChanged, NullabilityChanged, DefaultChanged,
                             UniqueChanged, ForeignKeyChanged, PrimaryKeyChanged, NeedsRewrite,
                             InvalidMigration }
```

`clot.Error` carries only `Conflict` (CAS `save`/`patch_at`) and `Usage` (migration files, invalid
input). `NotFound` stays `sql.Error.NotFound` (never wrapped). `Blocked`, `Destructive`, `Drift`
no longer exist: the CLI expresses these states via `Plan.notes`/`problems` and its exit code.

`clot.TableDef` (trait implemented by the derive): `fn table_name() -> str from {}`, `fn create_sql() -> str from {}`.

### 4.5 Modules (CLI + runtime)

**Revision 2026-12-24** — sources: `pkg/clot/migrate/*.blood`, `pkg/clot/observe.blood`, `pkg/clot.cli/`.
Full signatures in [`docs/contracts.md`](contracts.md).

```blood
// migrations (pkg/clot/migrate) — catalog
pub fn clot.migrate.model_catalog(tables: [clot.Table]) -> Catalog needs { sql.Db } fails { sql.Error }
pub fn clot.migrate.model_catalog_direct(tables: [clot.Table]) -> Catalog from {}   // parse DDL, no database
pub fn clot.migrate.catalog_from_ddl(tables: [clot.Table]) -> Catalog from {}       // parse_sqlite_ddl.blood
pub fn clot.migrate.live_catalog() -> Catalog needs { sql.Db } fails { sql.Error }
pub fn clot.migrate.canonical(cat: Catalog) -> str from {}
pub fn clot.migrate.hash(cat: Catalog) -> str from {}                               // canonical sha256

// migrations — diff / plan / files
pub fn clot.migrate.diff(tables: [clot.Table], model: Catalog, target: Catalog, renames: [Rename]) -> clot.Plan from {}
pub fn clot.migrate.plan(tables: [clot.Table], dialect: sql.Dialect) -> clot.Plan
      needs { sql.Db } fails { sql.Error }            // target = live_catalog() ; model = model_catalog_direct
pub fn clot.migrate.files(dir: str) -> Vec<clot.MigrationFile>
      needs { std.sys.Fs } fails { std.sys.IoError, clot.Error }
pub fn clot.migrate.verify_files(files: [clot.MigrationFile]) -> Vec<clot.Problem> from {}
pub fn clot.migrate.scaffold_sqlite(cat: Catalog) -> str from {}                    // introspect
pub fn clot.migrate.render_gen(module: str, files: [clot.MigrationFile]) -> str from {}

// observability (pkg/clot/observe.blood)
pub layer clot.LogQueries: sql.Db needs { sql.Db, std.Log }   // target "clot.query": kind, table, param_count
```

Applying migrations is not exposed by `clot.migrate`: the CLI calls `sql.migrate` (ledger).
`introspect_sqlite` is called by `live_catalog`; the CLI goes through `live_catalog`.

---

## 5. Migrations — full model

**Revision 2026-12-24** — sources: `pkg/clot/migrate/*.blood`, `pkg/clot.cli/*.blood`.

### 5.1 Source of truth

The **model catalog** is built from the `T.create_sql()` strings (generated at compile time). Two
paths produce the same **canonical `Catalog`** (sorted, no significant whitespace):

1. **`model_catalog_direct(tables)` / `catalog_from_ddl(tables)`** — parses spatter DDL
   (`pkg/clot/migrate/parse_sqlite_ddl.blood`), **with no database and no SQL executed**. This is the **default path** of
   `clot.migrate.plan` and the CLI (`plan`, `generate`, `check`, `snapshot`).
2. **`model_catalog(tables)`** — replays the `create_sql` in an in-memory SQLite `Memory` database, then introspects
   (`live_catalog`). This is the **equivalence reference** of the `parse_sqlite_ddl_tests` tests (parse ↔ replay,
   64 schemas); also used in benchmarks (direct catalog ≈ 170× faster).

```
Catalog { tables: Vec<TableCat { name, columns: Vec<ColCat { name, sql_type, not_null, default_expr, pk, unique }>,
                                fks: Vec<FkCat { from, to_table, to_col, on_delete, on_update }>,
                                indexes: Vec<IdxCat { name, unique, columns }> }> }
```

`hash(catalog)` = SHA-256 of the canonical rendering (`std.crypto.sha256`, already used by `sql.migrate`).
The rendering is **stable across architectures**: no HashMap in the JSON, no floats. SQLite types
(`TEXT`, `INTEGER`…) are canonicalized (case, `VARCHAR(n)` etc.).

### 5.2 Target (live) catalog

- **SQLite**: `live_catalog()` calls `introspect_sqlite()` (`PRAGMA table_info`, `foreign_key_list`,
  `index_list`, `sqlite_master`).
- **Replay**: for `plan`/`generate`/`check` without a live database, the `migrations/*.sql` files are replayed in an
  in-memory SQLite `Memory` database and then introspected (`pkg/clot.cli/ctx.blood`: `replay_catalog`).
- **PostgreSQL**: `live_catalog_pg()` (`information_schema`, `pg_indexes`, `current_schema()`), **dev-only**,
  gated by `PG_URL`, unaudited; no PG shadow schema, no PG replay.

### 5.3 Diff (truth table above)

| State | Action |
|---|---|
| Table in the model, absent from the target catalog | `Step.destructive = false`, `CREATE TABLE` (model DDL, in FK dependency order) |
| Column in the model, absent | `ADD COLUMN` (nullable or with a constant DEFAULT) → non-destructive step; otherwise `Problem.NeedsRewrite` |
| Column absent from the model | **`Problem.MissingInDb`** (blocking, never a DROP) |
| Type / nullability / default / unique / FK / PK different | **`Problem.<Kind>`** blocking |
| Index declared and absent | `CREATE [UNIQUE] INDEX` |
| Explicit `clot.migrate.Rename { table, from, to }` and `from` exists, `to` absent | `ALTER TABLE … RENAME COLUMN` marked `destructive = true` (allowed with `--allow-destructive`) — the `renamed_from` attribute is **not** wired |
| No difference | Empty `Plan` |

A single `Problem` ⇒ `generate` writes nothing, exit 1 (agents read the JSON). `plan` displays the steps and the problems.
No `DROP`, no `ALTER COLUMN`, no automatic table rebuild (SQLite). The documented procedure for
a destructive change: write `migrations/NNNN_<name>.sql` by hand with the
`-- clot: destructive (reason)` block at the top, then `clot migrate --allow-destructive`.

### 5.4 Files

- `migrations/NNNN_name.sql`: `NNNN` zero-padded to 4 digits, `name` `[a-z0-9_]+`; never overwritten;
  strictly increasing version; one file = one `clot.MigrationFile { version, name, up, destructive }`.
- `migrations.gen.blood` (regenerated by `generate` and `migrate` after success):
  ```blood
  namespace app.migrations_gen
  /// Generated by clot — do not edit.
  pub fn list() -> Vec<sql.Migration> {
      [sql.Migration { version: 1, name: "init", up: "CREATE TABLE …" }, …]
  }
  ```
  The runtime applies `sql.migrate(app.migrations_gen.list())?` without disk access (`caps: []`).
- `schema.lock.json` (optional, written by `snapshot`): `{ "dialect": "sqlite", "tables": [ … ], "hash": "…" }`
  — diffable in a PR and readable by an agent without a DB.

### 5.5 Apply

`sql.migrate([sql.Migration])`: `schema_migrations(version, name, checksum)` SHA-256 ledger, one `tx_write` per
migration, forward-only, `MigrationMismatch` on edit. clot **does not reinvent the ledger**; it adds:
1. refusal if a file contains a destructive keyword (`DROP`, `ALTER … RENAME`, `DELETE`, `TRUNCATE`) without
   `-- clot: destructive` on the first non-empty line;
2. refusal if a `-- clot: destructive` exists without `--allow-destructive`;
3. `migrate --dry-run` prints `[sql.Migration]` as JSON and exits without applying anything;
   `migrate --json` prints `{"applied":N}` after applying.

### 5.6 CLI — contract

The CLI is a **library** (`pkg/clot.cli`, no standalone binary): `clot.cli.run(tables, argv) -> u8`
called from the app's `main`. Usage (exit code: **0** ok, **1** blocked/drift/problem, **2** usage/CLI):

| Command | Input | Output |
|---|---|---|
| `clot plan [--json] [--dir DIR] [--rename SPEC]...` | tables + migration replay | Proposed SQL; `problems`; exit 1 if problems |
| `clot generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` | same | `migrations/NNNN_NAME.sql` + `migrations.gen.blood`; never a file if problems |
| `clot migrate [--db PATH] [--dir DIR] [--dry-run] [--allow-destructive] [--json]` | `--db` defaults to SQLite `app.db` | applies via `sql.migrate`; `--json` prints `{"applied":N}` |
| `clot check [--db PATH] [--dir DIR] [--json]` | live vs replay vs model | exit 1 if drift or pending migration |
| `clot verify [--dir DIR] [--json]` | files only | order, checksums, markers; exit 1 on violation |
| `clot snapshot [--dir DIR]` | model + dialect | `schema.lock.json` (canonical) |
| `clot introspect (--db PATH | --pg URL) [--out FILE]` | existing SQLite database, or PostgreSQL (experimental, dev-only, current schema) | Blood scaffold (`scaffold_sqlite`), stdout or file |
| `clot doctor` | env | toolchain, dialect, paths, state |

`SPEC = <table>.<from>:<to>` (repeatable): explicit `Rename` → destructive step, accepted by `plan` and `generate`.
The CLI is **stateless** (no server, no cache), with deterministic JSON output (`--json`) for agents.

---

## 6. Safety, concurrency, operations

- **Transactions**: never a stored handle. `sql.tx_write(|mut tx: sql.Tx| -> R { … })?`; compose with the
  `*_in(tx, …)` variants that wrap `provide { sql.InTx(tx.id()) }`. Nesting = `sql` savepoints;
  automatic rollback on error exit; `sql.tx_retry_write(3, …)` for `Busy`/`Timeout`.
- **Optimistic concurrency**: `version: true` → CAS on `save(row)` and `patch_at(id, expected, patch)`.
  A `patch` without version remains possible and is documented as "last-write-wins".
- **Timeouts / cancellation**: `std.tasks.with_timeout` around a tx closure; no internal loop, no
  hidden worker. The PG pool has `PoolConfig` (acquire timeout, statement cache).
- **Identifiers & injection**: spatter validates and quotes every identifier; all values are bound;
  no `sql.frag` on user input. Security doc in `docs/security.md`.
- **Observability**: zero hard dependency — clot queries are `spatter.*`/`sql.Query`, so
  `sql.SlowLog`, `sql.QueryBudget`, `sql.Recorder`, `sql.ReadOnly` apply. `clot.LogQueries`
  (`pkg/clot/observe.blood`) is a stateless `sql.Db` layer that emits a `clot.query` event
  (`kind`, `table`, `param_count` — never the values). CLI commands honor `std.Log` and `--json`.
- **Compatibility & versioning**: pre-1.0 (0.x) the API tiers in §4 are the intended contract — **Stable** changes
  are avoided, any breaking change = minor bump + "migration guide" (`CHANGELOG.md`), patches are fixes only.
  From 1.0, semver maps to tiers: **Stable** breaking = major, additive = minor, fix = patch; **Experimental**
  breaking = minor (never silently in a patch); **Internal** is outside semver. `clot verify` detects the
  persisted lock mismatch. Unknown attributes = compilation error.
- **Postgres**: `"pg"` dialect entities/relations + introspection, **dev-only** until the Blood crypto/TLS
  audit (`sql.pg` inherits the unaudited crypto). The v1.0 production core = SQLite.

---

## 7. Tests, properties, gates

Blood conventions: sibling `*_tests.blood`; `provide { std.sys.Clock.Fixed, sql.sqlite.Memory, … }`.
Status as of 2027-01-01 (v0.15.4): **326 tests** in the workspace command (including the 1 bench test); plus 50 golden fixtures, 12 refusal cases (11 compile-fail + 1 control), differential fuzz (git migration + ORM) and the `PG_URL` integration tests.

| Level | Content | Tool |
|---|---|---|
| Unit | `clot.now_ms`, catalog hash, diff props, DDL parse | `blood test -k` |
| Catalog equivalence | `parse_sqlite_ddl_tests`: `model_catalog_direct` ↔ `model_catalog` (replay) over 64 schemas | `blood test` |
| SQLite integration | CRUD + timestamps + version + soft-delete + pagination + upsert + loaders + `_in(tx)` | `sql.sqlite.Memory` |
| Query count | `provide { …, sql.QueryBudget(N) }` in every loader/crud test, `clot.test.assert_queries` | native |
| Property (`verify`) | `P-diff`, `P-safety`, `P-create`, `P-catalog` (`migrate/pbt_tests`), `P-pagination`, `P-loader` (`pbt_tests`) | `verify.property(seed:, trials:)` |
| Convergence fuzz | `convergence_tests`: 24 LCG seeds, `diff → apply → canonical`; no `sqlite3` differential (limitation) | `blood test -k convergence` |
| Compile-fail refusals | `refusals/*`: 11 cases + 1 positive control | `sh tools/check_refusals.sh` |
| Stress | 500 `create_in` in one tx, 200/25 pagination, CAS, Busy retry | `concurrency_tests` |
| Bench | CRUD, relations, catalog, diff, `LogQueries` | `./bench/run.sh` → `docs/benchmarks.md` |

**Real gates (source: `docs/contributing.md` §3)**:

- `G1` `blood check` + `blood lint` over all workspace packages (including `bench`) zero findings — blocking (CI job `check`).
- `G2` `blood test` over the workspace packages green — blocking (CI job `test`; the bench has its own blocking job `bench`).
- `G3` migration goldens (≥ 40 scenarios) byte-for-byte — `fixtures/*` (50 scenarios, exact
  `text_plan`/`json_report` goldens) asserted by `pkg/clot.cli/fixtures_tests.blood`
  (`sh fixtures/regen.sh` regenerates); plus `migrate/diff_tests`, `files_tests`.
- `G4` no `DROP`/`RENAME`/`TRUNCATE`/`DELETE` in generated SQL outside a marker — blocking (`diff_tests`,
  `props_tests`, `cli_tests`, `verify`).
- `G5` `rg "sql\.internal\." pkg/clot` = 0 — blocking (review / CI).
- `G6` `QueryBudget` test per loader (1 req/relation, 2 for M2M, 0 if `parents` empty) — blocking.
- `G7` `verify.property` properties green — CI job `pbt`, **blocking**.
- `G8` README examples compiled as tests — `examples/blog`, `examples/inventory`, `bench`.
- `G9` bench: diff 3 tables ≤ 10 ms; 100 tables ≤ 40 ms — `./bench/run.sh` (quick mode in CI job `bench`; full release bench is the weekly informational `bench.yml`).
- `G10` toolchain `0.0.30` pinned in `workspace.blood` — blocking.
- `docs` `sh tools/check_docs.sh`: stale API patterns + cited paths — blocking (CI job `docs`).

**Actual CI** (`.github/workflows/ci.yml`): 9 blocking jobs — `check`, `test`, `pbt`, `refusals`,
`pg` (`postgres:18-alpine` service), `bench` (`./bench/run.sh --quick`), `docs`, `fuzz`
(`differential.py` + `orm_differential.py`) and `halyard`. `.github/workflows/clot.yml` runs the
`examples/ci` example (`generate`, `verify`, `migrate`, `check`). The full 200-iteration release bench is
the weekly informational `.github/workflows/bench.yml` workflow.

---

## 8. Benchmarks & performance budget

Real measurements, p50/p95, baselines and limits: [`docs/benchmarks.md`](benchmarks.md) (`./bench/run.sh`,
SQLite Memory, Mac mini M4). Target budgets: `diff` 3 tables ≤ 10 ms, 100 tables ≤ 40 ms (release);
`R.load(1000)` = 1 query per relation (chunk 500); direct catalog ≪ replay. The measured numbers
beat the v0.3.0 budgets (see the Bench row in `docs/STATUS.md`).

---

## 9. Agent DX

- `skills/clot/SKILL.md`: 9 copy-paste sections (entity, CRUD, CLI migrations, relations, transaction, test,
  errors, destructive change, CAS concurrency).
- `docs/contracts.md`: all signatures from section 4 (source of truth for agents).
- Every deriver error message = `{ field, reason }` (`std.meta.Refused` format).
- CLI `--json`: `{ "ok": bool, "steps": [...], "problems": [...], "exit": int }`.
- Examples: `examples/blog` (CRUD + relations + migrations + test), `examples/inventory` (version +
  soft-delete + pagination), `examples/ci` (GitHub Actions workflow).
- Determinism: `clot.now_ms` under `Clock.Fixed` = 0; goldens have no timestamp.

---

## 10. Ecosystem & cooperation

- **spatter**: direct dependency, version pinned by tag, API used = `TableMeta`, `Column`, `Expr`,
  `Select`, `Insert`, `Update`, `Delete`, `Projection`, `Dialect`. An upstream PR is opened for any
  missing capability (e.g. typed `Cols` for `IN` lists, cursor). No fork.
- **bloodborm**: its ideas are adopted (engine diff, never-drop, exit codes, fuzz); in v1.1,
  `clot migrate` may accept `bloodborm.TableSpec` tables as input if its API stabilizes.
- **sql **: no modification required; every building block used is public.

---

## Annex A — Architecture decisions (ADRs)

1. **ADR-01 — Foundation = spatter (not reimplemented).** A competing builder to spatter would be a duplicate: spatter
   compiles on 0.0.21, covers 3 dialects, compile-time gating. Cost of coupling: its API may move →
   rev pinned in `pkg/clot/package.blood` (and `package.lock`).
2. **ADR-02 — No ActiveRecord.** No mutable state attached to structs, no `row.save()`. Operations
   are functions on `T` (`T.save(row)`, `T.patch(...)`) that take Blood values.
3. **ADR-03 — Relations as a companion type (`@derive(clot.Relations)`).** No virtual field in the entity
   struct (which must stay an exact `sql.Row`), no lazy. The target type comes from the field's type (and the
   `_parent` sentinel field); `parent` is a string resolved by the compiler (no schema lookup).
4. **ADR-04 — Migrations via DDL parsing + cross-introspection.** Revision 2026-12-24: the model catalog
   is parsed from `create_sql` (`model_catalog_direct`, default path, no database), with SQLite replay
   (`model_catalog`) as the equivalence reference; target catalog = introspection (`live_catalog`) or replay
   of the files in SQLite `Memory`. No mandatory snapshot; `schema.lock.json` optional for human/CI
   reviews.
5. **ADR-05 — Ledger = `sql.migrate`.** Not a ledger of our own: SHA-256 checksum, order, `MigrationMismatch` are already there.
6. **ADR-06 — No generated `DROP`/`RENAME`.** A destructive change is a `Problem`; the developer writes
   the migration, and the marker + flag make the action explicit.
7. **ADR-07 — Direct `fails { sql.Error }`.** No lossy wrapper: the user keeps `NotFound`,
   `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`. `clot.Error` is limited to
   `Conflict` (CAS) and `Usage` (invalid files/inputs).
8. **ADR-08 — Timestamps/version/soft-delete are derive opt-ins** that require explicit fields in
   the struct (visible in the schema, not magic). `soft_delete` is the separate derive
   `@derive(clot.SoftDelete)` so that `alive/soft_delete/restore` do not exist on models without soft delete.
   `soft_delete` never filters automatically.
9. **ADR-09 — CLI = separate package.** bloodborm constraint (two `main` + sql.sqlite in one package = generics bug).
10. **ADR-10 — No `clot.Db` capability.** The effect is `sql.Db` (plus `std.sys.Clock` if timestamps), already
    provided by the adapters. A `clot.Db = { sql.Db, std.sys.Clock }` bundle in the package is possible
    (**ASSUMPTION**: exporting a `layer`/bundle has not been verified outside the workspace) — fallback: document
    `provide { std.sys.Clock.Live, sql.sqlite.Open("app.db") }`.

## Annex B — Open risks

| Risk | Mitigation |
|---|---|
| Moving spatter API (daily commit) | rev pinned in `pkg/clot/package.blood` + `package.lock`, controlled updates |
| `bsqlite` does not support every DDL in introspection | catalog via supported `PRAGMA`s; `model_catalog_direct` (DDL parse) bypasses replay |
| `sql.pg` crypto not audited | v1.0 prod = SQLite, PG dev-only flagged everywhere |
| `has_many` derive + Blood generic types | no generics in emitted code (spatter verified); fallback: free function |
| Refined types in columns | `sql.Row` refuses them (`meta_reject_refined`) → **NEEDS PKG CHANGE**; v1: newtype + `FromVal/ToVal` |
| spatter `New`/`Patch` write payloads not nameable in emitted code | solved by the `T.ClotNew`/`T.ClotPatch` mirrors (WP-1.1); the `.{ … }` call stays unchanged |

## Annex C — Compiled probes (Blood 0.0.21, 24/12/2026)

`ws/app/main.blood` (compiled and executed successfully: `ok: check`, `feed 1`):

```blood
@derive(spatter.sqlite.Table, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true) pub id: i64,
    @spatter.sqlite.Table(unique: true) pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0") pub active: bool,
}
// Typed INSERT + RETURNING, typed filters, tx_write + provide { sql.InTx(tx.id()) }
let u = spatter.insert(User.table()).values(.{ email: email.clone(), name: name.clone() }).returning_one()?
sql.tx_write(|mut tx: sql.Tx| -> Post {
    let _ = tx.exec(sql"UPDATE posts SET title = ${"published"} WHERE id = ${post_id}")?
    provide { sql.InTx(tx.id()) } {
        spatter.select(Post.table()).filter(Post.cols().id.eq(post_id)).one()?
    }
})?
```

Facts confirmed by the compiler:
- `@derive(spatter.sqlite.Table)` + attributes `@spatter.sqlite.Table(name:, strict:, pk:, auto_increment:, unique:, default_sql:, references:, on_delete:)`;
- Blood attributes resolve an item (`@clot.Entity(...)` must point to a declared trait/item;
  `AttrValue` = `Bool | Int | Str | Fn | Variant` → type names are carried by the **field's type**);
- `provide { sql.InTx(tx.id()) } { … ? }` works inside a `sql.tx_write` closure (`?` propagation);
- DDL executed via `sql.exec(User.create_table_sql(), [])`; `Clock.Fixed` + `sql.sqlite.Memory` OK.

## Annex D — Repos & ecosystem status (24/12/2026)

- `anomalyco/blood` @ `20743377` (0.0.21): `sql` package (33,500 lines), docs, skills, `verify` package.
- `rvcas/spatter` @ `b8f8e088` (3 ★, pushed 23/12/2026): 9,376 lines in `src/`, compiles on 0.0.21 after `blood pkg update`.
- `pabloprx/bloodborm` @ HEAD (2 ★): 21 ms / 100 tables, 3,000 fuzz cases, `plan/generate/migrate/check`.
- `neiii/awesome-blood`: no other Blood ORM/query builder.
- Competitors: Diesel, SQLx, SeaORM, Rbatis, Prisma 7/8, Drizzle, Kysely, TypeORM, Ent, sqlc, GORM, Ecto,
  Django ORM, Hibernate/JPA, EF Core (matrix and detailed notes in `REPORT.md`).
- Cleanup: clones deleted after extraction; gitignored outside `/tmp/blood-orm-research-20261224-v2`.
