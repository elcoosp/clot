# clot

**ORM Blood production-grade, posé sur [`spatter`](https://github.com/rvcas/spatter) et `pkg/sql`.**
Le struct est le schéma. La migration ne supprime jamais. La requête est typée.

> Statut : **M0 — fondations gelées**. La spécification définitive est dans [`docs/spec.md`](docs/spec.md),
> le plan de bataille dans [`docs/roadmap.md`](docs/roadmap.md), les signatures gelées dans
> [`docs/contracts.md`](docs/contracts.md).

## Ce que clot apporte (au-dessus de spatter)

- `@derive(clot.Entity)` : CRUD typé (`create`, `find`, `update`, `patch`, `upsert`, `delete`, `page`),
  **timestamps**, **version optimiste (CAS)**, **soft delete** explicite, variantes `_in(tx)`.
- `@derive(clot.Relations)` : loaders explicites `has_many` / `has_one` / `belongs_to` / `many_to_many`,
  **1 requête par relation** (2 pour M2M), jamais de lazy loading.
- `@derive(clot.migrate)` (CLI `clot`) : diff modèle × cible par introspection du moteur, **jamais de DROP
  ni de RENAME généré**, `migrations/NNNN_name.sql`, `migrations.gen.blood` embarqué, `schema.lock.json`,
  `verify`, exit codes 0/1/2.
- `clot.test` : harnais `sql.sqlite.Memory`, budget de requêtes (`sql.QueryBudget`).

## Ce que clot n'est pas

Pas un ActiveRecord (`user.save()`), pas de lazy loading, pas de dirty checking, pas d'identity map,
pas de cache 2e niveau, pas de down-migrations, pas de DSL propriétaire.

## Démarrage (cible v1.0)

```blood
@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true, soft_delete: true)
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0") pub created_at: i64,
    @spatter.sqlite.Table(default_sql: "0") pub updated_at: i64,
    @spatter.sqlite.Table(default_sql: "0") pub version: i64,
    pub deleted_at: Option<i64>,
}

pub fn tables() -> [clot.Table] { [clot.table<User>()] }
```

```sh
clot plan
clot generate init
clot migrate --db app.db
clot check --db app.db
```

## Développement

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint pkg/clot pkg/clot.cli pkg/clot.test
blood test pkg/clot pkg/clot.cli pkg/clot.test
```

Voir [`skills/clot/SKILL.md`](skills/clot/SKILL.md) pour les recettes agent.
