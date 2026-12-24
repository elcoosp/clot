# État clot — v0.3.0 (pré-alpha, 2026-12-24)

Base : `docs/roadmap.md` §0, `docs/contracts.md`, `bench/README.md`, `fuzz/README.md` et les rapports de WP.
Vérifié le 2026-12-24 (WP-10.1) : `blood check` ok ; `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench`
→ 165 tests passés, 0 échec (+2 `examples/inventory`, hors CI → 167 au total). `sh tools/check_docs.sh` → ok (exit 0).

Audit « production ready » (12 axes, statut + preuves) : [`docs/production-readiness.md`](production-readiness.md).

Documentation d'usage : guide pas-à-pas [`docs/usage.md`](usage.md) (CLI, codes 0/1/2, `--rename`,
`--allow-destructive`, `introspect`) · 12 recettes vérifiées [`docs/cookbook.md`](cookbook.md).

| Composant | État | Tests | Limites / écarts |
| --- | --- | --- | --- |
| `@derive(clot.Entity)` — CRUD, timestamps, version CAS, upsert, pagination, `_in(tx)` | Livré (WP-1.1, WP-1.1b, WP-11.1) | `entity_tests`, `entity_save_tests`, `entity_version_tests`, `entity_upsert_tests`, `entity_tx_tests`, `entity_pg_tests` (Recorder PG + intégration `PG_URL`) | `alive`/`soft_delete`/`restore` viennent de `@derive(clot.SoftDelete)` (WP-5.4) ; dialecte `sqlite` (défaut) ou `pg` via l'attribut `dialect` ; pas de `find_by_<champ>` ; payloads `T.ClotNew`/`T.ClotPatch` ; moteur PG dev-only |
| `@derive(clot.Relations)` — `has_many`, `has_one`, `belongs_to`, `many_to_many`, chunk 500 | Livré (WP-3.1, WP-11.1) | `relations_tests`, `entity_pg_tests` (has_many pg) + `P-loader` | Champ sentinelle `_parent` obligatoire ; cibles `belongs_to`/`many_to_many` doivent dériver `clot.Entity` ; dialecte `sqlite`/`pg` |
| `clot.test` — harnais SQLite mémoire, `QueryBudget` | Livré (WP-1.3) | `harness_tests` | SQLite mémoire uniquement |
| `clot.migrate` SQLite — catalogue, hash, diff, plan, propriétés P1–P4 | Livré (WP-2.1/2.2, WP-7.1, WP-8.1) | `catalog_tests`, `parse_sqlite_ddl_tests` (équivalence parse DDL ↔ replay, 64 schémas), `diff_tests`, `props_tests`, `pbt_tests` (`P-diff`, `P-safety`, `P-create`, `P-catalog`) | Aucun `DROP`/`ALTER COLUMN`/reconstruction ; chaque cas non automatique est un `Problem` bloquant ; `model_catalog_direct` (parse DDL spatter, sans base) est le chemin par défaut de `diff.plan` et du CLI ; `model_catalog` (replay SQLite) reste la référence d'équivalence des tests |
| `clot.migrate` fichiers — `NNNN_name.sql`, marqueur destructif, `gen`, `verify` | Livré (WP-2.3) | `files_tests`, `gen_tests` | Forward-only, pas de down-migrations |
| `clot.cli` — `plan`, `generate`, `migrate`, `check`, `verify`, `snapshot`, `doctor`, `--rename` | Livré (WP-2.4/2.5/2.6, WP-9.3) | `cli_tests`, `args_tests`, `format_tests`, `e2e_tests` (parcours production sur fichier SQLite temporaire : generate/verify/migrate/check, WAL, entités, idempotence, drift) | Bibliothèque (`clot.cli.run`) ; pas de binaire autonome ; lint 0 warning ; `e2e_tests` écrit sur disque réel (dossier `TempDir` nettoyé par `defer`) |
| `introspect_pg` — catalogue PostgreSQL | Livré, dev-only (WP-4.1/4.1b) | `pg_tests` via `sql.Recorder` ; `pg_integration_tests` (`pg integration`) réel gated `PG_URL`, no-op sans serveur | Aucun serveur PG en CI (test gated) ; non audité ; `current_schema()` seul ; `indexdef` simple ; précision des types perdue ; FK composites approximées |
| Propriétés `pkg/verify` | Livré (WP-4.5a) | `P-diff`, `P-safety`, `P-create`, `P-catalog` (`migrate/pbt_tests`), `P-pagination`, `P-loader` (`pbt_tests`) | Nombre de trials modeste (tests rapides, pas ≥ 200 trials) |
| Concurrence, transactions, retries (`docs/concurrency.md`) | Livré (WP-7.2, WP-10.4) | `concurrency_tests` (12) : tx multi-op commit/rollback, `tx_retry_write` Busy scripté/succès/épuisement, CAS `Conflict { expected, actual }`, 500 `create_in`, pagination 200/25, `scope`/`fork` Déterministe, PoolTasks réel : 4 writers × 25 (100 lignes), CAS concurrent (1 gagnant + 1 Conflict), CAS avec relecture (version 2), Busy non retenté (`MemoryWith(busy_ms: 0)`) | SQLite mémoire (pool sérialise les writers, `busy_ms` 5000 par défaut) ; `.Scheduler` ajouté aux `test_caps` de `pkg/clot` ; retries immédiats sans backoff ; pas de test fichier WAL (couvert par `sql.sqlite`) |
| Fuzz de convergence | Livré (WP-4.5b) | `convergence_tests` (24 seeds LCG ; ~46 s en dev) | Convergence interne `diff → apply → canonical`, pas différentiel `sqlite3` CLI ; 3 000 cas visés non atteints |
| Fuzz différentiel `sqlite3` | Livré (WP-10.3, WP-11.3) | `fuzz/differential.py` + sonde `differential_probe_tests.blood` : 500 cas seed 1, 2 000 cas seeds 1–3, 5 000 cas seed 42 → 0 échec ; plans sans problem appliqués et vérifiés | `catalog_from_ddl` == introspection `sqlite3` ; plans sans problem vérifiés par application réelle ; problems vérifiés contre différences réelles ; DDL générés alignés spatter (`STRICT`, `WITHOUT ROWID`, `CHECK`, PK composites, `AUTOINCREMENT`, défauts NULL/boolean) ; pas de `GENERATED` (non productible par spatter), évolutions restreintes (pas de `RENAME`/données) |
| Bench | Livré (WP-4.5b, WP-7.1, WP-8.1, WP-9.1) | `bench/src/bench_tests.blood` | Release 200 iters, SQLite Memory, Mac mini M4 ([`docs/benchmarks.md`](benchmarks.md)) : p50 `crud.create` 9,3 µs, `find` 7,2 µs, `patch` 9,2 µs, `page(25)` 12,4 µs, `create_many(500)` 0,52 ms, `R.load(1000)` 10,8 ms vs N+1 61,9 ms (0,17×), catalogue direct 100 tables 0,217 ms vs replay 36,5 ms, `diff` 100 tables 0,113 ms, `LogQueries` ~+0 µs ; baselines spatter/sql dans `bench/results.json` ; limites : Memory mono-thread, pas de disque/PG/inter-ORM |
| `examples/blog` | Livré (WP-4.3/4.4) | `examples/blog/src/blog_tests.blood` (7 tests) | `examples/inventory` (2 tests, hors CI) et `examples/ci` (workflow `clot.yml`, 0 test Blood) livrés en 0.2.0 |
| Golden SQL | Livré (WP-11.2) | `golden_sql_tests` (13) + `derive/golden_relations_tests` (3) : capture via `sql.Recorder`, compare le texte exact (colonnes, WHERE, ORDER BY, LIMIT, `?`) et le type/ordre/nombre des binds pour create, find, find_or_fail, exists, patch, save CAS, patch_at, destroy, page, upsert, soft_delete, restore, has_many/belongs_to/many_to_many ; valeur hostile prouvée dans les binds uniquement | SQLite (helpers v1) ; les goldens verrouillent la forme émise par spatter/sql — toute évolution intentionnelle de forme exige de mettre à jour les goldens |
| Observabilité (`clot.LogQueries`, [`docs/observability.md`](observability.md)) | Livré (WP-8.3) | `observe_tests` (2) : `create`/`find` + DML/batch/transactions/savepoint, cible `clot.query`, aucune fuite hors couche | Pas de `clot.Observer` Noop/Metrics ; pas de timing dans `clot.query` (utiliser `sql.SlowLog`) ; détection de table simple (1 token) |
| Sécurité ([`docs/security.md`](security.md)) | Livré (WP-9.4) | `pkg/clot/security_tests` (9) : identifiants hostiles quotés par diff, valeurs liées, scaffold, marqueur destructif, `LogQueries` sans valeurs ; `pkg/clot.cli/security_tests` (8) : `--rename`, noms de migration, chemins, `migrate --allow-destructive` | Détection destructive lexicale (faux positifs acceptés, dollar-quoting PG non reconnu) ; `--allow-destructive` = choix conscient ; DDL `create_sql` et fichiers `.sql` exécutés tels quels |

## Entités dialecte-génériques (WP-11.1, 2026-12-24)

- Runtime `pkg/clot/entity.blood` et `pkg/clot/relations.blood` paramétré par `D: spatter.Dialect` :
  les helpers `clot.internal.*<D, T, …>` ciblent SQLite (`spatter.sqlite.Sqlite`) ou PostgreSQL
  (`spatter.pg.Pg`) sans duplication.
- Nouvelle clé d'attribut `dialect: "sqlite" | "pg"` sur `@clot.Entity`, `@clot.SoftDelete` et
  `@clot.Relations` (défaut `"sqlite"`, valeur inconnue = refus clair). API publique des fonctions générées
  inchangée ; `TableDef.create_sql()` émet le DDL du dialecte déclaré.
- Tests : suite SQLite inchangée + `pkg/clot/derive/entity_pg_tests.blood` (Recorder Postgres : `$N`,
  identifiants quotés, décodage, CRUD/CAS/upsert/page/soft-delete/relations ; intégration réelle
  `if clot.migrate.pg_enabled()` = no-op sans `PG_URL`).
- **Le moteur PG reste dev-only** (crypto/TLS Blood non audités) ; le cœur prod reste SQLite.

## Durcissement sécurité (WP-9.4, 2026-12-24)

- Modèle de menace, garanties et limites : [`docs/security.md`](security.md).
- Correctif : le commentaire `// default …` du scaffold `introspect` passe désormais par `attr_escape`
  (saut de ligne neutralisé) ; un `DEFAULT` multi-ligne issu d'une base SQLite ne peut plus injecter
  de lignes de code Blood dans le source généré.
- Tests adverses : `pkg/clot/security_tests.blood` (9) et `pkg/clot.cli/security_tests.blood` (8).

## Audit API publique (WP-7.3, 2026-12-24)

- Inventaire `rg '^pub ' pkg/clot` : chaque symbole public restant est soit utilisé (code/tests), soit documenté
  comme point d'entrée (derivers, attributs, dev-only PG), soit `clot.internal.*` explicitement interne.
- Retirés : `clot.Error.NotFound`/`Blocked`/`Destructive`/`Drift` (jamais levés), `TableDef.as_table`,
  `clot.migrate.is_rename_step`, `clot.internal.find_by`, `clot.REL_CHUNK` (privé).
- `docs/contracts.md` réécrit : types publics exacts, correspondance des erreurs, API `clot.migrate` complète,
  section « Surface publique stable » ; `clot.migrate.apply` (cité à tort) remplacé par `sql.migrate`.
- Vérifié (WP-9.2) : `docs/spec.md` ne cite plus les variantes d'erreur retirées ni `clot.migrate.apply` ;
  il restait périmé sur §4.2 (noms `New`/`Patch`/`update`/`delete`, finder par champ unique, MySQL) — résolu
  par WP-10.1 ci-dessous.

## Convergence docs ↔ code (WP-10.1, 2026-12-24)

- `docs/spec.md` §1–§7 réalignés sur le code livré (v0.3.0) : attributs (`soft_delete: true` refusé,
  `renamed_from` inactif, `find_by` refusé), fonctions générées (`save`/`destroy`, `ClotNew`/`ClotPatch`,
  dialecte SQLite, `_in(tx)`), relations (`_parent`, chunk 500), `clot.Error` = `Conflict | Usage` + `sql.Error`
  non enveloppé, modules (`model_catalog_direct`/`catalog_from_ddl`, `scaffold_sqlite`, `LogQueries`, pas de
  `clot.migrate.apply`), migrations (parse DDL par défaut, replay SQLite, PG dev-only) et gates réels
  (G1–G10, CI réelle, écarts connus).
- `tools/check_docs.sh` : échoue (exit 1) si un motif d'API périmée subsiste dans `README.md`, `docs/spec.md`,
  `docs/usage.md`, `docs/cookbook.md` ou `skills/clot/SKILL.md`, ou si un chemin cité n'existe pas.
  Exécuté sur les docs : `ok: docs conformes`, exit 0.
- `README.md` remis à v0.3.0 : `examples/inventory` et `examples/ci` marqués livrés, limite obsolète
  `alive`/`soft_delete`/`restore` retirée, mentions `pkg/sql`/`pkg/verify` remplacées par les noms de paquets.

## Gates et CI

- CI principale (`.github/workflows/ci.yml`) : 6 jobs **bloquants**, tous avec `timeout-minutes`.
  - `check` (10 min) : `blood check`, `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench`.
  - `test` (20 min) : `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory`
    (le bench a son propre job).
  - `pbt` (15 min) : `blood test pkg/clot -k "P-"` puis `blood test pkg/clot -k convergence`
    (`-k` n'accepte pas d'alternance `P-|convergence` : deux étapes). Bloquant.
  - `refusals` (10 min) : harnais compile-fail `tools/check_refusals.sh` (9 cas `refusals/*` attendus en échec avec `rejected derive_attr` + motif, 1 témoin positif).
  - `pg` (10 min) : service `postgres:16-alpine` (port 5432, healthcheck `pg_isready`), `PG_URL` sur
    `127.0.0.1:5432`, `blood test pkg/clot -k "pg integration"`. Le test crée un schéma temporaire,
    introspecte et supprime. Vérifié en local (Mac mini, Docker) avec la même URL.
  - `bench` (10 min) : `./bench/run.sh --quick` (20 itérations).
- Pas de job `docs` : `tools/check_docs.sh` n'existe pas encore dans le dépôt.
- Le test `pg integration` (`pg_integration_tests.blood`) reste un no-op en local sans `PG_URL`.
  Recette locale (Docker) :
  `docker run --rm -d --name clot-pg -p 5433:5432 -e POSTGRES_PASSWORD=postgres postgres:16-alpine`,
  puis `PG_URL='postgres://postgres:postgres@127.0.0.1:5433/postgres?sslmode=disable' blood test pkg/clot -k "pg integration"`,
  puis `docker rm -f clot-pg`.
