# Cookbook clot — 12 recettes vérifiées

API réelle du dépôt (Blood 0.0.21, SQLite). Chaque recette indique le fichier source de l'exemple
vérifié. Les extraits sont des fragments de corps de fonction : ajoute `needs { … } fails { … }`
selon l'opération et le contexte (voir `docs/contracts.md`).

Sources de référence : `examples/blog/` (users, posts, tags, relations, soft delete, version),
`examples/inventory/` (stock, transactions, pagination, soft delete, `QueryBudget`),
`pkg/clot/derive/*_tests.blood` (tests unitaires du derive), `pkg/clot.cli/README.md` (CLI).

## 1. Définir une entité + variantes de types

Entité minimale (`@clot.Entity()` nu : ni timestamps, ni version, ni soft delete) :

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

Variante complète : timestamps + version + cible d'upsert + soft delete.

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

Variantes de types et attributs vérifiées :

- `str`, `i64`, `bool` : colonnes `NOT NULL` ; `Option<str>` / `Option<i64>` : colonnes nulles.
- `@spatter.sqlite.Table(default_sql: "0")` : défaut SQL littéral ; un `0` sans défaut reste requis
  dans `T.ClotNew`.
- `timestamps: true` exige `created_at: i64` et `updated_at: i64`.
- `version: true` exige `version: i64` et active le compare-and-swap (`save`, `patch_at`).
- `conflict: "email"` désigne la colonne unique cible de `upsert` (déduite des `unique` sinon).
- `@derive(clot.SoftDelete)` + `@clot.SoftDelete()` exigent `deleted_at: Option<i64>`.
- Une table de jointure se dérive sans `clot.Entity` : `@derive(spatter.sqlite.Table, Copy, Eq, Show)`
  et s'expose au CLI via `PostTag.create_table_sql()`.

Sources : `examples/blog/src/blog.blood` (`Tag`, `PostTag`, `User`), `pkg/clot/derive/entity_tests.blood`
(`WpUser`, `WpDoc`, `WpNote`), `examples/blog/src/blog.blood` (`Post` : `unique`, `references`, `default_sql`).

## 2. Migration initiale + check CI

Câblage : `tables()` est la source de vérité du schéma ; `main()` appelle le CLI embarqué.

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

Enchaînement local (depuis le dossier de l'application) :

```sh
blood run blog.main -- plan
blood run blog.main -- generate init
blood run blog.main -- verify
blood run blog.main -- migrate --db app.db
blood run blog.main -- check --db app.db
```

- `plan` liste les `CREATE TABLE` à émettre (`steps: N, problems: 0`, exit 0).
- `generate init` écrit `migrations/0001_init.sql` (en-tête `-- clot: generated`) et régénère
  `migrations.gen.blood` (module `app.migrations_gen`).
- `verify` sort `ok: migrations valides` (exit 0).
- `migrate --db app.db` applique le ledger `schema_migrations` et affiche `migrations appliquées: N`.
- `check --db app.db` compare modèle, rejeu des migrations et base vivante ; sortie
  `ok: base, migrations et modèle sont synchronisés` (exit 0) ou drift/problème (exit 1).

En CI, les mêmes commandes sont rejouées par `.github/workflows/clot.yml` (exemple `examples/ci`) :
`generate` dans un dossier temporaire, `diff` du SQL généré, puis `verify`, `migrate --db ci.db`,
`check --db ci.db`.

Sources : `examples/blog/src/blog.blood`, `examples/ci/src/ci.blood`, `examples/ci/migrations/0001_init.sql`,
`examples/ci/migrations.gen.blood`, `pkg/clot.cli/README.md`, `pkg/clot.cli/cli_tests.blood`.

## 3. CRUD complet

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

Points clés : `create` remplit les timestamps et `version = 0` ; `.Set(x)` patche un champ ;
`save(row)` fait un CAS sur la version portée par `row` (et renvoie la ligne relue) ; `destroy(id)`
est le `DELETE` réel (à ne pas confondre avec `soft_delete`). `T.update()` et `T.delete()` restent
les builders `spatter`. Pas d'accesseur par champ unique : utiliser
`T.query().filter(T.cols().email.eq(x)).opt()?`.

Sources : `examples/blog/src/blog_tests.blood` (`create`, `find`, `find_or_fail`, `patch`, `save`,
`create_many`, `destroy`), `pkg/clot/derive/entity_tests.blood` (`exists`, `create_many`, `patch`),
`examples/inventory/src/inventory.blood` (`retire` : `query().filter(...).opt()?`).

## 4. Filtre typé / recherche via spatter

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

Les colonnes typées viennent de `T.cols()` : `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `like`, `not_like`,
`in_array`, `not_in_array`, `between`, `is_null`, `is_not_null`, `eq_some` (colonnes `Option<T>`) ;
les combinateurs `and`, `or`, `not` s'enchaînent sur `Expr`. `T.query()` renvoie un `spatter.Select` :
`.filter`, `.order(T.cols().id.desc())`, `.limit(n)`, `.offset(n)`, `.group_by`, `.having`, `.all()?`,
`.opt()?`, `.one()?`, `.first()?`. `ilike` et les opérateurs JSONB/regex sont gated par dialecte
(PostgreSQL uniquement ; SQLite ne les expose pas).

Sources : `examples/inventory/src/inventory.blood` (`history`, `retire`),
`examples/blog/src/blog_tests.blood`, `pkg/clot/derive/entity_tests.blood`, et l'API `spatter`
(commit `b8f8e088`, `src/expr.blood` et `src/select.blood`) ; l'extrait `like`/`in_array` a été compilé
et exécuté sur `examples/blog` pendant la rédaction.

## 5. Relations has_many / belongs_to / many_to_many + compter les requêtes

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

Chargement explicite et budget de requêtes :

```blood
let users = provide { sql.QueryBudget(1u64) } {
    UserRels.load([ada.clone(), bob.clone()])?
}
assert users[0].rels.posts.len() == 2u64

// 1 requête belongs_to + 2 requêtes many_to_many = 3
let posts = provide { sql.QueryBudget(3u64) } {
    PostRels.load([p1.clone(), p2.clone(), p3.clone()])?
}
assert posts[0].rels.author is .Some { value: a } && a.name == "Ada"
assert posts[0].rels.tags.len() == 2u64
```

Règles : `has_many`/`has_one`/`belongs_to` = 1 requête, `many_to_many` = 2 ; aucun chargement si
`parents` est vide ; chunk de 500 parents par requête `IN (...)` ; `limit: N` sur `has_many` s'applique
côté Rust après le fetch. Le champ sentinelle `_parent: Option<Parent> = .None` est obligatoire ; les
cibles `belongs_to`/`many_to_many` doivent dériver `clot.Entity`. Aucun lazy loading : ce que
`R.load` ne charge pas n'existe pas dans le résultat.

Sources : `examples/blog/src/blog.blood` (`UserRels`, `PostRels`),
`examples/blog/src/blog_tests.blood` (budgets 1 et 3), `pkg/clot/derive/relations_tests.blood`
(`has_one`, chunk 500, budget 0 pour `parents` vide).

## 6. Pagination keyset

```blood
let page1 = Product.page(.None, 2u64)?
// page1.items : Vec<Product> ; page1.next_after : Option<i64>
let page2 = Product.page(page1.next_after, 2u64)?
let page3 = Product.page(page2.next_after, 2u64)?
assert page3.next_after is .None
```

`T.page(after, limit)` trie par clé primaire croissante et fait `WHERE pk > after LIMIT limit + 1` :
`next_after` vaut `Some(pk_du_dernier_item)` s'il reste des lignes, `None` sinon.

Sources : `examples/inventory/src/inventory.blood` (`list_products`),
`examples/inventory/src/inventory_tests.blood` (pages 1–3), `pkg/clot/derive/entity_tests.blood`
(`page keyset sur la PK`).

## 7. Version optimiste + gestion Conflict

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

`patch_at(id, expected_version, patch)` : `WHERE pk = ? AND version = ?`, `SET version = version + 1` ;
0 ligne ⇒ `clot.Error.Conflict { expected, actual }` ; ligne absente ⇒ `sql.Error.NotFound`.
`save(row)` fait le même CAS avec `row.version` et rafraîchit `updated_at` si `timestamps: true`.
Le pattern transactionnel « lire la version, refuser si règle métier, écrire en CAS » est dans
`adjust_stock` (`Product.find_or_fail_in` + `Product.patch_at_in`).

Sources : `examples/blog/src/blog_tests.blood` (`version optimiste, Conflict`),
`pkg/clot/derive/entity_version_tests.blood` (`save` et `patch_at` CAS, `NotFound`, `updated_at`),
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

`soft_delete` pose `deleted_at = now_ms()` seulement si la colonne est nulle ; `alive()` est une
expression de filtre, rien n'est filtré automatiquement (`find(id)` renvoie toujours la ligne
supprimée). Les variantes transactionnelles sont `soft_delete_in(tx, id)` et `restore_in(tx, id)`.
Sans `@derive(clot.SoftDelete)`, ces fonctions n'existent pas ; `soft_delete: true` sur
`@clot.Entity(...)` est refusé à la compilation.

Sources : `examples/blog/src/blog_tests.blood` (`soft delete, alive() et restore`),
`examples/inventory/src/inventory.blood` (`retire`), `examples/inventory/src/inventory_tests.blood`,
`pkg/clot/derive/entity_tests.blood` (`WpNote`), `docs/contracts.md`.

## 9. Upsert par clé unique

```blood
@clot.Entity(timestamps: true, version: true, conflict: "sku")
// … Product : sku unique

let first = Product.upsert(.{ sku: "SKU-1", name: "Clou", price: 10i64, stock: 10i64 })?
let second = Product.upsert(.{ sku: "SKU-1", name: "Clou 2", price: 12i64, stock: 8i64 })?
assert second.id == first.id
```

La cible de conflit est la colonne `unique` (ou `conflict: "email"` comme sur `User`) ; le payload est
un `T.ClotNew` (tous les champs non-timestamp). `ON CONFLICT (cible) DO UPDATE` conserve `created_at`
et rafraîchit `updated_at`. Sans cible de conflit déductible, l'appel échoue `sql.Error.Usage`.

Sources : `examples/blog/src/blog_tests.blood` (`upsert sur email unique`),
`examples/inventory/src/inventory.blood` (`@clot.Entity(conflict: "sku")`),
`pkg/clot/derive/entity_upsert_tests.blood` (`upsert`, `upsert_in`, `Usage` sans cible).

## 10. Transaction + `_in(tx)` + retry Busy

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

Les variantes `_in(tx, …)` existent pour `find`, `find_or_fail`, `exists`, `create`, `create_many`,
`patch`, `patch_at`, `save`, `upsert`, `destroy`, `page`, `soft_delete`, `restore`. Alternative :
`provide { sql.InTx(tx.id()) } { User.create(…) }`. Un `fail`/`?` dans `sql.tx()` rollback ; la sortie
normale commit. Pour absorber la contention SQLite/PostgreSQL (`Busy`/`Timeout`), utiliser
`sql.tx_retry_write(attempts, body)` (ou `sql.tx_retry`) :

```blood
let u = sql.tx_retry_write(5u64, |mut tx: sql.Tx| -> Result<User, sql.Error> {
    try User.create_in(tx, .{ email: "ada@acme.dev", name: "Ada" })
})?
```

Sources : `examples/inventory/src/inventory.blood` (`adjust_stock`),
`examples/inventory/src/inventory_tests.blood` (`tx_adjust` + rollback `InsufficientStock`),
`pkg/clot/derive/entity_tx_tests.blood` (`create_in`, `patch_in`, rollback, `InTx`),
`sql` v0.0.21 `retry.blood` (`tx_retry`, `tx_retry_write`, `is_retryable`) ; l'extrait `tx_retry_write`
a été compilé et exécuté sur `examples/blog` pendant la rédaction.

## 11. Test en mémoire + `QueryBudget`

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

`std.sys.Clock.Fixed` + `sql.sqlite.Memory` isolent chaque test ; `clot.test.install` exécute les
`create_sql` d'une liste `[clot.Table]` (`tables().view_of()`). Pour utiliser `clot.test`, ajouter le
`test_deps: [Dep { name: "clot.test", caps: [.Clock] }]` dans `package.blood` (voir
`examples/inventory/package.blood`). `sql.QueryBudget(N)` facture chaque statement et échoue
`sql.Error.Usage` au dépassement ; `clot.test.assert_queries(N)` vérifie le compte exact. Le budget
pour les relations est 1 par relation (2 pour many_to_many, 0 si `parents` vide).

CLI en test : `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture } { clot.cli.run(tables().view_of(), args) }`,
sortie lue via `std.sys.Stdio.Capture.stdout_text()?`.

Sources : `pkg/clot.test/test.blood` (`install`, `queries_used`, `assert_queries`),
`examples/inventory/src/inventory_tests.blood` (`QueryBudget` sur pagination, loader, historique, tx),
`examples/inventory/package.blood`, `examples/blog/src/blog_tests.blood` (CLI sous `MemFs`).

## 12. Échappatoire SQL/spatter et projection custom

Projection typée : un DTO `@derive(spatter.Projection, Eq, Show)` avec `.pick()`.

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

Pour une requête qui ne rentre pas dans les builders spatter, le paquet `sql` reste accessible ; les
paramètres passent par `sql.int` / `sql.text` et les erreurs restent `sql.Error` :

```blood
let affected: i64 = sql.exec("UPDATE posts SET views = views + ? WHERE id = ?",
    [sql.int(1i64), sql.int(p.id)])?
let total: i64 = sql.scalar("SELECT COUNT(*) FROM posts", [])?
```

Charger un `T` par clé depuis l'échappatoire : `sql.query_opt<T>("SELECT … FROM posts WHERE id = ?", [sql.int(id)])?`
(retourne `Option<T>` ; `sql.query_as<T>` pour une liste). L'échappatoire ne remplace pas les migrations :
le DDL généré reste la seule source de vérité du schéma.

Sources : `spatter` commit `b8f8e088` (`src/projection.blood`, `src/projection_tests.blood`) ;
`sql` v0.0.21 (`db.blood` : `exec`, `scalar`, `query_as`, `query_opt` ; `value.blood` : `int`, `text`) ;
`examples/blog/src/blog_tests.blood` (`sql.exec`) ; les deux extraits ont été compilés et exécutés sur
`examples/blog` pendant la rédaction.

## 13. Entités PostgreSQL (dialecte `"pg"`, dev-only)

Le runtime clot est paramétré par le dialecte : déclarer `dialect: "pg"` sur les attributs clot en plus du
`@derive(spatter.pg.Table)`. Les fonctions générées sont identiques (mêmes noms, mêmes signatures) et
émettent du SQL PostgreSQL (placeholders `$1`, `$2`, … et identifiants quotés `"table"."colonne"`).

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

Même code appelant qu'en SQLite : `Article.create(.{ … })`, `Article.find(id)`, `Article.patch(id, …)`,
`Article.save(row)` (CAS version), `Article.patch_at`, `Article.destroy(id)`, `Article.page(...)`,
`Article.soft_delete(id)` / `Article.alive()` / `Article.restore(id)`, `Article.upsert(...)`,
`ArticleRels.load(parents)`. Le DDL vient de `Article.create_table_sql()` (ou
`clot.TableDef.create_sql<Article>()`), exécutable via `sql.exec(...)`.

Validé sans serveur avec `sql.Recorder(sql.Dialect.Postgres)` (`pkg/clot/derive/entity_pg_tests.blood`) et
optionnellement contre un vrai PostgreSQL via `PG_URL`.

> **Dev-only** : le *moteur* PostgreSQL de clot (entités comme migrations/introspection) n'est pas audité
> (crypto/TLS Blood) ; le cœur production reste SQLite. `docs/contracts.md` documente la clé `dialect`.
