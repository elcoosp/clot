<h1><img src="docs/public/favicon.svg" alt="" width="32" height="32" align="absmiddle" /> Spatter</h1>

Typed SQL query builder for [Blood](https://blood-lang.org), built over Blood's `sql` service.

Define tables once with a dialect derive, then write queries in one dialect-generic API — with typed columns, `.{ ... }` inserts and patches, typed projections, and compile-time dialect checks.

**[Documentation](https://spatter.rvcas.dev)**

## Install

```sh
blood pkg add github:rvcas/spatter --branch main --caps Clock
blood pkg lock
```

Pair with a Blood `sql` driver (`sql.pg` or `sql.sqlite`), or test directly with Blood's built-in `sql.Recorder` / `sql.sqlite.Memory`.

## Example

```blood
@derive(spatter.pg.Table, Eq, Show)
@spatter.pg.Table(name: "users", schema: "app")
pub struct User {
    @spatter.pg.Table(pk: true, serial: true)
    pub id: i64,
    @spatter.pg.Table(unique: true, col_type: "varchar(255)")
    pub email: str,
    pub bio: Option<str>,
    @spatter.pg.Table(default_sql: "0")
    pub views: i64,
}

@derive(spatter.Projection, Eq, Show)
pub struct UserCard {
    pub email: str,
    pub views: i64,
}

let u = User.cols()

// Insert (serial, nullable, and defaulted fields can be omitted)
let saved = User.insert()
    .values(.{ email: "ada@acme.com" })
    .returning_one()?

// Update with a typed patch + SQL expression
let _ = User.update()
    .set(.{ bio: .Clear })
    .set_expr(u.views, u.views.add_i64(1))
    .filter(u.id.eq(saved.id))
    .exec()?

// Select with fluent operators and .first() (auto LIMIT 1)
let top = User.select()
    .filter(u.views.gte(1).and(u.email.ilike("%@acme.com")))
    .order(u.views.desc_nulls_last())
    .first()?

// Custom projection with compile-time field & type checking
let cards = UserCard.select(.{
    email: u.email.lower().pick(),
    views: u.views.pick(),
})
    .from(User.table())
    .all()?
```

## Supported Databases

| Database | Module | Highlights |
|---|---|---|
| **PostgreSQL** | `spatter.pg` | `$1` placeholders, schemas, `RETURNING`, `ON CONFLICT`, `DISTINCT ON`, `ILIKE`, `JSONB`, regex, `FOR UPDATE` |
| **MySQL** | `spatter.mysql` | Backticks, `?` placeholders, `INSERT IGNORE`, `ON DUPLICATE KEY UPDATE`, InnoDB foreign keys, `FOR UPDATE` |
| **SQLite** | `spatter.sqlite` | SQLite 3.35+ `STRICT`, `WITHOUT ROWID`, `AUTOINCREMENT`, `RETURNING`, `ON CONFLICT`, `INSERT OR IGNORE/REPLACE` |

Unsupported clauses for a dialect (such as `RETURNING` on MySQL or `FOR UPDATE` on SQLite) are rejected at compile time. See the full [capability matrix](https://spatter.rvcas.dev/databases/capabilities/).

## Development

```sh
blood check
blood lint src/
blood test
```

Docs live in [`docs/`](docs/) (Astro + Nimbus):

```sh
cd docs && pnpm install && pnpm dev
```

## License

MIT
