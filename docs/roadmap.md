# clot — Roadmap & plan de bataille (swarm d'agents)

> Compagnon de `spec.md` (la spec est la loi ; ce document dit **qui fait quoi, quand, dans quel ordre et avec quels gates**).
> Hypothèse : 6 à 8 agents en parallèle, toolchain Blood 0.0.21, base `rvcas/spatter` + `pkg/sql` figés.

---

## 0. État d'avancement (mis à jour le 2026-12-24)

- **M0** fait (commit `97b32bf`, docs gelées + révisions `docs/contracts.md` datées).
- **M1** fait : WP-1.1 derive `clot.Entity` (query/find/create/create_many/patch/page/alive/soft_delete/restore/TableDef),
  WP-1.1b (`save/destroy/patch_at/upsert/version/_in(tx)`), WP-1.3 harness `clot.test`.
- **M2** fait (SQLite) : WP-2.1 catalogue + hash, WP-2.2 diff + propriétés, WP-2.3 fichiers/gen/verify,
  WP-2.4/2.5 CLI `clot.cli.run` (plan/generate/migrate/check/verify/snapshot/doctor).
- **M3** fait : WP-3.1 `@derive(clot.Relations)` + loaders batchés (4 kinds, chunk 500, `QueryBudget`).
- **M4** partiel : WP-4.3/4.4 exemple `examples/blog` + README + skill 8 recettes.
  Restent : WP-4.1 PostgreSQL (shadow schema), WP-4.5 pbt `pkg/verify` + fuzz 3000, bench.
- **Révisions de contrat** (voir `docs/contracts.md`) : `update/delete` → `save/destroy` (collision spatter),
  payloads `T.ClotNew`/`T.ClotPatch`, `_parent` sentinelle dans les structs de relations, cible SQLite v1.
- **Vague 4** (24/12 matin) : WP-4.1 `introspect_pg` + tests `sql.Recorder` (PG réel à brancher via `sql.pg`),
  WP-4.5a pbt `pkg/verify` (6 propriétés P-diff/safety/create/catalog/pagination/loader), WP-4.5b fuzz de
  convergence (24 seeds) + bench (`bench/`, chiffres dans `bench/README.md`), WP-2.6 CLI `--rename table.from:to`
  + lint `pkg/clot.cli` à 0 warning.
- **Vague 5** (24/12) : WP-5.4 `@derive(clot.SoftDelete)` séparé (Entity n'émet plus alive/soft_delete/restore ;
  `soft_delete: true` refusé sur Entity avec message de migration) ; WP-5.1 intégration PostgreSQL réelle validée
  contre PG 16 (Docker, test gated `PG_URL`, `sql.pg` en test_dep + grants) ; WP-5.3 `CHANGELOG.md`, CI 2 jobs
  (principal + pbt/fuzz), `docs/status.md`, README v0.1.0 ; WP-5.2 perf : bsqlite 0.0.21 ne supporte pas les
  table-valued pragma functions → batching impossible ; coût de `model_catalog(100 tables)` dominé par les
  `CREATE TABLE` (~30,6 ms) devant l'introspection (~4,4 ms) ; DDL regroupés en un `exec_script`, 36,8 → 35,6 ms.
  Tag local `v0.1.0` posé sur ce commit.
- **Vague 6** (24/12) : WP-6.1 `clot introspect --db PATH [--out FILE]` (scaffold d'entités Blood depuis une base
  SQLite existante, `scaffold_sqlite(cat)`) ; WP-6.2 `examples/inventory` (version/soft-delete/pagination/tx) et
  `examples/ci` + `.github/workflows/clot.yml` ; WP-6.3 lint zéro finding sur tout le workspace ; WP-6.4 harnais
  compile-fail `refusals/` (9 cas + témoin) + `tools/check_refusals.sh` + job CI `refusals`.
- **Vague 7** (24/12) : WP-7.1 `catalog_from_ddl` / `model_catalog_direct` (parseur DDL spatter, équivalence prouvée
  sur 64 schémas aléatoires + cas limites ; **0,22 ms** pour 100 tables contre 35,6 ms par replay) ; WP-7.2 tests
  concurrence/tx/retries (`concurrency_tests.blood`) + `docs/concurrency.md` ; WP-7.3 audit API (Error réduit à
  `Conflict|Usage`, orphelins retirés, `docs/contracts.md` exact) ; WP-7.4 `docs/cookbook.md` (12 recettes) +
  `docs/usage.md`.
- **Vague 8** (24/12) : WP-8.1 `model_catalog_direct` par défaut dans `diff.plan` et le CLI (0,22 ms / 100 tables) ;
  WP-8.2 `docs/architecture.md` + `docs/contributing.md` + carte rapide AGENTS.md ; WP-8.3 layer `clot.LogQueries`
  + `docs/observability.md`. Release **v0.2.0**.
- **Vague 9** (24/12, « production ready ») : WP-9.1 benchmark honnête (11 scénarios, p50/p95, baselines,
  `docs/benchmarks.md` : create 9,3 µs, find 7,0 µs, load 1000 parents 10,4 ms vs N+1 59,0 ms, catalog direct
  100 tables 0,217 ms vs replay 34,6 ms) ; WP-9.2 audit 12 axes (`docs/production-readiness.md`, fix `page(limit 0)`) ;
  WP-9.3 e2e fichier SQLite (WAL, generate/migrate/check, drift) ; WP-9.4 sécurité (fix injection scaffold
  `DEFAULT` multi-ligne, 17 tests adverses, `docs/security.md`). Release **v0.3.0**.
- **Vague 10** (24/12, clôture des écarts d'audit) : WP-10.1 convergence spec ↔ code + `tools/check_docs.sh` ;
  WP-10.2 CI 7 jobs bloquants (dont PG 16 et bench quick) ; WP-10.3 fuzz différentiel sqlite3
  (`fuzz/differential.py`, 1000 cas × 3 seeds + 5000 cas, 0 divergence) ; WP-10.4 concurrence `PoolTasks`
  (4 writers × 25, CAS, Busy). Release **v0.4.0**.
- **Vague 11** (24/12) : WP-11.1 entités dialecte-génériques (runtime `clot.internal.<op><D, T, …>`,
  attribut `dialect: "sqlite" | "pg"`, derivers entity/soft_delete/relations, tests PG `Recorder` +
  intégration réelle `PG_URL` ; PG reste dev-only) ; WP-11.2 golden SQL (16 tests : 13 entités + 3 relations,
  texte exact + binds typés + valeur hostile) ; WP-11.3 fuzz DDL étendu (STRICT, WITHOUT ROWID, CHECK, PK
  composites, AUTOINCREMENT, 0 échec sur 5000 cas) et fix réel du nommage d'index PK `WITHOUT ROWID`
  INTEGER dans `catalog_from_ddl`. Release **v0.5.0**.
- Suite : micro-optimisations bsqlite (ou chemin DDL direct), `clot.Observer` (v1.1), `clot introspect` (v1.1),
  remote GitHub + PRs.

## 1. Principes de travail du swarm

1. **Contract-first** : les signatures de `docs/contracts.md` (spec §4) sont gelées à M0. Un agent qui veut les
   changer ouvre une PR « contract » (revue architecte) avant de coder. Aucun agent ne modifie une signature
   d'un fichier qui n'est pas dans sa liste de propriété.
2. **Vertical slices** : un WP = une capacité visible de bout en bout (derive + runtime + tests + golden + doc).
3. **Fichiers disjoints** : chaque WP possède explicitement ses fichiers (tableau §2). Aucun fichier partagé
   n'est édité par deux agents ; les fichiers `contracts.md`, `entity.blood`, `migrate/catalog.blood`,
   `migrate/diff.blood`, `clot.cli/main.blood` sont *single-writer*.
4. **PR = 1 WP, ≤ 400 lignes hors tests** ; le message de PR cite le WP et la gate.
5. **Boucle locale** : `blood check && blood lint pkg/clot && blood test pkg/clot -k <sujet>` avant push.
6. **Définition de Done** d'un WP : code + tests + golden + doc à jour + gates G1–G10 de la spec vertes +
   zéro `todo` non suivi. Pas de « je finis plus tard ».
7. **Pas de fork upstream** : toute lacune de spatter est d'abord un patch proposé en PR upstream avec un
   contournement local dans `pkg/clot/deps.blood`.

### Carte d'ownership des fichiers (gelée à M0)

| Fichier | Owner |
|---|---|
| `pkg/clot/entity.blood`, `derive/entity.blood`, `stamp.blood` | WP-1.1 |
| `pkg/clot/relations.blood`, `derive/relations.blood` | WP-3.1 |
| `pkg/clot/migrate/catalog.blood`, `introspect_sqlite.blood` | WP-2.1 |
| `pkg/clot/migrate/diff.blood`, `props.blood` | WP-2.2 |
| `pkg/clot/migrate/files.blood`, `gen.blood`, `verify.blood` | WP-2.3 |
| `pkg/clot/migrate/introspect_pg.blood` | WP-4.1 |
| `pkg/clot.cli/main.blood` | WP-2.4 |
| `pkg/clot.cli/cmd_*.blood` | WP-2.4 / 2.5 |
| `pkg/clot.test/*` | WP-1.3 |
| `docs/contracts.md`, `docs/migrations.md`, `skills/clot/SKILL.md` | architecte (M0) puis WP-4.4 |
| `examples/*`, `bench/*`, `fuzz/*` | WP-4.3 / WP-4.5 |

---

## 2. Vue d'ensemble (dépendances)

```mermaid
flowchart LR
  subgraph M0[M0 · Contrat · D0-D2]
    A0[scaffold + CI + contracts.md + goldens vides]
  end
  subgraph M1[M1 · Entité · D3-D8]
    A1[WP-1.1 derive Entity]
    A2[WP-1.2 runtime: stamp/version/soft/paginate]
    A3[WP-1.3 harness clot.test]
  end
  subgraph M2[M2 · Migrations · D5-D11]
    B1[WP-2.1 catalog SQLite]
    B2[WP-2.2 diff+plan+props]
    B3[WP-2.3 files/gen/verify]
    B4[WP-2.4 CLI]
  end
  subgraph M3[M3 · Relations · D8-D13]
    C1[WP-3.1 derive Relations + loaders]
    C2[WP-3.2 pagination + QueryBudget tests]
  end
  subgraph M4[M4 · Hardening · D12-D18]
    D1[WP-4.1 PG + shadow schema]
    D2[WP-4.2 observabilité + docs API]
    D3[WP-4.3 examples + bench]
    D4[WP-4.4 skill + llms.txt + README]
    D5[WP-4.5 fuzz + pbt + stress]
  end
  subgraph M5[M5 · Release · D19-D21]
    E1[tag v1.0.0 + changelog + release notes]
  end
  M0 --> M1
  M0 --> M2
  M1 --> M3
  M2 --> M4
  M3 --> M4
  M4 --> M5
```

---

## 3. M0 — Contrat & fondations (D0–D2)

**But** : que 6 agents puissent coder en parallèle sans se marcher dessus dès D3.

| WP | Contenu | Sortie | Dep |
|---|---|---|---|
| **WP-0.1** scaffold | `pkg/clot/package.blood` (`caps: []`, deps spatter/sql), `pkg/clot.cli`, `pkg/clot.test`, `workspace.blood` (toolchain `0.0.21`), `.github/workflows/ci.yml` (check, lint, test), `Makefile`/scripts | `blood check` vert sur les coquilles | — |
| **WP-0.2** contrats | `docs/contracts.md` (copie spec §4), `pkg/clot/entity.blood` : `Error`, `Page`, `With`, `Table`, `Plan`, `Step`, `Problem`, `ProblemKind`, `TableDef` (stubs), `entity.blood` stubs des attributs `EntityAttrs` | fichier + `blood check` vert | 0.1 |
| **WP-0.3** fixtures | 12 mini-schémas de référence (1 table, 2 tables FK, unique, default, nullable, rename hint, colonne ajoutée…) + goldens `plan.json` attendus (vides au début, remplis en M2) | `fixtures/` versionné | 0.2 |
| **WP-0.4** docs | `README.md` (vision + 3 exemples), `skills/clot/SKILL.md` squelette (8 titres), `docs/migrations.md` (politique) | fichiers | 0.2 |

**Gate M0** : `blood check` + `blood lint` + `blood test` verts sur les stubs ; la spec et `docs/contracts.md` sont
étiquetées `frozen` (tout changement = PR contract) ; 3 agents peuvent travailler en parallèle sans conflit de
fichiers. **Go/No-go** : si `@derive` sur un struct déjà dérivé spatter ne compile pas → bascule de design
(`@derive(spatter.x.Table, clot.Entity)` → `clot` en vendored spatter) **avant** M1.

---

## 4. M1 — Entité core (D3–D8)

**But** : `User.create / find / patch / update / delete / upsert / page` sur SQLite avec timestamps, version,
soft-delete, prouvés par tests et `QueryBudget`.

| WP | Contenu | Fichiers | Dep | Parallèle avec |
|---|---|---|---|---|
| **WP-1.1** derive `clot.Entity` | `@deriver(clot.derive_entity, attrs: clot.EntityAttrs, outputs: […], uses: […])` ; émission des 16 fonctions + `_in` variants ; validations/refus `{field, reason}` ; `impl clot.TableDef` ; les 3 flags (timestamps/version/soft_delete) | `derive/entity.blood` | M0 | 1.2, 1.3, 2.x |
| **WP-1.2** runtime | `clot.now_ms` (`std.sys.Clock.wall().ns / 1_000_000`); helpers `clot.internal.opts_*` utilisés par le code émis (pas d'API publique non spécifiée) ; sémantique `Conflict` ; `Page` ; `upsert` colonnes exclued | `stamp.blood`, `entity.blood` (parties runtime) | 0.2 | 1.1, 1.3 |
| **WP-1.3** harness | `pkg/clot.test` : `install(tables: [clot.Table])`, `assert_queries(n, f)` (wrapper `sql.QueryBudget`), fixtures builders | `pkg/clot.test/*` | 0.2 | 1.1 |
| **WP-1.4** tests entité | `*_tests.blood` CRUD/patch/upsert/page/version/soft/timestamps ; cas d'erreur (`UniqueViolation`, `NotFound`, `Conflict`) ; budget de requêtes | `tests/*` | 1.1/1.2 | 2.x |
| **WP-1.5** goldens API | tests de refus du deriver (`refusals/*`) : chaque mauvaise combinaison d'attributs doit être refusée avec le bon `field` | `tests/refusals_*` | 1.1 | — |

**Gate M1** : G1/G2/G5/G6/G8 verts ; tous les scénarios CRUD de `examples/blog` passent en mémoire ;
`rg "INSERT INTO|UPDATE |DELETE FROM" pkg/clot/derive pkg/clot/*.blood` → aucun SQL écrit à la main hors
helpers (tout passe par spatter) ; audit : aucune fonction générée n'échoue avec autre chose que `sql.Error`
ou `clot.Error`.

---

## 5. M2 — Migrations (D5–D11, démarre dès que M0 est gelé)

**But** : `clot plan|generate|migrate|check|verify|snapshot` fonctionnels sur SQLite, zéro `DROP`/`RENAME`
généré, goldens stables, fuzz différentiel.

| WP | Contenu | Fichiers | Dep | Parallèle avec |
|---|---|---|---|---|
| **WP-2.1** catalog SQLite | exécuter les `create_sql` en `Memory`, introspecter (`pragma table_info`, `foreign_key_list`, `index_list`, `sqlite_master`), `Catalog` canonique trié, `hash` SHA-256 | `migrate/catalog.blood`, `introspect_sqlite.blood` | M0 | M1 |
| **WP-2.2** diff | `diff.blood` : règles §5.3, `Plan`, `Problem` ; `props.blood` : invariants purs (P1, P2, P5) testables `pkg/verify` | `migrate/diff.blood`, `migrate/props.blood` | 2.1 | M1 |
| **WP-2.3** fichiers | parse/écriture `NNNN_name.sql`, marqueur `-- clot: destructive`, rendu `migrations.gen.blood`, `verify_files` | `migrate/files.blood`, `gen.blood`, `verify.blood` | 2.2 | 2.4 |
| **WP-2.4** CLI | `clot.cli/main.blood` + `cmd_plan`, `cmd_migrate`, `cmd_check` ; flags `--json`, `--db`, `--dir`, `--dry-run`, `--allow-destructive`, exit 0/1/2 | `clot.cli/cmd_plan.blood`, `cmd_migrate.blood`, `cmd_check.blood`, `main.blood` | 2.2 | 2.3 |
| **WP-2.5** CLI gen/verify/snapshot | `cmd_generate`, `cmd_verify`, `cmd_snapshot`, `cmd_doctor` | `clot.cli/cmd_generate.blood`, `cmd_verify.blood`, `cmd_doctor.blood` | 2.3 | 2.4 |
| **WP-2.6** fuzz | port de `bloodborm/fuzz/fuzz.py` en Golang? NON : réécrit en Blood (`fuzz/fuzz.blood`) — générateur de schémas + comparaison `sqlite3` CLI ; CI nocturne ≥ 3 000 cas | `fuzz/*` | 2.2 | M4 |

**Gate M2** : G3 (≥ 40 goldens byte-identiques), G4 (aucun mot destructif hors marqueur), G9 (bench diff 3 tables
≤ 10 ms, 100 tables ≤ 40 ms), G7 (P1/P2/P5 verts), exit codes testés, `schema.lock.json` stable sur 3 runs.
**Go/No-go** : si l'introspection `bsqlite` manque un PRAGMA → fallback parsing `sqlite_master.sql` (documenté,
borné au dialecte SQLite) avant M4.

---

## 6. M3 — Relations (D8–D13)

**But** : `UserRels.load(users)` — 1 requête par relation, jamais de N+1, 4 kinds, chunking, `QueryBudget` prouvé.

| WP | Contenu | Fichiers | Dep | Parallèle avec |
|---|---|---|---|---|
| **WP-3.1** derive + loaders | `@derive(clot.Relations)` ; émission de `R.load(parents)` ; 4 kinds ; chunking par `D` ; tri + limit CRUOR-side ; `With<M, R>` | `derive/relations.blood`, `relations.blood` | M1 (entités) | 3.2, M2 |
| **WP-3.2** tests de coût | `QueryBudget` par loader (0 / 1 / 2 requêtes), parents vides, parents 1000, clés manquantes, ordre déterministe, M2M | `tests/relations_*` | 3.1 | M2 |
| **WP-3.3** pbt loaders | `verify.property` : `len(With) == len(parents)`, équivalence avec requêtes naïves, M2M sans doublon | `tests/relations_pbt` | 3.1 | — |

**Gate M3** : G6 verts pour les 4 kinds ; aucun `sql.load_many*` requis ; un test de non-régression échoue si
quelqu'un ajoute une boucle de requête par parent (budget).

---

## 7. M4 — Durcissement & v1.0-rc (D12–D18)

**But** : prêt pour la prod SQLite, PG dev-only, observabilité, docs, exemples, bench.

| WP | Contenu | Fichiers | Dep |
|---|---|---|---|
| **WP-4.1** Postgres | `introspect_pg.blood`, shadow schema (`CREATE SCHEMA …` + drop), parité testée sur `sql.pg` derrière un flag CI (`PG_URL`), avertissement non-audité partout | `migrate/introspect_pg.blood`, tests pg | M2 |
| **WP-4.2** observabilité & API | doc que les layers `sql.SlowLog`/`QueryBudget`/`Recorder` couvrent clot ; option `clot.Observer` (Noop/Log) derrière feature (v1.1) ; `docs/contracts.md` finalisé | `observability.md`, docs | M1/M3 |
| **WP-4.3** exemples & bench | `examples/blog`, `examples/inventory`, `examples/ci` ; `bench/` (diff 3/100 tables, CRUD, loader 1k) + README résultats | exemples, bench | M2/M3 |
| **WP-4.4** DX agent | `skills/clot/SKILL.md` (8 recettes), `llms.txt`, `README.md` final (exemples compilés en tests) | docs | M1–M3 |
| **WP-4.5** qualité | pbt P1–P5 complets (≥ 200 trials), stress (10k parents, 4 tasks, Busy), fuzz 3 000 cas, contrôle `@budget`, revue sécurité (identifiants, injection) | tests, `fuzz/` | M2/M3 |

**Gate M4** : G1–G10 toutes vertes ; `blood test pkg/clot pkg/clot.cli` < 60 s ; zéro warning lint ;
bench dans le budget ; doc relue ; 1 revue « adversariale » (un agent tente de générer un DROP via diff et de
faire un N+1 via loader — les deux doivent être impossibles/bloqués).

---

## 8. M5 — v1.0 (D19–D21)

- Tag `v1.0.0`, CHANGELOG (Keep a Changelog), release notes.
- Gel API (`docs/contracts.md` = référence), politique de compat (tiers stable/expérimental).
- `blood pkg add github:…/clot@v1.0.0` documenté ; test d'installation propre (clean clone, `blood pkg fetch`,
  `blood build clot.cli.main`).
- Issue tracker étiqueté `good-first-task` pour 5 renards.

**Gate release** : un agent « fresh » clone le dépôt, lit uniquement `README.md` + `skills/clot/SKILL.md`,
et écrit en < 30 min une app CRUD avec une migration, des relations et un test — sans poser de question.

---

## 9. Backlog post-v1 (v1.1 / v2)

| Priorité | Sujet | Pourquoi |
|---|---|---|
| P0 | `clot introspect --db app.db > models.blood` (scaffold depuis une base existante) | adoption brownfield |
| P0 | loaders `LATERAL`/fenêtre pour `limit` par parent portable | parité SQL exacte |
| P1 | `clot.Observer` service (Noop/Log/Metrics) | observabilité produit |
| P1 | `clot verify-queries` (rejouer des requêtes golden contre scratch DB, façon sqlc `verify`) | anti-breaking-change CI |
| P1 | data migrations Blood (`migrations/*.blood` appelant `sql.tx_write`) | évolution de données |
| P2 | `clot explain <fn>` (SQL généré par une fonction dérivée) | DX agent |
| P2 | support `sql.Row` des refined types (contribution `pkg/sql`) | `type Email = str where …` en colonne |
| P2 | MySQL expérimental | via spatter.mysql |
| P3 | multi-tenant (schéma par tenant) | SaaS |

---

## 10. Risques go/no-go (par jalon)

| Jalon | Risque | Décision si rouge |
|---|---|---|
| M0 | double `@derive` sur un struct spatter | vendor d'un layout spatter minimal dans `pkg/clot` ou patch upstream ; geler le design avant M1 |
| M1 | quotas `std.meta` (budget) sur l'émission de 16 fns × entité | découpler : `clot.Entity` émet le minimum (create/find/patch/delete) ; `clot.Timestamps`/`clot.SoftDelete` = derives séparés, à choisir par l'utilisateur |
| M2 | `bsqlite` ne répond pas aux `PRAGMA` d'introspection | parsing borné du SQL de `sqlite_master` + liste de DDL supportés |
| M3 | `@derive(clot.Relations)` ne peut pas lire le type cible | fallback attribut `model: "Post"` + résolution par identifiant émis (même mécanique que `parent`) |
| M4 | PG crypto non auditée bloque la prod | communiquer « v1.0 = SQLite production ; PG dev-only » dès le README |
| M5 | adoption nulle | le succès se mesure au test « fresh agent » de la gate ; sinon focus docs/exemples |

---

## 11. Estimation & staffing

| Jalon | Durée | Agents | WP parallèles max |
|---|---|---|---|
| M0 | 2 j | 2 | 2 |
| M1 | 5 j | 4 | 4 |
| M2 | 6 j | 4 | 4 |
| M3 | 4 j | 3 | 3 |
| M4 | 5 j | 5 | 5 |
| M5 | 2 j | 1 | 1 |
| **Total** | **≈ 4 semaines calendaires** | 6–8 | 5 |

Chemin critique : M0 → M1 → M3 → M4 → M5. M2 peut démarrer dès M0 et chevaucher M1.
Chemin critique secondaire : `WP-2.1 catalog` → `WP-2.2 diff` → `WP-2.4 CLI`.
