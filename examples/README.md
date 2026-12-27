# examples

- `bloodbank-shared/`, `bloodbank-bloody/`, `bloodbank-hyper/`, `bloodbank-web/`, `bloodbank-deploy/`:
  the Blood Bank demo — one shared clot data layer (donors, blood units, patients, transfusions)
  exposed through two Blood web frameworks (bloodyapi and hyper-blood, both on the same Blood
  0.0.25 workspace), one shared BloodX single-page frontend, and Vercel deployment prototype.
  Overview: [`bloodbank/README.md`](bloodbank/README.md).
- `blog/`: end-to-end example — entities `User` (timestamps, version, soft delete, upsert),
  `Post` (FK `author_id`, unique slug), `Tag` and join table `PostTag`; relations `UserRels`
  (`has_many posts`) and `PostRels` (`belongs_to author`, `many_to_many tags`); generated migrations
  in `migrations/0001_init.sql`; embedded CLI; in-memory SQLite tests (`src/blog_tests.blood`).
- `inventory/`: production example — `Product` (timestamps, `version: true`, `conflict: "sku"`,
  soft delete through `@derive(clot.SoftDelete)`, unique sku, `price`/`stock` i64), `Warehouse`,
  `StockMove` (FK `product_id`, `warehouse_id`, `qty`) and `ProductRels` (`has_many stock_moves`).
  Business operations: `adjust_stock(tx, product_id, delta)` (SQL transaction: read, `Product.patch_at`
  with version ⇒ `Conflict` if concurrent, insert the `StockMove`, rollback on negative stock),
  `list_products(after, limit)` (keyset pagination via `Product.page`), `retire(sku)` (soft delete + `alive()`),
  `history(product_id)`. Migrations in `migrations/0001_init.sql`; embedded CLI; in-memory SQLite tests
  (`src/inventory_tests.blood`: full scenario + `QueryBudget`).
- `ci/`: pipeline example — minimal `ci` package (entity `Build`, `main()` calling `clot.cli.run`)
  and GitHub Actions workflow `.github/workflows/clot.yml` that checks migration drift
  (`generate` into a temporary directory + `diff`), then `verify`, `migrate --db ci.db` and `check --db ci.db`.

## Running `blog`

From the repository root (toolchain 0.0.21):

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test examples/blog                  # 7 tests: CRUD, upsert, soft delete, version, relations, tx, CLI
blood run blog.main -- --help             # embedded CLI help
```

From `examples/blog` (`migrations/`, `app.db`, `migrations.gen.blood` paths are relative):

```sh
blood run blog.main -- plan
blood run blog.main -- generate init
blood run blog.main -- migrate --db app.db
blood run blog.main -- check --db app.db
blood run blog.main -- verify
```

`src/blog.blood` exposes `tables()` (migration source of truth) and `main()` which calls
`clot.cli.run(tables().view_of(), std.os.args())`. `migrations/0001_init.sql` is the result of
`generate init` on that schema.

## Running `inventory`

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test examples/inventory             # 2 tests: full scenario, QueryBudget
blood run inventory.main -- --help        # embedded CLI help
```

From `examples/inventory`:

```sh
blood run inventory.main -- plan
blood run inventory.main -- generate init
blood run inventory.main -- migrate --db inventory.db
blood run inventory.main -- check --db inventory.db
blood run inventory.main -- verify
```

`adjust_stock` attributes movements to the default warehouse (`warehouses.id = 1`). A failure inside
`sql.tx()` (negative stock, `Conflict` on a stale version) cancels the movement and the stock update.

## Running `ci`

The workflow `.github/workflows/clot.yml` runs, from `examples/ci`:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood run ci.main -- generate init --dir /tmp/clot-migrations --gen /tmp/clot-migrations/migrations.gen.blood
diff -u migrations/0001_init.sql /tmp/clot-migrations/0001_init.sql   # zero drift
blood run ci.main -- verify
blood run ci.main -- migrate --db ci.db
blood run ci.main -- check --db ci.db
```

`examples/ci` deliberately has neither tests nor relations: it proves the embedded CLI is enough
to wire `generate`, `verify`, `migrate` and `check` into CI, without a standalone `clot` binary.
