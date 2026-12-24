# Contribuer à clot

> Pour les humains et les agents. La loi est [`docs/spec.md`](spec.md), les signatures gelées
> [`docs/contracts.md`](contracts.md), l'état courant [`docs/status.md`](status.md) et les WP
> [`docs/roadmap.md`](roadmap.md). Vue d'ensemble du code : [`docs/architecture.md`](architecture.md).

## 1. Prérequis et commandes

Toolchain Blood **0.0.21**, pinné dans `workspace.blood` (gate G10). Ne pas changer la version sans
PR « contract ».

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
blood check                                                     # type + ownership, tout le workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench   # 0 finding attendu
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory   # suite (hors bench)
```

Installation de Blood si besoin :
`curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh`.

Scripts auxiliaires (tous exécutés par la CI ou utilisables en local) :

```sh
sh tools/check_refusals.sh       # harnais compile-fail refusals/ (9 cas + témoin)
./bench/run.sh                   # bench release -> bench/results.json
./bench/run.sh --dev             # bench dev
./fuzz/run.sh                    # fuzz de convergence (24 seeds, ~46 s en dev)
```

CI : `.github/workflows/ci.yml` — tous les jobs sont bloquants :

| Job | Commande | Timeout |
|---|---|---|
| `check` | `blood check` + `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench` | 10 min |
| `test` | `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory` (le bench a son propre job) | 20 min |
| `pbt` | `blood test pkg/clot -k "P-"` puis `blood test pkg/clot -k convergence` | 15 min |
| `refusals` | `sh tools/check_refusals.sh` (compile-fail `refusals/*`, 9 cas + témoin) | 10 min |
| `pg` | service `postgres:16-alpine`, `PG_URL` sur `127.0.0.1:5432`, `blood test pkg/clot -k "pg integration"` | 10 min |
| `bench` | `./bench/run.sh --quick` (20 itérations) | 10 min |

`.github/workflows/clot.yml` couvre l'exemple `examples/ci`. Un job `docs` n'existe pas tant que
`tools/check_docs.sh` n'est pas présent dans le dépôt.

## 2. Boucle de développement

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint pkg/clot pkg/clot.cli pkg/clot.test
blood test pkg/clot -k "<motif>"          # itération ciblée sur un nom de test
```

- `-k` accepte un motif, **pas** d'alternance (`P-|convergence` ne marche pas : lancer deux fois).
- Tests DB : `provide { std.sys.Clock.Fixed, sql.sqlite.Memory }` ; budget de requêtes :
  `provide { sql.QueryBudget(N) }` + `clot.test.assert_queries(N)`.
- Tests CLI : `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture }`.
- Nouveaux tests : sibling `*_tests.blood` du fichier testé, dans le package.
- Refus de derive : ajouter un cas dans `refusals/<cas>/main.blood` avec `/// expect: <motif>`
  (diagnostic `rejected derive_attr` requis), puis `sh tools/check_refusals.sh`.

## 3. Les 10 gates (spec §7)

| Gate | Exigence | Où c'est vérifié |
|---|---|---|
| G1 | `blood check` + `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench` zéro finding | job CI `check` |
| G2 | `blood test` vert sur `pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory` (+ `bench`) | jobs CI `test` et `bench` |
| G3 | Goldens de migration (≥ 40 scénarios) identiques au byte près | `fixtures/` (actuellement README seul) + `migrate/diff_tests`, `files_tests` — écart connu : les goldens byte-à-byte ne sont pas encore matérialisés dans `fixtures/` |
| G4 | Aucun `DROP`/`RENAME`/`TRUNCATE`/`DELETE` dans le SQL généré hors marqueur | `migrate/diff_tests`, `props_tests`, `cli_tests`, `verify` |
| G5 | `rg "sql\.internal\." pkg/clot` = 0 | revue / CI |
| G6 | Un test `QueryBudget` par loader (1 req/relation, 2 pour M2M, 0 si `parents` vide) | `derive/relations_tests`, `pbt_tests` |
| G7 | Propriétés `pkg/verify.property` vertes | `blood test pkg/clot -k P-` (job `pbt`, bloquant) |
| G8 | Exemples du README compilés en tests | `examples/blog`, `examples/inventory`, `bench` |
| G9 | Bench : diff 3 tables ≤ 10 ms ; 100 tables ≤ 40 ms | job CI `bench` (`./bench/run.sh --quick`) + garde-fous dans `bench_tests` |
| G10 | Toolchain `0.0.21` pinné | `workspace.blood` |

Un WP n'est Done que si G1, G2, G4, G5 et les tests ajoutés sont verts ; rapporter explicitement
tout gate non vérifié. La CI exécute le test PostgreSQL réel (`pg integration`) dans le job `pg`
avec un service `postgres:16-alpine` ; en local, ce test reste un no-op sans `PG_URL`.

## 4. Carte d'ownership des fichiers

Source : `docs/roadmap.md` §1 (gelée à M0). N'édite que les fichiers de ton WP ; un fichier hors
liste se demande via le WP parent.

| Fichier | Owner |
|---|---|
| `pkg/clot/entity.blood`, `derive/entity.blood`, `stamp.blood` | WP-1.1 |
| `pkg/clot/relations.blood`, `derive/relations.blood` | WP-3.1 |
| `pkg/clot/derive/soft_delete.blood` | WP-5.4 |
| `pkg/clot/migrate/catalog.blood`, `introspect_sqlite.blood`, `parse_sqlite_ddl.blood` | WP-2.1 / WP-7.1 |
| `pkg/clot/migrate/diff.blood`, `props.blood` | WP-2.2 |
| `pkg/clot/migrate/files.blood`, `gen.blood`, `verify.blood` | WP-2.3 |
| `pkg/clot/migrate/introspect_pg.blood` | WP-4.1 |
| `pkg/clot/migrate/scaffold.blood` | WP-6.1 |
| `pkg/clot.cli/main.blood` | WP-2.4 |
| `pkg/clot.cli/cmd_*.blood` | WP-2.4 / 2.5 / 2.6 / 6.1 |
| `pkg/clot.test/*` | WP-1.3 |
| `docs/contracts.md`, `docs/migrations.md`, `skills/clot/SKILL.md` | architecte (M0) puis WP-4.4 |
| `examples/*`, `bench/*`, `fuzz/*` | WP-4.3 / WP-4.5 |
| `docs/architecture.md`, `docs/contributing.md`, `AGENTS.md` | WP-8.2 |

Fichiers *single-writer* : `docs/contracts.md`, `pkg/clot/entity.blood`,
`pkg/clot/migrate/catalog.blood`, `pkg/clot/migrate/diff.blood`, `pkg/clot.cli/main.blood`.

## 5. Processus PR « contract »

Une signature de `docs/contracts.md` (ou `docs/spec.md` §4) est gelée. Pour la changer :

1. Ouvrir une PR dédiée titrée `contract: …` avant tout code.
2. Y modifier `docs/contracts.md` (et `docs/spec.md` §4 si la spec est concernée), en datant la
   révision et en expliquant la contrainte (ex. toolchain 0.0.21).
3. Mettre à jour les tests/goldens impactés dans la même PR et lister les WP dépendants.
4. Après revue architecte et merge, coder le WP sur la nouvelle surface.

Règles de PR ordinaire : 1 PR = 1 WP, ≤ 400 lignes hors tests, le message cite le WP et la gate
vérifiée. Aucun `todo` non suivi : un manque = `fail clot.Error.Usage` ou une issue dans le rapport.

## 6. Ajouter un output de `@derive`

Les derivers sont des fonctions compile-time (`std.meta`) déclarées par `@deriver(...)` sur un trait
dans `pkg/clot/entity.blood` et implémentées dans `pkg/clot/derive/*.blood`.

1. Ajouter l'output dans la liste `outputs:` du `@deriver` concerné et tout symbole runtime en `uses:`.
2. Écrire le helper runtime dans `pkg/clot/entity.blood` (namespace `clot.internal.*`) ou
   `pkg/clot/relations.blood` selon le sujet.
3. Émettre la fonction dans `derive/<fichier>.blood` (`build_*_plan` + `std.meta.Item.Fn`), en
   respectant les `needs` (`sql.Db`, `std.sys.Clock` si timestamps) et `fails` (`sql.Error`,
   `clot.Error` si CAS).
4. Ajouter validation/refus (`std.meta.Refused { field, reason }`) si l'attribut peut être invalide.
5. Tester dans le sibling `*_tests.blood`, compléter `docs/contracts.md` (PR contract) et, si c'est
   un refus, `refusals/`.

Pièges connus (toolchain 0.0.21) :

- **Outputs statiques** : `outputs` n'accepte que des noms fixes (`{T}.create`, `{T}.ClotNew`…) —
  pas de nom dynamique `find_by_<champ>`. D'où `ClotNew`/`ClotPatch` au lieu de `T.New`/`T.Patch`.
- **Dialecte non lisible** : le deriver ne connaît pas le dialecte de `T.table()` ; les helpers émis
  ciblent SQLite (`spatter.sqlite.Sqlite`). Ne pas prétendre générer du PostgreSQL dans un deriver.
- **Collision spatter** : spatter émet déjà `T.update()`/`T.delete()` — clot émet `save`/`destroy`.
- **Quirk 2 `main` / bloodborm** : un package qui contient un `main` et importe `sql.sqlite` en
  même temps qu'un autre `main` échoue (`unsupported generics`). Le CLI est donc un package séparé
  (`pkg/clot.cli`) et l'app porte `main()` ; ne jamais fusionner CLI et entités dans un package.
- **`std.meta` ne nomme pas les types compagnons d'un autre derive** : passer par les miroirs clot ou
  par les traits (`spatter.InsertRow`, `spatter.PatchRow`).
- **Budget du deriver** : `@budget(max_steps: …)` sur la fonction deriver ; une émission trop
  gourmande doit être découpée.

## 7. Structurer un WP pour un agent

Toujours dans un worktree séparé (ne pas éditer le checkout principal tant qu'un autre WP tourne) :

```sh
git -C /Users/adm/Documents/Repos/clot worktree add ~/.capy/worktrees/w8-<slug> -b w8-<slug> main
cd ~/.capy/worktrees/w8-<slug>
```

1. Lire `AGENTS.md`, `docs/status.md`, `docs/contracts.md`, la section du WP dans `docs/roadmap.md`
   et le code/les tests concernés.
2. Éditer **uniquement** les fichiers du WP. Ne jamais committer `.blood/` (déjà ignoré).
3. Vérifier : `blood check`, `blood lint` sur les packages touchés (0 finding), `blood test` sur ces
   packages (et `examples/blog`/`bench` si impact).
4. Committer sur la branche (`git add -A && git commit`), sans push ni merge ; laisser le parent
   ouvrir la PR.
5. Rapporter : WP, fichiers touchés, commandes exécutées + résultats, écarts/limites, SHA du commit.

## 8. Pièges toolchain

- **bsqlite 0.0.21 n'accepte pas les table-valued pragma functions** (`pragma_table_info(...)`,
  `pragma_index_list(...)`) : l'introspection passe par les `PRAGMA` classiques (une requête par
  métadonnée) et les DDL sont exécutés en un seul `exec_script`. Ne pas tenter de regrouper les
  PRAGMA ; `model_catalog_direct` (parse DDL) contourne le replay quand c'est possible.
- **`blood lint`** : zéro finding exigé sur `pkg/clot pkg/clot.cli pkg/clot.test` ; `blood lint --fix`
  existe. Advice récurrents : clones inutiles, dérive `Copy`, boucles `for` sans `else`, noms de
  variables internes trop proches. Corriger le code, jamais désactiver un lint.
- **`-k` sans alternance** : une seule expression par invocation (d'où deux étapes CI pour `P-` et
  `convergence`).
- **Capabilities de test** : `pkg/clot` n'a pas `.Scheduler` dans `test_caps` → les tests de
  concurrence utilisent `std.tasks.Tasks.Deterministic`, pas `PoolTasks`.
- **PostgreSQL** : `pg integration` est un no-op sans `PG_URL` ; en CI il tourne contre le service
  `postgres:16-alpine` du job `pg` (recette Docker locale dans `docs/status.md`). `sql.pg`/`pg`
  héritent d'une crypto non auditée → dev-only.
- **Syntaxe Blood** : `//`/`///` uniquement, pas de `;` en fin de statement, pas d'`import` (chemins
  complets), `needs { … } fails { … }`, `.clone()` explicite (`view str` → `.to_owned()`), `move` sur
  les paramètres consommés.
- **Tests lents** : `convergence_tests` ≈ 46 s en dev ; ne pas l'inclure dans une boucle `-k` large.
- **`.blood/`** est un cache local : ignoré par git, ne jamais l'ajouter ni le committer.
