# État « production ready » — audit WP-9.2

> Audit daté du 2026-12-24, base `main` = `0d85a27` (tag `v0.2.0`), toolchain Blood **0.0.21**,
> travaillé sur la branche `w9-prodready`. Chaque statut renvoie à une preuve vérifiable :
> fichier + ligne, ou commande + sortie exacte. Aucun chiffre n'est estimé.

Verdict global : **bon pour un usage SQLite en pré-alpha (0.x)** — pas pour une 1.0 tant que les
points « blockers » ci-dessous restent ouverts. Aucune injection SQL, aucun trap/assert dans le code
de bibliothèque, aucune migration destructive générée ; les écarts sont surtout de la CI, des docs
périmées et l'absence de licence.

## Synthèse

| # | Axe | Statut | Preuve courte |
|---|---|---|---|
| 1 | Sûreté SQL | PASS | spatter valide + quote ; `sql.ident` pour les PRAGMA ; `quote_ident` pour le DDL diffusé |
| 2 | Gestion d'erreurs | PASS | 4 `catch` en lib, tous documentés ; 0 `??` ; `fails { sql.Error[, clot.Error] }` |
| 3 | Traps/asserts (lib) | PASS | 0 occurrence ; `blood lint` = 0 finding |
| 4 | Migrations | PASS | aucun DROP/RENAME hors `--rename` marqué ; checksum `sql.migrate` ; `--dry-run` |
| 5 | Concurrence / ownership | PASS | 0 `static`/`global`/`Shared` ; tx linéaires ; maps locales bornées ; 8 tests |
| 6 | Observabilité | PASS | `clot.LogQueries` : kind/table/param_count, jamais les valeurs ; 2 tests |
| 7 | Tests | PASS | 146 tests verts (CI) + 2 `examples/inventory` = 148 ; pbt, fuzz, 10 refus |
| 8 | CI | PARTIAL | pas de PG, pbt/fuzz `continue-on-error`, pas de bench release, `inventory` absent |
| 9 | Dépendances & crypto | PASS* | toolchain 0.0.21, spatter rev pinnée, `sql.pg` test-only ; *pas de LICENSE ; PG non audité |
| 10 | Compatibilité & versioning | PARTIAL | tags v0.1.0/v0.2.0 + CHANGELOG, mais README/status disent encore v0.1.0 ; tiers d'API non typés |
| 11 | Docs | PARTIAL | 5 exemples vérifiés (2 recompilés) ; dérive connue README/status/architecture/spec |
| 12 | Limites connues | PASS | documentées (SQLite-only, PG dev-only, pas de down/lazy/pool, etc.) |

Commandes exécutées (dans ce worktree, `export PATH="$HOME/.blood/bin:$PATH"`) :

```text
blood check                                                       -> ok: check
blood lint pkg/clot pkg/clot.cli pkg/clot.test                    -> ok: 0 lint findings
blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/* bench   -> ok: 0 lint findings
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench
    -> ok listed=0 picked=146 executed=146 passed=146 failed=0 skipped=0 refused=0 (91,7 s)
blood test examples/inventory                                     -> picked=2 executed=2 passed=2
sh tools/check_refusals.sh                                        -> 10 lignes OK (9 cas + témoin), exit 0 (27,6 s)
```

## 1. Sûreté SQL — PASS

- Requêtes runtime : 100 % via spatter (`spatter.select/insert/update/delete`), qui **valide** les
  identifiants (`validate_ident`) et les quote au rendu — `.blood/pkgs/ed8b304…/src/sql_ast.blood:187-189`
  (`SqlWriter.ident`) ; les valeurs passent en paramètres liés (`spatter.Column.eq`, `in_array`, etc.,
  `pkg/clot/entity.blood:285-339`, `pkg/clot/relations.blood:50-53,150-152,241-243`).
- Introspection SQLite : seuls littéraux `sql"…"` avec identifiant interpolé par `sql.ident`, qui
  valide (`validate_ident`) et quote : `pkg/clot/migrate/introspect_sqlite.blood:93,96,97,103` ;
  requête sans paramètre : ligne 155.
- Introspection PG : 4 requêtes constantes sans interpolation (`pkg/clot/migrate/introspect_pg.blood:224-227`).
- DDL émis par `diff` : identifiants passés par `quote_ident` (double les `"`) —
  `pkg/clot/migrate/diff.blood:255-265`, utilisé lignes 270-313. Ce n'est pas `sql.validate_ident`
  (fonction locale), mais l'échappement est correct et les noms viennent du modèle compilé ou de
  l'introspection, jamais d'une entrée runtime. Écart de forme, pas de sécurité.
- `rg 'concat'|'format'` sur SQL : aucune concaténation de valeur dans une chaîne SQL exécutée.
- Tests : `pkg/clot/migrate/diff_tests.blood` (16), `props_tests.blood` (P1–P4, P-safety),
  `files_tests.blood` (`is_destructive` hors commentaires/littéraux).

## 2. Gestion d'erreurs — PASS

- `catch` dans `pkg/clot/**` hors tests : **4 occurrences**, toutes légitimes :
  - `pkg/clot/migrate/files.blood:32` : `read_text` → `Malformed` devient `clot.Error.Usage`, le reste
    est re-propagé (`?`).
  - `pkg/clot/derive/entity.blood:668-671`, `derive/relations.blood:499-502`,
    `derive/soft_delete.blood:150-153` : conversion compile-time `std.meta.Refused` →
    `DerivePlan.Refuse` (refus de derive, pas d'erreur avalée).
- `??` : 0 occurrence dans `pkg/clot/**`.
- Signatures : 78 `pub fn` dans `pkg/clot` hors tests ; les fonctions faillibles déclarent
  `fails { sql.Error }` ou `{ sql.Error, clot.Error }` (`entity.blood:449-520,614-639` pour CAS) — le
  compilateur Blood impose `fails`. Les seules fonctions sans `fails` sont pures (`from {}`,
  `now_ms`, `pg_enabled`, `now_assign`) ou construisent des plans (`diff`, `verify_files`).
- Seul « swallow » restant : `pkg/clot/entity.blood:336` `let _ = (try out.pop()).ok()` dans `page`
  (garanti non vide quand `has_more`) — sans effet, laissé tel quel.
- CLI (hors périmètre de modif) : `pkg/clot.cli/cmd_migrate.blood:37-44` convertit **toute** erreur
  SQL en `échec SQL sur <db>` et perd le détail (`MigrationMismatch { version }`, `Usage`…). À voir
  (nice-to-have) : afficher l'erreur.

## 3. Traps / asserts dans le code de bibliothèque — PASS

- `rg -n '\b(assert|trap|unreachable|panic)\b' pkg/clot --glob '!*_tests.blood'` → **0** occurrence.
- `blood lint pkg/clot pkg/clot.cli pkg/clot.test` → `ok: 0 lint findings` ; étendu aux exemples et
  `bench` → idem.
- Les seules panics implicites possibles restent les accès indexés (revus : `entity.blood` `page`,
  `relations.blood`, `diff.blood` — bornés par les longueurs des `Vec`).

## 4. Migrations — PASS

- Aucun `DROP`/`TRUNCATE`/`ALTER COLUMN`/reconstruction généré : `pkg/clot/migrate/diff.blood`
  n'émet que `CREATE TABLE` (DDL spatter), `ALTER TABLE … ADD COLUMN` (267-295) et
  `CREATE [UNIQUE] INDEX` (297-317) ; `RENAME COLUMN` uniquement via `renames` explicites, marqué
  `destructive: true` (60-65, 267-276). Tout le reste est un `Problem` bloquant (92-143), et un
  `Problem` interdit tout step destructif (163-179 ; test `props_tests.blood`, P1/P-safety).
- Marqueur + flag : `verify_files` exige `-- clot: destructive` sur du SQL destructif
  (`pkg/clot/migrate/verify.blood:32-38`), `cmd_migrate.blood:20-23` exige `--allow-destructive`.
- Checksum & atomicité : `sql.migrate` (toolchain 0.0.21) vérifie SHA-256, `MigrationMismatch`,
  applique chaque migration dans un `tx_write` (`blood show sql.migrate` : doc lignes 18-25) ; appelé
  par `pkg/clot.cli/cmd_migrate.blood:33-35`.
- `--dry-run` : `cmd_migrate.blood:28-31` (JSON, aucune écriture) ; test `cli_tests.blood:125-140`.
- Rollback : `sql.tx`/`sql.tx_write` (transactionnel) ; test `concurrency_tests.blood:51-67`.
- Down-migrations : absentes par conception (`docs/migrations.md`).

## 5. Concurrence / ownership — PASS

- `rg '\b(static|global|Shared)\b' pkg/clot` hors tests → **0** occurrence. Aucun cache, aucun
  singleton, aucune horloge globale (`clot.now_ms` passe par `std.sys.Clock`, `stamp.blood:5`).
- Transactions linéaires scoped : `sql.tx` / `sql.tx_write` / `sql.tx_retry_write` ; variantes `_in(tx)`
  via `provide { sql.InTx(tx.id()) }` (`entity.blood:541-648`). CAS via `WHERE pk = ? AND version = ?`
  (`entity.blood:449-520`).
- Maps transitoires bornées : `rel_group` / `rel_many_to_many` dimensionnent sur `parents` et `to_ids`
  (`relations.blood:70-106, 179-243`) ; aucun état conservé entre appels.
- `docs/concurrency.md` + 8 tests (`concurrency_tests.blood:26-225` : commit/rollback, retry Busy,
  épuisement, CAS `Conflict { expected, actual }`, stress 500 `create_in`, pagination 200/25, tasks/scope).
- Limite : `pkg/clot` n'a pas `.Scheduler` en `test_caps` → `Tasks.Deterministic` ; pas de contention
  réelle de writers concurrents (documenté `docs/status.md`).

## 6. Observabilité — PASS

- `clot.LogQueries` (`pkg/clot/observe.blood:164-205`) : layer `sql.Db` sans état, target
  `"clot.query"`, champs `kind`, `table` (si détectable), `param_count` — **jamais** de valeur ni de
  texte SQL (`oq_emit`, lignes 152-162). `run_batch` émet un événement par op puis délègue une fois.
- `std.Log.enabled(.Info, "clot.query")` short-circuite (`observe.blood:153`).
- Tests : `pkg/clot/observe_tests.blood` (2 tests : `create`/`find`, DML/batch/transactions/savepoint).
- `docs/observability.md` décrit aussi les couches `sql.SlowLog`, `sql.QueryBudget`, `sql.ReadOnly`,
  `sql.Recorder`. Limites : pas de timing dans `clot.query` ; détection de table à 1 token.

## 7. Tests — PASS

`blood test --list <pkg>` (compte des tests listés) :

| Module | Tests listés |
|---|---:|
| `pkg/clot` | 98 |
| `pkg/clot.cli` | 35 |
| `pkg/clot.test` | 5 |
| `examples/blog` | 7 |
| `examples/inventory` | 2 |
| `bench` | 1 |
| **Total** | **148** (146 dans la commande CI, sans `inventory`) |

- Répartition `pkg/clot` (déclarations `test "` par fichier) : `diff_tests` 16, `files_tests` 10,
  `concurrency_tests` 8, `relations_tests` 7, `entity_tests` 6, `props_tests` 6, puis
  `catalog_tests`/`entity_tx_tests`/`pg_tests` 5 chacun, `entity_version_tests`/`parse_sqlite_ddl_tests`/`scaffold_tests` 4,
  `entity_save_tests`/`entity_upsert_tests` 3, `gen_tests`/`observe_tests`/`pbt_tests`/`pg_integration_tests` 2,
  `entity_tests` (top) 1, `convergence_tests` 1, `migrate/pbt_tests` 4.
- Cas d'erreur : 33 références à `sql.Error.*`/`clot.Error.*` dans 7 fichiers de test
  (`files_tests`, `diff_tests`, `concurrency_tests`, `entity_upsert_tests`, `entity_version_tests`,
  `entity_tx_tests`, `pbt_tests`) — NotFound, Conflict, Usage, Busy, UniqueViolation.
- PBT (`pkg/verify`) : 6 tests `P-*` : `P-diff`, `P-safety`, `P-create`, `P-catalog`, `P-pagination`,
  `P-loader` (200 trials chacun).
- Fuzz de convergence : 1 test `convergence` (24 seeds LCG, `convergence_tests.blood:134-139`), inclus
  dans la suite complète ; pas un fuzz différentiel `sqlite3` (limite documentée).
- Refus compile-fail : `sh tools/check_refusals.sh` → 10 lignes `OK` (9 cas + `control_ok`), exit 0.
- `examples/ci` n'a **aucun** test Blood (`blood test examples/ci` → `refused : no matching tests`) ;
  il est couvert par le workflow `clot.yml` (`blood run ci.main -- …`).

## 8. CI — PARTIAL

`.github/workflows/ci.yml` fait réellement (jobs sur `ubuntu-latest`) :

- `blood` : installe Blood via `install.sh` (HEAD), puis `blood check`,
  `blood lint pkg/clot pkg/clot.cli pkg/clot.test`, `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench`.
- `refusals` : `sh tools/check_refusals.sh`.
- `pbt-fuzz` : `continue-on-error: true` → `blood test pkg/clot -k P-` puis `-k convergence`.
- `.github/workflows/clot.yml` : exemple `examples/ci` (generate+diff, verify, migrate, check).

Ce qu'elle ne fait **pas** :

- Pas de service PostgreSQL : `pg integration` est un no-op sans `PG_URL` (test gated).
- pbt et fuzz ne sont pas bloquants (`continue-on-error: true`).
- Pas de bench release (`./bench/run.sh`) : les garde-fous de non-régression (G9) ne tournent pas en CI.
- `blood test` ne lance pas `examples/inventory` (2 tests) ni un lint des exemples/`bench` ; pourtant
  `CHANGELOG` 0.2.0 dit « lint 0 finding sur tout le workspace ».
- L'installateur Blood n'est pas épinglé dans le workflow (`install.sh` HEAD) ; seul `workspace.blood`
  (`toolchain: "0.0.21"`) et `tools/check_refusals.sh` le sont.

## 9. Dépendances & crypto — PASS (avec réserves)

- Toolchain : `workspace.blood:4` `toolchain: "0.0.21"` ; installateur documenté (README).
- spatter : épinglé par rev `b8f8e0887ccedbe675e6743bdd0e703091c1d7c8` dans `pkg/clot/package.blood:8`
  et `pkg/clot.test/package.blood:13`, verrouillé dans `package.lock` (avec hash blake3).
- `sql`, `sql.sqlite`, `sql.pg`, `verify` : source `.Blood` (tag toolchain `v0.0.21`).
- `sql.pg`/`pg`/`pool`/`tls`/`tls.io` : `test_only: true` dans `package.lock`, et `sql.pg` déclaré en
  `test_deps` de `pkg/clot` — jamais dans les dépendances runtime.
- Capabilities : `pkg/clot` a `caps: [.Clock]` (aucun `.Net`, `.Fs`, `.Random`) ; `pkg/clot.cli` a
  `[.Clock, .Fs, .Stdio]` — pas de réseau dans le core.
- Réserves : (a) aucune crypto ni TLS n'est utilisée par le core ; `sql.pg`/`pg` en embarquent une non
  auditée → PG **dev-only** ; (b) **pas de fichier `LICENSE`** dans le dépôt (ni `SECURITY.md`).

## 10. Compatibilité & versioning — PARTIAL

- `CHANGELOG.md` à jour (0.1.0, 0.2.0, Keep a Changelog) ; tags annotés `v0.1.0`, `v0.2.0` sur des
  commits de `main` ; les trois `package.blood` sont en `version: "0.2.0"`.
- Dérive : `README.md:3,10` annonce encore **v0.1.0** (`docs/status.md:1` corrigé en v0.2.0 dans ce WP).
- Pas de tiers d'API formel (« stable / expérimental ») : `docs/contracts.md` §« Surface publique
  stable (v0.1) » liste les symboles mais aucun tier n'est marqué `expérimental` ; en 0.x le SemVer
  autorise les ruptures (rappelé dans `CHANGELOG.md:4-5`).
- Ruptures déjà consignées (0.1.0/0.1.0 « révision de contrat », 0.2.0 `clot.Error` réduit, etc.).

## 11. Docs vs code — PARTIAL

Spot-check de 5 exemples (choisis au hasard) :

1. **README §Exemple minimal + CRUD** (`README.md:60-138`) → correspond à `examples/blog/src/blog.blood`
   et à `examples/blog/src/blog_tests.blood:13,19,22,33,46-48,100` (compilé/exécuté en test). OK.
2. **Cookbook §1 entités + variantes** (`docs/cookbook.md:10-95`) → conforme à `docs/contracts.md`
   et aux structs `Tag`/`User` de `examples/blog/src/blog.blood:38-64`. OK.
3. **Cookbook §11 `QueryBudget` + `clot.test.install`** (`docs/cookbook.md:339-368`) → conforme à
   `pkg/clot.test/test.blood` et `examples/inventory/src/inventory_tests.blood:83-109`. OK.
4. **Usage §8 `--rename` / `--dry-run` / `introspect`** (`docs/usage.md:195-355`) → couvert par
   `pkg/clot.cli/cli_tests.blood:125-140,237-336`. OK.
5. **Cookbook §12 projection `PostTitleViews` + échappatoire SQL + §10 `tx_retry_write`** →
   **recompilés et exécutés** pendant l'audit sur `examples/blog` (test temporaire, supprimé depuis) :
   1 test exécuté, 1 passé. OK (mais pas maintenu en CI).

Dérive documentaire relevée (hors périmètre d'édition de ce WP sauf `docs/status.md`) :

- `README.md:3,10` : version v0.1.0 (package 0.2.0 ; `docs/status.md` corrigé dans ce WP).
- `README.md:178-180` : « Non livré : `examples/inventory` et `examples/ci` » alors qu'ils existent
  et que le CHANGELOG 0.2.0 les liste comme livrés ; ligne 180 reprend la limite obsolète
  `alive`/`soft_delete`/`restore` « toujours émis par le deriver ».
- `docs/architecture.md:174` : dit `model_catalog_direct` « pas encore branché dans `diff`/`plan` » —
  faux depuis WP-8.1 (`catalog.blood:75-77`, `diff.blood:189`).
- `docs/spec.md:229-238` : noms `T.find_by_<champ>`, `T.New`, `T.Patch`, `T.update`, `T.delete`,
  `MySQL` — remplacés par la révision de contrat (`T.save`/`T.destroy`, `ClotNew`/`ClotPatch`, SQLite).
- `docs/status.md` note « spec cite encore les variantes retirées / `clot.migrate.apply` » :
  `rg` sur `docs/spec.md` = 0 occurrence (la note est périmée, corrigée dans ce WP).
- `pkg/clot/package.blood:2` commentaire « `caps: []` » alors que `caps: [.Clock]` (ligne 5).

## 12. Limites connues — PASS (documentées)

- Helpers générés (`@derive(clot.Entity)`, `clot.SoftDelete`, `clot.Relations`) : ciblent **SQLite**
  uniquement (`spatter.sqlite.Sqlite`), le dialecte n'est pas lisible par le deriver.
- PostgreSQL : introspection seule, **dev-only**, non auditée, crypto TLS non auditée ; `current_schema()`
  seul, `indexdef` simple, types approx., FK composites approximées ; test réel gated `PG_URL`, pas en CI.
- Pas de `DROP`/`ALTER COLUMN`/reconstruction générés ; tout cas non automatique est un `Problem` bloquant.
- Pas de down-migrations ; pas de lazy loading / identity map / dirty checking / cache 2ᵉ niveau.
- Pas de pool dans `clot` (fourni par l'app hôte via `sql.pg`/`pool` en dev) ; dépendance runtime = `sql.Db`.
- `soft_delete` ne filtre jamais automatiquement ; `alive()` à ajouter explicitement.
- `docs/status.md` disait « `alive`/`soft_delete`/`restore` toujours émis même sans `soft_delete: true` »
  — n'est plus vrai depuis `@derive(clot.SoftDelete)` (émis seulement avec le derive ; cf.
  `derive/soft_delete.blood` et `examples/blog`) ; corrigé dans ce WP.
- Fuzz : convergence interne 24 seeds (pas différentiel `sqlite3`, 3 000 cas non atteints).
- Concurrence : pas de vrai contention de writers (`Tasks.Deterministic`) ; retries immédiats sans backoff.
- Observabilité : pas de timing dans `clot.query` (utiliser `sql.SlowLog`) ; détection de table simple.
- Tests : `examples/ci` n'a pas de test Blood ; bench non mesuré en CI.

## Correctifs appliqués

1. **`clot.internal.page` avec `limit == 0` renvoyait 1 ligne** (`pkg/clot/entity.blood:313-339`).
   Avant : `page(None, 0)` demandait `LIMIT 1` et renvoyait cet élément (`has_more` faux car
   `limit > 0`). Reproduit par un test qui échouait (`1 != 0`), corrigé par un retour anticipé
   `Page { items: [], next_after: .None }` et `has_more = n > limit`. Test ajouté :
   `pkg/clot/derive/entity_tests.blood` « page avec limit 0 renvoie une page vide ».
   Suite `page` : 5 tests exécutés, 5 passés.

Aucun autre défaut réel corrigible en < 30 lignes n'a été trouvé dans `pkg/clot/**`.

2. **`docs/status.md`** : lien vers cet audit, en-tête v0.2.0, compteurs réels (146 CI / 148 total),
   examples `inventory`/`ci` marqués livrés, limite `alive` obsolète retirée, note spec corrigée.

## Blockers prod

1. **Aucune licence** (`LICENSE` absent) : bloquant pour distribuer/consommer le paquet.
2. **PostgreSQL non audité + crypto/TLS non auditée** : bloquant pour une cible PG prod (mitigé
   aujourd'hui par « PG dev-only », à condition de le tenir hors du chemin production).
3. **Contention writers non testée réellement** (pas de `.Scheduler` dans `pkg/clot`, `Tasks.Deterministic`,
   SQLite un seul writer) : risque de comportement `Busy`/retry en prod non mesuré.
4. **CI incomplète sur les garde-fous** : pbt/fuzz non bloquants, bench release absent, PG absent,
   `examples/inventory` hors suite CI → régressions possibles sans signal rouge.

## Nice-to-have

- CI : `continue-on-error: false` (ou gate dédié) pour pbt/fuzz ; ajouter `examples/inventory` à la
  commande `blood test` ; lancer `./bench/run.sh` (release) sur `main`/tag ; épingler l'installateur
  Blood 0.0.21 dans les workflows (ou vérifier `blood --version`).
- Docs : aligner README/status sur v0.2.0 ; corriger `architecture.md` (« pas encore branché »),
  `spec.md` §4.2 (noms `save`/`destroy`, `ClotNew`/`ClotPatch`, pas de `find_by_`, SQLite), la note
  `status.md` sur la spec, la limite `alive` (obsolète), et le commentaire `caps: []` de
  `pkg/clot/package.blood:2`.
- CLI : faire remonter le détail de l'erreur SQL de `sql.migrate` dans `cmd_migrate` (aujourd'hui
  « échec SQL sur <db> » seulement) ; distinguer `MigrationMismatch`/`Usage`.
- `diff.blood` : utiliser `sql.validate_ident`/`sql.ident` à la place du `quote_ident` local (déjà sûr).
- `relations.rel_belongs_to` : boucle `rows × parents` O(n·m) → index par pk.
- `pkg/clot/entity.blood:336` : simplifier le `try out.pop()` restant.
- Ajouter `LICENSE` + éventuellement `SECURITY.md` ; documenter les tiers d'API (stable/experimental).
- Formulaire de fuzz différentiel (`sqlite3` CLI) et 3 000 cas visés ; backoff dans `tx_retry_write`.
