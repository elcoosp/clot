# clot fuzzing

Two differential fuzzers and one historical convergence generator:

1. Migration catalog/plan differential (`differential.py`) against `sqlite3`.
2. ORM entity/relations differential (`orm_differential.py`) against a `sqlite3` reference model.
3. Convergence fuzzing in `pkg/clot/migrate/convergence_tests.blood` (`./fuzz/run.sh`).

## 1. Differential fuzzing against sqlite3 (`differential.py`)

Compares clot's decision (`clot.migrate.model_catalog_direct` / `catalog_from_ddl` and
`clot.migrate.diff`) with the SQLite engine's ground truth (Python `sqlite3` module).

```sh
python3 fuzz/differential.py --cases 1000 --seed 1
```

Options: `--cases N` (default 200), `--seed S` (default 1). Exits 1 on a failure, and prints the
first 10 faulty cases.

### What is generated

For each case, a random SQLite schema (1 to 4 tables `t0..tN`) with:

- primary keys: `INTEGER PRIMARY KEY`, `INTEGER PRIMARY KEY AUTOINCREMENT`,
  `TEXT PRIMARY KEY`, or composite `PRIMARY KEY (a, b)`;
- `INTEGER` / `TEXT` / `REAL` / `BLOB` / `NUMERIC` columns (the latter and `TRUE`/`FALSE`
  for boolean defaults, represented as `INTEGER` as in spatter) with `NOT NULL`,
  `UNIQUE`, the `NOT NULL UNIQUE` combination, and literal `DEFAULT` (`0`, `1`, `-5`,
  `TRUE`, `FALSE`, `NULL`, `'x'`, `'a b'`, `''`, `'it''s'`, `'NULL'`, `1.5`, `-2.25`,
  `x'00'`, `x'abcd'`);
- `STRICT` (25% of tables, types limited to `INTEGER`/`TEXT`/`REAL`/`BLOB`) and
  `WITHOUT ROWID` (20%, primary key required, never with `AUTOINCREMENT`), alone or
  combined (`WITHOUT ROWID, STRICT`);
- column and table `CHECK` constraints, with or without a `CONSTRAINT` name;
- foreign keys to a preceding table (`REFERENCES t (id)` with explicit target column,
  `ON DELETE` / `ON UPDATE` among `NO ACTION`, `CASCADE`, `SET NULL`, `RESTRICT`);
- table constraints `UNIQUE(c0)` / `UNIQUE(c0, c1)`, with or without a `CONSTRAINT` name.

The DDLs follow exactly the shapes `spatter.sqlite.create_table_sql` can emit:
`CREATE TABLE IF NOT EXISTS`, quoted identifiers, column constraint order
(`PRIMARY KEY`, `NOT NULL`, `UNIQUE`, `DEFAULT`, `REFERENCES`, `CHECK`), then
table-level `PRIMARY KEY`/`UNIQUE`/`CHECK` and the `WITHOUT ROWID, STRICT` suffix. Therefore the
following are not generated: `GENERATED`, `REFERENCES` without a target column, table-level `FOREIGN KEY`, `COLLATE`,
or `NUMERIC` in a `STRICT` table (rejected by SQLite).

Then 1 to 3 random changes (target = live + changes):

- adding a column (`nullable`, `DEFAULT`, or `NOT NULL DEFAULT`, `STRICT`-compatible
  types);
- adding a table;
- dropping a column;
- changing a type;
- adding `UNIQUE` to an existing column.

### Blood probe

The clot side is executed by a Blood probe, `pkg/clot/migrate/differential_probe_tests.blood`
(test `differential probe`, no-op without environment variables): the harness writes a batch of cases
to a temporary file, sets `CLOT_PROBE_IN` / `CLOT_PROBE_OUT`, runs
`blood test pkg/clot -k "differential probe"`, and reads back one JSON line per case. A single
Blood invocation processes the whole batch (not one process per case).

For each case, the probe returns: the canonical rendering of the target's direct catalog
(`model_catalog_direct`), the canonical rendering of the live database (in-memory SQLite via
`live_catalog`), and the plan (`steps` with sql/destructive/table, `problems` with
table/column/kind/message).

### What is checked

1. **Catalog equivalence**: `canonical(catalog_from_ddl(target))` == canonical rendering of
   the `sqlite3` introspection of the target (PRAGMA `table_info`/`index_list`/`index_info`/
   `foreign_key_list` + `sqlite_master`). Same check for the live catalog
   (`introspect_sqlite`).
2. **Problem-free plan**: if `diff` returns no `Problem`, all steps are non-
   destructive, and applying them to a `sqlite3` database loaded with the live schema yields
   exactly the target catalog.
3. **Blocking plan**: if `diff` returns at least one `Problem`, the live and target `sqlite3`
   catalogs really differ, and each problem corresponds to a real difference
   (type, nullability, default, unique, PK, FK, missing column, or required rewrite).
4. No destructive step is emitted when the plan blocks (P1).

### Observed results

Mac mini, macOS arm64, Blood 0.0.21, Python 3.9.6 / SQLite 3.51.0 (2026-12-24, WP-11.3):

```text
$ python3 fuzz/differential.py --cases 500 --seed 1
cas: 500 (seed 1) en 2.81s
catalog_from_ddl(cible) != sqlite3: 0
introspect_sqlite(vivant) != sqlite3: 0
plans without problem: 148 (applied), blocking: 352, steps: 391
failures: 0
ok

$ python3 fuzz/differential.py --cases 2000 --seed 1
cas: 2000 (seed 1) en 5.08s
catalog_from_ddl(cible) != sqlite3: 0
introspect_sqlite(vivant) != sqlite3: 0
plans without problem: 574 (applied), blocking: 1426, steps: 1587
failures: 0
ok
```

Other passes: seeds 2 and 3 (2,000 cases each) → 0 failures; seed 42, 5,000 cases →
1,532 applied plans, 3,468 blocking, 3,983 steps, 0 failures (~15 s).

The first extended pass (500 cases, seed 1) revealed a real divergence: for a table
`WITHOUT ROWID` whose primary key is a single `INTEGER` column, SQLite numbers the
primary key index after the `UNIQUE` indexes (`sqlite_autoindex_t_2` when one
`UNIQUE` exists, `_3` with two `UNIQUE`s), unless a `UNIQUE` covers the same column
(it is then deduplicated). `catalog_from_ddl` assigned `_1` to the primary key. Fixed
in `ddl_finish_table` and covered by the Blood test
`parse_ddl: WITHOUT ROWID cle INTEGER PK numerote son index apres les UNIQUE`.

### Limitations

- The changes are a deliberately restricted subset (no `RENAME`, no
  FK change, no dropped table, no data); the fuzzer targets the
  `diff → apply → catalog` path, not data migrations.
- No `GENERATED` (not producible by spatter), nor `REFERENCES` without a target column,
  table-level `FOREIGN KEY`, or `COLLATE` in generated schemas (aligned with spatter).
- `CHECK` does not appear in the `Catalog`: the fuzzer checks that its parsing does not disturb
  the rest of the DDL, not semantic equivalence of the constraint. `STRICT`/`WITHOUT ROWID`
  are compared only through their introspection effects (implicit `not_null`, `pk`
  index), not as table attributes.
- When clot blocks, the harness checks the reality of each problem but does not perform a
  manual rewrite.
- Depends on the Blood toolchain (test compiled on first invocation, ~25 s cold).

## 2. Convergence fuzzing (historical)

The Blood generator in `pkg/clot/migrate/convergence_tests.blood` runs as a test of the
`clot` package:

```sh
./fuzz/run.sh
# equivalent to: blood test pkg/clot -k convergence
```

24 fixed LCG seeds build 1 to 4 tables `t0..tN` (`id INTEGER PRIMARY KEY` plus 1 to 3
`INTEGER`/`TEXT`/`REAL` columns, nullable/DEFAULT/NOT NULL/UNIQUE/FK constraints) and a partial
target DDL that only produces `CREATE TABLE` and `ADD COLUMN`. Invariants checked:
problem-free `diff`, P1/P2, application to an in-memory SQLite database, `canonical(applied) ==
canonical(model)`, empty second diff (P4).

Observed result (Blood 0.0.21): `ok listed=0 picked=1 executed=1 passed=1 failed=0 skipped=0
refused=0` (24 seeds, ~46 s in dev mode). This is internal convergence, not a
`sqlite3` differential — the differential is `differential.py` above.

## 3. ORM-level differential fuzzing (`orm_differential.py`)

Drives clot's entity and relations API from a random sequence of operations (deterministic from
`--seed`), and compares both the operation result and the full database state after every step
with a plain Python `sqlite3` reference model.

```sh
python3 fuzz/orm_differential.py --steps 300 --seed 1,2,3,4,5
# or through the wrapper:
./fuzz/run.sh orm --steps 300 --seed 1,2,3,4,5
```

Options: `--steps N` (default 200), `--seed S` or a comma-separated list (`1,2,3,4,5`). All seeds
run in a single Blood probe invocation; the harness writes one `#RESET` separator between seeds.
Exits 1 on the first mismatches (prints up to 10 with expected/actual values).

### Entities and operations generated

Three strict SQLite entities: `FzUser` (`id` auto-increment PK, `email` unique, `name`, `score`,
`version`, `@clot.Entity(version: true, conflict: "email")`), `FzPost` (`author_id`, `title`,
`views`) and `FzProfile` (`user_id`, `bio`), plus `FzUserRels` with a `has_many` posts relation
(`order: "views"`, `limit: 2`) and a `has_one` profile relation (`order: "id"`).

Random operations (weights depend on the current state; rows are bounded to keep sequences dense):

- `create` user (with occasional duplicate-email conflict), post, profile;
- `patch` user (`email` / `name` / `score`) and post (`title` / `views`);
- `patch_at` with an up-to-date or stale version (CAS conflict / NotFound);
- `save` with version CAS (full row, current or stale version);
- `upsert` on `email` (existing or new email, conflict update preserves `version`);
- `page` with random `after` (none, existing, missing) and random `limit` (0..4);
- `destroy` user / post (existing or missing id);
- relations `load` for a random subset of existing (plus occasional missing) user ids.

### Blood probe

`pkg/clot/orm_fuzz_probe_tests.blood` (test `orm differential probe`) performs the operations
through `FzUser`/`FzPost`/`FzProfile`/`FzUserRels` in an in-memory `sql.sqlite.Memory` database,
and emits one JSON line per operation with the outcome (`status`, returned `row`, `affected`,
`ids`/`next`, `items`, `conflict` expected/actual) and the complete rows of the three tables.
It is a no-op without `CLOT_ORM_PROBE_IN`; the harness sets `CLOT_ORM_PROBE_IN` /
`CLOT_ORM_PROBE_OUT` and `BLOOD_TEST_TIMEOUT_MS=300000` (large multi-seed batches can exceed the
30 s default per-test timeout under load).

### What is checked

At every step: outcome equality (`ok`, `conflict {expected, actual}`, `notfound`, `unique`),
returned entity row, destroy rowcount, page item ids and `next_after`, loaded relation items
(ordered post ids truncated to the `has_many` limit, first profile id for `has_one`), and the full
`users` / `posts` / `profiles` row sets against the `sqlite3` reference model.

### Observed results

macOS arm64, Blood 0.0.23, Python 3 / SQLite 3.51, 2026-12-25 (WP-17.5):

```text
$ python3 fuzz/orm_differential.py --steps 300 --seed 1,2,3,4,5
seeds: 5 steps/seed: 300 (seed 1,2,3,4,5) in 12.19s
statuses: conflict=55 notfound=63 ok=1351 unique=31
failures: 0
ok

$ python3 fuzz/orm_differential.py --steps 500 --seed 11,12,13,14,15
seeds: 5 steps/seed: 500 (seed 11,12,13,14,15) in 3.36s
statuses: conflict=94 notfound=126 ok=2223 unique=57
failures: 0
ok
```

No divergence found against the reference model over 4,000 operations.

### Limitations

- Scope limited to the operations above (no timestamps, soft-delete, `belongs_to`/`many_to_many`,
  transactions, or `create_many`); the schema has no foreign keys or CHECK constraints.
- The reference model is SQLite-only; PostgreSQL is not exercised.
- The probe runs in the package's test suite (no-op without env vars) and recompiles when
  `pkg/clot` sources change.
