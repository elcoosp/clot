# clot — Spécification définitive (v1.0)

> ORM Blood production-grade. Statut : **spécification gelée pour implémentation par swarm d'agents**.
> Date : 24 décembre 2026. Vérifié contre `anomalyco/blood` @ `20743377` (toolchain **0.0.21**), `rvcas/spatter` @ `b8f8e088`
> et `pabloprx/bloodborm` @ HEAD. Toute API citée sans mention « ASSUMPTION » est vérifiée dans le code ou compilée
> en sonde locale (voir Annexe C).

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
pkg/clot/                    name "clot", caps: [], deps: [spatter (Clock), sql (Clock)]
  entity.blood                clot.Entity (trait porteur des attributs) + types publics (Page, With, Error)
  derive/entity.blood         @derive(clot.Entity) → second deriver du même struct
  relations.blood             clot.Relations (trait) + With<M, R>
  derive/relations.blood      @derive(clot.Relations)
  stamp.blood                 clot.now_ms() needs { std.sys.Clock }
  migrate/
    catalog.blood             Catalog { tables: [TableCat] } + canonicalisation + hash
    introspect_sqlite.blood   introspection d'une base SQLite via sql.Db (pragma/sqlite_master)
    introspect_pg.blood       introspection information_schema (v1.0)
    diff.blood                Catalog × Catalog → Plan { steps, problems, notes }
    props.blood               properties pures (invariants, invariants de plan) testables par pkg/verify
    files.blood               NNNN_name.sql ↔ sql.Migration, marqueur destructif
    gen.blood                 rendu de migrations.gen.blood (source Blood embeddée)
    verify.blood              règles de verify (ordre, checksum, marqueur, drift)
  sqlite.blood?              NON : les dialectes viennent de spatter.*.Table
pkg/clot.cli/               name "clot.cli", caps: [.Clock, .Fs, .Stdio], entry clot.cli.main
  main.blood  cmd_plan.blood  cmd_generate.blood  cmd_migrate.blood  cmd_check.blood  cmd_verify.blood  cmd_doctor.blood
pkg/clot.test/              (test_dep) clot.test.install / count_queries / fixtures
skills/clot/SKILL.md        recettes agent (≤ 120 lignes)
docs/contracts.md            signatures gelées (référence pour les agents)
docs/migrations.md           format et politique
```

**Pourquoi `clot.cli` est un package séparé** : bloodborm documente qu'un package contenant un `main` + un
autre `main` utilisant `sql.sqlite` échoue avec `unsupported generics` (« If your app already has a `main` »).
Le CLI est donc un binaire à part qui importe le package d'entités de l'app.

**Capabilities / needs**

| Objet | Déclaration |
|---|---|
| `clot` (paquet) | `caps: []`, deps `spatter` (caps `[.Clock]`), `sql` (caps `[.Clock]`) |
| entités sans timestamps | `needs { sql.Db } fails { sql.Error }` |
| entités `timestamps: true` | `needs { sql.Db, std.sys.Clock } fails { sql.Error }` |
| `update`/`patch_at` avec `version: true` | `fails { sql.Error, clot.Error }` (Conflict) |
| `clot.cli` | `caps: [.Clock, .Fs, .Stdio]`, `main(...) -> u8 needs { std.sys.Host }` |
| app | `grants: [Grant { via: ["sql.sqlite", "bsqlite"], caps: [.Clock, .Fs, .Stdio] }]` |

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
}

/// Source de vérité des migrations (lue par le CLI).
pub fn tables() -> [clot.Table] { [clot.table<User>(), clot.table<Post>()] }
```

Usage :

```blood
pub fn signup(email: str, name: str) -> User needs { sql.Db, std.sys.Clock } fails { sql.Error } {
    User.create(.{ email: email.clone(), name: name.clone() })   // stamps created_at/updated_at, version=0
}

pub fn rename(id: i64, expected_version: i64, name: str)
    -> User needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error } {
    User.patch_at(id, expected_version, .{ name: .Set(name.clone()) })   // bump version, Conflict si stale
}

pub fn feed(limit: u64) -> Vec<clot.With<User, UserRels>> needs { sql.Db } fails { sql.Error } {
    let users = User.query().filter(User.alive()).order(User.cols().id.desc()).limit(limit).all()?
    UserRels.load(users)        // 1 SELECT sur posts, WHERE author_id IN (...) ; jamais de N+1
}
```

---

## 4. Surface publique (contrats gelés)

### 4.1 Attributs

**`@clot.Entity(...)`** (header) — sur un struct qui dérive déjà d'un `spatter.<dialect>.Table` :

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `timestamps` | bool | false | exige les champs `created_at: i64`, `updated_at: i64` ; `create/update/patch*` les remplissent (`needs std.sys.Clock`) |
| `version` | bool | false | exige `version: i64` ; `update`, `patch_at` font du compare-and-swap |
| `conflict` | str | `""` | colonne(s) unique(s) cible d'`upsert` (séparées par `,`), sinon déduites des `unique` |
| `renamed_from` | str | `""` | (sur un champ) ancien nom de colonne → `generate` peut émettre `ALTER TABLE … RENAME COLUMN` |

`soft_delete: true` n'est plus accepté sur `@clot.Entity(...)` (refus compile-time avec message de migration).

**`@clot.SoftDelete()`** (header) — sur un struct qui dérive aussi de `clot.Entity` :

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| — | — | — | exige `deleted_at: Option<i64>` ; émet `alive()`, `soft_delete`, `restore` et leurs variantes `_in(tx, …)` |

**`@clot.Relations(...)`** : header `parent: "User"` (identificateur Blood, résolu par le compilateur dans le
namespace émetteur ; le deriver ne fait pas de lookup de schéma).
Champs : `kind` ∈ `has_many | has_one | belongs_to | many_to_many`, `fk` (colonne côté enfant pour
`has_many/has_one` ; côté parent pour `belongs_to`), `order` (colonne, défaut = pk cible), `limit: N`,
`via`, `from`, `to` pour `many_to_many`.
Le **type cible est le type du champ** (`Vec<Post>` / `Option<Org>`) : aucune référence de type dans les attributs
(`AttrValue` ne porte que `Bool | Int | Str | Fn | Variant` — vérifié dans `std/meta.blood`).

**Dérivations refusées au compile-time** (`std.meta.Refused { field, reason }`), jamais d'avertissement :
clé inconnue, `timestamps` sans les champs, `version` sans champ, `soft_delete` sur `clot.Entity`
(remplacé par `@derive(clot.SoftDelete)`), `clot.SoftDelete` sans `deleted_at: Option<i64>`,
`has_many` sur `Option<T>`, `belongs_to` sur `Vec<T>`, `many_to_many` sans `via/from/to`, cible non-struct,
`renamed_from` non identifiant, plus les refus hérités de spatter.

### 4.2 Fonctions générées par `@derive(clot.Entity)` (toutes sur `T`)

Avec `D` le dialecte de `T.table()` (inféré, jamais nommé dans les signatures générées) :

```blood
pub fn T.query() -> spatter.Select<D, T> from {}
pub fn T.find(id: i64) -> Option<T> needs { sql.Db } fails { sql.Error }
pub fn T.find_or_fail(id: i64) -> T needs { sql.Db } fails { sql.Error }          // sql.Error.NotFound
pub fn T.find_by_<champ_unique>(v: Fc) -> Option<T> needs { sql.Db } fails { sql.Error }
pub fn T.exists(id: i64) -> bool needs { sql.Db } fails { sql.Error }
pub fn T.create(new: T.New) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.create_many(rows: [T.New]) -> Vec<T> needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.update(row: T) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error[, clot.Error] }
pub fn T.patch(id: i64, patch: T.Patch) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }
pub fn T.patch_at(id: i64, expected_version: i64, patch: T.Patch) -> T        // si version: true
      needs { sql.Db[, std.sys.Clock] } fails { sql.Error, clot.Error }
pub fn T.upsert(new: T.New) -> T needs { sql.Db[, std.sys.Clock] } fails { sql.Error }   // si cible de conflit
pub fn T.delete(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
pub fn T.page(after: Option<i64>, limit: u64) -> clot.Page<T> needs { sql.Db } fails { sql.Error }
// Variantes transactionnelles générées pour TOUTE fonction `needs { sql.Db }` ci-dessus :
pub fn T.<fn>_in(tx: sql.Tx, ...) -> ...   // wrapper interne : provide { sql.InTx(tx.id()) } { ... }
```

Fonctions générées par `@derive(clot.SoftDelete)` (`@clot.SoftDelete()`, exige `deleted_at: Option<i64>`) :

```blood
pub fn T.alive() -> spatter.Expr<D, bool> from {}
pub fn T.soft_delete(id: i64) -> i64 needs { sql.Db, std.sys.Clock } fails { sql.Error }
pub fn T.restore(id: i64) -> i64 needs { sql.Db } fails { sql.Error }
// et leurs variantes _in(tx, ...) : soft_delete_in, restore_in
```

Sémantique:

- `create` : `spatter.insert(T.table()).values(new).returning_one()?` ; avec `timestamps`, injecte
  `created_at = updated_at = clot.now_ms()` dans `New` ; avec `version`, `version = 0` (déjà la valeur par défaut
  SQL) ; avec `clot.SoftDelete`, `deleted_at` reste absent (NULL).
- `create_many` : `.values_many(rows)` (1 statement multi-lignes tant que `len ≤ max_bind_params` ; spatter chunk).
- `update(row)` : `spatter.update(T.table()).set_all(T.to_values(row))` filtré par pk ; avec `version`,
  `WHERE pk = ? AND version = ?` + `SET version = version + 1` (CAS) → 0 ligne ⇒ `fail clot.Error.Conflict`.
  Retourne la ligne relue par `RETURNING` (si supporté) sinon relecture.
- `patch(id, patch)` : `spatter.update(T.table()).set(patch).filter(pk.eq(id)).returning_one()`
  (`.Patch` garantit déjà qu'on ne clear pas une colonne non nullable).
- `patch_at` : comme `patch` + `WHERE version = expected` + bump ; 0 ligne ⇒ `Conflict { expected, actual }`.
- `upsert` : `ON CONFLICT (<cible>) DO UPDATE SET col = excluded.col` pour chaque colonne non-pk, non-conflit,
  non-générée (+ `created_at` préservé, `updated_at` rafraîchi si timestamps) ; MySQL via `on_duplicate_key_update`.
  Refusé au compile-time si la cible de conflit est vide (aucune colonne unique) et non fournie par `conflict:`.
- `page` : `WHERE pk > after` (si `Some`) `ORDER BY pk LIMIT n+1` ; `next_after = items.pop()` si n+1 > n.
- `soft_delete` (généré par `clot.SoftDelete`) : `UPDATE … SET deleted_at = now_ms() WHERE pk = ? AND deleted_at IS NULL` ;
  `restore` : `SET deleted_at = NULL WHERE pk = ?`. **Aucune autre fonction ne filtre `deleted_at`**.
- Toute fonction dérivée de 1ʳᵉ classe retourne `fails { sql.Error }` ou `{ sql.Error, clot.Error }` — jamais
  d'erreur enveloppée : `NotFound`, `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`
  sont ceux de `sql`.

### 4.3 `@derive(clot.Relations)` sur `R` (`@clot.Relations(parent: "M")`)

```blood
pub fn R.load(parents: [M]) -> Vec<clot.With<M, R>> needs { sql.Db } fails { sql.Error }
```

| kind | Requêtes | Implémentation |
|---|---|---|
| `has_many` | 1 (chunkée si `ids > chunk`) | `SELECT <cols C> FROM child WHERE fk IN (ids) [ORDER BY order] [LIMIT 5]` (LIMIT par parent non portable → v1.0 : limit appliqué côté CRUOR après tri, documenté ; parité SQL exacte = v1.1 via `LATERAL`/fenêtres) |
| `has_one` | 1 | comme has_many, prend le premier par `order` (défaut pk) |
| `belongs_to` | 1 | `SELECT <cols Target> FROM target WHERE pk IN (distinct fk du parent)` |
| `many_to_many` | 2 | (1) `SELECT from, to FROM via WHERE from IN (ids)` (2) `SELECT <cols Target> FROM target WHERE pk IN (to_ids)` |

Règles:
- Chunking automatique selon `D` (borne de paramètres liés) ; ordre stable et déterministe.
- Combinaison `order` + `limit N` sur `has_many` : tri CRUOR-side, `limit` par parent. Documenté dans le README.
- Clés parent non trouvées → `Vec` vide / `None`.
- `With<M, R> { pub model: M, pub rels: R }` aligné 1:1 avec `parents`.
- **Coût garanti** : `parents.len() == 0` ⇒ 0 requête ; sinon exactement 1 (ou 2 pour M2M) par chunk.
- Les clés parent sont supposées fiables (elles sortent de la DB). Pour des clés de requête, le code dérive de
  `spatter.select` — `sql.load_many_with_key` n'est pas utilisé.

### 4.4 Types & erreurs

```blood
pub enum clot.Error {
    Conflict { expected: i64, actual: i64 },
    NotFound,
    Blocked { problems: u32 },
    Destructive { file: str },
    Drift { tables: u32 },
    Usage,
}
pub struct clot.Page<T> { pub items: Vec<T>, pub next_after: Option<i64> }
pub struct clot.With<M, R> { pub model: M, pub rels: R }
pub struct clot.Table { pub name: str, pub create_sql: str }
pub struct clot.Plan { pub steps: Vec<clot.Step>, pub problems: Vec<clot.Problem>, pub notes: Vec<str> }
pub struct clot.Step { pub sql: str, pub destructive: bool, pub table: str }
pub struct clot.Problem { pub table: str, pub column: str, pub kind: clot.ProblemKind, pub message: str }
pub enum clot.ProblemKind { MissingInDb, MissingInModel, TypeChanged, NullabilityChanged, DefaultChanged,
                             UniqueChanged, ForeignKeyChanged, PrimaryKeyChanged, NeedsRewrite }
```

`clot.TableDef` (trait implémenté par le derive) : `fn table_name() -> str from {}`, `fn create_sql() -> str from {}`.

### 4.5 Modules (CLI + runtime)

```blood
// migrations (pkg/clot/migrate)
pub fn clot.migrate.plan(tables: [clot.Table], dialect: sql.Dialect) -> clot.Plan
      needs { sql.Db } fails { sql.Error }            // target = replay des migrations de la cible
pub fn clot.migrate.apply(migrations: [sql.Migration]) -> u64
      needs { sql.Db } fails { sql.Error }            // délègue à sql.migrate
pub fn clot.migrate.files(dir: str) -> Vec<clot.MigrationFile>
      needs { std.sys.Fs } fails { std.sys.IoError, clot.Error }
pub fn clot.migrate.verify_files(files: [clot.MigrationFile]) -> Vec<clot.Problem> from {}
pub fn clot.migrate.hash(cat: clot.Catalog) -> str from {}        // sha256 canonique
```

---

## 5. Migrations — modèle complet

### 5.1 Source de vérité

Le **catalogue modèle** est construit à partir des `T.create_sql()` (chaînes générées au compile-time) : on les
exécute dans une base SQLite en mémoire (`sql.sqlite.Memory`), puis on introspecte `sqlite_master` + `PRAGMA
table_info` / `index_list` / `foreign_key_list`. On obtient un **`Catalog` canonique** (trié, sans espaces
significatifs) :

```
Catalog { tables: Vec<TableCat { name, columns: Vec<ColCat { name, type, not_null, default, pk, unique }>,
                                fks: Vec<FkCat { from, to_table, to_col, on_delete, on_update }>,
                                indexes: Vec<IdxCat { name, unique, cols }> }> }
```

`hash(catalog)` = SHA-256 du rendu canonique (`std.crypto.sha256`, déjà utilisé par `sql.migrate`).
Le rendu est **stable entre architectures** : pas de HashMap dans le JSON, pas de flottants.

**Pourquoi par le moteur** : c'est la méthode bloodbORM (fuzzée 3 000 cas contre `sqlite3`). On ne parse pas le
DDL à la main, on interroge le moteur qui a la vérité. Les types SQLite (`TEXT`, `INTEGER`…) sont canonisés
(casse, `VARCHAR(n)` etc.).

### 5.2 Catalogue cible (live)

- **SQLite** : `sql"PRAGMA table_info(…)"`, `sqlite_master`, `PRAGMA foreign_key_list`, `PRAGMA index_list`.
- **PostgreSQL** : `information_schema.columns`, `table_constraints`, `key_column_usage`, `referential_constraints`,
  `pg_indexes` (agrégés en une seule requête par métadata ; v1.0).
- **Schéma de rejeu (shadow)** : pour `generate`/`plan` sans base vivante, les `migrations/*.sql` sont rejouées
  dans une base scratch (SQLite `Memory` ; PG : `CREATE SCHEMA clot_shadow_<n>` sur la connexion, drop en sortie).

### 5.3 Diff (table verité ci-dessus)

| État | Action |
|---|---|
| Table dans le modèle, absente du catalogue cible | `Step.destructive = false`, `CREATE TABLE` (DDL du modèle, dans l'ordre des dépendances FK) |
| Colonne dans le modèle, absente | `ADD COLUMN` (nulable ou avec DEFAULT constant) → step non destructif ; sinon `Problem.NeedsRewrite` |
| Colonne absente du modèle | **`Problem.MissingInDb`** (bloquant, jamais de DROP) |
| Type / nullabilité / default / unique / FK / PK différent | **`Problem.<Kind>`** bloquant |
| Index déclaré et absent | `CREATE [UNIQUE] INDEX` |
| `renamed_from: "old"` fourni et `old` existe, `new` absent | `ALTER TABLE … RENAME COLUMN` marqué `destructive = true` (autorisé à l'apply avec flag) |
| Aucune différence | `Plan` vide |

Un seul `Problem` ⇒ `generate` n'écrit rien, exit 1 (les agents lisent le JSON). `plan` affiche les steps et les problèmes.
Pas de `DROP`, pas de `ALTER COLUMN`, pas de reconstruction de table automatique (SQLite). La procédure documentée pour
un changement destructif : écrire `migrations/NNNN_<name>.sql` à la main avec le bloc
`-- clot: destructive (raison)` en tête, puis `clot migrate --allow-destructive`.

### 5.4 Fichiers

- `migrations/NNNN_name.sql` : `NNNN` zéro-paddé sur 4 chiffres, `name` `[a-z0-9_]+` ; jamais écrasé ;
  version strictement croissante ; un fichier = un `sql.Migration { version: NNNN, name, up }`.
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

Binaire : `clot.cli.main`. Usage (code de sortie : **0** ok, **1** bloqué/drift/problème, **2** usage/CLI) :

| Commande | Entrée | Sortie |
|---|---|---|
| `clot plan [--json]` | tables + replay migrations | SQL proposé ; `problems`; exit 1 si problèmes |
| `clot generate NAME [--allow-destructive]` | idem | `migrations/NNNN_NAME.sql` + `migrations.gen.blood`; jamais de fichier si problems |
| `clot migrate [--db PATH] [--dir migrations] [--dry-run] [--allow-destructive]` | `--db` optionnel (défaut `app.db` SQLite) | applique via `sql.migrate` |
| `clot check [--db PATH] [--json]` | live vs replay vs modèle | exit 1 si drift ou migration en attente |
| `clot verify [--json]` | fichiers uniquement | ordre, checksums, marqueurs, lock hash ; exit 1 si violation |
| `clot snapshot` | modèle + dialecte | `schema.lock.json` (canonique) |
| `clot doctor` | env | toolchain, dialecte, chemins, état |

Le CLI est **stateless** (pas de serveur, pas de cache), sortie JSON déterministe (`--json`) pour les agents.

---

## 6. Sûreté, concurrence, opérations

- **Transactions** : jamais de handle stocké. `sql.tx_write(|mut tx: sql.Tx| -> R { … })?` ; on compose avec les
  variantes `*_in(tx, …)` qui encapsulent `provide { sql.InTx(tx.id()) }`. Nidification = savepoints `sql` ;
  rollback automatique à la sortie d'erreur ; `sql.tx_retry_write(3, …)` pour `Busy`/`Timeout`.
- **Concurrence optimiste** : `version: true` → CAS sur toutes les mises à jour qui passent par `update`/`patch_at`.
  Un `patch` sans version reste possible et documenté comme « last-write-wins ».
- **Timeouts / annulation** : `std.tasks.with_timeout` autour d'une closure tx ; aucune boucle interne, aucun
  worker caché. Le pool PG a `PoolConfig` (acquire timeout, statement cache).
- **Identifiants & injection** : spatter valide et quote chaque identifiant ; toutes les valeurs sont liées ;
  aucun `sql.frag` sur entrée utilisateur. Doc de sécurité dans le README.
- **Observabilité** : zéro dépendance dure — les requêtes clot sont des `spatter.*`/`sql.Query`, donc
  `sql.SlowLog`, `sql.QueryBudget`, `sql.Recorder`, `sql.ReadOnly` s'appliquent. Les commandes CLI respectent
  `std.Log` (info/warn) et `--json`. v1.1 : hook `clot.Observer` (service Noop par défaut).
- **Compatibilité** : pré-1.0 → tiers d'API (`stable`: entités, loaders, format migration, codes de sortie ;
  `experimental`: `--json`, `doctor`, `snapshot`). Toute rupture = bump mineur + "migration guide" + `clot
  verify` qui détecte le décalage de lock. Les attributs inconnus = erreur de compilation (jamais ignorés).
- **Postgres** : pleinement supporté par le design, **dev-only** jusqu'à l'audit crypto/TLS de Blood
  (avertissement README : `sql.pg` hérite de `pkg/pg`, crypto non auditée). Le cœur prod v1.0 = SQLite.

---

## 7. Tests, propriétés, gates

Conventions Blood : `*_tests.blood` sibling ; `provide { std.sys.Clock.Fixed, sql.sqlite.Memory, … }`.

| Niveau | Contenu | Outil |
|---|---|---|
| Unit | `clot.now_ms`, catalog hash, props du diff | `blood test -k` |
| Golden | pour chaque scénario de migration : `plan.json` (steps + problems) comparé à la fixture | `std.test.assert_eq` |
| Intégration SQLite | CRUD + timestamps + version + soft-delete + pagination + upsert + loaders | `sql.sqlite.Memory` |
| Compte de requêtes | `provide { …, sql.QueryBudget(N) }` dans chaque test de loader/crud | natif |
| Property (`pkg/verify`) | (P1) `apply(replay, generated) == model catalog` ; (P2) `plan(model, replay(model)) == vide` ; (P3) `len(load(R, parents)) == len(parents)` ; (P4) `patch` aléatoire ⇒ résultat == espérance ; (P5) un `Problem` ⇒ aucun `Step` destructif | `verify.property(seed:, trials:)` |
| Fuzz différentiel | schémas aléatoires, comparaison avec `sqlite3` CLI (port bloodborm `fuzz/fuzz.py`) ≥ 3 000 cas | CI nocturne |
| Stress | 10k parents / 5 relations, concurrence 4 tasks, Busy/rollback ; memory budget via `@budget` | bench |

**Gates obligatoires (bloquants pour tout merge)** :

- `G1` `blood check` et `blood lint pkg/clot pkg/clot.cli` zéro warning.
- `G2` `blood test pkg/clot pkg/clot.cli` 100 % vert.
- `G3` goldens de migration (≥ 40 scénarios) identiques au byte près.
- `G4` aucune occurrence de `DROP`, `RENAME`, `TRUNCATE`, `DELETE` dans le SQL généré par `generate` hors marqueur.
- `G5` `rg "sql\.internal\." pkg/clot` = 0 (on n'utilise que l'API publique).
- `G6` pour chaque loader : test `QueryBudget` (1 req/relation, 2 pour M2M, 0 si parents vides).
- `G7` pbt `verify.property` verts (≥ 200 trials).
- `G8` README compilé en tests (les exemples du README sont des tests).
- `G9` bench : diff 3 tables ≤ 10 ms ; 100 tables ≤ 40 ms (médiane, release, réf bloodborm 21 ms).
- `G10` CI 0.0.21 pinné (`toolchain: "0.0.21"` dans `workspace.blood`).

---

## 8. Benchmarks & budget de performance

| Scénario | Budget | Mesure |
|---|---|---|
| `clot plan` (3 entités, SQLite mémoire) | ≤ 10 ms | médiane de 20 |
| `clot plan` (100 tables) | ≤ 40 ms | idem bloodborm bench |
| `User.create` | ≤ 1,3× le SQL spatter équivalent | microbench `–O3` |
| `UserRels.load(1000 users)` | 1 requête, ≤ 1,5× la requête manuelle | count + temps |
| Taille du code généré par entité | ≤ 250 lignes / entité | token count |
| Allocation par `find` | 0 allocation de `String` en dehors du décode | `@budget` |

---

## 9. DX agent

- `skills/clot/SKILL.md` : 8 recettes copiables (entity, migrate, relations, pagination, tx, tests, erreurs,
  migration destructrice). Format aligné sur `skills/blood/SKILL.md`.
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
   pin de tag + `spatter_dep` isolée dans `pkg/clot/deps.blood`.
2. **ADR-02 — Pas d'ActiveRecord.** Pas d'état mutable attaché aux structs, pas de `save()`. Les opérations
   sont des fonctions sur l'entité qui prennent/vivent des valeurs Blood.
3. **ADR-03 — Relations en type compagnon (`@derive(clot.Relations)`).** Aucun champ virtuel dans le struct
   d'entité (qui doit rester un `sql.Row` exact), aucun lazy. Le type cible vient du type du champ ; `parent` est
   une chaîne résolue par le compiler (pas de lookup schéma).
4. **ADR-04 — Migrations par introspections croisées + shadow DB.** Pas de parsing de DDL, pas de snapshot
   obligatoire. `schema.lock.json` optionnel pour les revues humaines CI.
5. **ADR-05 — Ledger = `sql.migrate`.** Pas un ledger à nous : checksum SHA-256, ordre, `MigrationMismatch` déjà là.
6. **ADR-06 — Pas de `DROP`/`RENAME` générés.** Un changement destructif est un `Problem` ; le développeur écrit
   la migration, et le marqueur + flag rendent l'action explicite.
7. **ADR-07 — `fails { sql.Error }` direct.** Aucun wrapper lossy : l'utilisateur garde `NotFound`,
   `UniqueViolation`, `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`. `clot.Error` pour `Conflict` et les
   erreurs d'outillage.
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
| API spatter mouvante (commit quotidien) | pin par tag, CI nuitée sur `main` pour détecter la casse, `deps.blood` wrapper |
| `LIMIT` par parent non portable pour `has_many` | tri/limit CRUOR-side v1.0, `LATERAL`/fenêtres v1.1 |
| `bsqlite` ne gère pas tous les DDL en introspection | catalog via `PRAGMA` supporté ; testé par fuzz |
| `sql.pg` crypto non auditée | v1.0 prod = SQLite, PG dev-only flaggé partout |
| dérive `has_many` + types génériques Blood | aucun générique dans le code émis (verifié spatter) ; fallback fonction libre |
| Refined types dans les colonnes | `sql.Row` les refuse (`meta_reject_refined`) → **NEEDS PKG CHANGE** ; v1 : newtype + `FromVal/ToVal` |
| `{T}.New` : forme exacte des champs optionnels/défaut quand `timestamps: true` doit surcharger `created_at`/`updated_at` | **ASSUMPTION** — à confirmer en WP-1.1 (spatter émet `New` avec défauts) ; fallback : le code émis construit les cellules via `spatter.InsetRow`/`to_insert_cells` au lieu du struct update `..new` |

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

- `anomalyco/blood` @ `20743377` (0.0.21) : `pkg/sql` (33 500 l.), docs, `skills/blood`, `pkg/verify`.
- `rvcas/spatter` @ `b8f8e088` (3 ★, poussé le 23/12/2026) : 9 376 l. dans `src/`, compile sur 0.0.21 après `blood pkg update`.
- `pabloprx/bloodborm` @ HEAD (2 ★) : 21 ms / 100 tables, 3 000 fuzz, `plan/generate/migrate/check`.
- `neiii/awesome-blood` : aucun autre ORM/query builder Blood.
- Concurrents : Diesel, SQLx, SeaORM, Rbatis, Prisma 7/8, Drizzle, Kysely, TypeORM, Ent, sqlc, GORM, Ecto,
  Django ORM, Hibernate/JPA, EF Core (matrix et fiches détaillées dans `REPORT.md`).
- Cleanup : clones supprimés après extraction ; gitignored hors `/tmp/blood-orm-research-20261224-v2`.
