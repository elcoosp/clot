# Changelog

Toutes les évolutions notables de clot sont consignées ici.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et le versionnage
[Semantic Versioning](https://semver.org/lang/fr/) (0.x : API expérimentale).

## [0.5.0] — 2026-12-24

### Added

- Entités dialecte-génériques : `@derive(clot.Entity, ...)` accepte `dialect: "sqlite"` (défaut) ou
  `dialect: "pg"` sur `EntityAttrs`, `SoftDeleteAttrs`, `RelationAttrs` ; runtime
  `clot.internal.<op><D, T, …>` paramétré par `D: spatter.Dialect` (SQL `$N`, `RETURNING`, `ON CONFLICT`).
  DDL `pg_create_table_sql`, tests `sql.Recorder(Postgres)` et test d'intégration réel gate `PG_URL`
  (`pkg/clot/derive/entity_pg_tests.blood`). PG reste dev-only (crypto/TLS Blood non audités).
- Tests golden SQL : 16 tests (`pkg/clot/golden_sql_tests.blood`, `pkg/clot/derive/golden_relations_tests.blood`)
  verrouillant texte SQL exact, binds typés/ordonnés et neutralisation d'une valeur hostile
  `'); DROP TABLE gs_users; --`.
- Fuzz DDL étendu (`fuzz/differential.py`) : `STRICT`, `WITHOUT ROWID`, `CHECK`, PK composites,
  `AUTOINCREMENT`, `NOT NULL UNIQUE`, défauts variés, `NUMERIC` hors STRICT, `IF NOT EXISTS`.

### Fixed

- `catalog_from_ddl` : pour une table `WITHOUT ROWID` à clé primaire `INTEGER`, SQLite numérote l'index PK
  après les index `UNIQUE` (`_2`, `_3`) ; le catalogue attribuait `_1` et le diff driftait à tort
  (régression testée dans `parse_sqlite_ddl_tests.blood`).

## [0.4.0] — 2026-12-24

### Added

- Fuzz différentiel contre `sqlite3` : `fuzz/differential.py` (stdlib Python) + sonde Blood
  `differential_probe_tests.blood` ; 0 divergence sur 1000 cas × 3 seeds et 5000 cas seed 42.
- Concurrence réelle `PoolTasks` : 4 writers × 25 `create_in` sous `tx_retry_write`, CAS concurrent,
  Busy sans retry (12 tests `concurrency`) ; `.Scheduler` ajouté aux `test_caps` de `pkg/clot`.
- CI complète et bloquante : jobs `check`, `test`, `pbt`, `refusals`, `pg` (service postgres:16),
  `bench --quick`, `docs` (7 jobs, plus de `continue-on-error`).
- `tools/check_docs.sh` : échoue si un motif d'API périmée réapparaît dans les docs ou si un chemin cité
  n'existe pas.

### Changed

- `docs/spec.md` réaligné sur le code livré (révision 2026-12-24) ; README v0.4.0 ; `docs/contributing.md`
  et `docs/status.md` à jour.

## [0.3.0] — 2026-12-24

### Added

- Benchmarks honnêtes et reproductibles (`bench/`, `docs/benchmarks.md`) : 11 scénarios avec baselines
  spatter/sql/N+1, warmup, N itérations, min/p50/p95/max, `bench/results.json` (env, version, date) ;
  `bench/run.sh [--release|--dev] [--quick]`.
- Audit « production ready » sur 12 axes avec preuves : `docs/production-readiness.md`.
- Tests e2e sur fichier SQLite réel (`pkg/clot.cli/e2e_tests.blood`) : generate → verify → migrate → check,
  WAL, entités sur le fichier, idempotence, drift ; `docs/usage.md` §11.
- Revue de sécurité (`docs/security.md`) + 17 tests adverses (`pkg/clot/security_tests.blood`,
  `pkg/clot.cli/security_tests.blood`) ; harnais `tools/check_refusals.sh` (10/10).

### Fixed

- **Sécurité** : `scaffold_sqlite` (`introspect`) neutralise les sauts de ligne dans un `DEFAULT` multi-ligne
  (un défaut SQLite pouvait injecter des lignes de code Blood dans le source généré).
- `page(after, 0)` renvoyait 1 ligne au lieu d'une page vide.
- Bench lancé directement (`blood test bench`) ne dépasse plus le timeout par défaut (5 itérations,
  `bench/run.sh` force 200).

## [0.2.0] — 2026-12-24

### Added

- `clot introspect --db PATH [--out FILE]` : scaffold d'entités Blood depuis une base SQLite existante
  (`clot.migrate.scaffold_sqlite`, types/`Option`/PK/unique/default/FK).
- Catalogue modèle **sans replay DDL** : `clot.migrate.catalog_from_ddl` / `model_catalog_direct`
  (parseur dédié aux DDL `spatter.sqlite.create_table_sql`, équivalence prouvée sur 64 schémas
  aléatoires + cas limites). `diff.plan` et le CLI l'utilisent par défaut : **0,22 ms pour 100 tables**
  contre ~36 ms par replay.
- Observabilité : layer `clot.LogQueries` au-dessus de `sql.Db` (logs `std.Log` target `"clot.query"`,
  kind/table/param_count) + `docs/observability.md`.
- Exemples `examples/inventory` (version, soft-delete, pagination keyset, transactions, QueryBudget) et
  `examples/ci` (+ `.github/workflows/clot.yml`).
- Harnais compile-fail `refusals/` (9 cas + témoin) et `tools/check_refusals.sh` (+ job CI `refusals`).
- Tests de concurrence (`pkg/clot/concurrency_tests.blood`) : tx, retries Busy, CAS Conflict, stress,
  pagination, scope/fork déterministe.
- Docs : `architecture.md`, `contributing.md`, `concurrency.md`, `cookbook.md` (12 recettes),
  `usage.md`, `observability.md`.

### Changed

- `clot.Error` réduit à `Conflict | Usage` (variantes jamais levées retirées), orphelins supprimés
  (`TableDef.as_table`, `is_rename_step`, `clot.internal.find_by`), `docs/contracts.md` aligné.
- CLI : `--rename <table>.<from>:<to>` (répétable) pour `plan`/`generate`, lint `pkg/clot.cli` à 0 finding.
- `blood lint` : 0 finding sur tout le workspace (pkg, exemples, bench).

### Fixed

- `bench/run.sh` (flag `--release` dupliqué), conflit d'éditions de docs, clones inutiles.

## [0.1.0] — 2026-12-24

Première version publiable : **pré-alpha**, cible d'exécution SQLite (`sql.sqlite`), toolchain Blood 0.0.21.
PostgreSQL est expérimental et non audité.

### Added

- `@derive(clot.Entity)` : `query`, `find`, `find_or_fail`, `exists`, `create`, `create_many`, `save`,
  `patch`, `patch_at`, `upsert`, `destroy`, `page`, `alive`, `soft_delete`, `restore`, `TableDef`,
  `impl clot.InternalPk`, et les variantes `_in(tx)` de ces fonctions.
  Opt-ins d'attribut : `timestamps`, `version` (CAS optimiste), `soft_delete`, `conflict` (cible d'upsert),
  `renamed_from`. Payloads miroirs `T.ClotNew` / `T.ClotPatch`.
- `@derive(clot.Relations)` : `R.load(parents)` batché pour `has_many`, `has_one`, `belongs_to`,
  `many_to_many`, avec chunking par 500 clés, `order`/`limit` côté CRUOR, `Vec<clot.With<M, R>>`,
  champ sentinelle obligatoire `_parent: Option<Parent> = .None`.
- `clot.migrate` : catalogue SQLite (`PRAGMA table_info` / `foreign_key_list` / `index_list` /
  `sqlite_master`), catalogue canonique + hash SHA-256, `diff` / `plan` avec `Problem` bloquants
  (`MissingInDb`, `MissingInModel`, `TypeChanged`, `NullabilityChanged`, `DefaultChanged`,
  `UniqueChanged`, `ForeignKeyChanged`, `PrimaryKeyChanged`, `NeedsRewrite`), fichiers `NNNN_name.sql`,
  marqueur `-- clot: destructive (<raison>)`, rendu du module `migrations.gen.blood`, `verify_files`,
  renommages `Rename` (`--rename <table>.<from>:<to>`), propriétés P1–P4.
- `clot.cli` : bibliothèque `clot.cli.run(tables, argv) -> u8` avec `plan`, `generate`, `migrate`,
  `check`, `verify`, `snapshot`, `doctor` ; flags `--json`, `--dir`, `--db`, `--gen`, `--dry-run`,
  `--allow-destructive`, `--rename` ; codes de sortie 0 (ok), 1 (bloqué/drift/problème), 2 (usage).
- `clot.test` : harnais SQLite mémoire (`install`, `assert_queries`) et budget `sql.QueryBudget`.
- `examples/blog` : exemple bout en bout (entités, relations `has_many`/`belongs_to`/`many_to_many`,
  migration `0001_init.sql`, CLI embarqué, transaction, tests SQLite mémoire).
- `pkg/clot/migrate/introspect_pg.blood` : introspection d'une base PostgreSQL (`information_schema`,
  `pg_indexes`) vers `Catalog`, testée via `sql.Recorder`, plus test d'intégration réel gated par `PG_URL`
  (`pg_integration_tests.blood`, no-op sans serveur) ; `pg_enabled()` reflète `PG_URL`.
- Propriétés `pkg/verify` : `P-diff`, `P-safety`, `P-create`, `P-catalog`, `P-pagination`, `P-loader`.
- Fuzz de convergence des migrations (24 seeds LCG) dans `pkg/clot/migrate/convergence_tests.blood`
  et script `fuzz/run.sh`.
- Bench `bench/` (catalogue 3/100 tables, `diff(cat, cat)` 3/100 tables, CRUD create+find) et
  `bench/run.sh` ; résultats de référence dans `bench/README.md`.
- Documentation : `docs/contracts.md`, `docs/migrations.md`, `docs/roadmap.md`, `docs/spec.md`,
  `docs/status.md`, `skills/clot/SKILL.md` (8 recettes), `README.md`.
- CI GitHub Actions : `blood check`, lint, tests `pkg/clot`, `pkg/clot.cli`, `pkg/clot.test`,
  `examples/blog`, `bench`, et job optionnel pbt/fuzz (`-k P-` et `-k convergence`).

### Changed

- Révision de contrat (2026-12-24) : `T.update` / `T.delete` restent les builders `spatter` ; clot émet
  `T.save(row)` (CAS) et `T.destroy(id)`.
- Les payloads d'écriture sont `T.ClotNew` et `T.ClotPatch` (pas de `T.New`/`T.Patch` nommables dans le code émis).
- Pas de `find_by_<champ>` généré : `T.query().filter(T.cols().<champ>.eq(x)).opt()?`.
- `@derive(clot.Relations)` exige désormais le champ sentinelle `_parent`.
- `soft_delete` est un opt-in et ne filtre rien automatiquement (ajouter `.filter(T.alive())`).
- Cible d'exécution v1.0 = SQLite ; les helpers émis par le deriver ciblent `spatter.sqlite.Sqlite`.
- `examples/*` et `bench` sont membres du workspace Blood ; le CLI est une bibliothèque, pas un binaire autonome.

### Fixed

- Aucun correctif de comportement : première version. (Le cache compilateur `.blood/` n'est plus suivi,
  `bench/results.json` est une sortie générée ignorée par git, et `pkg/clot.cli` est sans avertissement lint.)

### Limites connues (v0.1.0)

- **PostgreSQL** : introspection livrée (tests `sql.Recorder` + intégration réelle gated `PG_URL`,
  no-op sans serveur ; aucun serveur PG en CI). Non audité, dev-only.
  Limites de l'introspection PG : `current_schema()` seul, pas de schémas multiples ; parsing simple de
  `indexdef` (pas d'index d'expression/partiel/include) ; précision des types perdue
  (`varchar(255)` → `TEXT`) ; FK composites approximées ; `unique` = contraintes mono-colonne.
- **Soft delete** : `alive`, `soft_delete`, `restore` (et leurs variantes `_in`) sont émis même sans
  `soft_delete: true` (WP-1.1c en attente) ; les appeler sur une entité sans `deleted_at` échoue.
- **Dialecte** : le deriver ne lit pas le dialecte de `T.table()` ; les helpers entité ciblent SQLite.
- **Fuzz** : convergence interne `diff → apply → canonical` sur 24 seeds, pas un fuzz différentiel contre
  `sqlite3` CLI (3 000 cas visés non atteints).
- **Bench** : `catalog 100 tables` ≈ 38,5 ms en release (budget indicatif 40 ms) ; en mode dev ≈ 778 ms.
  Les budgets `diff` (3 tables ≤ 10 ms, 100 tables ≤ 40 ms) sont largement respectés.
- **Migrations** : aucun `DROP`, `ALTER COLUMN` ni reconstruction de table généré ; tout cas non
  automatique reste un `Problem` bloquant. Pas de down-migrations. Pas de MySQL.
- **Observabilité** : pas d'option `clot.Observer` dédiée (les couches `sql.SlowLog` / `QueryBudget` /
  `Recorder` restent utilisables) ; `examples/inventory` et `examples/ci` non livrés.
