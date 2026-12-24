# fixtures

Migration golden scenarios for gate **G3** (spec §7): each folder is one deterministic diff between a
model schema and a target schema, asserted byte-for-byte by
`pkg/clot.cli/fixtures_tests.blood` (50 scenarios, ≥ 40 required).

## Layout

```
fixtures/<NN>_<scenario>/
  model.sql             model DDL: one `CREATE TABLE ...` per non-empty, non-`--` line
  target.sql            target (live) DDL, same syntax; may be empty
  renames.txt           optional explicit renames, one `table.from:to` per line
  model_indexes.txt     optional model indexes, one `table|name|unique(0/1)|col1,col2` per line
  target_indexes.txt    optional target indexes, same syntax
  expected.txt          byte-for-byte `clot.cli.text_plan(plan)`
  expected.json         byte-for-byte `clot.cli.json_report(ok, steps, problems)`
```

`model.sql` / `target.sql` build the canonical catalogs with `clot.migrate.catalog_from_ddl` (no database
is opened). `model_indexes.txt` / `target_indexes.txt` add explicit `IdxCat` entries because explicit
`CREATE INDEX` is not part of the `CREATE TABLE` DDL. `renames.txt` feeds `clot.migrate.Rename`.
The plan is computed with `clot.migrate.diff`; the goldens are the exact CLI text/JSON renderings
(`pkg/clot.cli/format.blood`), including `ok` / `exit` computed from `problems.len() == 0`.

The test also asserts `p1_no_destructive_with_problems` and `p2_no_duplicate_create` on every plan.

## Scenarios

| # | Folder | Covers |
|---|---|---|
| 01 | `01_create_table_simple` | model table absent → CREATE TABLE |
| 02 | `02_create_table_multi_fk_order` | FK dependency order (parents first) |
| 03 | `03_create_table_unique_default` | UNIQUE + constant DEFAULT in CREATE |
| 04 | `04_noop_identical` | identical catalogs → no changes |
| 05 | `05_noop_empty_catalog` | empty model and target → no changes |
| 06 | `06_add_nullable_column` | ADD COLUMN nullable |
| 07 | `07_add_multiple_columns_order` | several columns in model ordinal order |
| 08 | `08_add_column_not_null_default_text` | NOT NULL + text DEFAULT |
| 09 | `09_add_column_not_null_default_int` | NOT NULL + integer DEFAULT |
| 10 | `10_add_column_not_null_no_default_problem` | NOT NULL column without DEFAULT → NeedsRewrite |
| 11 | `11_add_column_pk_problem` | PK column added → NeedsRewrite |
| 12 | `12_add_column_unique_problem` | UNIQUE column added → NeedsRewrite |
| 13 | `13_drop_column_missing_in_db` | column absent from model → MissingInDb (never DROP) |
| 14 | `14_type_change_problem` | type change → TypeChanged |
| 15 | `15_type_canonical_case_noop` | type case canonicalization → no changes |
| 16 | `16_nullability_change_problem` | nullability change → NullabilityChanged |
| 17 | `17_default_change_problem` | default change → DefaultChanged |
| 18 | `18_default_null_noop` | `DEFAULT NULL` normalizes to no default |
| 19 | `19_unique_change_problem` | UNIQUE change → UniqueChanged |
| 20 | `20_pk_change_problem` | PK change → PrimaryKeyChanged |
| 21 | `21_fk_add_problem` | FK absent from target → ForeignKeyChanged |
| 22 | `22_fk_change_action_problem` | ON DELETE action change → two ForeignKeyChanged |
| 23 | `23_fk_absent_from_model_problem` | FK absent from model → ForeignKeyChanged |
| 24 | `24_index_create_named` | named index → CREATE INDEX |
| 25 | `25_index_create_unnamed` | unnamed index → deterministic `idx_<table>_<cols>` |
| 26 | `26_index_create_unique` | unique index → CREATE UNIQUE INDEX |
| 27 | `27_index_create_composite` | composite index column order |
| 28 | `28_index_present_noop` | index already present → no changes |
| 29 | `29_index_unique_mismatch` | uniqueness mismatch → CREATE UNIQUE INDEX |
| 30 | `30_index_duplicate_signature_dedup` | duplicate index signature emitted once |
| 31 | `31_composite_pk_create` | composite PRIMARY KEY table create |
| 32 | `32_composite_pk_noop` | composite PK identical → no changes |
| 33 | `33_strict_table_create` | STRICT table create |
| 34 | `34_strict_table_noop` | STRICT ignored in catalog → no changes |
| 35 | `35_without_rowid_create` | WITHOUT ROWID table create |
| 36 | `36_without_rowid_noop` | WITHOUT ROWID identical → no changes |
| 37 | `37_check_constraint_create` | CHECK constraints create |
| 38 | `38_autoincrement_create` | INTEGER PRIMARY KEY AUTOINCREMENT |
| 39 | `39_not_null_unique_create` | NOT NULL UNIQUE create |
| 40 | `40_rename_column_destructive` | explicit rename → destructive step + note |
| 41 | `41_rename_without_spec_problems` | rename without spec → ADD COLUMN + MissingInDb |
| 42 | `42_rename_blocked_by_problem` | rename withheld when problems exist |
| 43 | `43_rename_ignored_target_exists` | rename whose target exists already → no changes |
| 44 | `44_enum_default_text_create` | enum-like text DEFAULT + integer DEFAULT create |
| 45 | `45_enum_default_change_problem` | enum-like DEFAULT change → DefaultChanged |
| 46 | `46_mixed_add_and_problem_withheld` | safe ADD COLUMN emitted alongside problems |
| 47 | `47_create_and_existing_problem_ordering` | steps ordered create → columns → indexes with problem |
| 48 | `48_composite_unique_table_constraint_noop` | table-level UNIQUE identical → no changes |
| 49 | `49_new_table_with_index_only_create` | index on a newly created table is not re-emitted |
| 50 | `50_create_three_tables_topological` | three-table FK chain ordered c → b → a |

## Regenerating the goldens

The goldens are generated from the scenario inputs, never edited by hand:

```sh
sh fixtures/regen.sh
```

or directly:

```sh
export PATH="$HOME/.blood/bin:$PATH"
CLOT_FIXTURE_REGEN=1 blood test pkg/clot.cli -k fixtures
```

Review the diff of `expected.txt` / `expected.json` before committing: a golden change is a behaviour
change of the migration planner or of the CLI rendering.
