<div align="center">
  <img src="https://cdn.jsdelivr.net/gh/elcoosp/clot@main/docs/logo.png" alt="clot logo" width="300"/>
  <p>
    <strong>A struct-first ORM for Blood with typed SQLite entities, batched relations, and never-drop migrations.</strong><br/>
    One Blood struct defines the table, the typed query surface, and the migration DDL, because clot wraps <a href="https://github.com/rvcas/spatter">spatter</a> and the <code>sql</code> package instead of replacing them. Relations load in one query each, every write can use optimistic versioning, and the migration planner turns anything it cannot do safely into a blocking problem instead of a destructive statement. SQLite is the supported runtime; PostgreSQL is available behind an experimental, dev-only dialect.
  </p>
  <p>
    <a href="https://github.com/elcoosp/clot/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/elcoosp/clot/ci.yml?style=flat-square&label=ci" alt="CI status"/></a>
    <a href="https://github.com/elcoosp/clot/releases/latest"><img src="https://img.shields.io/github/v/release/elcoosp/clot?style=flat-square" alt="Latest version"/></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/elcoosp/clot?style=flat-square" alt="MIT license"/></a>
    <a href="https://github.com/anomalyco/blood"><img src="https://img.shields.io/badge/Blood-0.0.25-blue?style=flat-square" alt="Blood 0.0.25"/></a>
    <a href="docs/spec.md"><img src="https://img.shields.io/badge/SQL-SQLite%20%7C%20PostgreSQL%20(dev)-blue?style=flat-square" alt="SQLite runtime, PostgreSQL development-only"/></a>
  </p>
  <p>
    <a href="#quickstart">Quickstart</a> •
    <a href="#features">Features</a> •
    <a href="#usage">Usage</a> •
    <a href="#benchmarks">Benchmarks</a> •
    <a href="#status">Status</a> •
    <a href="docs/">Docs</a>
  </p>
</div>

## Quickstart

Requires the **Blood 0.0.25** toolchain and `git`.

```bash
curl -fsSLO https://github.com/anomalyco/blood/raw/v0.0.25/tools/install/install.sh
sh install.sh --version 0.0.25
export PATH="$HOME/.blood/bin:$PATH"

git clone https://github.com/elcoosp/clot && cd clot
blood pkg fetch
blood test examples/blog
```

```text
ok listed=0 picked=7 executed=7 passed=7 failed=0 skipped=0 refused=0
```

The blog example is a complete app: entities, relations, generated migrations, an embedded CLI and in-memory SQLite tests. To drive its CLI:

```bash
cd examples/blog
blood run blog.main -- plan
```

```text
no changes
```

## Features

- **The struct is the schema**: `@derive(spatter.sqlite.Table, clot.Entity)` generates `create`, `create_many`, `find`, `find_or_fail`, `exists`, `patch`, `patch_at`, `save`, `upsert`, `destroy`, `page` and the `_in(tx, …)` variants from the fields you already wrote.
- **Never-drop migrations**: `clot plan` / `generate` / `check` diff the model against the target; anything needing `DROP`, `RENAME` or a table rewrite becomes a blocking problem. A destructive step is only written with an explicit `-- clot: destructive` marker and applied with `--allow-destructive`.
- **No N+1**: `R.load(parents)` batches `has_many`, `has_one`, `belongs_to` and `many_to_many` in chunked `IN` queries (one query per relation, two for `many_to_many`); per-parent limits run in SQL through `ROW_NUMBER() OVER (PARTITION BY …)`.
- **Optimistic locking and soft delete**: `version: true` turns `save`/`patch_at` into compare-and-swap returning `Conflict { expected, actual }`; `@derive(clot.SoftDelete)` adds `alive`, `soft_delete` and `restore` without hiding rows implicitly.
- **SQLite first, PostgreSQL opt-in**: the same derivations compile for the `sqlite` (default) or `pg` dialect, with introspection for both (`clot introspect --db PATH` or `--pg URL`) and a matching portable window SQL for relations.
- **Safety checked in tests**: values are bound, identifiers are quoted at query and derive time, CLI errors escape control characters. 328 workspace tests (unit, in-memory SQLite, CLI e2e, PostgreSQL recorder), 50 byte-for-byte migration golden plans, 12 compile-fail refusal cases, and differential fuzzing against `sqlite3` (4 000 ORM operations and thousands of DDL cases, 0 divergences).
- **Small runtime surface**: `fails { sql.Error }` errors are never wrapped, `clot.test` provides an in-memory harness and `sql.QueryBudget`, and `clot.LogQueries` / `clot.Observer` expose per-query observability without reading the clock.

## How it works

`@derive(clot.Entity)` expands into plain functions that build spatter queries and run them through `sql.Db` or `sql.Tx`. The migration side parses the DDL produced by the same structs (`model_catalog_direct`) and diffs two catalogs into a `Plan` of steps and problems; `clot.cli` renders that plan, writes numbered `.sql` files and applies them through `sql.migrate`.

```mermaid
flowchart LR
  S[Blood struct + @derive] --> E[clot.Entity / SoftDelete / Relations]
  E --> G[generated typed API]
  G --> SP[spatter query builder]
  SP --> SQL[sql.Db / sql.Tx]
  SQL --> DB[(SQLite / PostgreSQL dev-only)]
  S --> M[clot.migrate model catalog]
  M --> D[diff → Plan of steps + problems]
  D --> CLI[clot.cli plan / generate / migrate / check]
  CLI --> SQL
```

## Usage

Define entities, relations, then call the generated functions:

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

@derive(clot.Relations)
@clot.Relations(parent: "User")
pub struct UserRels {
    @clot.Relations(kind: "has_many", fk: "author_id", order: "id", limit: 5)
    pub posts: Vec<Post>,
    pub _parent: Option<User> = .None,
}
```

```blood
let u = User.create(.{ email: "ada@acme.dev", name: "Ada" })?        // stamps + version = 0
let u = User.patch_at(u.id, 0i64, .{ name: .Set("Ada L.") })?         // CAS, version = 1
let u = User.save(u)?                                                 // CAS on the current version
let page = User.page(.None, 20u64)?                                   // keyset on the PK
let up = User.upsert(.{ email: "ada@acme.dev", name: "Ada" })?        // conflict target: email
User.soft_delete(u.id)?
let alive = User.query().filter(User.alive()).all()?
let with_posts = UserRels.load([u.clone()])?                          // batched, limit pushed to SQL
```

Write payloads are `User.ClotNew` / `User.ClotPatch`. `@derive(clot.Relations)` needs the `_parent` sentinel field, and `clot.SoftDelete` never filters automatically: add `.filter(User.alive())`.

### CLI

| Command | Effect |
|---|---|
| `plan [--json] [--dir DIR] [--rename SPEC]...` | diff the model against the migration replay |
| `generate NAME [--allow-destructive] ...` | write `NNNN_NAME.sql` and regenerate `migrations.gen.blood` |
| `migrate [--db PATH] [--dry-run] [--allow-destructive]` | apply migrations through `sql.migrate` |
| `check [--db PATH] [--json]` | compare model, replay and live database |
| `verify [--dir DIR] [--json]` | validate migration files (order, names, marker) |
| `snapshot [--dir DIR]` | write `schema.lock.json` (global and per-table hashes) |
| `introspect --db PATH` or `--pg URL` | scaffold Blood entities from an existing database |
| `doctor` | print version, toolchain, dialect and paths |

Exit codes: **0** ok, **1** blocked / drift / problem, **2** usage. The CLI is a library, `clot.cli.run(tables, argv) -> u8`, wired from your app's `main`.

## Benchmarks

Release build, Blood 0.0.25, single-threaded SQLite, Mac mini (Apple M4), 100 iterations. Full tables, p95, baselines, caveats and methodology live in [`docs/benchmarks.md`](docs/benchmarks.md); the reproduction script is [`./bench/run.sh`](bench/README.md).

| Scenario | ORM p50 | Baseline | Ratio |
| --- | ---: | --- | ---: |
| `crud.create` (1 row) | 7.8 µs | spatter `insert … returning_one` | 1.01× |
| `crud.find` (by pk) | 4.6 µs | spatter `select … opt` | 0.96× |
| `crud.patch` (1 column) | 7.5 µs | spatter `update … returning_one` | 0.99× |
| `crud.page25` (keyset) | 25.3 µs | spatter `select order limit 26` | 1.00× |
| `relations.load1000` (2 000 children) | 81.2 ms | naive N+1 (1 000 SELECTs) | 0.17× |
| `migrate.diff_100` (equal catalogs) | 2.3 µs | — | — |
| `migrate.catalog_direct_100` | 0.21 ms | SQLite replay of the same catalog | 0.001× |
| `workload.blog_memory` (9-step app loop) | 1.06 ms/iter, 4 300 ops/s | hand-written spatter/SQL loop | 0.96× |
| `workload.blog_file_wal` (same loop on disk) | 0.64 ms/iter, 4 196 ops/s | same baseline | 0.87× |

> [!NOTE]
> The host was shared and loaded (load average ≈ 37–55) during the 2026-12-25 run, so p50 values are indicative; `min` is the stable lower bound and sits at or below the original 0.0.21 release (`crud.create` min 7.5 µs vs 9.1 µs). The `N+1` baseline is a naive per-parent query, included to show batching, not a rival ORM.

## Fuzzing

clot runs its own fuzzing campaigns with [coag](https://github.com/elcoosp/coag) (pinned by SHA
in `pkg/clot.fuzz/package.blood`). The `pkg/clot.fuzz` package defines three targets, each a
property family driven by coag's deterministic tape, shrinker and `bt1_` witnesses:

| Target | Property |
| --- | --- |
| `clot.scaffold_sqlite` | any catalog (hostile `$`, quotes, backslashes, newlines, UTF-8 names) scaffolds deterministically, doubles every `$`, and emits one struct/field per table/column |
| `clot.migrate.diff` | no destructive step escapes while a problem exists, no table gets two `CREATE TABLE` steps, a valid `--rename` emits exactly one step with no stale FK/index problem, and different catalogs never diff to an empty plan |
| `clot.migrate.verify_files` | strictly increasing, valid, marked migrations pass `verify_files`; duplicate versions, empty `up`, unmarked `DROP` and bad names are rejected; `next_version` stays above the max |

```sh
# CI gate (512 execs per campaign) with the coverage ratchet against ledger/clot.jsonl
blood test pkg/clot.fuzz -k "coag gate"

# longer soak: 50 000 execs per campaign, another seed, no ratchet
CLOT_FUZZ_SOAK=1 CLOT_FUZZ_EXECS=50000 CLOT_FUZZ_SEED=7 blood test pkg/clot.fuzz -k "coag gate"

# refresh the reference ledger after a deliberate coverage change
CLOT_FUZZ_BASELINE=1 blood test pkg/clot.fuzz -k "coag baseline"
```

The reference ledger is [`ledger/clot.jsonl`](ledger/clot.jsonl); the corpora live under
`.coag/` (ignored). The first campaign found a real defect: `attr_escape` sliced a UTF-8 name in
the middle of a character (`utf8_boundary` trap on a `café`-style identifier), fixed in
`scaffold.blood` with a regression test. The suites from `fuzz/` (Python `differential.py` and
`orm_differential.py`) still cover SQL generation and the ORM runtime.

## Integrations

The workspace ships the core library and its dogfood packages side by side:

| Package | Role |
| --- | --- |
| `pkg/clot` | core ORM: entities, relations, migration catalog, diff, planner |
| `pkg/clot.cli` | the CLI as a library: `run(tables, argv) -> u8`, `help_text()`, plan formatting, migration files |
| `pkg/clot.test` | in-memory SQLite harness and `sql.QueryBudget` |
| `pkg/clot.fuzz` | [coag](https://github.com/elcoosp/coag) fuzzing targets and the coverage ratchet (see [Fuzzing](#fuzzing)) |
| `pkg/clot.cicatrix` | [cicatrix](https://github.com/elcoosp/cicatrix) adapter: `clot.cicatrix.plan(project_dir, tables, replay, dialect)` turns the migration plan into a `PlanOutcome { plan, files, blocking, executions, hits, cutoffs }`, exposed as the cicatrix queries `clot.migration.diff`, `clot.migration.files` and `clot.migration.report` over the `clot.catalog`, `clot.replay` and `clot.dialect` inputs |
| `pkg/clot.aorte` | [aorte](https://github.com/elcoosp/aorte) dogfood: generates the man page, Markdown help and shell completions from `clot.cli.help_text()` |

Because `clot` reads the filesystem (migrations, snapshots) and the clock/environment, a consumer
manifest grants those capabilities explicitly. The core package widens to `.Clock`, `.Env`, `.Fs`:

```blood
// your package.blood
deps: [
    Dep { name: "clot", caps: [.Clock, .Env, .Fs] },
    Dep { name: "clot.cli", caps: [.Clock, .Env, .Fs] },
]
```

and the root `workspace.blood` approves them with a `Grant` for the calling package
(`Grant { via: ["clot.cli", "clot.migrate"], caps: [.Fs] }`). Every in-repo consumer
(`clot.cli`, `clot.test`, `clot.fuzz`, `clot.cicatrix`, `clot.aorte`) grants the same on its `clot` deps.

## Status

> [!WARNING]
> **Pre-alpha (v0.15.0) on the Blood 0.0.25 toolchain.** Blood itself promises no backward compatibility before 1.0 and its crypto/TLS packages are unaudited, so treat clot as a hardened technical preview rather than a production guarantee.

- **Runtime targets**: SQLite (`sql.sqlite`) is the supported path. The `pg` dialect, `clot introspect --pg` and PostgreSQL migrations are experimental and dev-only until the toolchain's crypto/TLS stack is audited.
- **Tested in CI**: Ubuntu (`ubuntu-latest`) with 7 blocking jobs — `check`, `test`, `pbt`, `refusals`, `pg` (PostgreSQL 18 service), `bench --quick`, `docs`. Development is verified on macOS arm64. Windows is not tested.
- **Known limits**: SQLite is single-writer, transactions have no down-migrations, `ALTER COLUMN`/table rebuilds are blocked as problems, retries have no automatic backoff unless you call `clot.retry_write_backoff`, and there is no prepared-statement cache yet. The rest of the honest list is in [`docs/production-readiness.md`](docs/production-readiness.md).
- **Support**: open an issue on [GitHub](https://github.com/elcoosp/clot/issues); API stability tiers are defined in [`docs/contracts.md`](docs/contracts.md).

## Learn more

- [Usage guide](docs/usage.md) and [cookbook](docs/cookbook.md) (verified recipes)
- [Specification](docs/spec.md), [contracts and API tiers](docs/contracts.md), [architecture](docs/architecture.md)
- [Benchmarks](docs/benchmarks.md), [security](docs/security.md), [concurrency](docs/concurrency.md), [observability](docs/observability.md)
- [Examples](examples/README.md): `blog`, `inventory`, `ci`, and the [Blood Bank demo](examples/bloodbank/README.md) (bloodyapi + hyper-blood + shared BloodX UI) · [agent skill](skills/clot/SKILL.md)
- [Changelog](CHANGELOG.md) · [Contributing](docs/contributing.md) · [Production readiness audit](docs/production-readiness.md)
