# clot

`v0.3.0` · `pré-alpha` · `Blood 0.0.21` · `SQLite`

**ORM Blood posé sur [`spatter`](https://github.com/rvcas/spatter) et le paquet `sql`.**

Le struct est le schéma. Les migrations ne suppriment jamais. La requête est typée.
La référence exécutable est [`examples/blog`](examples/blog) (entités, relations, CLI, tests SQLite mémoire).

> **Statut v0.3.0 — pré-alpha (2026-12-24)** : entités, version optimiste, soft delete, pagination, upsert,
> transactions, relations, migrations SQLite + CLI, harnais de test, pbt, fuzz de convergence et bench sont
> livrés et couverts par les tests. Cible d'exécution : **SQLite** (`sql.sqlite`) ; l'introspection
> PostgreSQL existe (tests `sql.Recorder` + intégration réelle gated `PG_URL`) mais reste dev-only et non auditée.
> Spécification : [`docs/spec.md`](docs/spec.md) · contrats : [`docs/contracts.md`](docs/contracts.md) ·
> roadmap : [`docs/roadmap.md`](docs/roadmap.md) · état par composant : [`docs/status.md`](docs/status.md) ·
> journal : [`CHANGELOG.md`](CHANGELOG.md) · recettes agent : [`skills/clot/SKILL.md`](skills/clot/SKILL.md) ·
> guide pas-à-pas : [`docs/usage.md`](docs/usage.md) · cookbook (12 recettes vérifiées) : [`docs/cookbook.md`](docs/cookbook.md) ·
> architecture : [`docs/architecture.md`](docs/architecture.md) · contribuer : [`docs/contributing.md`](docs/contributing.md).

## Ce que clot apporte

- `@derive(clot.Entity)` : `query`, `find`, `find_or_fail`, `exists`, `create`, `create_many`, `save`,
  `patch`, `patch_at`, `upsert`, `destroy`, `page`, `TableDef`, et les variantes `_in(tx, …)`.
  **timestamps** et **version optimiste (CAS)** sont des opt-ins de `@clot.Entity(...)`.
- `@derive(clot.SoftDelete)` : ajoute `alive`, `soft_delete`, `restore` et leurs variantes `_in(tx, …)`
  (exige `deleted_at: Option<i64>`). Sans ce derive, ces fonctions n'existent pas.
- `@derive(clot.Relations)` : `R.load(parents)` pour `has_many`, `has_one`, `belongs_to`, `many_to_many` ;
  1 requête par relation (2 pour M2M), jamais de N+1 ni de lazy loading.
- Migrations (`clot.migrate` + `clot.cli`) : diff modèle × cible, `migrations/NNNN_name.sql`,
  module généré, `verify`, code de sortie 0/1/2. **Jamais de `DROP`/`RENAME` généré.**
- `clot.test` : harnais SQLite mémoire (`install`, `assert_queries`) et budget `sql.QueryBudget`.

À savoir :

- `T.update()` et `T.delete()` restent les builders de `spatter` ; clot émet `T.save(row)` (CAS) et
  `T.destroy(id)`.
- Les payloads d'écriture sont `T.ClotNew` et `T.ClotPatch` (les littéraux `.{ … }` s'écrivent pareil).
- Pas d'accesseur par champ unique : `T.query().filter(T.cols().email.eq(x)).opt()?`.
- `@derive(clot.Relations)` exige le champ sentinelle `_parent: Option<Parent> = .None`.
- `clot.SoftDelete` ne filtre rien automatiquement : ajouter `.filter(T.alive())`.
- Le CLI est une bibliothèque : `clot.cli.run(tables, argv) -> u8`, appelée depuis le `main` de l'app.

## Exemple minimal compilable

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

CRUD et relations :

```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?       // stamps + version = 0
let u = User.patch_at(u.id, 0i64, .{ name: .Set("Ada L.") })?        // CAS, version = 1
let u = User.save(u)?                                                // CAS sur sa version courante
let u = User.patch(u.id, .{ name: .Set("Ada") })?                    // last-write-wins

User.soft_delete(u.id)?                                              // SET deleted_at = now
let alive = User.query().filter(User.alive()).all()?
User.restore(u.id)?

let page = User.page(.None, 20u64)?                                  // keyset sur la PK
let up = User.upsert(.{ email: "ada@acme.dev", name: "Ada" })?       // cible : email unique

let with_posts = UserRels.load([u.clone()])?                         // 1 SELECT sur posts
assert with_posts[0].rels.posts.len() >= 0u64
```

Test SQLite mémoire :

```blood
test "user" {
    provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
        let _ = sql.exec(User.create_table_sql(), [])?
        let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?
        assert User.find_or_fail(u.id)?.name == "Ada"
    }
}
```

## Migrations (CLI embarqué)

```sh
blood run app.main -- plan
blood run app.main -- generate init
blood run app.main -- migrate --db app.db
blood run app.main -- check --db app.db
blood run app.main -- verify
```

`plan`, `generate`, `migrate`, `check`, `verify`, `snapshot`, `doctor` — exit **0** ok, **1** bloqué / drift,
**2** usage. Un changement destructif se fait par une migration manuelle marquée
`-- clot: destructive (<raison>)` et appliquée avec `--allow-destructive`
(voir [`docs/migrations.md`](docs/migrations.md)).

## Ce que clot n'est pas

Pas un ActiveRecord (`row.save()`), pas de lazy loading, pas de dirty checking, pas d'identity map,
pas de cache 2e niveau, pas de down-migrations, pas de DSL propriétaire, pas de filtre automatique du
soft delete.

## Développement

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint pkg/clot pkg/clot.cli pkg/clot.test
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench
blood test pkg/clot -k P-              # propriétés verify.property
blood test pkg/clot -k convergence     # fuzz de convergence (24 seeds, ~46 s en dev)
./bench/run.sh                         # bench release, écrit bench/results.json
```

## État / roadmap

Le détail (work packages, gates, limites) est dans [`docs/roadmap.md`](docs/roadmap.md) et le tableau
par composant dans [`docs/status.md`](docs/status.md) ; l'historique est dans [`CHANGELOG.md`](CHANGELOG.md).

- Livré : `@derive(clot.Entity)` (CRUD, timestamps, version CAS, upsert, pagination, `_in(tx)`),
  `@derive(clot.SoftDelete)` (`alive`/`soft_delete`/`restore`), `@derive(clot.Relations)` (4 kinds + chunking),
  `clot.migrate` (catalogue direct par parse DDL, diff, fichiers, verify), `clot.LogQueries`,
  `clot.cli` (plan/generate/migrate/check/verify/snapshot/doctor/introspect, `--rename`), `clot.test`,
  `examples/blog`, `examples/inventory`, `examples/ci`, pbt `verify.property`, fuzz de convergence, bench et
  `introspect_pg` (Recorder + intégration réelle gated `PG_URL`).
- Non livré / partiel : PostgreSQL réel en CI (gated `PG_URL`, dev-only non audité), hook `clot.Observer`
  dédié, fuzz différentiel `sqlite3` (3 000 cas), goldens byte-à-byte dans `fixtures/`.
- Limites connues : helpers générés ciblant SQLite uniquement ; `soft_delete` ne filtre jamais
  automatiquement — voir [`CHANGELOG.md`](CHANGELOG.md) et [`docs/status.md`](docs/status.md).
