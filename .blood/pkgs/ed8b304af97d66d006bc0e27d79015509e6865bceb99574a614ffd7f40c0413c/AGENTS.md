# Spatter

Drizzle-like type-safe SQL query builder for [Blood](https://github.com/anomalyco/blood), built over Blood's `sql` service interface.

## Layout

- `src/dialect.blood` — `spatter.Dialect`, capability marker traits (`SupportsReturning`, `SupportsOnConflict`, `SupportsOnDuplicateKey`, `SupportsInsertIgnore`, `SupportsInsertOrConflict`, `SupportsIlike`, `SupportsNullsOrder`, `SupportsDistinctOn`, `SupportsRowLock`, `SupportsUpdateFrom`, `SupportsSchemaQualifier`, `SupportsJsonb`, `SupportsRegex`), and identifier validation.
- `src/sql_ast.blood` — dialect-neutral `SqlFragment` / `SqlPart` AST, `BuiltQuery` (with single-type-param `.all<R>()`, `.one<R>()`, `.opt<R>()`, `.scalar<R>()`, `.exec()`, `.returning_*<R>()`), and `SqlWriter` with UTF-8-safe `$N` rebasing.
- `src/schema.blood` — dialect-agnostic DDL model (`SchemaTable`, `SchemaColumn`, `ForeignKey`, `IndexDef`, `DropOptions`).
- `src/table.blood` — `spatter.TableMeta`, typed `spatter.Table<D, T, N, P>` handle, `TableRef<D>`, `Column<D, T>`, `Field<T>`, `NullableField<T>`, `InsertRow`, `PatchRow`, `SelectItem<D>`, `Assignment<D>`, `OrderBy<D>`.
- `src/expr.blood` — phantom-typed `Expr<D, T>`, operators (including capability-gated `ilike`, `jsonb_*`, `regex_*`), aggregates, and fluent `Column`/`Expr` methods.
- `src/select.blood`, `src/insert.blood`, `src/update.blood`, `src/delete.blood` — top-level table-driven `spatter.select` (`.all()`, `.one()`, `.opt()`, `.first()`, `.*_as<R>()`), `spatter.select_cols`, `spatter.select_scalar`, `spatter.insert` (`.values(.{ ... })`, `.values_many([.{ ... }])`, `.ignore()`, `.or_ignore()`, `.or_replace()`, `.on_conflict_*`, `.on_duplicate_key_update`), `spatter.update` (`.set(.{ ... })`, `.set_expr(...)`), `spatter.delete`, and `sql.Db` execution helpers.
- `src/projection.blood` — `@derive(spatter.Projection)`, `Picked<T>`, `ProjectionSpec<R>`, `Column.pick()`, `Expr.pick()`, and `spatter.select_from` for compile-time type-checked `.{ ... }` custom projections.
- `src/derive_common.blood` — shared compile-time (`std.meta`) struct/type validation, common column/FK attribute parsing, primary-key resolution, and AST emission for `{T}.Cols`, `{T}.New`, `{T}.Patch`, `{T}.select()`/`{T}.insert()`/`{T}.update()`/`{T}.delete()`, companion methods, and trait `impl`s across all dialects.
- `src/pg/` — PostgreSQL dialect (`spatter.pg.Pg`), column/schema builders, DDL renderer, `spatter.pg.Table`, and `@derive(spatter.pg.Table)`.
- `src/mysql/` — MySQL dialect (`spatter.mysql.Mysql`), column/schema builders, DDL renderer (backticks, InnoDB table-level `FOREIGN KEY`, `ENGINE`/`CHARSET`/`COLLATE`), `spatter.mysql.Table`, and `@derive(spatter.mysql.Table)`.
- `src/sqlite/` — SQLite 3.35+ dialect (`spatter.sqlite.Sqlite`), column/schema builders, DDL renderer (`AUTOINCREMENT`, `STRICT`, `WITHOUT ROWID`, partial indexes), `spatter.sqlite.Table`, `@derive(spatter.sqlite.Table)`, and live `sql.sqlite.Memory` integration tests (`integration_tests.blood`).

## Workflow

```sh
blood test         # inner loop (includes live SQLite integration tests via sql.sqlite.Memory)
blood check        # type & ownership check across all definitions
blood lint src/    # zero-warning lint gate on Spatter sources
```

## Conventions

- Keep all query builders and operators in top-level `namespace spatter`, inferring dialect `D`, row type `T`, insert model `N`, and update patch `P` from `spatter.Table<D, T, N, P>` (`User.table()`). Keep dialect modules (`spatter.pg`, `spatter.mysql`, `spatter.sqlite`) focused on schema definitions, DDL, and dialect traits.
- Validate all SQL identifiers via `spatter.validate_ident` / `spatter.is_valid_ident` and bind all user values via `sql.Val`.
- Write `pub` on exported items/fields and `priv` on internal helpers. Keep `blood check` and `blood lint src/` clean with zero warnings.
