# clot — Spécification définitive (v1.0)

> ORM Blood production-grade. Statut : **spécification gelée pour implémentation par swarm d'agents**.
> Date : 24 décembre 2026. **Révision 2026-12-24 (WP-10.1)** : §1–§7 réalignés sur le code livré (v0.3.0,
> Blood 0.0.21, SQLite) ; les signatures exactes et la surface publique font foi dans
> [`docs/contracts.md`](contracts.md). Vérifié contre `anomalyco/blood` @ `20743377` (toolchain **0.0.21**),
> `rvcas/spatter` @ `b8f8e088` et `pabloprx/bloodborm` @ HEAD. Toute API citée sans mention « ASSUMPTION »
> est vérifiée dans le code ou compilée en sonde locale (voir Annexe C).

---

## 0. TL;DR

**clot** est l'étage ORM manquant de Blood. Il ne réécrit ni `sql` ni `spatter` : il les compose en un workflow
qui a des invariants vérifiés.

```
struct Blood ──derive──► spatter (Table/Cols/New/Patch, SQL typé, DDL par dialecte)
                          │
              clot.Entity ──► CRUD, timestamps, version optimiste, soft-delete, pagination, upsert
              clot.Relations ──► loaders explicites (1 requête par relation, jamais de lazy)
              clot.migrate  ──► catalog → diff non destructif → fichiers + migrate() embeddé → check/verify
                          │
                          ▼
                   sql (Db, Tx/InTx, savepoints, migrate/checksums, pool, middlewares, Recorder)
                          │
                 sql.sqlite / sql.pg
```

Trois promesses prod :
1. **Aucune perte de données par accident** — le diff de migration n'émet jamais `DROP`/`RENAME`/type change sans
   marqueur explicite `-- clot: destructive` **et** flag CLI `--allow-destructive`.
2. **Aucune requête cachée** — pas de lazy loading, pas d'identity map, pas de change tracking. Le nombre de
   requêtes est une propriété testable (`sql.QueryBudget`), et chaque loader est batché (1 requête / relation).
3. **Aucun état global** — la seule capability est `sql.Db` ; les transactions sont des closures scoped (`sql.Tx` linéaire).

---

## 1. Positionnement & non-goals

| | |
|---|---|
| Nom | **clot** (caillot : le sang coagule autour de la lésion ; clot lie les structs aux tables). Package `clot`, CLI `clot`, skill `skills/clot`. |
| Tagline | *« Le struct est le schéma. La migration ne supprime jamais. La requête est typée. »* |
| Style | **DataMapper codegen + schéma-as-code**, posé sur `spatter` (qui repose sur `sql`). |
| Différenciateurs | migrations never-drop + `verify` + snapshot hashé ; relations explicites sans N+1 ; version optimiste par défaut ; effets `needs { sql.Db }` ; linéarité des tx ; property tests + fuzz dans le langage. |
| Non-goals v1 | ActiveRecord (`user.save()`), lazy loading, dirty checking, identity map, cache 2ème niveau, down-migrations, DSL propriétaire, sync runtime du schéma, filtrage automatique du soft-delete, MySQL garanti (expérimental via spatter). |

### Pourquoi sur spatter et pas sur `sql` directement

Spatter fournit déjà — et nous l'avons compilé sur Blood 0.0.21 :

- `@derive(spatter.sqlite.Table | spatter.pg.Table | spatter.mysql.Table)` → `{T}.cols()` (colonnes typées),
  `{T}.New`, `{T}.Patch` (`spatter.Field<T>` / `NullableField<T>` avec `.Set/.Clear/.Default/.Unchanged`),
  `{T}.table()`, `{T}.create_table_sql()`, `{T}.to_values(row)`, `impl sql.Row`, `impl spatter.TableMeta`,
  DDL dialecte-spécifique négocié au compile-time (attributs `pk, auto_increment, serial, identity, unique,
  col_type, default_sql, references, on_delete, on_update, check, strict, without_rowid, schema`).
- Builder fluent typé : `.filter(u.id.eq(x).and(...))`, `in_array`, opérateurs capability-gated (`ilike`, `jsonb_*`,
  `regex_*`, `nulls_last`), `LIKE`, agrégats, `GROUP BY/HAVING`, `JOIN` (5 types), CTE, `FOR UPDATE` (gated),
  `ON CONFLICT` / `ON DUPLICATE KEY`, `RETURNING`, `.one/.opt/.all/.first/.to_sql()/.to_query()`.
- `@derive(spatter.Projection)` + `select_from(..., .{ ... })` pour les projections typées.

Ce que spatter **n'a pas** (le périmètre exact de clot) : CRUD d'entité ergonomique, timestamps, version
optimiste, soft delete, relations/loaders, pagination keyset, upsert typé, migrations (diff + files + lock +
verify), CLI, harnais de test, passerelle d'observabilité, propriétés de sûreté.

**Règle d'or** : clot ne duplique aucune brique de `spatter` ni de `sql` ; quand une capacité manque dans
spatter, elle est d'abord proposée en PR upstream (`spatter` est actif : commit le 2026-12-23).

---

## 2. Architecture des paquets

```
pkg/clot/                    name "clot", version 0.3.0, caps: [.Clock], deps: [spatter (Clock), sql (Clock)]
  entity.blood                clot.Entity (trait porteur des attributs) + types publics (Page, With, Error, Table, Plan, …)
                              + clot.internal.* (helpers runtime des derivers)
  derive/entity.blood         @derive(clot.Entity) → ClotNew/ClotPatch + CRUD + variantes _in(tx)
  relations.blood             clot.Relations (trait) + loaders internes (rel_children, rel_group, …)
  derive/relations.blood      @derive(clot.Relations)
  derive/soft_delete.blood    @derive(clot.SoftDelete)
  stamp.blood                 clot.now_ms() needs { std.sys.Clock }
  observe.blood               clot.LogQueries (layer sql.Db → std.Log, cible "clot.query")
  migrate/
    catalog.blood             Catalog { tables: [TableCat] } + canonicalisation + hash ;
                              model_catalog (replay SQLite) et model_catalog_direct (parse DDL)
    parse_sqlite_ddl.blood    parse des create_sql → Catalog (catalog_from_ddl), sans base
    introspect_sqlite.blood   introspection d'une base SQLite via sql.Db (pragma/sqlite_master)
    introspect_pg.blood       introspection information_schema (dev-only, WP-4.1)
    diff.blood                Catalog × Catalog → Plan { steps, problems, notes } ; plan(tables, dialect)
    props.blood               propriétés pures (invariants de plan) testées via le paquet verify
    files.blood               NNNN_name.sql ↔ clot.MigrationFile, marqueur destructif
    gen.blood                 rendu de migrations.gen.blood (source Blood embeddée)
    verify.blood              règles de verify (ordre, checksum, marqueur, drift)
    scaffold.blood            scaffold Blood depuis un Catalog (pour introspect)
  sqlite.blood?              NON : les dialectes viennent de spatter.*.Table
pkg/clot.cli/               name "clot.cli", caps: [.Clock, .Fs, .Stdio] (bibliothèque, pas de binaire autonome)
  main.blood  args.blood  ctx.blood  format.blood
  cmd_plan.blood  cmd_generate.blood  cmd_migrate.blood  cmd_check.blood  cmd_verify.blood  cmd_doctor.blood  cmd_introspect.blood
pkg/clot.test/              harnais mémoire : clot.test.install / assert_queries / queries_used
skills/clot/SKILL.md        recettes agent (9 sections)
docs/contracts.md           signatures gelées (référence pour les agents)
docs/migrations.md          format et politique
```

**Pourquoi `clot.cli` est un package séparé** : bloodborm documente qu'un package contenant un `main` + un
autre `main` utilisant `sql.sqlite` échoue avec `unsupported generics` (« If your app already has a `main` »).
Le CLI est donc un binaire à part qui importe le package d'entités de l'app.

**Capabilities / needs**

| Objet | Déclaration |
|---|---|
| `clot` (paquet) | `caps: [.Clock]`, deps `spatter` (caps `[.Clock]`), `sql` (caps `[.Clock]`) |
| entités sans timestamps | `needs { sql.Db } fails { sql.Error }` |
| entités `timestamps: true` | `needs { sql.Db, std.sys.Clock } fails { sql.Error }` |
| `save`/`patch_at` avec `version: true` | `fails { sql.Error, clot.Error }` (Conflict) |
| `clot.cli` | `caps: [.Clock, .Fs, .Stdio]`, `clot.cli.run(tables, argv) -> u8 needs { std.sys.Clock, std.sys.Fs, std.sys.Stdio }` |
| app | `main() -> u8 needs { std.sys.Host }` ; `grants: [Grant { via: ["sql.sqlite", "bsqlite"], caps: [.Clock, .Fs, .Stdio] }]` |

---

## 3. Le modèle mental (exemple de référence compilable)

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
    pub _parent: Option<User> = .None,      // sentinelle obligatoire : résout le type parent
}

/// Source de vérité des migrations (lue par le CLI).
pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
        clot.Table { name: "posts", create_sql: clot.TableDef.create_sql<Post>().clone() },
    ]
    list
}
```

Usage :

```blood
pub fn signup(email: str, name: str) -> User needs { sql.Db, std.sys.Clock } fails { sql.Error } {
    User.create(.{ email: email.clone(), name: name.clone() })?   // stamps created_at/updated_at, version=0
}

pub fn rename(id: i64, expected_version: i64, name: str)
    -> User needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error } {
    User.patch_at(id, expected_version, .{ name: .Set(name.clone()) })?   // bump version, Conflict si stale
}

pub fn feed(limit: u64) -> Vec<clot.With<User, UserRels>> needs { sql.Db } fails { sql.Error } {
    let users = User.query().filter(User.alive()).order(User.cols().id.desc()).limit(limit).all()?
    UserRels.load(users)?       // 1 SELECT sur posts, WHERE author_id IN (...) ; jamais de N+1
}
```

---

## 4. Surface publique (contrats gelés)

### 4.1 Attributs

**Révision 2026-12-24** — source d'exécution : `pkg/clot/entity.blood` (`EntityAttrs`, `SoftDeleteAttrs`,
`RelationAttrs`) et `pkg/clot/derive/*`.

**`@clot.Entity(...)`** (header) — sur un struct qui dérive déjà d'un `spatter.<dialect>.Table` :

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `dialect` | str | `"sqlite"` | `"sqlite"` ou `"pg"` ; mappe les helpers runtime vers `spatter.sqlite.Sqlite` / `spatter.pg.Pg` (doit être cohérent avec le `@derive(spatter.<dialect>.Table)`) ; valeur inconnue = refus clair |
| `timestamps` | bool | false | exige les champs `created_at: i64`, `updated_at: i64` ; `create`, `save`, `patch`, `patch_at`, `upsert` les remplissent (`needs std.sys.Clock`) |
| `version` | bool | false | exige `version: i64` ; `save` et `patch_at` font du compare-and-swap |
| `conflict` | str | `""` | colonne(s) unique(s) cible d'`upsert` (séparées par `,`), sinon déduites des `unique` |
| `renamed_from` | str | `""` | accepté mais **inactif** : aucun renommage n'est déduit ; passer par `clot.migrate.Rename` / `--rename` |
| `find_by: true` | champ | — | **refusé** à la compilation (pas d'accesseur par champ unique généré) |

`soft_delete: true` sur `@clot.Entity(...)` est **refusé au compile-time** avec un message de migration
vers `@derive(clot.SoftDelete)`.

**`@clot.SoftDelete(...)`** (header) — sur un struct qui dérive aussi de `clot.Entity` :

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `dialect` | str | `"sqlite"` | `"sqlite"` ou `"pg"` ; dialecte des helpers `alive`/`soft_delete`/`restore` |
| — | — | — | exige `deleted_at: Option<i64>` ; émet `alive()`, `soft_delete`, `restore` et leurs variantes `_in(tx, …)` |

**`@clot.Relations(...)`** : header `parent: "User"` et `dialect: "sqlite" | "pg"` (défaut `"sqlite"`,
identificateur Blood pour `parent`, doublé par le champ sentinelle
`pub _parent: Option<User> = .None` — le deriver ne résout pas un nom de type depuis une chaîne).
Champs : `kind` ∈ `has_many | has_one | belongs_to | many_to_many`, `fk` (colonne côté enfant pour
`has_many/has_one` ; côté parent pour `belongs_to`), `order` (colonne, défaut = pk cible), `limit: N`,
`via`, `from`, `to` pour `many_to_many`.
Le **type cible est le type du champ** (`Vec<Post>` / `Option<Org>`) : aucune référence de type dans les attributs
(`AttrValue` ne porte que `Bool | Int | Str | Fn | Variant` — vérifié dans `std/meta.blood`).

**Dérivations refusées au compile-time** (`std.meta.Refused { field, reason }`), jamais d'avertissement :
clé inconnue, `timestamps` sans les champs, `version` sans champ, `soft_delete` sur `clot.Entity`
(remplacé par `@derive(clot.SoftDelete)`), `find_by: true`, `clot.SoftDelete` sans `deleted_at: Option<i64>`,
`clot.Relations` sans champ sentinelle `_parent`, `has_many` sur `Option<T>`, `belongs_to` sur `Vec<T>`,
`many_to_many` sans `via/from/to`, cible non-struct, plus les refus hérités de spatter. Les refus vivent
dans `refusals/` et sont vérifiés par `sh tools/check_refusals.sh`.

### 4.2 Fonctions générées par `@derive(clot.Entity)` (toutes sur `T`)

**Révision 2026-12-24** — source : `pkg/clot/derive/entity.blood`, signatures gelées dans
[`docs/contracts.md`](contracts.md). Contraintes de la toolchain 0.0.21 :

- spatter émet déjà `T.update()` et `T.delete()` (builders) → clot émet **`T.save(row)`** et **`T.destroy(id)`**.
- `std.meta` ne permet pas de nommer les types `New`/`Patch` de spatter dans le code émis → clot émet ses
  miroirs **`T.ClotNew`** et **`T.ClotPatch`** (mêmes champs ; `create(.{ … })` et `patch(id, .{ … })` restent
  inchangés à l'appel).
- Pas d'accesseur par champ unique généré (`find_by` refusé) : utiliser
  `T.query().filter(T.cols().email.eq(x)).opt()?`.
- Le dialecte est déclaré sur les attributs (`dialect: "sqlite" | "pg"`) ; les helpers runtime sont génériques
  `clot.internal.<op><D, T, …>` et le code émis cible `spatter.sqlite.Sqlite` (défaut) ou `spatter.pg.Pg`.
  Les signatures générées ne changent pas ; `TableDef.create_sql()` émet le DDL du dialecte choisi
  (`sqlite_create_table_sql` / `pg_create_table_sql`). **Le moteur PG reste dev-only** (crypto/TLS Blood non
  audités) : SQLite est le cœur prod v1.0.

Avec `D` le dialecte de `T.table()` (inféré, jamais nommé dans les signatures générées) :

```blood
pub fn T.query() -> spatter.Select<D, T> from {}
pub fn T.find(id: i64) -> Option<T> needs { sql.Db } fails { sql.Error }
pub fn T.find_or_fail(id: i64) -> T needs { sql.Db } fails { sql.Error }      // sql.Error.NotFound
pub fn T.exists(id: i64) -> bool needs { sql.Db } fails { sql.Error }
pub fn T.create(new: T.ClotNew) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.create_many(rows: Vec<T.ClotNew>) -> Vec<T> needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.save(row: T) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error[, clot.Error] }
pub fn T.patch(id: i64, patch: T.ClotPatch) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.patch_at(id: i64, expected_version: i64, patch: T.ClotPatch) -> T   // si version: true
      needs { sql.Db[, std.sys.Clock] } fails { sql.Error, clot.Error }
pub fn T.upsert(new: T.ClotNew) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }   // si cible de conflit
pub fn T.destroy(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
pub fn T.page(after: Option<i64>, limit: u64) -> clot.Page<T> needs { sql.Db } fails { sql.Error }
// Variantes transactionnelles pour chaque fonction `needs { sql.Db }` ci-dessus :
pub fn T.<fn>_in(tx: sql.Tx, ...) -> ...   // wrapper : provide { sql.InTx(tx.id()) } { ... }
// find_in, find_or_fail_in, exists_in, page_in, create_in, create_many_in, patch_in,
// save_in, patch_at_in, upsert_in, destroy_in (plus soft_delete_in/restore_in, cf. ci-dessous)
```

Fonctions générées par `@derive(clot.SoftDelete)` (`@clot.SoftDelete()`, exige `deleted_at: Option<i64>`) :

```blood
pub fn T.alive() -> spatter.Expr<D, bool> from {}
pub fn T.soft_delete(id: i64) -> i64 needs { sql.Db, std.sys.Clock } fails { sql.Error }
pub fn T.restore(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
// variantes _in(tx, ...) : soft_delete_in, restore_in
```

Sémantique :

- `create` : `spatter.insert(T.table()).values(new).returning_one()?` ; avec `timestamps`, injecte
  `created_at = updated_at = clot.now_ms()` dans `ClotNew` ; avec `version`, `version = 0` (défaut SQL) ;
  avec `clot.SoftDelete`, `deleted_at` reste absent (NULL).
- `create_many` : `.values_many(rows)` (1 statement multi-lignes tant que `len ≤ max_bind_params` ; spatter chunk).
- `save(row)` : `spatter.update(T.table()).set_all(T.to_values(row))` filtré par pk ; avec `version`,
  `WHERE pk = ? AND version = ?` + `SET version = version + 1` (CAS) → 0 ligne ⇒ `fail clot.Error.Conflict`.
  Retourne la ligne relue par `RETURNING` sinon relecture.
- `patch(id, patch)` : `spatter.update(T.table()).set(patch).filter(pk.eq(id)).returning_one()`
  (`ClotPatch` garantit déjà qu'on ne clear pas une colonne non nullable).
- `patch_at` : comme `patch` + `WHERE version = expected` + bump ; 0 ligne ⇒ `Conflict { expected, actual }`.
- `upsert` : `ON CONFLICT (<cible>) DO UPDATE SET col = excluded.col` pour chaque colonne non-pk, non-conflit,
  non-générée (+ `created_at` préservé, `updated_at` rafraîchi si timestamps) ; cible = colonne `unique` ou
  `conflict:`. Sans cible de conflit déductible, l'appel échoue `sql.Error.Usage`.
- `destroy(id)` : `DELETE` réel (`spatter.delete`) — à ne pas confondre avec `soft_delete`.
- `page` : `WHERE pk > after` (si `Some`) `ORDER BY pk LIMIT n+1` ; `next_after = items.pop()` si n+1 > n ;
  `limit == 0` ⇒ page vide.
- `soft_delete` (généré par `clot.SoftDelete`) : `UPDATE … SET deleted_at = now_ms() WHERE pk = ? AND deleted_at IS NULL` ;
  `restore` : `SET deleted_at = NULL WHERE pk = ?`. **Aucune autre fonction ne filtre `deleted_at`**.
- Toute fonction dérivée de 1ʳᵉ classe retourne `fails { sql.Error }` ou `{ sql.Error, clot.Error }` — jamais
  d'erreur enveloppée : `NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`
  sont ceux de `sql`.

### 4.3 `@derive(clot.Relations)` sur `R` (`@clot.Relations(parent: "M")`)

**Révision 2026-12-24** — source : `pkg/clot/derive/relations.blood`, `pkg/clot/relations.blood`.

```blood
pub fn R.load(parents: [M]) -> Vec<clot.With<M, R>> needs { sql.Db } fails { sql.Error }
```

Le struct `R` déclare `pub _parent: Option<M> = .None` (champ **sentinelle obligatoire** : le deriver ne
résout pas `parent: "M"` en type). Les cibles de `belongs_to` et `many_to_many` doivent dériver `clot.Entity`.

| kind | Requêtes | Implémentation |
|---|---|---|
| `has_many` | 1 (chunkée) | `SELECT <cols C> FROM child WHERE fk IN (ids) [ORDER BY order]` ; `limit N` appliqué CRUOR-side après tri (parité SQL exacte = v1.1 via `LATERAL`/fenêtres) |
| `has_one` | 1 | comme has_many, prend le premier par `order` (défaut pk) |
| `belongs_to` | 1 | `SELECT <cols Target> FROM target WHERE pk IN (distinct fk du parent)` |
| `many_to_many` | 2 | (1) `SELECT from, to FROM via WHERE from IN (ids)` (2) `SELECT <cols Target> FROM target WHERE pk IN (to_ids)` |

Règles :
- Chunking : **500 clés par requête** (`clot.REL_CHUNK`, privé) ; ordre stable et déterministe.
- Combinaison `order` + `limit N` sur `has_many` : tri CRUOR-side, `limit` par parent.
- Clés parent non trouvées → `Vec` vide / `None`.
- `With<M, R> { pub model: M, pub rels: R }` aligné 1:1 avec `parents`.
- **Coût garanti** : `parents.len() == 0` ⇒ 0 requête ; sinon exactement 1 (ou 2 pour M2M) par chunk.
- Les clés parent sont supposées fiables (elles sortent de la DB) ; `spatter.select` est utilisé directement,
  `sql.load_many_with_key` n'est pas utilisé.

### 4.4 Types & erreurs

**Révision WP-7.3** — source : `pkg/clot/entity.blood`, liste exhaustive dans [`docs/contracts.md`](contracts.md).

```blood
pub enum clot.Error { Conflict { expected: i64, actual: i64 }, Usage }
pub struct clot.Page<T> { pub items: Vec<T>, pub next_after: Option<i64> }
pub struct clot.With<M, R> { pub model: M, pub rels: R }
pub struct clot.Table { pub name: str, pub create_sql: str }
pub struct clot.Plan { pub steps: Vec<clot.Step>, pub problems: Vec<clot.Problem>, pub notes: Vec<str> }
pub struct clot.Step { pub sql: str, pub destructive: bool, pub table: str }
pub struct clot.Problem { pub table: str, pub column: str, pub kind: clot.ProblemKind, pub message: str }
pub enum clot.ProblemKind { MissingInDb, MissingInModel, TypeChanged, NullabilityChanged, DefaultChanged,
                             UniqueChanged, ForeignKeyChanged, PrimaryKeyChanged, NeedsRewrite }
```

`clot.Error` ne porte que `Conflict` (CAS `save`/`patch_at`) et `Usage` (fichiers de migration, entrée
invalide). `NotFound` reste `sql.Error.NotFound` (jamais enveloppé). `Blocked`, `Destructive`, `Drift`
n'existent plus : le CLI exprime ces états par `Plan.notes`/`problems` et son code de sortie.

`clot.TableDef` (trait implémenté par le derive) : `fn table_name() -> str from {}`, `fn create_sql() -> str from {}`.

### 4.5 Modules (CLI + runtime)

**Révision 2026-12-24** — sources : `pkg/clot/migrate/*.blood`, `pkg/clot/observe.blood`, `pkg/clot.cli/`.
Signatures complètes dans [`docs/contracts.md`](contracts.md).

```blood
// migrations (pkg/clot/migrate) — catalogue
pub fn clot.migrate.model_catalog(tables: [clot.Table]) -> Catalog needs { sql.Db } fails { sql.Error }
pub fn clot.migrate.model_catalog_direct(tables: [clot.Table]) -> Catalog from {}   // parse DDL, sans base
pub fn clot.migrate.catalog_from_ddl(tables: [clot.Table]) -> Catalog from {}       // parse_sqlite_ddl.blood
pub fn clot.migrate.live_catalog() -> Catalog needs { sql.Db } fails { sql.Error }
pub fn clot.migrate.canonical(cat: Catalog) -> str from {}
pub fn clot.migrate.hash(cat: Catalog) -> str from {}                               // sha256 canonique

// migrations — diff / plan / fichiers
pub fn clot.migrate.diff(tables: [clot.Table], model: Catalog, target: Catalog, renames: [Rename]) -> clot.Plan from {}
pub fn clot.migrate.plan(tables: [clot.Table], dialect: sql.Dialect) -> clot.Plan
      needs { sql.Db } fails { sql.Error }            // target = live_catalog() ; model = model_catalog_direct
pub fn clot.migrate.files(dir: str) -> Vec<clot.MigrationFile>
      needs { std.sys.Fs } fails { std.sys.IoError, clot.Error }
pub fn clot.migrate.verify_files(files: [clot.MigrationFile]) -> Vec<clot.Problem> from {}
pub fn clot.migrate.scaffold_sqlite(cat: Catalog) -> str from {}                    // introspect
pub fn clot.migrate.render_gen(module: str, files: [clot.MigrationFile]) -> str from {}

// observabilité (pkg/clot/observe.blood)
pub layer clot.LogQueries: sql.Db needs { sql.Db, std.Log }   // cible "clot.query" : kind, table, param_count
```

L'application des migrations n'est pas exposée par `clot.migrate` : le CLI appelle `sql.migrate` (ledger).
`introspect_sqlite` est appelé par `live_catalog` ; le CLI passe par `live_catalog`.

---

## 5. Migrations — modèle complet

**Révision 2026-12-24** — sources : `pkg/clot/migrate/*.blood`, `pkg/clot.cli/*.blood`.

### 5.1 Source de vérité

Le **catalogue modèle** est construit à partir des `T.create_sql()` (chaînes générées au compile-time). Deux
chemins produisent le même **`Catalog` canonique** (trié, sans espaces significatifs) :

1. **`model_catalog_direct(tables)` / `catalog_from_ddl(tables)`** — parse des DDL spatter
   (`pkg/clot/migrate/parse_sqlite_ddl.blood`), **sans base ni SQL exécuté**. C'est le **chemin par défaut** de
   `clot.migrate.plan` et du CLI (`plan`, `generate`, `check`, `snapshot`).
2. **`model_catalog(tables)`** — rejoue les `create_sql` dans une base SQLite `Memory`, puis introspecte
   (`live_catalog`). C'est la **référence d'équivalence** des tests `parse_sqlite_ddl_tests` (parse ↔ replay,
   64 schémas) ; utilisé aussi en benchmark (catalogue direct ≈ 170× plus rapide).

```
Catalog { tables: Vec<TableCat { name, columns: Vec<ColCat { name, sql_type, not_null, default_expr, pk, unique }>,
                                fks: Vec<FkCat { from, to_table, to_col, on_delete, on_update }>,
                                indexes: Vec<IdxCat { name, unique, columns }> }> }
```

`hash(catalog)` = SHA-256 du rendu canonique (`std.crypto.sha256`, déjà utilisé par `sql.migrate`).
Le rendu est **stable entre architectures** : pas de HashMap dans le JSON, pas de flottants. Les types SQLite
(`TEXT`, `INTEGER`…) sont canonisés (casse, `VARCHAR(n)` etc.).

### 5.2 Catalogue cible (live)

- **SQLite** : `live_catalog()` appelle `introspect_sqlite()` (`PRAGMA table_info`, `foreign_key_list`,
  `index_list`, `sqlite_master`).
- **Rejeu** : pour `plan`/`generate`/`check` sans base vivante, les `migrations/*.sql` sont rejouées dans une base
  SQLite `Memory` puis introspectées (`pkg/clot.cli/ctx.blood` : `replay_catalog`).
- **PostgreSQL** : `live_catalog_pg()` (`information_schema`, `pg_indexes`, `current_schema()`), **dev-only**,
  gated `PG_URL`, non audité ; pas de schéma shadow PG, pas de replay PG.

### 5.3 Diff (table vérité ci-dessus)

| État | Action |
|---|---|
| Table dans le modèle, absente du catalogue cible | `Step.destructive = false`, `CREATE TABLE` (DDL du modèle, dans l'ordre des dépendances FK) |
| Colonne dans le modèle, absente | `ADD COLUMN` (nulable ou avec DEFAULT constant) → step non destructif ; sinon `Problem.NeedsRewrite` |
| Colonne absente du modèle | **`Problem.MissingInDb`** (bloquant, jamais de DROP) |
| Type / nullabilité / default / unique / FK / PK différent | **`Problem.<Kind>`** bloquant |
| Index déclaré et absent | `CREATE [UNIQUE] INDEX` |
| `clot.migrate.Rename { table, from, to }` explicite et `from` existe, `to` absent | `ALTER TABLE … RENAME COLUMN` marqué `destructive = true` (autorisé avec `--allow-destructive`) — l'attribut `renamed_from` n'est **pas** câblé |
| Aucune différence | `Plan` vide |

Un seul `Problem` ⇒ `generate` n'écrit rien, exit 1 (les agents lisent le JSON). `plan` affiche les steps et les problèmes.
Pas de `DROP`, pas de `ALTER COLUMN`, pas de reconstruction de table automatique (SQLite). La procédure documentée pour
un changement destructif : écrire `migrations/NNNN_<name>.sql` à la main avec le bloc
`-- clot: destructive (raison)` en tête, puis `clot migrate --allow-destructive`.

### 5.4 Fichiers

- `migrations/NNNN_name.sql` : `NNNN` zéro-paddé sur 4 chiffres, `name` `[a-z0-9_]+` ; jamais écrasé ;
  version strictement croissante ; un fichier = un `clot.MigrationFile { version, name, up, destructive }`.
- `migrations.gen.blood` (régénéré par `generate` et `migrate` après succès) :
  ```blood
  namespace app.migrations_gen
  /// Généré par clot — ne pas éditer.
  pub fn list() -> Vec<sql.Migration> {
      [sql.Migration { version: 1, name: "init", up: "CREATE TABLE …" }, …]
  }
  ```
  Le runtime applique `sql.migrate(app.migrations_gen.list())?` sans accès disque (`caps: []`).
- `schema.lock.json` (optionnel, écrit par `snapshot`) : `{ "dialect": "sqlite", "tables": [ … ], "hash": "…" }`
  — diffable en PR et lisible par un agent sans DB.

### 5.5 Apply

`sql.migrate([sql.Migration])` : ledger `schema_migrations(version, name, checksum)` SHA-256, une `tx_write` par
migration, forward-only, `MigrationMismatch` sur édition. clot **ne réinvente pas le ledger** ; il ajoute :
1. refus si un fichier contient un mot-clé destructif (`DROP`, `ALTER … RENAME`, `DELETE`, `TRUNCATE`) sans
   `-- clot: destructive` en première ligne non vide ;
2. refus s'il existe un `-- clot: destructive` sans `--allow-destructive` ;
3. `migrate --dry-run` imprime `[sql.Migration]` en JSON et sort sans rien appliquer.

### 5.6 CLI — contrat

Le CLI est une **bibliothèque** (`pkg/clot.cli`, pas de binaire autonome) : `clot.cli.run(tables, argv) -> u8`
appelée depuis le `main` de l'app. Usage (code de sortie : **0** ok, **1** bloqué/drift/problème, **2** usage/CLI) :

| Commande | Entrée | Sortie |
|---|---|---|
| `clot plan [--json] [--dir DIR] [--rename SPEC]...` | tables + replay migrations | SQL proposé ; `problems`; exit 1 si problèmes |
| `clot generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` | idem | `migrations/NNNN_NAME.sql` + `migrations.gen.blood`; jamais de fichier si problems |
| `clot migrate [--db PATH] [--dir DIR] [--dry-run] [--allow-destructive]` | `--db` défaut `app.db` SQLite | applique via `sql.migrate` |
| `clot check [--db PATH] [--dir DIR] [--json]` | live vs replay vs modèle | exit 1 si drift ou migration en attente |
| `clot verify [--dir DIR] [--json]` | fichiers uniquement | ordre, checksums, marqueurs ; exit 1 si violation |
| `clot snapshot [--dir DIR]` | modèle + dialecte | `schema.lock.json` (canonique) |
| `clot introspect --db PATH [--out FILE]` | base SQLite existante | scaffold Blood (`scaffold_sqlite`), stdout ou fichier |
| `clot doctor` | env | toolchain, dialecte, chemins, état |

`SPEC = <table>.<from>:<to>` (répétable) : `Rename` explicite → step destructif, accepté par `plan` et `generate`.
Le CLI est **stateless** (pas de serveur, pas de cache), sortie JSON déterministe (`--json`) pour les agents.

---

## 6. Sûreté, concurrence, opérations

- **Transactions** : jamais de handle stocké. `sql.tx_write(|mut tx: sql.Tx| -> R { … })?` ; on compose avec les
  variantes `*_in(tx, …)` qui encapsulent `provide { sql.InTx(tx.id()) }`. Nidification = savepoints `sql` ;
  rollback automatique à la sortie d'erreur ; `sql.tx_retry_write(3, …)` pour `Busy`/`Timeout`.
- **Concurrence optimiste** : `version: true` → CAS sur `save(row)` et `patch_at(id, expected, patch)`.
  Un `patch` sans version reste possible et documenté comme « last-write-wins ».
- **Timeouts / annulation** : `std.tasks.with_timeout` autour d'une closure tx ; aucune boucle interne, aucun
  worker caché. Le pool PG a `PoolConfig` (acquire timeout, statement cache).
- **Identifiants & injection** : spatter valide et quote chaque identifiant ; toutes les valeurs sont liées ;
  aucun `sql.frag` sur entrée utilisateur. Doc de sécurité dans `docs/security.md`.
- **Observabilité** : zéro dépendance dure — les requêtes clot sont des `spatter.*`/`sql.Query`, donc
  `sql.SlowLog`, `sql.QueryBudget`, `sql.Recorder`, `sql.ReadOnly` s'appliquent. `clot.LogQueries`
  (`pkg/clot/observe.blood`) est un layer `sql.Db` sans état qui émet un événement `clot.query`
  (`kind`, `table`, `param_count` — jamais les valeurs). Les commandes CLI respectent `std.Log` et `--json`.
- **Compatibilité** : pré-1.0 → tiers d'API (`stable`: entités, loaders, format migration, codes de sortie ;
  `experimental`: `--json`, `doctor`, `snapshot`, `introspect`). Toute rupture = bump mineur + "migration
  guide" + `clot verify` qui détecte le décalage de lock. Les attributs inconnus = erreur de compilation.
- **Postgres** : entités/relations dialecte `"pg"` + introspection, **dev-only** jusqu'à l'audit crypto/TLS de
  Blood (`sql.pg` hérite de la crypto non auditée). Le cœur prod v1.0 = SQLite.

---

## 7. Tests, propriétés, gates

Conventions Blood : `*_tests.blood` sibling ; `provide { std.sys.Clock.Fixed, sql.sqlite.Memory, … }`.
État au 2026-12-24 : **167 tests** listés (`pkg/clot` 98, `pkg/clot.cli` 35, `pkg/clot.test` 5,
`examples/blog` 7, `examples/inventory` 2, `bench` 1) ; la CI en exécute 165 (hors `examples/inventory`).

| Niveau | Contenu | Outil |
|---|---|---|
| Unit | `clot.now_ms`, catalog hash, props du diff, parse DDL | `blood test -k` |
| Équivalence catalogue | `parse_sqlite_ddl_tests` : `model_catalog_direct` ↔ `model_catalog` (replay) sur 64 schémas | `blood test` |
| Intégration SQLite | CRUD + timestamps + version + soft-delete + pagination + upsert + loaders + `_in(tx)` | `sql.sqlite.Memory` |
| Compte de requêtes | `provide { …, sql.QueryBudget(N) }` dans chaque test de loader/crud, `clot.test.assert_queries` | natif |
| Property (`verify`) | `P-diff`, `P-safety`, `P-create`, `P-catalog` (`migrate/pbt_tests`), `P-pagination`, `P-loader` (`pbt_tests`) | `verify.property(seed:, trials:)` |
| Fuzz de convergence | `convergence_tests` : 24 seeds LCG, `diff → apply → canonical` ; pas de différentiel `sqlite3` (limite) | `blood test -k convergence` |
| Refus compile-fail | `refusals/*` : 9 cas + 1 témoin positif | `sh tools/check_refusals.sh` |
| Stress | 500 `create_in` en une tx, pagination 200/25, CAS, retry Busy | `concurrency_tests` |
| Bench | CRUD, relations, catalogue, diff, `LogQueries` | `./bench/run.sh` → `docs/benchmarks.md` |

**Gates réels (source : `docs/contributing.md` §3)** :

- `G1` `blood check` + `blood lint pkg/clot pkg/clot.cli pkg/clot.test` zéro finding — bloquant (CI job `blood`).
- `G2` `blood test pkg/clot pkg/clot.cli pkg/clot.test` (+ `examples/blog bench`) vert — bloquant (CI).
- `G3` goldens de migration (≥ 40 scénarios) byte-à-byte — **écart connu** : `fixtures/` ne contient que son
  README ; la couverture passe par `migrate/diff_tests`, `files_tests`.
- `G4` aucun `DROP`/`RENAME`/`TRUNCATE`/`DELETE` dans le SQL généré hors marqueur — bloquant (`diff_tests`,
  `props_tests`, `cli_tests`, `verify`).
- `G5` `rg "sql\.internal\." pkg/clot` = 0 — bloquant (revue / CI).
- `G6` test `QueryBudget` par loader (1 req/relation, 2 pour M2M, 0 si `parents` vide) — bloquant.
- `G7` propriétés `verify.property` vertes — job CI `pbt-fuzz`, **non bloquant** (`continue-on-error: true`).
- `G8` exemples du README compilés en tests — `examples/blog`, `examples/inventory`, `bench`.
- `G9` bench : diff 3 tables ≤ 10 ms ; 100 tables ≤ 40 ms — `./bench/run.sh` (hors CI).
- `G10` toolchain `0.0.21` pinné dans `workspace.blood` — bloquant.
- `docs` `sh tools/check_docs.sh` : motifs d'API périmés + chemins cités — vérification locale (WP-10.1).

**CI réelle** (`.github/workflows/ci.yml`) : job `blood` (`check`, `lint`, `test`), job `refusals`
(`tools/check_refusals.sh`), job `pbt-fuzz` optionnel (`-k P-` puis `-k convergence`) ; `.github/workflows/clot.yml`
exécute l'exemple `examples/ci` (`generate`, `verify`, `migrate`, `check`). Pas de PG live (test gated `PG_URL`,
no-op sans serveur), pas de bench release.

---

## 8. Benchmarks & budget de performance

Mesures réelles, p50/p95, baselines et limites : [`docs/benchmarks.md`](benchmarks.md) (`./bench/run.sh`,
SQLite Memory, Mac mini M4). Budgets cibles : `diff` 3 tables ≤ 10 ms, 100 tables ≤ 40 ms (release) ;
`R.load(1000)` = 1 requête par relation (chunk 500) ; `catalogue direct` ≪ replay. Les nombres mesurés
dépassent les budgets de la v0.3.0 (voir `docs/status.md` pour la ligne Bench).

---

## 9. DX agent

- `skills/clot/SKILL.md` : 9 sections copiables (entité, CRUD, migrations CLI, relations, transaction, test,
  erreurs, changement destructif, concurrence CAS).
- `docs/contracts.md` : toutes les signatures de la section 4 (source de vérité pour les agents).
- Tous les messages d'erreur du deriver = `{ field, reason }` (format `std.meta.Refused`).
- CLI `--json` : `{ "ok": bool, "steps": [...], "problems": [...], "exit": int }`.
- Exemples : `examples/blog` (CRUD + relations + migrations + test), `examples/inventory` (version +
  soft-delete + pagination), `examples/ci` (workflow GitHub Actions).
- Déterminisme : `clot.now_ms` sous `Clock.Fixed` = 0 ; les goldens n'ont pas de timestamp.

---

## 10. Écosystème & coopération

- **spatter** : dépendance directe, version pinnée par tag, API utilisée = `TableMeta`, `Column`, `Expr`,
  `Select`, `Insert`, `Update`, `Delete`, `Projection`, `Dialect`. Un PR upstream est ouvert pour toute
  capacité manquante (ex. `Cols` typé pour `IN` list, curseur). Pas de fork.
- **bloodborm** : ses idées sont reprises (diff par moteur, never-drop, codes de sortie, fuzz) ; en v1.1,
  `clot migrate` peut accepter en entrée des tables `bloodborm.TableSpec` si son API se stabilise.
- **sql ** : aucune modification requise ; toute brique utilisée est publique.

---

## Annexe A — Décisions d'architecture (ADR)

1. **ADR-01 — Base = spatter (pas réimplémenté).** Un builder concurrent de spatter serait un doublon : spatter
   compile sur 0.0.21, couvre 3 dialectes, gating compile-time. Coût du couplage : son API peut bouger →
   rev pinnée dans `pkg/clot/package.blood` (et `package.lock`).
2. **ADR-02 — Pas d'ActiveRecord.** Pas d'état mutable attaché aux structs, pas de `row.save()`. Les opérations
   sont des fonctions sur `T` (`T.save(row)`, `T.patch(...)`) qui prennent des valeurs Blood.
3. **ADR-03 — Relations en type compagnon (`@derive(clot.Relations)`).** Aucun champ virtuel dans le struct
   d'entité (qui doit rester un `sql.Row` exact), aucun lazy. Le type cible vient du type du champ (et du champ
   sentinelle `_parent`) ; `parent` est une chaîne résolue par le compiler (pas de lookup schéma).
4. **ADR-04 — Migrations par parsing DDL + introspections croisées.** Révision 2026-12-24 : le catalogue modèle
   est parsé depuis `create_sql` (`model_catalog_direct`, chemin par défaut, sans base), avec le replay SQLite
   (`model_catalog`) comme référence d'équivalence ; catalogue cible = introspection (`live_catalog`) ou rejeu
   des fichiers dans SQLite `Memory`. Pas de snapshot obligatoire ; `schema.lock.json` optionnel pour les revues
   humaines CI.
5. **ADR-05 — Ledger = `sql.migrate`.** Pas un ledger à nous : checksum SHA-256, ordre, `MigrationMismatch` déjà là.
6. **ADR-06 — Pas de `DROP`/`RENAME` générés.** Un changement destructif est un `Problem` ; le développeur écrit
   la migration, et le marqueur + flag rendent l'action explicite.
7. **ADR-07 — `fails { sql.Error }` direct.** Aucun wrapper lossy : l'utilisateur garde `NotFound`,
   `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`. `clot.Error` se limite à
   `Conflict` (CAS) et `Usage` (fichiers/entrées invalides).
8. **ADR-08 — Timestamps/version/soft-delete sont des opt-ins de derive** qui exigent des champs explicites dans
   le struct (donc visibles dans le schéma, pas magiques). `soft_delete` est le derive séparé
   `@derive(clot.SoftDelete)` pour que `alive/soft_delete/restore` n'existent pas sur les modèles sans soft delete.
   `soft_delete` ne filtre jamais automatiquement.
9. **ADR-09 — CLI = package séparé.** Contrainte bloodborm (deux `main` + sql.sqlite dans un package = bug generics).
10. **ADR-10 — Pas de capability `clot.Db`.** L'effet est `sql.Db` (plus `std.sys.Clock` si timestamps), déjà
    fourni par les adaptateurs. Un bundle `clot.Db = { sql.Db, std.sys.Clock }` dans le paquet est possible
    (**ASSUMPTION** : l'export d'un `layer`/bundle n'est pas vérifié hors workspace) — fallback : documenter
    `provide { std.sys.Clock.Live, sql.sqlite.Open("app.db") }`.

## Annexe B — Risques ouverts

| Risque | Mitigation |
|---|---|
| API spatter mouvante (commit quotidien) | rev pinnée dans `pkg/clot/package.blood` + `package.lock`, mise à jour contrôlée |
| `LIMIT` par parent non portable pour `has_many` | tri/limit CRUOR-side v1.0, `LATERAL`/fenêtres v1.1 |
| `bsqlite` ne gère pas tous les DDL en introspection | catalog via `PRAGMA` supporté ; `model_catalog_direct` (parse DDL) contourne le replay |
| `sql.pg` crypto non auditée | v1.0 prod = SQLite, PG dev-only flaggé partout |
| dérive `has_many` + types génériques Blood | aucun générique dans le code émis (vérifié spatter) ; fallback fonction libre |
| Refined types dans les colonnes | `sql.Row` les refuse (`meta_reject_refined`) → **NEEDS PKG CHANGE** ; v1 : newtype + `FromVal/ToVal` |
| Payloads d'écriture `New`/`Patch` de spatter non nommables dans le code émis | résolu par les miroirs `T.ClotNew`/`T.ClotPatch` (WP-1.1) ; l'appel `.{ … }` reste inchangé |

## Annexe C — Sondes compilées (Blood 0.0.21, 24/12/2026)

`ws/app/main.blood` (compilé et exécuté avec succès : `ok: check`, `feed 1`) :

```blood
@derive(spatter.sqlite.Table, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true) pub id: i64,
    @spatter.sqlite.Table(unique: true) pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0") pub active: bool,
}
// INSERT typé + RETURNING, filtres typés, tx_write + provide { sql.InTx(tx.id()) }
let u = spatter.insert(User.table()).values(.{ email: email.clone(), name: name.clone() }).returning_one()?
sql.tx_write(|mut tx: sql.Tx| -> Post {
    let _ = tx.exec(sql"UPDATE posts SET title = ${"published"} WHERE id = ${post_id}")?
    provide { sql.InTx(tx.id()) } {
        spatter.select(Post.table()).filter(Post.cols().id.eq(post_id)).one()?
    }
})?
```

Faits confirmés par le compilateur :
- `@derive(spatter.sqlite.Table)` + attributs `@spatter.sqlite.Table(name:, strict:, pk:, auto_increment:, unique:, default_sql:, references:, on_delete:)` ;
- les attributs Blood résolvent un item (`@clot.Entity(...)` doit pointer sur un trait/item déclaré ;
  les `AttrValue` = `Bool | Int | Str | Fn | Variant` → les noms de types se portent par le **type du champ**) ;
- `provide { sql.InTx(tx.id()) } { … ? }` fonctionne à l'intérieur d'une closure `sql.tx_write` (propagation de `?`) ;
- DDL exécuté via `sql.exec(User.create_table_sql(), [])` ; `Clock.Fixed` + `sql.sqlite.Memory` OK.

## Annexe D — Repos & état de l'écosystème (24/12/2026)

- `anomalyco/blood` @ `20743377` (0.0.21) : paquet `sql` (33 500 l.), docs, skills, paquet `verify`.
- `rvcas/spatter` @ `b8f8e088` (3 ★, poussé le 23/12/2026) : 9 376 l. dans `src/`, compile sur 0.0.21 après `blood pkg update`.
- `pabloprx/bloodborm` @ HEAD (2 ★) : 21 ms / 100 tables, 3 000 fuzz, `plan/generate/migrate/check`.
- `neiii/awesome-blood` : aucun autre ORM/query builder Blood.
- Concurrents : Diesel, SQLx, SeaORM, Rbatis, Prisma 7/8, Drizzle, Kysely, TypeORM, Ent, sqlc, GORM, Ecto,
  Django ORM, Hibernate/JPA, EF Core (matrix et fiches détaillées dans `REPORT.md`).
- Cleanup : clones supprimés après extraction ; gitignored hors `/tmp/blood-orm-research-20261224-v2`.
