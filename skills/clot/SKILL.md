# clot — recettes agent

API réelle (Blood 0.0.21, SQLite). Référence : `examples/blog`, `docs/contracts.md`.
Recettes étendues (12, exemples vérifiés) : `docs/cookbook.md` · guide CLI pas-à-pas : `docs/usage.md`.

## 1. Entité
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
Opt-ins : `timestamps` → `created_at`/`updated_at`, `version` → `version`.
Soft delete : `@derive(clot.SoftDelete)` + `@clot.SoftDelete()` (exige `deleted_at: Option<i64>`, émet
`alive/soft_delete/restore` et leurs variantes `_in`).
Tout champ non-timestamp (ex. `views`) est obligatoire dans `T.ClotNew`.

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
User.destroy(id)?                                    // DELETE réel
```
`T.update()`/`T.delete()` sont les builders spatter. `T.query()` renvoie un `spatter.Select`
(`T.cols().<champ>.eq(...)`, `.order(...)`, `.limit(...)`, `.all()?`, `.opt()?`).
Pas de `find_by_<champ>` ni de filtrage auto du soft delete.

## 3. Migrations CLI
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
Exit 0 ok, 1 bloqué/drift/problème, 2 usage. Table sans `clot.Entity` (jointure) :
`clot.Table { name: "post_tags", create_sql: PostTag.create_table_sql().clone() }`.

## 4. Relations
```blood
@derive(clot.Relations)
@clot.Relations(parent: "User")
pub struct UserRels {
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id")
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,              // sentinelle obligatoire
}
// belongs_to : fk = colonne côté parent ; many_to_many : via/from/to
// let loaded = UserRels.load(users)?              // loaded[i].model, loaded[i].rels
```
1 requête par relation (2 pour M2M), 0 si `parents` vide, chunk de 500.

## 5. Transaction
```blood
let id = sql.tx() { tx => User.create_in(tx, .{ email: "a@x.dev", name: "A" })?.id }?
let ok = sql.tx() { tx => User.exists_in(tx, id)? }?
// __in(tx, …) : find_in, find_or_fail_in, exists_in, create_in, create_many_in, patch_in,
// patch_at_in, save_in, upsert_in, destroy_in, page_in, soft_delete_in, restore_in.
// Ou provide { sql.InTx(tx.id()) } { User.create(…) }
```
`sql.tx()` rollback sur `fail`/`?`; commit en sortie normale.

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
CLI en test : `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture }`,
`clot.cli.run(tables().view_of(), args)`, sortie `std.sys.Stdio.Capture.stdout_text()?`.

## 7. Erreurs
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
Les erreurs SQL restent `sql.Error` (`NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`,
`Timeout`, `Decode`, `Usage`). `upsert` sans cible de conflit ⇒ `sql.Error.Usage`.

## 8. Changement destructif
Aucun `DROP`/`RENAME`/`TRUNCATE` généré : `plan`/`generate` renvoient un `Problem` bloquant (exit 1).
Écrire à la main `migrations/NNNN_name.sql` avec en première ligne utile :
```sql
-- clot: destructive (remplace la table legacy)
DROP TABLE legacy;
```
Puis `blood run app.main -- verify` et `... migrate --allow-destructive`.
<<<<<<< HEAD
Renommage de colonne : `@clot.Entity(renamed_from: "ancien")` sur le champ.

## 9. Concurrence : CAS, Conflict, retries
```blood
// Lecture-modification-écriture optimiste dans une tx (version: true) :
let res = sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    try {
        let p = Product.find_or_fail_in(tx, id)?
        let _ = Product.patch_at_in(tx, id, p.version, .{ stock: .Set(p.stock + 1i64) })?
        p.id
    }
})?   // retente Busy/Timeout (Immediate) ; Conflict n'est PAS retenté
// Sur clot.Error.Conflict { expected, actual } : relire la ligne et réappliquer la logique,
// ou remonter le conflit à l'appelant ; ne jamais réutiliser un payload périmé.
// save/patch_at = CAS et incrément de version ; patch/patch_in = écriture aveugle.
// SQLite = un seul writer : tx_write/tx_retry_write (Immediate), tx courtes,
// tout l'accès dans la tx via _in(tx, …) ou provide { sql.InTx(tx.id()) } { … }.
// Tests de référence : pkg/clot/concurrency_tests.blood, docs/concurrency.md.
```
||||||| 96fb8b5
Renommage de colonne : `@clot.Entity(renamed_from: "ancien")` sur le champ.
=======
Renommage de colonne : `plan --rename users.ancien:nom`, puis
`generate rename --allow-destructive --rename users.ancien:nom` (voir `docs/usage.md` §8).
>>>>>>> w7-cookbook
