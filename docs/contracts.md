# clot — contrats gelés (M0)

> Source de vérité : `docs/spec.md` §4. Toute modification passe par une PR « contract » (revue architecte).
> Un agent ne modifie une signature listée ici que si son work package la possède.

## Attributs (identifiants résolus par le compilateur)

`@clot.Entity(timestamps: true, version: true, conflict: "email", renamed_from: "old")`
(header + champs ; clés inconnues = refus de compilation ; `soft_delete: true` est refusé avec un message
de migration vers `@derive(clot.SoftDelete)`)

`@clot.SoftDelete()` (header ; exige `deleted_at: Option<i64>`)

`@clot.Relations(parent: "User")` (header) ;
`@clot.Relations(kind: "has_many|has_one|belongs_to|many_to_many", fk: "author_id", order: "id", limit: 5, via: "post_tags", from: "post_id", to: "tag_id")`
(champs ; le type cible est le type du champ `Vec<Post>` / `Option<Org>`).

## Fonctions générées par `@derive(clot.Entity)` — sur `T`  (révision 2026-12-24, PR contract)

> Changements issus de WP-1.1 (contraintes réelles de la toolchain 0.0.21) :
> - spatter émet déjà `T.update()` et `T.delete()` (builders) → clot émet **`T.save(row)`** et **`T.destroy(id)`**.
> - `std.meta` ne permet pas de nommer `T.New`/`T.Patch` dans le code émis → clot émet ses miroirs
>   **`T.ClotNew`** et **`T.ClotPatch`** (mêmes champs ; `create(.{ ... })` et `patch(id, .{ ... })` inchangés à l'appel).
> - `outputs` n'accepte que `{T}` → pas de `find_by_<champ>` généré ; utiliser
>   `T.query().filter(T.cols().email.eq(x)).opt()?`.
> - Le dialecte n'est pas lisible par le deriver → les helpers émis ciblent SQLite (spatter.sqlite.Sqlite)
>   pour v1.0. PostgreSQL = WP-4.1.

```
T.query()                                          -> spatter.Select<D, T>                 from {}
T.find(id: i64)                                    -> Option<T>                            needs { sql.Db } fails { sql.Error }
T.find_or_fail(id: i64)                            -> T                                     needs { sql.Db } fails { sql.Error }
T.exists(id: i64)                                  -> bool                                 needs { sql.Db } fails { sql.Error }
T.create(new: T.ClotNew)                           -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.create_many(rows: Vec<T.ClotNew>)                -> Vec<T>                               needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.save(row: T)                                     -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error[, clot.Error] }
T.patch(id: i64, patch: T.ClotPatch)               -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.patch_at(id: i64, expected_version: i64, patch: T.ClotPatch) -> T                      needs { sql.Db[, std.sys.Clock] } fails { sql.Error, clot.Error }
T.upsert(new: T.ClotNew)                           -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.destroy(id: i64)                                 -> i64                                   needs { sql.Db } fails { sql.Error }
T.page(after: Option<i64>, limit: u64)             -> clot.Page<T>                         needs { sql.Db } fails { sql.Error }
T.<fn>_in(tx: sql.Tx, ...)                         -> ...                                   wrapper provide { sql.InTx(tx.id()) }
```

Notes :
- `D` = dialecte de `T.table()`, inféré — jamais nommé dans les signatures générées.
- `[, std.sys.Clock]` : requis si et seulement si `timestamps: true`.
- `[, clot.Error]` : requis si et seulement si `version: true` (`save`/`patch_at` en compare-and-swap).
- `upsert` : émis si une cible de conflit est déductible (champ `unique` unique) ou fournie par `conflict:`.
- Toute erreur de base est `sql.Error` tel quel (`NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`,
  `Timeout`, `Decode`) ; jamais enveloppée.
- État d'implémentation (main) : `query/find/find_or_fail/exists/create/create_many/patch/page/TableDef`
  livrés (WP-1.1) ; `save/destroy/patch_at/upsert/version/_in(tx)` = WP-1.1b ;
  `alive/soft_delete/restore` = `@derive(clot.SoftDelete)` (WP-5.4).

## Fonctions générées par `@derive(clot.SoftDelete)` — sur `T` (`@clot.SoftDelete()`)

Exige `deleted_at: Option<i64>` (refus compile-time sinon). Requiert `@derive(clot.Entity)` sur le même struct.

```
T.alive()                                          -> spatter.Expr<D, bool>                from {}
T.soft_delete(id: i64)                             -> i64                                   needs { sql.Db, std.sys.Clock } fails { sql.Error }
T.restore(id: i64)                                 -> i64                                   needs { sql.Db } fails { sql.Error }
T.soft_delete_in(tx: sql.Tx, id: i64)              -> i64                                   needs { sql.Db, std.sys.Clock } fails { sql.Error }
T.restore_in(tx: sql.Tx, id: i64)                  -> i64                                   needs { sql.Db } fails { sql.Error }
```

## `@derive(clot.Relations)` sur `R` (`@clot.Relations(parent: "M")`)

```
R.load(parents: [M]) -> Vec<clot.With<M, R>>    needs { sql.Db } fails { sql.Error }
```

| kind | requêtes | regroupement |
|---|---|---|
| `has_many` | 1 (chunké) | par fk, ordre `order` (défaut pk cible), `limit` appliqué CRUOR-side |
| `has_one` | 1 | premier par `order` |
| `belongs_to` | 1 | par pk cible, depuis fk du parent |
| `many_to_many` | 2 | via (`from`→`to`) puis cibles par pk |

> **Révision 2026-12-24 (WP-3.1, contrainte toolchain 0.0.21)** : le deriver ne peut pas résoudre `parent: "User"`
> en `Def` ; le struct de relations doit donc référencer le type parent dans un champ sentinelle ignoré, en plus
> de l'attribut : `pub _parent: Option<User> = .None,`. Sans ce champ, le deriver refuse avec un message d'aide.
> Les cibles de `belongs_to` et `many_to_many` doivent dériver `clot.Entity` (impl `clot.InternalPk`).
> Chunking : 500 clés par requête ; `parents` vide ⇒ 0 requête.

## Types publics (pkg/clot/entity.blood — owner WP-1.1)

```blood
pub enum Error { Conflict { expected: i64, actual: i64 }, NotFound, Blocked { problems: u32 },
                 Destructive { file: str }, Drift { tables: u32 }, Usage }
pub struct Page<T> { pub items: Vec<T>, pub next_after: Option<i64> }
pub struct With<M, R> { pub model: M, pub rels: R }
pub struct Table { pub name: str, pub create_sql: str }
pub trait TableDef { fn table_name() -> str from {}; fn create_sql() -> str from {} }
pub struct Step { pub sql: str, pub destructive: bool, pub table: str }
pub struct Problem { pub table: str, pub column: str, pub kind: ProblemKind, pub message: str }
pub enum ProblemKind { MissingInDb, MissingInModel, TypeChanged, NullabilityChanged, DefaultChanged,
                       UniqueChanged, ForeignKeyChanged, PrimaryKeyChanged, NeedsRewrite }
pub struct Plan { pub steps: Vec<Step>, pub problems: Vec<Problem>, pub notes: Vec<str> }
pub struct EntityAttrs { timestamps, version, soft_delete, conflict, renamed_from }  // soft_delete refusé (migration)
pub struct SoftDeleteAttrs {}
pub struct RelationAttrs { parent, kind, fk, order, limit, via, from, to }
pub trait Entity {}      // porteur des attributs @clot.Entity(...)
pub trait SoftDelete {}  // porteur des attributs @clot.SoftDelete()
pub trait Relations {}   // porteur des attributs @clot.Relations(...)
pub fn now_ms() -> i64 needs { std.sys.Clock }
```

## Migrations (pkg/clot/migrate — owners WP-2.x)

```
clot.migrate.plan(tables: [clot.Table], dialect: sql.Dialect) -> clot.Plan needs { sql.Db } fails { sql.Error }
clot.migrate.apply(migrations: [sql.Migration]) -> u64 needs { sql.Db } fails { sql.Error }
clot.migrate.files(dir: str) -> Vec<clot.MigrationFile> needs { std.sys.Fs } fails { std.sys.IoError, clot.Error }
clot.migrate.verify_files(files: [clot.MigrationFile]) -> Vec<clot.Problem> from {}
clot.migrate.hash(cat: clot.Catalog) -> str from {}
```

## CLI (pkg/clot.cli — owner WP-2.4/2.5)

`clot plan [--json] [--dir DIR] [--rename SPEC]...` ·
`clot generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` ·
`clot migrate [--db PATH] [--dir migrations] [--dry-run] [--allow-destructive]` ·
`clot check [--db PATH] [--dir DIR] [--json]` · `clot verify [--json] [--dir DIR]` ·
`clot snapshot [--dir DIR]` · `clot doctor` — exit **0** ok, **1** bloqué/drift/problème, **2** usage.

`SPEC = <table>.<from>:<to>` (répétable) : déclare un `RENAME COLUMN` → step **destructif** (affiché `[destructive]`
dans `plan` ; `generate` l'écrit seulement avec `--allow-destructive`) et supprime le `Problem MissingInDb`
correspondant. Interface : `clot.cli.run(tables: Vec<clot.Table>, argv: Vec<str>) -> u8 needs { std.sys.Clock, std.sys.Fs, std.sys.Stdio }`.
