# clot — contrats gelés (M0)

> Source de vérité : `docs/spec.md` §4. Toute modification passe par une PR « contract » (revue architecte).
> Un agent ne modifie une signature listée ici que si son work package la possède.

## Attributs (identifiants résolus par le compilateur)

`@clot.Entity(timestamps: true, version: true, soft_delete: true, conflict: "email", renamed_from: "old")`
(header + champs ; clés inconnues = refus de compilation)

`@clot.Relations(parent: "User")` (header) ;
`@clot.Relations(kind: "has_many|has_one|belongs_to|many_to_many", fk: "author_id", order: "id", limit: 5, via: "post_tags", from: "post_id", to: "tag_id")`
(champs ; le type cible est le type du champ `Vec<Post>` / `Option<Org>`).

## Fonctions générées par `@derive(clot.Entity)` — sur `T`

```
T.query()                                          -> spatter.Select<D, T>                 from {}
T.find(id: i64)                                    -> Option<T>                            needs { sql.Db } fails { sql.Error }
T.find_or_fail(id: i64)                            -> T                                     needs { sql.Db } fails { sql.Error }
T.find_by_<champ_unique>(v: Fc)                    -> Option<T>                            needs { sql.Db } fails { sql.Error }
T.exists(id: i64)                                  -> bool                                 needs { sql.Db } fails { sql.Error }
T.create(new: T.New)                               -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.create_many(rows: [T.New])                       -> Vec<T>                               needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.update(row: T)                                   -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error[, clot.Error] }
T.patch(id: i64, patch: T.Patch)                   -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.patch_at(id: i64, expected_version: i64, patch: T.Patch) -> T                          needs { sql.Db[, std.sys.Clock] } fails { sql.Error, clot.Error }
T.upsert(new: T.New)                               -> T                                     needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.delete(id: i64)                                  -> i64                                   needs { sql.Db } fails { sql.Error }
T.page(after: Option<i64>, limit: u64)             -> clot.Page<T>                         needs { sql.Db } fails { sql.Error }
T.alive()                                          -> spatter.Expr<D, bool>                from {}   (si soft_delete)
T.soft_delete(id: i64)                             -> i64                                   needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
T.restore(id: i64)                                 -> i64                                   needs { sql.Db } fails { sql.Error }
T.<fn>_in(tx: sql.Tx, ...)                         -> ...                                   wrapper provide { sql.InTx(tx.id()) }
```

Notes :
- `D` = dialecte de `T.table()`, inféré — jamais nommé dans les signatures générées.
- `[, std.sys.Clock]` : requis si et seulement si `timestamps: true`.
- `[, clot.Error]` : requis si et seulement si `version: true`.
- `upsert` : émis si une cible de conflit est déductible (champ `unique` unique) ou fournie par `conflict:`.
- Toute erreur de base est `sql.Error` tel quel (`NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`,
  `Timeout`, `Decode`) ; jamais enveloppée.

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
pub struct EntityAttrs { timestamps, version, soft_delete, conflict, renamed_from }
pub struct RelationAttrs { parent, kind, fk, order, limit, via, from, to }
pub trait Entity {}      // porteur des attributs @clot.Entity(...)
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

`clot plan [--json]` · `clot generate NAME [--allow-destructive]` · `clot migrate [--db PATH] [--dir migrations]
[--dry-run] [--allow-destructive]` · `clot check [--db PATH] [--json]` · `clot verify [--json]` ·
`clot snapshot` · `clot doctor` — exit **0** ok, **1** bloqué/drift/problème, **2** usage.
