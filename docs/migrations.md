# clot migrations — policy

- **Source of truth**: the `@derive(spatter.<dialect>.Table, clot.Entity)` structs.
- **Model catalog**: run `T.create_sql()` in an in-memory SQLite database, then introspect
  (`pragma table_info`, `foreign_key_list`, `index_list`, `sqlite_master`).
- **Target catalog**: live database (SQLite `PRAGMA`; PostgreSQL `information_schema`), or replay of
  `migrations/*.sql` in a scratch database (PG: shadow schema `clot_shadow_<n>`).
- **Automatic actions**: `CREATE TABLE`, `ADD COLUMN` (nullable or constant DEFAULT), `CREATE INDEX`,
  `CREATE UNIQUE INDEX`, `ALTER TABLE … RENAME COLUMN` **only** with `renamed_from`.
- **Never generated**: `DROP`, `ALTER COLUMN`, type/nullability/default/unique/PK/FK changes, table
  rebuild. Each case is a blocking `clot.Problem` (no SQL emitted, exit 1).
- **Destructive change**: manual migration `migrations/NNNN_name.sql` with `-- clot: destructive (<reason>)`
  as its first meaningful line, applied only with `clot migrate --allow-destructive`.
- **Files**: `NNNN_name.sql` (never overwritten, strictly increasing versions);
  `migrations.gen.blood` regenerated (`Vec<sql.Migration>` literal → zero `.Fs` at runtime).
- **Ledger**: `sql.migrate` as-is (`schema_migrations(version, name, checksum)` SHA-256, `tx_write` per
  migration, forward-only, `MigrationMismatch`).
- **Verify**: order, checksums, destructive markers, lock hash. Exit 0/1/2.
- **Snapshot**: `clot snapshot` writes `schema.lock.json` (canonical, sorted, SHA-256 hash) — diffable in PRs.
- **Parser limits (WP-20.4)**: `catalog_from_ddl` skips BOM/comments/CRLF/empty statements and never
  traps on malformed DDL, but returns a partial or empty catalog for truncated input (no error
  channel) and skips unknown table constraints. Hostile catalogs are rejected by `diff` as problems;
  see `docs/security.md`.
