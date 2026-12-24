# examples

- `blog/` : exemple de bout en bout — entités `User` (timestamps, version, soft delete, upsert),
  `Post` (FK `author_id`, slug unique), `Tag` et jointure `PostTag` ; relations `UserRels`
  (`has_many posts`) et `PostRels` (`belongs_to author`, `many_to_many tags`) ; migrations générées
  dans `migrations/0001_init.sql` ; CLI embarqué ; tests SQLite mémoire (`src/blog_tests.blood`).
- `inventory/` (cible) : version optimiste, soft delete, pagination keyset.
- `ci/` (cible) : workflow `clot migrate && clot check && clot verify`.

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
