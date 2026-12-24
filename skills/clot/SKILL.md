# clot — agent recipes

Real API (Blood 0.0.21, SQLite). Reference: `examples/blog`, `docs/contracts.md`.
Extended recipes (12, verified examples): `docs/cookbook.md` · step-by-step CLI guide: `docs/usage.md`.

## 1. Entity
```blood
@derive(spatter.sqlite.Table, clot.Entity, clot.SoftDelete, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true, conflict: "email")
@clot.SoftDelete()
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true) pub id: i64,
    @spatter.sqlite.Table(unique: true) pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0") pub created_at: i64,
    @spatter.sqlite.Table(default_sql: "0") pub updated_at: i64,
    @spatter.sqlite.Table(default_sql: "0") pub version: i64,
    pub deleted_at: Option<i64>,
}
```
Opt-ins: `timestamps` → `created_at`/`updated_at`, `version` → `version`.
Soft delete: `@derive(clot.SoftDelete)` + `@clot.SoftDelete()` (requires `deleted_at: Option<i64>`, emits
`alive/soft_delete/restore` and their `_in` variants).
Every non-timestamp field (e.g. `views`) is required in `T.ClotNew`.

## 2. CRUD
```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
let u = User.find_or_fail(id)?
let u = User.patch(id, .{ name: .Set("Ada L.") })?
let u = User.save(row_with_current_version)?
let u = User.patch_at(id, expected_version, .{ name: .Set("Ada L.") })?
let u = User.upsert(.{ email: "ada@acme.dev", name: "Ada" })?
let p = User.page(.None, 20u64)?                     // p.items, p.next_after
User.soft_delete(id)?; User.query().filter(User.alive()).all()?; User.restore(id)?
User.destroy(id)?                                    // actual DELETE
```
`T.update()`/`T.delete()` are the spatter builders. `T.query()` returns a `spatter.Select`
(`T.cols().<field>.eq(...)`, `.order(...)`, `.limit(...)`, `.all()?`, `.opt()?`).
No unique-field accessor and no automatic soft-delete filtering.

## 3. CLI migrations
```blood
pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() }]
    list
}
pub fn main() -> u8 needs { std.sys.Host } { clot.cli.run(tables().view_of(), std.os.args()) }
```
```sh
blood run app.main -- plan --json
blood run app.main -- generate init
blood run app.main -- migrate --db app.db
blood run app.main -- check --db app.db
blood run app.main -- verify
```
Exit 0 ok, 1 blocked/drift/problem, 2 usage. Table without `clot.Entity` (join table):
`clot.Table { name: "post_tags", create_sql: PostTag.create_table_sql().clone() }`.

## 4. Relations
```blood
@derive(clot.Relations)
@clot.Relations(parent: "User")
pub struct UserRels {
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id")
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,              // mandatory sentinel
}
// belongs_to: fk = column on the parent side; many_to_many: via/from/to
// let loaded = UserRels.load(users)?              // loaded[i].model, loaded[i].rels
```
1 query per relation (2 for M2M), 0 if `parents` is empty, chunk of 500.

## 5. Transaction
```blood
let id = sql.tx() { tx => User.create_in(tx, .{ email: "a@x.dev", name: "A" })?.id }?
let ok = sql.tx() { tx => User.exists_in(tx, id)? }?
// __in(tx, …): find_in, find_or_fail_in, exists_in, create_in, create_many_in, patch_in,
// patch_at_in, save_in, upsert_in, destroy_in, page_in, soft_delete_in, restore_in.
// Or provide { sql.InTx(tx.id()) } { User.create(…) }
```
`sql.tx()` rolls back on `fail`/`?`; commits on normal exit.

## 6. Test
```blood
test "user" {
    provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
        let _ = sql.exec(User.create_table_sql(), [])?
        let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
        let loaded = provide { sql.QueryBudget(1u64) } { UserRels.load([u.clone()])? }
        assert loaded.len() == 1u64
    }
}
```
CLI in tests: `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture }`,
`clot.cli.run(tables().view_of(), args)`, output `std.sys.Stdio.Capture.stdout_text()?`.

## 7. Errors
```blood
let conflict: bool = try {
    let _ = User.patch_at(id, stale, .{ name: .Set("x") })?
    false
} catch {
    clot.Error.Conflict { expected, actual } => expected == stale && actual == current
    sql.Error.NotFound => false
    _ => ?
}
```
SQL errors remain `sql.Error` (`NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`,
`Timeout`, `Decode`, `Usage`). `upsert` without a conflict target ⇒ `sql.Error.Usage`.

## 8. Destructive change
No `DROP`/`RENAME`/`TRUNCATE` is generated: `plan`/`generate` return a blocking `Problem` (exit 1).
Hand-write `migrations/NNNN_name.sql` with this as its first meaningful line:
```sql
-- clot: destructive (replaces the legacy table)
DROP TABLE legacy;
```
Then `blood run app.main -- verify` and `... migrate --allow-destructive`.
Column rename: `plan --rename users.old_name:name`, then
`generate rename --allow-destructive --rename users.old_name:name` (see `docs/usage.md` §8).

## 9. Concurrency: CAS, Conflict, retries
```blood
// Optimistic read-modify-write inside a tx (version: true):
let res = sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    try {
        let p = Product.find_or_fail_in(tx, id)?
        let _ = Product.patch_at_in(tx, id, p.version, .{ stock: .Set(p.stock + 1i64) })?
        p.id
    }
})?   // retries Busy/Timeout (Immediate); Conflict is NOT retried
// On clot.Error.Conflict { expected, actual }: re-read the row and reapply the logic,
// or propagate the conflict to the caller; never reuse a stale payload.
// save/patch_at = CAS and version increment; patch/patch_in = blind write.
// SQLite = a single writer: tx_write/tx_retry_write (Immediate), short txs,
// all access inside the tx via _in(tx, …) or provide { sql.InTx(tx.id()) } { … }.
// Reference tests: pkg/clot/concurrency_tests.blood, docs/concurrency.md.
```
