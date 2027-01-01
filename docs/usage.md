# clot usage guide — from zero to migration

Step-by-step walkthrough to create a Blood application with clot, generate its first migration and
verify it in CI. The CLI is a **library**: `clot.cli.run(tables, argv) -> u8`, called from
your application's `main`. Commands and options verified in `pkg/clot.cli/README.md` and
`pkg/clot.cli/args.blood`; outputs and codes verified in `pkg/clot.cli/cli_tests.blood` and on
`examples/blog`.

## 0. Prerequisites

Blood toolchain **0.0.25** (pinned in `workspace.blood`):

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

## 1. Create the application

An `app/` folder in the workspace (or add it to the `members` of `workspace.blood`):

`app/package.blood`

```blood
/// Application: entities + clot CLI entry point.
Package {
    name: "app"
    src: "src"
    entry: "app.main"
    caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty]
    test_caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty]
    deps: [
        Dep { name: "clot", caps: [.Clock] }
        Dep { name: "clot.cli", caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty] }
        Dep { name: "spatter", source: .Git { url: "https://github.com/rvcas/spatter", rev: "b8f8e0887ccedbe675e6743bdd0e703091c1d7c8" }, caps: [.Clock] }
        Dep { name: "sql", source: .Blood, caps: [.Clock] }
        Dep { name: "sql.sqlite", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty] }
    ]
}
```

`app/src/app.blood`

```blood
namespace app

@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true, conflict: "email")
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
}

pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
    ]
    list
}

pub fn main() -> u8 needs { std.sys.Host } {
    clot.cli.run(tables().view_of(), std.os.args())
}
```

All commands below run **from the application folder** (the paths
`migrations/`, `app.db`, `migrations.gen.blood` are relative to the current folder).
`blood run app.main -- <args>` passes `<args>` to `clot.cli.run`.

## 2. Plan: `plan`

```sh
blood run app.main -- plan
```

Output (exit **0**):

```text
steps: 1, problems: 0
  step [safe] users: CREATE TABLE IF NOT EXISTS "users" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "email" TEXT NOT NULL UNIQUE, "name" TEXT NOT NULL, "created_at" INTEGER NOT NULL DEFAULT 0, "updated_at" INTEGER NOT NULL DEFAULT 0, "version" INTEGER NOT NULL DEFAULT 0) STRICT
```

- `plan [--json] [--dir DIR] [--rename SPEC]...` compares the model (`tables()`) to the replay of
  `migrations/NNNN_*.sql`; it writes nothing. Default `--dir migrations`.
- `--json` produces `{"ok":true,"exit":0,"steps":[...],"problems":[]}`; each step carries `sql`,
  `destructive`, `table`.
- A blocking `Problem` (column missing from the model, type change, etc.) exits with **1**; a
  `plan` with no change prints `aucun changement` (exit 0); a destructive step is shown as
  `step [destructive] users: …`.
- An unknown option (for example `plan --db x`) exits with **2**:
  `clot: usage: plan [--json] [--dir DIR] [--rename SPEC]...` then `essayez: clot --help` (stderr).

## 3. Generate: `generate`

```sh
blood run app.main -- generate init
```

Output (exit **0**):

```text
wrote migrations/0001_init.sql
wrote migrations.gen.blood
```

- `generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...`; `NAME` must
  be `[a-z0-9_]+`. Version = `max + 1` (1 if the folder is empty), file
  `<dir>/NNNN_NAME.sql` never overwritten (header `-- clot: generated`).
- The Blood module `app.migrations_gen` is regenerated in `--gen` (default `migrations.gen.blood`)
  as a `Vec<sql.Migration>` literal (no `.Fs` access at runtime).
- Nothing is written if the plan contains a `Problem` (exit 1,
  `clot generate: blocking problems, no file written`) or if there is no step
  (`aucun changement`, exit 1).
- A destructive step is only written with `--allow-destructive` (otherwise exit 1,
  `clot generate: un step est destructif ; relancer avec --allow-destructive`, no file).

## 4. Verify files: `verify`

```sh
blood run app.main -- verify
```

Output (exit **0**):

```text
ok: migrations valides
```

`verify [--dir DIR] [--json]` checks the order, names, checksums and destructive markers
of the files (`clot.migrate.verify_files`). A violation exits with **1** along with the list of problems
(`problem <table>.<column> <Kind>: <message>`).

## 5. Apply: `migrate`

```sh
blood run app.main -- migrate --db app.db
```

Output (exit **0**):

```text
applied migrations: 1
```

- `migrate [--db PATH] [--dir DIR] [--dry-run] [--allow-destructive] [--json]` applies migrations via
  `sql.migrate` (ledger `schema_migrations`, forward-only). Defaults: `--db app.db`, `--dir migrations`.
- Running the command again is idempotent: `applied migrations: 0` (exit 0).
- `--dry-run` applies nothing and prints the migrations as JSON:
  `[{"version":1,"name":"init","up":"-- clot: generated\n…"}]`.
- If a file carries the destructive marker and `--allow-destructive` is absent: exit **1**,
  stderr `clot migrate: destructive migration present; rerun with --allow-destructive`.
- SQL failure (unreadable database, constraint): exit **1**, stderr `clot migrate: SQL failure on <path>: <error class>`.
- `--json` prints `{"applied":N}` on success (the dry-run output is unchanged).

## 6. Check in CI: `check`

```sh
blood run app.main -- check --db app.db
```

Output (exit **0**):

```text
ok: database, migrations and model are in sync
```

`check [--db PATH] [--dir DIR] [--json]` compares three states: the model (`tables()`), the replay of
migrations, the live database. On drift, a pending migration or a migration to generate, it
prints:

```text
drift: yes, pending migrations: no, migrations to generate: no
steps: 1, problems: 0
  step [safe] users: CREATE TABLE …
```

and exits with **1**. `--json` yields `{"ok":false,"exit":1,"steps":[...],"problems":[...]}`.

Useful companion commands:

- `blood run app.main -- snapshot --dir .` writes `schema.lock.json` (global + per-table SHA-256 hash,
  sorted by name), meant to be compared in PRs; output `wrote schema.lock.json` (exit 0).
- `blood run app.main -- doctor` shows version, toolchain, dialect, paths and table count:

  ```text
  clot 0.15.0
  toolchain: 0.0.25
  dialect: sqlite
  dir: migrations (present)
  db: app.db (absent)
  tables: 1
  ```

- `blood run app.main -- --help` (or `-h`) prints the full help and exits with **0**.

## 7. Exit codes

| Code | Meaning |
| --- | --- |
| **0** | ok (plan without problems, migration written/applied, verify/check green, `--help`) |
| **1** | blocked: migration `Problem`, drift, invalid file, unauthorized destructive step, SQL failure, unreadable database |
| **2** | usage: unknown command or option, missing value, extra argument, invalid `--rename`, `introspect` without `--db`/`--pg` or with both |

Usage and failure error messages go to **stderr**; reports (`plan`, JSON, `check`,
`verify`, `migrate`, `introspect`) go to **stdout**.

## 8. Renaming a column: `--rename` and `--allow-destructive`

`SPEC = <table>.<from>:<to>` (identifiers `[a-z_][a-z0-9_]*`), repeatable, accepted by `plan` and
`generate` only. Example: the database (or the replay) has `users.old_name`, the model has `name`.

```sh
# 1) declare the rename for the plan: the MissingInDb Problem disappears
blood run app.main -- plan --rename users.old_name:name
```

The plan shows the destructive step, for example:

```text
steps: 1, problems: 0
  step [destructive] users: ALTER TABLE "users" RENAME COLUMN "old_name" TO "name"
```

(JSON: `"destructive":true`, `"problems":[]`; exit 0).

```sh
# 2) without --allow-destructive: refused, no file written (exit 1)
blood run app.main -- generate rename_name --rename users.old_name:name

# 3) with --allow-destructive: the file is written with the destructive marker (exit 0)
blood run app.main -- generate rename_name --allow-destructive --rename users.old_name:name
```

`migrations/0002_rename_name.sql` starts with:

```sql
-- clot: destructive (generated by clot)
-- clot: generated

ALTER TABLE "users" RENAME COLUMN "old_name" TO "name";
```

Then `verify` accepts the marker, and the application requires the flag:

```sh
blood run app.main -- verify
blood run app.main -- migrate --db app.db --dry-run                    # exit 1 without the flag
blood run app.main -- migrate --db app.db --allow-destructive          # exit 0
```

An invalid specification (`users.old_name`, `Users.old_name:name`, two `.` or `:`) exits with **2**.

### Manual destructive change

No `DROP`, `RENAME`, `TRUNCATE` is generated without an explicit rename. For a destructive
operation decided by hand, write `migrations/NNNN_name.sql` with the marker on the first
non-empty line:

```sql
-- clot: destructive (remplace la table legacy)
DROP TABLE legacy;
```

Then:

```sh
blood run app.main -- verify                                  # accepts the marker (exit 0)
blood run app.main -- migrate --db app.db --allow-destructive  # applies it (exit 0)
```

When `generate` picks up the file name, it sets the `-- clot: destructive (generated by clot)` marker
when a destructive step is allowed.

## 9. Inspect an existing database: `introspect`

`clot introspect --db PATH [--out FILE]` reads an existing **SQLite** database and writes a Blood
entity scaffold (`@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)`), one per table, tables sorted by
name and columns in ordinal order. `clot introspect --pg URL [--out FILE]` reads an existing
**PostgreSQL** database (current schema only, experimental/dev-only) and renders the same scaffold.
It is called from the application's CLI; exactly one of `--db` or `--pg` is mandatory, `--out` optional
(otherwise stdout).

```sh
# to stdout, redirected to a file
blood run app.main -- introspect --db legacy.db > models.blood

# or directly via --out (stdout stays empty)
blood run app.main -- introspect --db legacy.db --out models.blood

# PostgreSQL (experimental, dev-only: current schema, `sql.pg` inherits unaudited crypto)
blood run app.main -- introspect --pg "postgres://user@127.0.0.1:5432/app" --out models.blood
```

Excerpt of expected output:

```blood
// Generated by clot introspect — review before use.
// Limitations: indexes and CHECK constraints not rendered; FK on_update ignored;
// SQL types mapped (INTEGER -> i64, TEXT -> str, REAL -> f64, BLOB -> Vec<u8>, NUMERIC -> str).

@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
pub struct Users {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub email: str,
    pub name: Option<str>,
    @spatter.sqlite.Table(default_sql: "0")
    pub age: i64,
    // default CURRENT_TIMESTAMP
    pub created_at: str,
}
```

Things to review before use:

- the scaffold is a **starting point**: structs named in PascalCase (`users` → `Users`,
  `post_tags` → `PostTags`), non-null columns as `Option<T>` except PK, SQL types mapped as
  indicated in the header;
- indexes and `CHECK` constraints are not rendered, FK `on_update` is ignored, only simple literal
  defaults (`'pending'`, `0`) become `default_sql`; the others stay as a comment
  `// default <expr>`;
- no `timestamps`, `version`, `soft_delete`, `conflict`, `renamed_from` is inferred: add them
  by hand, then expose the tables in `tables()` and `main()` as in step 1.

Codes: **0** if the scaffold is written, **1** if the database is unreadable or writing fails
(stderr `clot introspect: unable to read database: <path>`, `clot introspect: unable to read PostgreSQL
database` — the URL is never echoed because it may carry credentials — or
`clot introspect: write failed: <path>`), **2** if neither `--db` nor `--pg` is given, if both are
given (`introspect accepts only one of --db or --pg`), or if an option forbidden to `introspect` is passed
(`usage: introspect (--db PATH | --pg URL) [--out FILE]`).

PostgreSQL limitations: only the current schema is introspected, tables only (views/partitions are returned
as tables), types are normalized to a canonical set (`BIGINT`, `TEXT`, `BOOLEAN`, …) with precision lost,
and the scaffold still carries the `spatter.sqlite.Table` derive (PostgreSQL remains **dev-only /
experimental**; the v1.0 production core is SQLite).

## 10. CI pipeline recap

```sh
export PATH="$HOME/.blood/bin:$PATH"

# 1. verify the committed schema
blood run app.main -- verify

# 2. apply
blood run app.main -- migrate --db app.db

# 3. verify that no migration is missing (drift / pending / stale)
blood run app.main -- check --db app.db
```

A complete workflow example (`generate` in a temporary folder + `diff`, then `verify`,
`migrate`, `check`) is in `examples/ci/` and `.github/workflows/clot.yml`. See also
[`docs/cookbook.md`](cookbook.md) for the 12 API recipes and [`docs/migrations.md`](migrations.md)
for the migration policy.

## 11. Production walkthrough (SQLite file)

Outside the in-memory harness (`sql.sqlite.Memory`), the CLI opens a real SQLite file via
`sql.sqlite.Open(path)`: pool released when the `provide` exits, `journal_mode = wal`,
`synchronous = NORMAL`, `foreign_keys = ON`. The walkthrough is covered by
`pkg/clot.cli/e2e_tests.blood` in a temporary folder (`std.r#test.TempDir.with_prefix`).

Tested commands (example `ci`, temporary folder `$DIR`; outputs actually captured):

```sh
export PATH="$HOME/.blood/bin:$PATH"
DIR=$(mktemp -d)
blood run ci.main -- generate init --dir "$DIR/migrations" --gen "$DIR/migrations.gen.blood"
blood run ci.main -- verify --dir "$DIR/migrations"
blood run ci.main -- migrate --db "$DIR/app.db" --dir "$DIR/migrations"
blood run ci.main -- check --db "$DIR/app.db" --dir "$DIR/migrations"
```

Outputs (exit **0**):

```text
wrote $DIR/migrations/0001_init.sql
wrote $DIR/migrations.gen.blood
ok: migrations valides
applied migrations: 1
ok: database, migrations and model are in sync
```

- `migrate` run again is idempotent: `applied migrations: 0` (exit **0**), `check` stays at **0**.
- Data written through an entity (`Author.create`, `Post.create`) inside `provide { sql.sqlite.Open(DB, .{}) } { … }`
  is read back after closing/reopening the pool (`Author.find_or_fail`, `query().all()`), and
  `sql.sqlite.Sqlite.pragma_str("journal_mode")?` equals `"wal"`.
- Drift: a column added outside migrations (here via `sqlite3`, equivalent to
  `sql.exec("ALTER TABLE … ADD COLUMN …", [])`) makes `check` exit with **1**:

```sh
sqlite3 "$DIR/app.db" "ALTER TABLE builds ADD COLUMN legacy TEXT;"
blood run ci.main -- check --db "$DIR/app.db" --dir "$DIR/migrations"
```

```text
drift: yes, pending migrations: yes, migrations to generate: no
steps: 0, problems: 1
  problem builds.legacy MissingInDb: column absent from the model (never a DROP)
```

The test's temporary folder is deleted by
`defer std.r#test.TempDir.close_quiet(move tmp)`; the example test creates its `authors`/`posts`
tables (one FK) with `tables()` and goes through `generate`, `verify`, `migrate`, `check`.
