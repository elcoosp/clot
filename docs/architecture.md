# Architecture de clot

> Compagnon de [`docs/spec.md`](spec.md) (la loi) et [`docs/contracts.md`](contracts.md) (les signatures).
> Décrit les couches, les invariants, la carte des modules et les points d'extension. Vérifié contre
> Blood 0.0.21 et l'état du dépôt au 2026-12-24.

## 1. Vue d'ensemble

clot ne réécrit ni `sql` ni `spatter` : il compose leurs briques publiques en un ORM où le struct
est le schéma.

```
struct Blood (@derive(spatter.<dialecte>.Table, clot.Entity, clot.SoftDelete, ...))
        │
        ├─ @derive(clot.Entity)        → T.query/find/create/save/patch/patch_at/upsert/destroy/page
        ├─ @derive(clot.SoftDelete)    → T.alive/soft_delete/restore
        └─ @derive(clot.Relations)     → R.load(parents)   (type compagnon, pas de champ virtuel)
                │
                ▼
        clot.internal.*                (helpers runtime, non contractuels : table, col, *_with, rel_*)
                │
                ▼
        spatter                        (Select/Insert/Update/Delete typés, Table/Column, DDL par dialecte)
                │
                ▼
        sql                            (sql.Db, sql.Tx linéaire, sql.InTx/savepoints, sql.migrate, QueryBudget)
                │
                ▼
        adaptateurs                    sql.sqlite (bsqlite) · sql.pg (pg, dev-only non audité)
```

Migrations (hors requêtes runtime) :

```
clot.Table { name, create_sql }        (DDL rendu au compile-time par spatter)
        │
        ├─ model_catalog / model_catalog_direct   → Catalog modèle (canonical + hash)
        ├─ live_catalog / live_catalog_pg         → Catalog vivant (introspection)
        └─ migrations/NNNN_name.sql (rejeu)       → Catalog cible (base SQLite mémoire)
                │
                ▼
        clot.migrate.diff(tables, model, target, renames) → clot.Plan { steps, problems, notes }
                │
                ▼
        clot.cli.run(...)              (plan/generate/migrate/check/verify/snapshot/introspect/doctor)
                │
                ▼
        sql.migrate([sql.Migration])   (ledger schema_migrations, checksum SHA-256, forward-only)
```

### Qui appelle quoi

| Appelant | Appelé | Jamais |
|---|---|---|
| code utilisateur | fonctions générées (`T.create`, `R.load`, `T.alive`, …), `T.query()` → spatter | `clot.internal.*` en direct |
| fonctions générées (compile-time, derivers) | `clot.internal.*` (runtime) | SQL écrit à la main |
| `clot.internal.*` | `spatter.select/insert/update/delete`, `spatter.Table/Column`, `sql.Db` | `sql.internal.*`, `spatter.internal.*` hors `uses` |
| `clot.migrate.*` | `spatter`, `sql.Db`, `std.sys.Fs` (fichiers), `std.text`, `std.crypto` (hash) | `sql.migrate` pour le diff |
| `clot.cli.*` | `clot.migrate.*`, `clot.cli.*`, `sql.sqlite` (plan/check), `sql.migrate` (apply) | tables d'un utilisateur |
| `clot.test` | `sql.Db`, `sql.QueryBudgetCtrl` | helpers runtime de clot |

## 2. Invariants

1. **Aucun lazy loading, aucune requête cachée.** Pas d'identity map, pas de change tracking, pas de
   filtrage automatique du soft delete. Le nombre de requêtes est testable : un loader = 1 requête par
   relation (2 pour `many_to_many`, 0 si `parents` est vide), chunk de 500 clés (`REL_CHUNK` privé).
   `T.query()` renvoie un `spatter.Select` : l'utilisateur voit et compose sa requête.
2. **Aucun `DROP`/`RENAME`/`TRUNCATE`/`DELETE` généré.** `clot.migrate.diff` émet un `clot.Problem`
   bloquant pour tout changement non automatisable ; un renommage n'existe que déclaré
   (`--rename` / `renamed_from`) et marqué `destructive` ; l'application exige le marqueur
   `-- clot: destructive` **et** `--allow-destructive`.
3. **Les erreurs SQL restent `sql.Error`, jamais enveloppées.** `NotFound`, `UniqueViolation`,
   `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`, `Usage` passent tel quel. `clot.Error` ne porte
   que `Conflict { expected, actual }` (CAS de version) et `Usage` (entrée/fichiers invalides).
4. **Transactions linéaires et scoped.** Pas de handle stocké, pas d'état global. `sql.tx`/`sql.tx_write`/
   `sql.tx_retry_write` ouvrent une closure ; en variante `_in(tx, …)` ou `provide { sql.InTx(tx.id()) }`.
   Un `fail`/`?` annule tout ; l'imbrication devient un savepoint.
5. **Pas de SQL écrit à la main quand spatter le produit.** Le code émis passe par
   `spatter.select/insert/update/delete` ; `sql.exec`/`sql.scalar` restent une échappatoire documentée
   côté utilisateur, jamais un chemin interne de migration.
6. **API publique uniquement.** `rg 'sql\.internal\.' pkg/clot` = 0 ; `clot.internal.*` est un namespace
   interne non contractuel (aucune garantie de stabilité).
7. **Le struct est le schéma.** Le DDL vient de `T.create_sql()` (spatter). Le catalogue modèle est
   introspecté (ou parsé) depuis ce DDL ; le ledger est celui de `sql.migrate`.
8. **Aucune capability propre à clot.** L'effet runtime est `sql.Db` (plus `std.sys.Clock` quand
   `timestamps: true`) ; le CLI ajoute `.Clock`, `.Fs`, `.Stdio`.

## 3. Carte des modules

### `pkg/clot` (`Package caps: [.Clock]` ; deps `spatter`, `sql`)

| Fichier | Rôle |
|---|---|
| `package.blood` | Manifeste : deps pinnées (spatter `b8f8e088`, `sql`), `test_deps` (`sql.sqlite`, `sql.pg`, `verify`), batches `clot`/`tests` |
| `entity.blood` | Types publics (`Error`, `Page`, `With`, `Table`, `TableDef`, `InternalPk`, `Step`, `Problem`, `ProblemKind`, `Plan`, attributs), traits marqueurs `@deriver` (`Entity`, `SoftDelete`, `Relations`) et helpers runtime `clot.internal.*` (CRUD, CAS, upsert, pagination, soft delete, variantes `_in`) |
| `stamp.blood` | `clot.now_ms()` via `std.sys.Clock.wall().ns / 1_000_000` |
| `relations.blood` | Loaders batchés `clot.internal.rel_children`, `rel_group`, `rel_first`, `rel_belongs_to`, `rel_many_to_many` ; `REL_CHUNK = 500` |
| `derive/entity.blood` | Deriver `@derive(clot.Entity)` : valide les attributs (refus `std.meta.Refused`), émet `ClotNew`/`ClotPatch`, `impl spatter.InsertRow`/`PatchRow`, les fonctions CRUD + `_in`, `impl clot.TableDef` et `clot.InternalPk` |
| `derive/soft_delete.blood` | Deriver `@derive(clot.SoftDelete)` : exige `deleted_at: Option<i64>`, émet `alive`, `soft_delete`, `restore`, `soft_delete_in`, `restore_in` |
| `derive/relations.blood` | Deriver `@derive(clot.Relations)` : exige la sentinelle `_parent`, résout les types cibles dans les champs, émet `R.load(parents)` |
| `*_tests.blood`, `derive/*_tests.blood` | Tests sibling : `entity_tests`, `derive/entity_{save,version,upsert,tx}_tests`, `relations_tests`, `concurrency_tests`, `pbt_tests` |

### `pkg/clot/migrate` (namespace `clot.migrate`)

| Fichier | Rôle |
|---|---|
| `catalog.blood` | Modèle de catalogue (`Catalog`, `TableCat`, `ColCat`, `FkCat`, `IdxCat`), `model_catalog` (replay SQLite mémoire), `model_catalog_direct` (parse DDL), `canonical`, `hash` (SHA-256) |
| `introspect_sqlite.blood` | Introspection d'une base SQLite via `sql.Db` (`PRAGMA table_info` / `index_list` / `index_info` / `foreign_key_list`, `sqlite_master`), `canon_type`, `norm_default`, `live_catalog` |
| `introspect_pg.blood` | Introspection PostgreSQL (`information_schema`, `pg_indexes`) — dev-only, activé par `PG_URL`, non audité |
| `parse_sqlite_ddl.blood` | Parseur DDL spatter → `Catalog` sans base (`catalog_from_ddl`) ; utilisé par `model_catalog_direct` |
| `diff.blood` | `diff(tables, model, target, renames) -> clot.Plan` (règles spec §5.3) et `plan(tables, dialect)` (base scratch) ; aucune destruction silencieuse |
| `props.blood` | Propriétés pures du plan : `is_create_step`, `is_add_column_step`, `p1..p4`, `check_plan` |
| `files.blood` | Lecture `migrations/NNNN_name.sql` (`files`), `file_name`, `next_version`, `migration_name_valid`, `is_destructive`, `has_marker`, type `clot.MigrationFile` |
| `gen.blood` | `render_gen(module, files)` → source Blood `Vec<sql.Migration>` embarquée (`migrations.gen.blood`) |
| `verify.blood` | `verify_files(files)` : ordre, doublons, noms, `up` vide, marqueur destructif |
| `scaffold.blood` | `scaffold_sqlite(cat)` → source Blood d'entités depuis une base existante (`clot introspect`) |
| `*_tests.blood` | `catalog_tests`, `diff_tests`, `props_tests`, `files_tests`, `gen_tests`, `verify` (couvert par `files_tests`), `scaffold_tests`, `parse_sqlite_ddl_tests`, `pg_tests`, `pg_integration_tests` (gated `PG_URL`), `pbt_tests` (`P-diff/safety/create/catalog`), `convergence_tests` (fuzz 24 seeds) |

### `pkg/clot.cli` (`Package caps: [.Clock, .Fs, .Stdio]`, bibliothèque — pas de binaire autonome)

| Fichier | Rôle |
|---|---|
| `main.blood` | `clot.cli.run(tables, argv) -> u8` : dispatch des commandes, `help_text` |
| `args.blood` | `parse_args` pur → `Command` (Help, Plan, Generate, Migrate, Check, Verify, Snapshot, Introspect, Doctor, Invalid) + `parse_rename_spec` |
| `ctx.blood` | Chargement des catalogues : `load_files`, `model_catalog_of`, `replay_catalog`, `live_catalog_of`, `plan_against_replay` |
| `format.blood` | Rendus déterministes : `json_report`, `text_plan`, `text_problems`, `migration_sql`, `json_migrations`, `snapshot_json` |
| `cmd_plan.blood` | `plan` : diff modèle × rejeu, exit 0/1 |
| `cmd_generate.blood` | `generate NAME` : écrit `NNNN_NAME.sql` + `migrations.gen.blood`, jamais partiellement |
| `cmd_migrate.blood` | `migrate` : vérifie, refuse destructif non autorisé, `--dry-run` JSON, applique via `sql.migrate` |
| `cmd_check.blood` | `check` : drift vivant / migrations en attente / migrations à générer |
| `cmd_verify.blood` | `verify` (fichiers) et `snapshot` (`schema.lock.json`) |
| `cmd_introspect.blood` | `introspect --db PATH [--out FILE]` : scaffold depuis une base SQLite |
| `cmd_doctor.blood` | `doctor` : version, toolchain, dialecte, présence des chemins |
| `*_tests.blood` | `args_tests`, `format_tests`, `cli_tests` (bout en bout sous `Clock.Fixed`, `MemFs`, `Stdio.Capture`) |

### Annexes

| Chemin | Rôle |
|---|---|
| `pkg/clot.test/test.blood` | Harnais : `install(tables)`, `queries_used()`, `assert_queries(n)` (pattern `sql.QueryBudget(N)`) |
| `examples/blog`, `examples/inventory`, `examples/ci` | Exemples compilés en tests ; `ci` porte `.github/workflows/clot.yml` |
| `bench/src/bench_tests.blood` + `bench/run.sh` | Bench release/dev, garde-fous de non-régression, `bench/results.json` |
| `fuzz/run.sh` → `convergence_tests.blood` | Fuzz de convergence interne (`diff → apply → canonical`) |
| `refusals/*` + `tools/check_refusals.sh` | Harnais compile-fail des refus de derive (9 cas + témoin positif) |
| `docs/contracts.md`, `docs/status.md`, `docs/usage.md`, `docs/cookbook.md`, `docs/concurrency.md` | Contrats gelés, état, guide CLI, recettes, concurrence |
| `skills/clot/SKILL.md` | Recettes agent |

## 4. Décisions structurantes

### ADR (condensées de `docs/spec.md` Annexe A)

| # | Décision | Conséquence |
|---|---|---|
| ADR-01 | Base = `spatter`, pas de builder concurrent | Couplage : spatter est pinné par commit dans `package.blood`/`package.lock` ; toute lacune est proposée upstream, pas de fork |
| ADR-02 | Pas d'ActiveRecord | Pas d'état mutable ni de `row.save()` : fonctions statiques sur l'entité, valeurs Blood |
| ADR-03 | Relations en type compagnon | Le struct d'entité reste un `sql.Row` exact ; type cible porté par le champ (`Vec<Post>`), `parent` résolu par le compilateur |
| ADR-04 | Migrations par introspection croisée + base de rejeu | Pas de parsing DDL obligatoire ; `schema.lock.json` optionnel (revue humaine) |
| ADR-05 | Ledger = `sql.migrate` | Checksum SHA-256, ordre, `MigrationMismatch` fournis par `sql` |
| ADR-06 | Pas de `DROP`/`RENAME` générés | Un changement destructif est un `Problem`, migration manuelle marquée + flag |
| ADR-07 | `fails { sql.Error }` direct | Erreurs typées préservées ; `clot.Error` seulement pour `Conflict`/`Usage` |
| ADR-08 | Timestamps/version/soft delete = opt-ins de derive séparés | Champs explicites dans le struct ; `soft_delete` ne filtre jamais automatiquement |
| ADR-09 | CLI = package séparé | Contrainte bloodborm (deux `main` + `sql.sqlite` → `unsupported generics` en 0.0.21) |
| ADR-10 | Pas de capability `clot.Db` | L'effet est `sql.Db` (+ `std.sys.Clock` si timestamps), fourni par les adaptateurs |

### Révisions de contrat du 2026-12-24 (détaillées dans `docs/contracts.md`)

- **`update`/`delete` → `save`/`destroy`** : spatter émet déjà `T.update()`/`T.delete()` (builders).
- **`T.ClotNew`/`T.ClotPatch`** : `std.meta` ne permet pas de nommer `T.New`/`T.Patch` dans le code émis.
- **Pas de `find_by_<champ>`** : `outputs` n'accepte que `{T}`.
- **Helpers émis ciblant SQLite** (`spatter.sqlite.Sqlite`) : le dialecte de `T.table()` n'est pas lisible par le deriver.
- **`_parent: Option<Parent> = .None` obligatoire** dans les structs `@derive(clot.Relations)` : le deriver ne peut pas résoudre `parent: "…"` seul.
- **`@derive(clot.SoftDelete)` séparé** : `soft_delete: true` sur `@clot.Entity` est refusé avec message de migration.
- **`clot.Error` réduit à `Conflict | Usage`** (WP-7.3) ; `plan`/`generate` expriment les blocages par `Plan.problems` et le code de sortie.
- **`model_catalog_direct`** (WP-7.1) : catalogue modèle sans base par parse DDL ; équivalence prouvée, pas encore branché dans `diff`/`plan`.

## 5. Points d'extension

- **spatter direct** : `T.query()` renvoie `spatter.Select<D, T>` ; `T.cols().<champ>` expose `Expr`/`Column` typés (filtres, `order`, `limit`, joins, CTE, agrégats). Tout ce que spatter accepte reste disponible sans wrapper clot.
- **Projections typées** : `@derive(spatter.Projection, Eq, Show)` sur un DTO, puis `Dto.select(.{ title: c.title.pick(), … }).from(T.table()).all()?` (exemple vérifié : `docs/cookbook.md` §12).
- **Types custom / newtypes** : pour un type que `sql.Row` refuse (types raffinés), utiliser un newtype + `FromVal`/`ToVal` (piste v1, voir `docs/roadmap.md` §9) ; les colonnes clot restent des scalaires `sql.Row` (`i64`, `str`, `bool`, `Option<T>`).
- **Échappatoire SQL** : `sql.exec`, `sql.scalar`, `sql.query_opt<T>`, `sql.query_as<T>` restent accessibles ; le DDL de référence demeure celui des entités (`clot.Table`).
- **Autre dialecte** : ajouter un deriver/parseur (`introspect_pg` est le précédent) ; les helpers runtime clot v1 ciblent SQLite.
- **Nouvelle commande CLI** : variante dans `Command` (`args.blood`) + module `cmd_*.blood` + rendu dans `format.blood` + tests `args_tests`/`cli_tests`.
- **Propriétés** : les prédicats purs de `pkg/clot/migrate/props.blood` et le harnais `verify.property` (`pkg/verify` du toolchain, test_dep) sont le point d'entrée pour de nouvelles propriétés.

Ce que clot **n'est pas** : ActiveRecord, lazy loading, dirty checking, identity map, cache 2e niveau,
down-migrations, DSL propriétaire, filtrage auto du soft delete, MySQL garanti.
