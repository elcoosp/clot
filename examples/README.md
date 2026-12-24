# examples

- `blog/` : exemple de bout en bout — entités `User` (timestamps, version, soft delete, upsert),
  `Post` (FK `author_id`, slug unique), `Tag` et jointure `PostTag` ; relations `UserRels`
  (`has_many posts`) et `PostRels` (`belongs_to author`, `many_to_many tags`) ; migrations générées
  dans `migrations/0001_init.sql` ; CLI embarqué ; tests SQLite mémoire (`src/blog_tests.blood`).
- `inventory/` : exemple production — `Product` (timestamps, `version: true`, `conflict: "sku"`,
  soft delete via `@derive(clot.SoftDelete)`, sku unique, `price`/`stock` i64), `Warehouse`,
  `StockMove` (FK `product_id`, `warehouse_id`, `qty`) et `ProductRels` (`has_many stock_moves`).
  Opérations métier : `adjust_stock(tx, product_id, delta)` (transaction SQL : lecture, `Product.patch_at`
  avec version ⇒ `Conflict` si concurrent, insertion du `StockMove`, rollback si stock négatif),
  `list_products(after, limit)` (pagination keyset via `Product.page`), `retire(sku)` (soft delete + `alive()`),
  `history(product_id)`. Migrations dans `migrations/0001_init.sql` ; CLI embarqué ; tests SQLite mémoire
  (`src/inventory_tests.blood` : scénario complet + `QueryBudget`).
- `ci/` : exemple de pipeline — package `ci` minimal (entité `Build`, `main()` appelant `clot.cli.run`)
  et workflow GitHub Actions `.github/workflows/clot.yml` qui vérifie la dérive des migrations
  (`generate` dans un dossier temporaire + `diff`), puis `verify`, `migrate --db ci.db` et `check --db ci.db`.

## Lancer `blog`

Depuis la racine du dépôt (toolchain 0.0.21) :

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test examples/blog                  # 7 tests : CRUD, upsert, soft delete, version, relations, tx, CLI
blood run blog.main -- --help             # aide du CLI embarqué
```

Depuis `examples/blog` (les chemins `migrations/`, `app.db`, `migrations.gen.blood` sont relatifs) :

```sh
blood run blog.main -- plan
blood run blog.main -- generate init
blood run blog.main -- migrate --db app.db
blood run blog.main -- check --db app.db
blood run blog.main -- verify
```

`src/blog.blood` expose `tables()` (source de vérité des migrations) et `main()` qui appelle
`clot.cli.run(tables().view_of(), std.os.args())`. `migrations/0001_init.sql` est le résultat de
`generate init` sur ce schéma.

## Lancer `inventory`

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test examples/inventory             # 2 tests : scénario complet, QueryBudget
blood run inventory.main -- --help        # aide du CLI embarqué
```

Depuis `examples/inventory` :

```sh
blood run inventory.main -- plan
blood run inventory.main -- generate init
blood run inventory.main -- migrate --db inventory.db
blood run inventory.main -- check --db inventory.db
blood run inventory.main -- verify
```

`adjust_stock` impute les mouvements au dépôt par défaut (`warehouses.id = 1`). Un échec dans
`sql.tx()` (stock négatif, `Conflict` sur version périmée) annule le mouvement et la mise à jour du stock.

## Lancer `ci`

Le workflow `.github/workflows/clot.yml` exécute, depuis `examples/ci` :

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood run ci.main -- generate init --dir /tmp/clot-migrations --gen /tmp/clot-migrations/migrations.gen.blood
diff -u migrations/0001_init.sql /tmp/clot-migrations/0001_init.sql   # zéro dérive
blood run ci.main -- verify
blood run ci.main -- migrate --db ci.db
blood run ci.main -- check --db ci.db
```

`examples/ci` ne contient volontairement ni tests ni relations : il prouve que le CLI embarqué suffit
à câbler `generate`, `verify`, `migrate` et `check` dans une CI, sans binaire `clot` autonome.
