# Migrations clot — politique

- **Source de vérité** : les structs `@derive(spatter.<dialecte>.Table, clot.Entity)`.
- **Catalogue modèle** : on exécute les `T.create_sql()` dans une base SQLite en mémoire, puis on introspecte
  (`pragma table_info`, `foreign_key_list`, `index_list`, `sqlite_master`).
- **Catalogue cible** : base vivante (SQLite `PRAGMA` ; PostgreSQL `information_schema`), ou rejeu des
  `migrations/*.sql` dans une base scratch (PG : schéma shadow `clot_shadow_<n>`).
- **Actions automatiques** : `CREATE TABLE`, `ADD COLUMN` (nulable ou DEFAULT constant), `CREATE INDEX`,
  `CREATE UNIQUE INDEX`, `ALTER TABLE … RENAME COLUMN` **uniquement** avec `renamed_from`.
- **Jamais généré** : `DROP`, `ALTER COLUMN`, changement de type/nullabilité/default/unique/PK/FK, reconstruction
  de table. Chaque cas est un `clot.Problem` bloquant (aucun SQL émis, exit 1).
- **Changement destructif** : migration manuelle `migrations/NNNN_name.sql` avec en première ligne utile
  `-- clot: destructive (<raison>)`, appliquée seulement avec `clot migrate --allow-destructive`.
- **Fichiers** : `NNNN_name.sql` (jamais écrasés, versions strictement croissantes) ;
  `migrations.gen.blood` régénéré (littéral `Vec<sql.Migration>` → zéro `.Fs` au runtime).
- **Ledger** : `sql.migrate` tel quel (`schema_migrations(version, name, checksum)` SHA-256, `tx_write` par
  migration, forward-only, `MigrationMismatch`).
- **Verify** : ordre, checksums, marqueurs destructifs, hash du lock. Exit 0/1/2.
- **Snapshot** : `clot snapshot` écrit `schema.lock.json` (canonique, trié, hash SHA-256) — diffable en PR.
