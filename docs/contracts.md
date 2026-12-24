# clot — contrats gelés (M0)

> Source de vérité : `docs/spec.md` §4. Toute modification passe par une PR « contract » (revue architecte).
> Un agent ne modifie une signature listée ici que si son work package la possède.

## Attributs (identifiants résolus par le compilateur)

`@clot.Entity(dialect: "sqlite" | "pg", timestamps: true, version: true, conflict: "email", renamed_from: "old")`
(header + champs ; clés inconnues = refus de compilation ; `soft_delete: true` est refusé avec un message
de migration vers `@derive(clot.SoftDelete)` ; `dialect` défaut `"sqlite"`, valeur inconnue = refus clair)

`@clot.SoftDelete(dialect: "sqlite" | "pg")` (header ; exige `deleted_at: Option<i64>`)

`@clot.Relations(parent: "User", dialect: "sqlite" | "pg")` (header) ;
`@clot.Relations(kind: "has_many|has_one|belongs_to|many_to_many", fk: "author_id", order: "id", limit: 5, via: "post_tags", from: "post_id", to: "tag_id")`
(champs ; le type cible est le type du champ `Vec<Post>` / `Option<Org>`).

> `dialect` doit être cohérent avec le derive spatter du struct (`spatter.sqlite.Table` ↔ `"sqlite"`,
> `spatter.pg.Table` ↔ `"pg"`). Le deriver ne lit jamais les attributs spatter : il mappe la clé `dialect`
> vers `spatter.sqlite.Sqlite` / `spatter.pg.Pg` et émet les helpers runtime correspondants. Le *moteur* PG
> reste **dev-only** (crypto/TLS Blood non audités).

## Fonctions générées par `@derive(clot.Entity)` — sur `T`  (révision 2026-12-24, PR contract)

> Changements issus de WP-1.1 (contraintes réelles de la toolchain 0.0.21) :
> - spatter émet déjà `T.update()` et `T.delete()` (builders) → clot émet **`T.save(row)`** et **`T.destroy(id)`**.
> - `std.meta` ne permet pas de nommer `T.New`/`T.Patch` dans le code émis → clot émet ses miroirs
>   **`T.ClotNew`** et **`T.ClotPatch`** (mêmes champs ; `create(.{ ... })` et `patch(id, .{ ... })` inchangés à l'appel).
> - `outputs` n'accepte que `{T}` → pas de `find_by_<champ>` généré ; utiliser
>   `T.query().filter(T.cols().email.eq(x)).opt()?`.
> - Le dialecte est déclaré par l'utilisateur via `@clot.Entity(dialect: "pg")` (défaut `"sqlite"`) ;
>   les helpers runtime sont génériques `clot.internal.<op><D, T, …>` et le code émis cible
>   `spatter.sqlite.Sqlite` ou `spatter.pg.Pg` selon la clé. L'API publique des fonctions générées ne change pas.
>   `TableDef.create_sql()` appelle `sqlite_create_table_sql` ou `pg_create_table_sql` selon le dialecte.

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
@derive(Eq, Show)
pub enum Error {
    Conflict { expected: i64, actual: i64 },   // CAS échoué (save / patch_at avec `version: true`)
    Usage,                                     // entrée invalide (fichiers de migration)
}
pub struct Page<T> { pub items: Vec<T>, pub next_after: Option<i64> }
pub struct With<M, R> { pub model: M, pub rels: R }
pub struct Table { pub name: str, pub create_sql: str }
pub trait TableDef { fn table_name() -> str from {}; fn create_sql() -> str from {} }
pub trait InternalPk { fn pk_value(row: Self) -> i64 from {} }   // implémenté par le derive
pub struct Step { pub sql: str, pub destructive: bool, pub table: str }
pub struct Problem { pub table: str, pub column: str, pub kind: ProblemKind, pub message: str }
pub enum ProblemKind { MissingInDb, MissingInModel, TypeChanged, NullabilityChanged, DefaultChanged,
                       UniqueChanged, ForeignKeyChanged, PrimaryKeyChanged, NeedsRewrite }
pub struct Plan { pub steps: Vec<Step>, pub problems: Vec<Problem>, pub notes: Vec<str> }
pub struct EntityAttrs { timestamps: bool = false, version: bool = false, soft_delete: bool = false,
                         conflict: str = "", renamed_from: str = "", find_by: bool = false,
                         dialect: str = "sqlite" }
pub struct SoftDeleteAttrs { dialect: str = "sqlite" }
pub struct RelationAttrs { parent: str = "", kind: str = "", fk: str = "", order: str = "",
                           limit: i64 = 0, via: str = "", from: str = "", to: str = "",
                           dialect: str = "sqlite" }
pub trait Entity {}      // porteur des attributs @clot.Entity(...)
pub trait SoftDelete {}  // porteur des attributs @clot.SoftDelete()
pub trait Relations {}   // porteur des attributs @clot.Relations(...)
pub fn now_ms() -> i64 needs { std.sys.Clock }
```

Notes :
- `Error` ne porte que `Conflict` et `Usage`. `NotFound` reste `sql.Error.NotFound` (jamais enveloppé) ;
  `Blocked`/`Destructive`/`Drift` ont été retirés (WP-7.3) : le CLI exprime ces états par `clot.Plan.notes`/`problems`
  et son code de sortie, jamais par une erreur `clot.Error`.
- `EntityAttrs.soft_delete` n'est accepté que pour refuser `soft_delete: true` avec un message de migration
  vers `@derive(clot.SoftDelete)`. `find_by: true` (attribut de champ) est refusé à la compilation.
  `renamed_from` est accepté mais inactif (aucun `find_by_<champ>` ni renommage automatique généré).
- `InternalPk` est public uniquement pour que les relations génériques accèdent à la clé primaire ;
  il est implémenté par `@derive(clot.Entity)` et ne fait pas partie de la surface utilisateur.
- `clot.internal.*` (helpers runtime référencés par les derivers, paramétrés par le dialecte `D: spatter.Dialect` : `table`, `col`, `pk_col`, `find`, `find_one`,
  `exists`, `delete`, `page`, `alive_expr`, `soft_delete`, `restore`, `create_with`, `create_many_with`,
  `patch_with`, `patch_with_ts`, `update_row`, `now_assign`, `version_col`, `version_of`, `save_cas`,
  `patch_cas`, `patch_cas_ts`, `upsert_with`, leurs variantes `_in`, et `rel_children`, `rel_group`,
  `rel_first`, `rel_belongs_to`, `rel_many_to_many`) est **interne** : aucune garantie de stabilité.
  Les helpers sont génériques `clot.internal.<op><D, T, …>` (`D` = `spatter.sqlite.Sqlite` ou `spatter.pg.Pg`).
- Les points d'entrée compilateur `clot.derive_entity`, `clot.derive_relations`, `clot.derive_soft_delete`
  sont référencés par `@deriver` et ne sont pas appelés par le code utilisateur.

### Erreurs — correspondance

| Origine | Erreur |
|---|---|
| Toute requête SQL (y compris `find_or_fail`, contraintes UNIQUE/FK) | `sql.Error` tel quel |
| `save`/`patch_at` avec `version: true`, version périmée | `clot.Error.Conflict { expected, actual }` |
| `clot.migrate.files` (nom invalide, version en double) | `clot.Error.Usage` |
| `clot.migrate.plan` sur un dialecte non SQLite | `sql.Error.Usage` |

## Migrations (pkg/clot/migrate — owners WP-2.x)

```blood
pub struct Rename { pub table: str, pub from: str, pub to: str }
pub struct ColCat { pub name: str, pub sql_type: str, pub not_null: bool,
                    pub default_expr: Option<str>, pub pk: bool, pub unique: bool }
pub struct FkCat { pub from: str, pub to_table: str, pub to_col: str, pub on_delete: str, pub on_update: str }
pub struct IdxCat { pub name: str, pub unique: bool, pub columns: Vec<str> }
pub struct TableCat { pub name: str, pub columns: Vec<ColCat>, pub fks: Vec<FkCat>, pub indexes: Vec<IdxCat> }
pub struct Catalog { pub tables: Vec<TableCat> }
pub struct MigrationFile { pub version: i64, pub name: str, pub up: str, pub destructive: bool }   // namespace clot

clot.migrate.diff(tables: [clot.Table], model: Catalog, target: Catalog, renames: [Rename]) -> clot.Plan from {}
clot.migrate.plan(tables: [clot.Table], dialect: sql.Dialect) -> clot.Plan needs { sql.Db } fails { sql.Error }
clot.migrate.model_catalog(tables: [clot.Table]) -> Catalog needs { sql.Db } fails { sql.Error }
clot.migrate.live_catalog() -> Catalog needs { sql.Db } fails { sql.Error }
clot.migrate.canonical(cat: Catalog) -> str from {}
clot.migrate.hash(cat: Catalog) -> str from {}

clot.migrate.files(dir: str) -> Vec<clot.MigrationFile> needs { std.sys.Fs } fails { std.sys.IoError, clot.Error }
clot.migrate.verify_files(files: [clot.MigrationFile]) -> Vec<clot.Problem> from {}
clot.migrate.migration_name_valid(name: str) -> bool from {}
clot.migrate.file_name(version: i64, name: str) -> str from {}
clot.migrate.next_version(files: [clot.MigrationFile]) -> i64 from {}
clot.migrate.is_destructive(sql_text: str) -> bool from {}
clot.migrate.has_marker(sql_text: str) -> bool from {}
clot.migrate.render_gen(module: str, files: [clot.MigrationFile]) -> str from {}

clot.migrate.introspect_sqlite() -> Catalog needs { sql.Db } fails { sql.Error }
clot.migrate.canon_type(t: str) -> str from {}
clot.migrate.norm_default(v: Option<str>) -> Option<str> from {}
clot.migrate.scaffold_sqlite(cat: Catalog) -> str from {}

// PostgreSQL — dev-only, non audité (WP-4.1) ; activé par PG_URL
clot.migrate.pg_enabled() -> bool needs { std.sys.Env }
clot.migrate.canon_pg_type(t: str) -> str from {}
clot.migrate.live_catalog_pg() -> Catalog needs { sql.Db } fails { sql.Error }

// Propriétés P1–P4 (pkg/clot/migrate/props.blood)
clot.migrate.is_create_step(s: clot.Step) -> bool from {}
clot.migrate.is_add_column_step(s: clot.Step) -> bool from {}
clot.migrate.p1_no_destructive_with_problems(p: clot.Plan) -> bool from {}
clot.migrate.p2_no_duplicate_create(p: clot.Plan) -> bool from {}
clot.migrate.p3_add_column_tables_exist(p: clot.Plan, existing: [str]) -> bool from {}
clot.migrate.p4_empty(p: clot.Plan) -> bool from {}
clot.migrate.check_plan(p: clot.Plan, existing: [str]) -> Vec<str> from {}
```

> `clot.migrate.apply` (ancien contrat) n'existe pas : le CLI applique via `sql.migrate(migrations)`.
> `introspect_sqlite` est appelé par `live_catalog` ; utiliser `live_catalog`.

## Surface publique stable (v0.1)

Liste exhaustive des symboles `pub` de `pkg/clot` (hors namespaces `clot.internal.*`, internes) :

- **clot** : `Error` (`Conflict`, `Usage`), `Page`, `With`, `Table`, `TableDef`, `InternalPk`, `Step`, `Problem`,
  `ProblemKind`, `Plan`, `EntityAttrs`, `SoftDeleteAttrs`, `RelationAttrs`, `Entity`, `SoftDelete`, `Relations`,
  `MigrationFile`, `now_ms`.
- **deriveurs** : `clot.derive_entity`, `clot.derive_relations`, `clot.derive_soft_delete`.
- **clot.migrate** : `Rename`, `ColCat`, `FkCat`, `IdxCat`, `TableCat`, `Catalog`, `diff`, `plan`, `model_catalog`,
  `live_catalog`, `canonical`, `hash`, `files`, `verify_files`, `migration_name_valid`, `file_name`, `next_version`,
  `is_destructive`, `has_marker`, `render_gen`, `introspect_sqlite`, `canon_type`, `norm_default`,
  `scaffold_sqlite`, `pg_enabled`, `canon_pg_type`, `live_catalog_pg`, `is_create_step`, `is_add_column_step`,
  `p1_no_destructive_with_problems`, `p2_no_duplicate_create`, `p3_add_column_tables_exist`, `p4_empty`,
  `check_plan`.
- **interne (non contractuel)** : tout `clot.internal.*` ; `REL_CHUNK` est privé.

Retirés par WP-7.3 (audit) : `clot.Error.NotFound`, `.Blocked`, `.Destructive`, `.Drift`, `TableDef.as_table`,
`clot.migrate.is_rename_step`, `clot.internal.find_by`, `clot.REL_CHUNK` (devenu privé).

## CLI (pkg/clot.cli — owner WP-2.4/2.5)

`clot plan [--json] [--dir DIR] [--rename SPEC]...` ·
`clot generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` ·
`clot migrate [--db PATH] [--dir migrations] [--dry-run] [--allow-destructive]` ·
`clot check [--db PATH] [--dir DIR] [--json]` · `clot verify [--json] [--dir DIR]` ·
`clot snapshot [--dir DIR]` · `clot doctor` — exit **0** ok, **1** bloqué/drift/problème, **2** usage.

`SPEC = <table>.<from>:<to>` (répétable) : déclare un `RENAME COLUMN` → step **destructif** (affiché `[destructive]`
dans `plan` ; `generate` l'écrit seulement avec `--allow-destructive`) et supprime le `Problem MissingInDb`
correspondant. Interface : `clot.cli.run(tables: Vec<clot.Table>, argv: Vec<str>) -> u8 needs { std.sys.Clock, std.sys.Fs, std.sys.Stdio }`.
