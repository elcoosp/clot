# clot cookbook — 12 verified recipes

Real API of the repository (Blood 0.0.21, SQLite). Each recipe names the source file of the verified
example. The excerpts are function body fragments: add `needs { … } fails { … }`
depending on the operation and context (see `docs/contracts.md`).

Reference sources: `examples/blog/` (users, posts, tags, relations, soft delete, version),
`examples/inventory/` (stock, transactions, pagination, soft delete, `QueryBudget`),
`pkg/clot/derive/*_tests.blood` (derive unit tests), `pkg/clot.cli/README.md` (CLI).

## 1. Define an entity + type variants

Minimal entity (bare `@clot.Entity()`: no timestamps, no version, no soft delete):

```blood
@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "tags", strict: true)
@clot.Entity()
pub struct Tag {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub name: str,
}
```

Full variant: timestamps + version + upsert target + soft delete.

```blood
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
```

Verified type and attribute variants:

- `str`, `i64`, `bool`: `NOT NULL` columns; `Option<str>` / `Option<i64>`: nullable columns.
- `@spatter.sqlite.Table(default_sql: "0")`: literal SQL default; a `0` without a default remains required
  in `T.ClotNew`.
- `timestamps: true` requires `created_at: i64` and `updated_at: i64`.
- `version: true` requires `version: i64` and enables compare-and-swap (`save`, `patch_at`).
- `conflict: "email"` designates the unique target column of `upsert` (inferred from `unique` otherwise).
- `@derive(clot.SoftDelete)` + `@clot.SoftDelete()` require `deleted_at: Option<i64>`.
- A join table is derived without `clot.Entity`: `@derive(spatter.sqlite.Table, Copy, Eq, Show)`
  and exposed to the CLI via `PostTag.create_table_sql()`.

Sources: `examples/blog/src/blog.blood` (`Tag`, `PostTag`, `User`), `pkg/clot/derive/entity_tests.blood`
(`WpUser`, `WpDoc`, `WpNote`), `examples/blog/src/blog.blood` (`Post`: `unique`, `references`, `default_sql`).

## 2. Initial migration + CI check

Wiring: `tables()` is the schema source of truth; `main()` calls the embedded CLI.

```blood
pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
        clot.Table { name: "posts", create_sql: clot.TableDef.create_sql<Post>().clone() },
        clot.Table { name: "tags", create_sql: clot.TableDef.create_sql<Tag>().clone() },
        clot.Table { name: "post_tags", create_sql: PostTag.create_table_sql().clone() },
    ]
    list
}

pub fn main() -> u8 needs { std.sys.Host } {
    clot.cli.run(tables().view_of(), std.os.args())
}
```

Local sequence (from the application folder):

```sh
blood run blog.main -- plan
blood run blog.main -- generate init
blood run blog.main -- verify
blood run blog.main -- migrate --db app.db
blood run blog.main -- check --db app.db
```

- `plan` lists the `CREATE TABLE` statements to emit (`steps: N, problems: 0`, exit 0).
- `generate init` writes `migrations/0001_init.sql` (header `-- clot: generated`) and regenerates
  `migrations.gen.blood` (module `app.migrations_gen`).
- `verify` prints `ok: migrations valides` (exit 0).
- `migrate --db app.db` applies through the `schema_migrations` ledger and prints `applied migrations: N`.
- `check --db app.db` compares model, migration replay and live database; output
  `ok: database, migrations and model are in sync` (exit 0) or drift/problem (exit 1).

In CI, the same commands are replayed by `.github/workflows/clot.yml` (example `examples/ci`):
`generate` in a temporary folder, `diff` of the generated SQL, then `verify`, `migrate --db ci.db`,
`check --db ci.db`.

Sources: `examples/blog/src/blog.blood`, `examples/ci/src/ci.blood`, `examples/ci/migrations/0001_init.sql`,
`examples/ci/migrations.gen.blood`, `pkg/clot.cli/README.md`, `pkg/clot.cli/cli_tests.blood`.

## 3. Full CRUD

```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
let found: Option<User> = User.find(u.id)?
let same: User = User.find_or_fail(u.id)?
let present: bool = User.exists(u.id)?

let patched = User.patch(u.id, .{ name: .Set("Ada Lovelace") })?

let saved = User.save(User {
    id: u.id, email: "ada@new.dev", name: "Ada L.",
    created_at: u.created_at, updated_at: u.updated_at, version: 0i64, deleted_at: .None,
})?

let others = User.create_many([
    .{ email: "bob@acme.dev", name: "Bob" },
    .{ email: "cy@acme.dev", name: "Cy" },
])?
let removed: i64 = User.destroy(others[0].id)?
```

Key points: `create` fills the timestamps and sets `version = 0`; `.Set(x)` patches one field;
`save(row)` does a CAS on the version carried by `row` (and returns the re-read row); `destroy(id)`
is the actual `DELETE` (not to be confused with `soft_delete`). `T.update()` and `T.delete()` remain
the `spatter` builders. No unique-field accessor: use
`T.query().filter(T.cols().email.eq(x)).opt()?`.

Sources: `examples/blog/src/blog_tests.blood` (`create`, `find`, `find_or_fail`, `patch`, `save`,
`create_many`, `destroy`), `pkg/clot/derive/entity_tests.blood` (`exists`, `create_many`, `patch`),
`examples/inventory/src/inventory.blood` (`retire`: `query().filter(...).opt()?`).

## 4. Typed filter / search via spatter

```blood
let hits = Post.query()
    .filter(Post.cols().title.like("%blood%").and(Post.cols().views.gte(10i64)))
    .order(Post.cols().id.desc())
    .limit(20u64)
    .all()?

let slugs: [str] = ["blood-orm", "other"]
let by_slug = Post.query().filter(Post.cols().slug.in_array(slugs)).all()?

let one: Option<Post> = Post.query()
    .filter(Post.cols().slug.eq("hello"))
    .opt()?
```

Typed columns come from `T.cols()`: `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `like`, `not_like`,
`in_array`, `not_in_array`, `between`, `is_null`, `is_not_null`, `eq_some` (`Option<T>` columns);
the combinators `and`, `or`, `not` chain on `Expr`. `T.query()` returns a `spatter.Select`:
`.filter`, `.order(T.cols().id.desc())`, `.limit(n)`, `.offset(n)`, `.group_by`, `.having`, `.all()?`,
`.opt()?`, `.one()?`, `.first()?`. `ilike` and JSONB/regex operators are gated by dialect
(PostgreSQL only; SQLite does not expose them).

Sources: `examples/inventory/src/inventory.blood` (`history`, `retire`),
`examples/blog/src/blog_tests.blood`, `pkg/clot/derive/entity_tests.blood`, and the `spatter` API
(commit `b8f8e088`, `src/expr.blood` and `src/select.blood`); the `like`/`in_array` excerpt was compiled
and run on `examples/blog` while writing this.

## 5. Relations has_many / belongs_to / many_to_many + counting queries

```blood
@derive(clot.Relations)
@clot.Relations(parent: "User")
pub struct UserRels {
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id")
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,
}

@derive(clot.Relations)
@clot.Relations(parent: "Post")
pub struct PostRels {
    @clot.Relations(kind: "belongs_to", fk: "author_id")
    pub author: Option<User>,
    @clot.Relations(kind: "many_to_many", via: "post_tags", from: "post_id", to: "tag_id")
    pub tags: Vec<Tag>,
    pub _parent: Option<Post> = .None,
}
```

Explicit loading and query budget:

```blood
let users = provide { sql.QueryBudget(1u64) } {
    UserRels.load([ada.clone(), bob.clone()])?
}
assert users[0].rels.posts.len() == 2u64

// 1 belongs_to query + 2 many_to_many queries = 3
let posts = provide { sql.QueryBudget(3u64) } {
    PostRels.load([p1.clone(), p2.clone(), p3.clone()])?
}
assert posts[0].rels.author is .Some { value: a } && a.name == "Ada"
assert posts[0].rels.tags.len() == 2u64
```

Rules: `has_many`/`has_one`/`belongs_to` = 1 query, `many_to_many` = 2; no loading if
`parents` is empty; chunk of 500 parents per `IN (...)` query; `limit: N` on `has_many` and the
per-parent `LIMIT 1` on `has_one` are applied in SQL with a portable
`ROW_NUMBER() OVER (PARTITION BY fk ORDER BY ...)` window. The sentinel field `_parent: Option<Parent> = .None` is mandatory;
`belongs_to`/`many_to_many` targets must derive `clot.Entity`. No lazy loading: whatever
`R.load` does not load does not exist in the result.

For large tables, add a composite index on each relation's partition/order columns so SQLite
can seek instead of scanning and sorting (benchmarks in `docs/performance-audit.md` show about
2–3× on the window query):

```sql
CREATE INDEX "posts_author_id_id" ON "posts" ("author_id", "id");
CREATE INDEX "posts_author_views_id" ON "posts" ("author_id", "views", "id");
CREATE INDEX "post_tags_post_id" ON "post_tags" ("post_id");
CREATE INDEX "post_tags_tag_id" ON "post_tags" ("tag_id");
```

`belongs_to` needs no extra index (it looks up the target primary key).

Sources: `examples/blog/src/blog.blood` (`UserRels`, `PostRels`),
`examples/blog/src/blog_tests.blood` (budgets 1 and 3), `pkg/clot/derive/relations_tests.blood`
(`has_one`, chunk 500, budget 0 for empty `parents`).

## 6. Keyset pagination

```blood
let page1 = Product.page(.None, 2u64)?
// page1.items: Vec<Product>; page1.next_after: Option<i64>
let page2 = Product.page(page1.next_after, 2u64)?
let page3 = Product.page(page2.next_after, 2u64)?
assert page3.next_after is .None
```

`T.page(after, limit)` sorts by ascending primary key and does `WHERE pk > after LIMIT limit + 1`:
`next_after` is `Some(last_item_pk)` if rows remain, `None` otherwise.

Sources: `examples/inventory/src/inventory.blood` (`list_products`),
`examples/inventory/src/inventory_tests.blood` (pages 1–3), `pkg/clot/derive/entity_tests.blood`
(`page keyset sur la PK`).

## 7. Optimistic version + Conflict handling

```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
let v1 = User.patch_at(u.id, 0i64, .{ name: .Set("Ada 1") })?
assert v1.version == 1i64

let conflict: bool = try {
    let _ = User.patch_at(u.id, 0i64, .{ name: .Set("Ada 2") })?
    false
} catch {
    clot.Error.Conflict { expected, actual } => expected == 0i64 && actual == 1i64
    _ => ?
}
assert conflict
```

`patch_at(id, expected_version, patch)`: `WHERE pk = ? AND version = ?`, `SET version = version + 1`;
0 rows ⇒ `clot.Error.Conflict { expected, actual }`; missing row ⇒ `sql.Error.NotFound`.
`save(row)` does the same CAS with `row.version` and refreshes `updated_at` if `timestamps: true`.
The transactional pattern "read the version, refuse if a business rule fails, write in CAS" is in
`adjust_stock` (`Product.find_or_fail_in` + `Product.patch_at_in`).

Sources: `examples/blog/src/blog_tests.blood` (`version optimiste, Conflict`),
`pkg/clot/derive/entity_version_tests.blood` (`save` and `patch_at` CAS, `NotFound`, `updated_at`),
`examples/inventory/src/inventory.blood` (`adjust_stock`), `docs/contracts.md`.

## 8. Soft delete (`clot.SoftDelete`) + `alive()`

```blood
@derive(spatter.sqlite.Table, clot.Entity, clot.SoftDelete, Eq, Show)
@spatter.sqlite.Table(name: "products", strict: true)
@clot.Entity(timestamps: true, version: true, conflict: "sku")
@clot.SoftDelete()
pub struct Product { /* … deleted_at: Option<i64>, … */ }

let deleted: i64 = Product.soft_delete(p.id)?
let alive = Product.query().filter(Product.alive()).all()?
let restored: i64 = Product.restore(p.id)?
```

`soft_delete` sets `deleted_at = now_ms()` only if the column is null; `alive()` is a filter
expression, nothing is filtered automatically (`find(id)` still returns the deleted row).
The transactional variants are `soft_delete_in(tx, id)` and `restore_in(tx, id)`.
Without `@derive(clot.SoftDelete)`, these functions do not exist; `soft_delete: true` on
`@clot.Entity(...)` is rejected at compile time.

Sources: `examples/blog/src/blog_tests.blood` (`soft delete, alive() et restore`),
`examples/inventory/src/inventory.blood` (`retire`), `examples/inventory/src/inventory_tests.blood`,
`pkg/clot/derive/entity_tests.blood` (`WpNote`), `docs/contracts.md`.

## 9. Upsert by unique key

```blood
@clot.Entity(timestamps: true, version: true, conflict: "sku")
// … Product: unique sku

let first = Product.upsert(.{ sku: "SKU-1", name: "Clou", price: 10i64, stock: 10i64 })?
let second = Product.upsert(.{ sku: "SKU-1", name: "Clou 2", price: 12i64, stock: 8i64 })?
assert second.id == first.id
```

The conflict target is the `unique` column (or `conflict: "email"` as on `User`); the payload is
a `T.ClotNew` (all non-timestamp fields). `ON CONFLICT (target) DO UPDATE` keeps `created_at`
and refreshes `updated_at`. Without a deducible conflict target, the call fails with `sql.Error.Usage`.

Sources: `examples/blog/src/blog_tests.blood` (`upsert sur email unique`),
`examples/inventory/src/inventory.blood` (`@clot.Entity(conflict: "sku")`),
`pkg/clot/derive/entity_upsert_tests.blood` (`upsert`, `upsert_in`, `Usage` without target).

## 10. Transaction + `_in(tx)` + Busy retry

```blood
priv fn adjust_stock(tx: sql.Tx, product_id: i64, delta: i64)
    -> StockMove needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error, Error } {
    let p = Product.find_or_fail_in(tx, product_id)?
    let next = p.stock + delta
    if next < 0i64 { fail Error.InsufficientStock { product_id: product_id, available: p.stock, delta: delta } }
    let _updated = Product.patch_at_in(tx, product_id, p.version, .{ stock: .Set(next) })?
    StockMove.create_in(tx, .{ product_id: product_id, warehouse_id: 1i64, qty: delta })?
}

let stock_move = sql.tx() { tx => adjust_stock(tx, p1.id, 5i64)? }?
```

The `_in(tx, …)` variants exist for `find`, `find_or_fail`, `exists`, `create`, `create_many`,
`patch`, `patch_at`, `save`, `upsert`, `destroy`, `page`, `soft_delete`, `restore`. Alternative:
`provide { sql.InTx(tx.id()) } { User.create(…) }`. A `fail`/`?` inside `sql.tx()` rolls back; normal
exit commits. A non-`_in` query (`T.query()...all()`) run **inside** `sql.tx()` opens a second
connection and fails with `sql.Error.Busy`: read before opening the transaction, or use the `_in(tx)`
variants inside it. To absorb SQLite/PostgreSQL contention (`Busy`/`Timeout`), use
`sql.tx_retry_write(attempts, body)` (or `sql.tx_retry`):

```blood
let u = sql.tx_retry_write(5u64, |mut tx: sql.Tx| -> Result<User, sql.Error> {
    try User.create_in(tx, .{ email: "ada@acme.dev", name: "Ada" })
})?
```

Sources: `examples/inventory/src/inventory.blood` (`adjust_stock`),
`examples/inventory/src/inventory_tests.blood` (`tx_adjust` + rollback `InsufficientStock`),
`pkg/clot/derive/entity_tx_tests.blood` (`create_in`, `patch_in`, rollback, `InTx`),
`sql` v0.0.21 `retry.blood` (`tx_retry`, `tx_retry_write`, `is_retryable`); the `tx_retry_write` excerpt
was compiled and run on `examples/blog` while writing this.

## 11. In-memory test + `QueryBudget`

```blood
test "user" {
    provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
        clot.test.install(tables().view_of())?
        let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
        assert User.find_or_fail(u.id)?.name == "Ada"
        provide { sql.QueryBudget(1u64) } {
            let loaded = UserRels.load([u.clone()])?
            assert loaded[0].rels.posts.len() == 0u64
            clot.test.assert_queries(1u64)?
        }
    }
}
```

`std.sys.Clock.Fixed` + `sql.sqlite.Memory` isolate each test; `clot.test.install` runs the
`create_sql` of a `[clot.Table]` list (`tables().view_of()`). To use `clot.test`, add
`test_deps: [Dep { name: "clot.test", caps: [.Clock] }]` in `package.blood` (see
`examples/inventory/package.blood`). `sql.QueryBudget(N)` bills each statement and fails with
`sql.Error.Usage` on overrun; `clot.test.assert_queries(N)` checks the exact count. The budget
for relations is 1 per relation (2 for many_to_many, 0 if `parents` is empty).

CLI in tests: `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture } { clot.cli.run(tables().view_of(), args) }`,
output read via `std.sys.Stdio.Capture.stdout_text()?`.

Sources: `pkg/clot.test/test.blood` (`install`, `queries_used`, `assert_queries`),
`examples/inventory/src/inventory_tests.blood` (`QueryBudget` on pagination, loader, history, tx),
`examples/inventory/package.blood`, `examples/blog/src/blog_tests.blood` (CLI under `MemFs`).

## 12. SQL/spatter escape hatch and custom projection

Typed projection: a DTO `@derive(spatter.Projection, Eq, Show)` with `.pick()`.

```blood
@derive(spatter.Projection, Eq, Show)
pub struct PostTitleViews {
    pub title: str,
    @spatter.Projection(column: "total_views")
    pub views: i64,
}

let c = Post.cols()
let rows = PostTitleViews.select(.{
    title: c.title.pick(),
    views: c.views.pick(),
}).from(Post.table())
    .filter(c.views.gte(1i64))
    .order(c.views.desc())
    .all()?
```

For a query that does not fit the spatter builders, the `sql` package remains accessible; parameters
go through `sql.int` / `sql.text` and errors remain `sql.Error`:

```blood
let affected: i64 = sql.exec("UPDATE posts SET views = views + ? WHERE id = ?",
    [sql.int(1i64), sql.int(p.id)])?
let total: i64 = sql.scalar("SELECT COUNT(*) FROM posts", [])?
```

Load a `T` by key from the escape hatch: `sql.query_opt<T>("SELECT … FROM posts WHERE id = ?", [sql.int(id)])?`
(returns `Option<T>`; `sql.query_as<T>` for a list). The escape hatch does not replace migrations:
generated DDL remains the only schema source of truth.

Sources: `spatter` commit `b8f8e088` (`src/projection.blood`, `src/projection_tests.blood`);
`sql` v0.0.21 (`db.blood`: `exec`, `scalar`, `query_as`, `query_opt`; `value.blood`: `int`, `text`);
`examples/blog/src/blog_tests.blood` (`sql.exec`); both excerpts were compiled and run on
`examples/blog` while writing this.

## 13. PostgreSQL entities (dialect `"pg"`, dev-only)

The clot runtime is parameterized by dialect: declare `dialect: "pg"` on clot attributes in addition to
`@derive(spatter.pg.Table)`. Generated functions are identical (same names, same signatures) and
emit PostgreSQL SQL (`$1`, `$2`, … placeholders and quoted `"table"."column"` identifiers).

```blood
@derive(spatter.pg.Table, clot.Entity, clot.SoftDelete, Eq, Show)
@spatter.pg.Table(name: "articles")
@clot.Entity(dialect: "pg", version: true, timestamps: true, conflict: "email")
@clot.SoftDelete(dialect: "pg")
pub struct Article {
    @spatter.pg.Table(pk: true, serial: true)
    pub id: i64,
    @spatter.pg.Table(unique: true)
    pub email: str,
    pub name: str,
    pub version: i64,
    @spatter.pg.Table(default_sql: "0")
    pub created_at: i64,
    @spatter.pg.Table(default_sql: "0")
    pub updated_at: i64,
    pub deleted_at: Option<i64>,
}

@derive(clot.Relations, Eq, Show)
@clot.Relations(parent: "Article", dialect: "pg")
pub struct ArticleRels {
    pub _parent: Option<Article> = .None,
    @clot.Relations(kind: "has_many", fk: "article_id")
    pub comments: Vec<Comment>,
}
```

Same calling code as in SQLite: `Article.create(.{ … })`, `Article.find(id)`, `Article.patch(id, …)`,
`Article.save(row)` (version CAS), `Article.patch_at`, `Article.destroy(id)`, `Article.page(...)`,
`Article.soft_delete(id)` / `Article.alive()` / `Article.restore(id)`, `Article.upsert(...)`,
`ArticleRels.load(parents)`. The DDL comes from `Article.create_table_sql()` (or
`clot.TableDef.create_sql<Article>()`), executable via `sql.exec(...)`.

Validated without a server with `sql.Recorder(sql.Dialect.Postgres)` (`pkg/clot/derive/entity_pg_tests.blood`) and
optionally against a real PostgreSQL via `PG_URL`.

> **Dev-only**: clot's PostgreSQL *engine* (entities as well as migrations/introspection) is not audited
> (Blood crypto/TLS); the production core remains SQLite. `docs/contracts.md` documents the `dialect` key.
