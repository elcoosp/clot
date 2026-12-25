# clot

`v0.3.0` · `pre-alpha` · `Blood 0.0.23` · `SQLite`

**Blood ORM built on [`spatter`](https://github.com/rvcas/spatter) and the `sql` package.**

The struct is the schema. Migrations never drop. Queries are typed.
The executable reference is [`examples/blog`](examples/blog) (entities, relations, CLI, in-memory SQLite tests).

> **v0.3.0 status — pre-alpha (2026-12-24)**: entities, optimistic versioning, soft delete, pagination, upsert,
> transactions, relations, SQLite migrations + CLI, test harness, pbt, convergence fuzz and bench are
> delivered and covered by tests. Runtime target: **SQLite** (`sql.sqlite`) — PostgreSQL introspection
> exists (`sql.Recorder` tests + real integration gated by `PG_URL`) but remains dev-only and unaudited.
> Specification: [`docs/spec.md`](docs/spec.md) · contracts: [`docs/contracts.md`](docs/contracts.md) ·
> roadmap: [`docs/roadmap.md`](docs/roadmap.md) · component status: [`docs/status.md`](docs/status.md) ·
> changelog: [`CHANGELOG.md`](CHANGELOG.md) · agent recipes: [`skills/clot/SKILL.md`](skills/clot/SKILL.md) ·
> step-by-step guide: [`docs/usage.md`](docs/usage.md) · cookbook (12 verified recipes): [`docs/cookbook.md`](docs/cookbook.md) ·
> architecture: [`docs/architecture.md`](docs/architecture.md) · contributing: [`docs/contributing.md`](docs/contributing.md).

## What clot provides

- `@derive(clot.Entity)`: `query`, `find`, `find_or_fail`, `exists`, `create`, `create_many`, `save`,
  `patch`, `patch_at`, `upsert`, `destroy`, `page`, `TableDef`, and the `_in(tx, …)` variants.
  **timestamps** and **optimistic versioning (CAS)** are opt-ins on `@clot.Entity(...)`.
- `@derive(clot.SoftDelete)`: adds `alive`, `soft_delete`, `restore` and their `_in(tx, …)` variants
  (requires `deleted_at: Option<i64>`). Without this derive, these functions do not exist.
- `@derive(clot.Relations)`: `R.load(parents)` for `has_many`, `has_one`, `belongs_to`, `many_to_many`;
  1 query per relation (2 for M2M), never N+1 nor lazy loading.
- Migrations (`clot.migrate` + `clot.cli`): model × target diff, `migrations/NNNN_name.sql`,
  generated module, `verify`, exit codes 0/1/2. **No `DROP`/`RENAME` is ever generated.**
- `clot.test`: in-memory SQLite harness (`install`, `assert_queries`) and `sql.QueryBudget` budget.

Good to know:

- `T.update()` and `T.delete()` remain `spatter` builders; clot emits `T.save(row)` (CAS) and
  `T.destroy(id)`.
- Write payloads are `T.ClotNew` and `T.ClotPatch` (the `.{ … }` literals are written the same way).
- No unique-field accessor: `T.query().filter(T.cols().email.eq(x)).opt()?`.
- `@derive(clot.Relations)` requires the sentinel field `_parent: Option<Parent> = .None`.
- `clot.SoftDelete` does not filter anything automatically: add `.filter(T.alive())`.
- The CLI is a library: `clot.cli.run(tables, argv) -> u8`, called from the app's `main`.

## Minimal compilable example

```blood
namespace app

@derive(spatter.sqlite.Table, clot.Entity, clot.SoftDelete, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true, conflict: "email")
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
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id")
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,
}

pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
        clot.Table { name: "posts", create_sql: clot.TableDef.create_sql<Post>().clone() },
    ]
    list
}

pub fn main() -> u8 needs { std.sys.Host } {
    clot.cli.run(tables().view_of(), std.os.args())
}
```

CRUD and relations:

```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?       // stamps + version = 0
let u = User.patch_at(u.id, 0i64, .{ name: .Set("Ada L.") })?        // CAS, version = 1
let u = User.save(u)?                                                // CAS on its current version
let u = User.patch(u.id, .{ name: .Set("Ada") })?                    // last-write-wins

User.soft_delete(u.id)?                                              // SET deleted_at = now
let alive = User.query().filter(User.alive()).all()?
User.restore(u.id)?

let page = User.page(.None, 20u64)?                                  // keyset on the PK
let up = User.upsert(.{ email: "ada@acme.dev", name: "Ada" })?       // target: unique email

let with_posts = UserRels.load([u.clone()])?                         // 1 SELECT on posts
assert with_posts[0].rels.posts.len() >= 0u64
```

In-memory SQLite test:

```blood
test "user" {
    provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
        let _ = sql.exec(User.create_table_sql(), [])?
        let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
        assert User.find_or_fail(u.id)?.name == "Ada"
    }
}
```

## Migrations (embedded CLI)

```sh
blood run app.main -- plan
blood run app.main -- generate init
blood run app.main -- migrate --db app.db
blood run app.main -- check --db app.db
blood run app.main -- verify
```

`plan`, `generate`, `migrate`, `check`, `verify`, `snapshot`, `doctor` — exit **0** ok, **1** blocked / drift,
**2** usage. A destructive change is made through a manual migration tagged
`-- clot: destructive (<reason>)` and applied with `--allow-destructive`
(see [`docs/migrations.md`](docs/migrations.md)).

## Benchmarks

Measured on a Mac mini (Apple M4), Blood 0.0.23, release, single-threaded SQLite; full scenarios,
baselines, caveats and the `bench/results.json` schema are in [`docs/benchmarks.md`](docs/benchmarks.md).

- **Realistic blog + stock workload** (one measured loop = create user + 5 posts, upsert 3 tags +
  10 links, load `has_many`/`belongs_to`/`many_to_many` relations, keyset page, patch, upsert,
  soft-delete/restore, stock transaction): **1.06 ms per iteration**, **4 300 ops/s**, **0.96×** the
  hand-written spatter/raw-SQL baseline (in-memory, 100 iterations; the 2026-12-24 run on Blood 0.0.21
  measured 0.53 ms / 2 453 ops/s / 1.07× — host-load noise, see caveat).
- **ORM overhead on single operations**: `create` **1.01×**, `find` **0.96×** of direct spatter
  (`find` **1.28×** the raw `SELECT` `sql.query_opt`), `patch` **0.99×**, `page(25)` **1.00×**.
- **No N+1**: `R.load` on 1 000 parents (2 000 children) in 2 queries — **0.17×** the naive
  N+1 (1 000 SELECTs), i.e. **~6× faster** (81 ms vs 475 ms on a loaded host; ~11 ms vs ~62 ms
  when the host was idle).
- **Workload operations** (ORM p50, this run): `upsert_user` **34.4 µs**, `soft_delete` + `restore`
  **34.0 µs**, stock transaction **67.3 µs**, relations load **172 µs** (0.99× the batched baseline);
  ratios 0.66–1.56× across steps.
- **Migrations**: 100-table `model_catalog_direct` + `canonical` + `hash` **0.21 ms** vs **261 ms**
  SQLite replay; `diff(cat, cat)` on 100 tables **2.3 µs**; 6-table blog plan **28 µs**.
- **File-backed WAL cost**: p50 **0.64 ms** on disk (`sqlite.Open`, WAL) vs **1.06 ms** in memory in
  this run (file p50 is dominated by WAL/IO stalls; the 0.0.21 run saw ~+50 % best-iteration cost).

Methodology caveat: these are single-threaded Blood release measurements on a shared Mac mini
(host load ≈ 37–55 during the 2026-12-25 runs), in-memory unless labelled file-backed, with no
PostgreSQL or cross-language comparison — treat p50s as indicative and `min` as the stable lower bound.

## What clot is not

Not an ActiveRecord (`row.save()`), no lazy loading, no dirty checking, no identity map,
no second-level cache, no down-migrations, no proprietary DSL, no automatic soft-delete
filtering.

## Development

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint pkg/clot pkg/clot.cli pkg/clot.test
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench
blood test pkg/clot -k P-              # verify.property properties
blood test pkg/clot -k convergence     # convergence fuzz (24 seeds, ~46 s in dev)
./bench/run.sh                         # release bench, writes bench/results.json
```

## Status / roadmap

Details (work packages, gates, limits) are in [`docs/roadmap.md`](docs/roadmap.md) and the
per-component table in [`docs/status.md`](docs/status.md); history is in [`CHANGELOG.md`](CHANGELOG.md).

- Delivered: `@derive(clot.Entity)` (CRUD, timestamps, CAS version, upsert, pagination, `_in(tx)`, dialect
  `sqlite` or dev-only `pg`), `@derive(clot.SoftDelete)`, `@derive(clot.Relations)` (4 kinds, chunking,
  per-parent SQL `LIMIT` through window functions), `clot.migrate` (direct catalog via DDL parsing, diff,
  files, verify, 50 golden fixtures), `clot.LogQueries`, `clot.Observer` (Noop / Metrics), `clot.cli`
  (plan/generate/migrate/check/verify/snapshot/doctor/introspect, `--rename`), `clot.test`,
  `examples/blog`, `examples/inventory`, `examples/ci`, pbt `verify.property`, differential fuzz against
  `sqlite3`, convergence fuzz, bench (`docs/benchmarks.md`), and `introspect_pg` with real `PG_URL`
  integration in CI (`postgres:18-alpine`).
- Not delivered / partial: PostgreSQL engine is dev-only (crypto/TLS unaudited); no down-migrations;
  no destructive SQL generated without an explicit marker.
- Known limits: `soft_delete` never filters automatically — see [`CHANGELOG.md`](CHANGELOG.md) and
  [`docs/status.md`](docs/status.md).

## License

MIT — see [`LICENSE`](LICENSE). Security policy: [`SECURITY.md`](SECURITY.md).
