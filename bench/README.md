# Bench

Commande :

```sh
./bench/run.sh          # blood test bench --release --show-output
./bench/run.sh --dev    # variante dev
```

Le test `bench/src/bench_tests.blood` mesure à l'horloge monotone `std.sys.Clock.now()`
(nanosecondes), prend la médiane de chaque échantillon et écrit `bench/results.json` :

- `catalog_3_tables_ns` / `catalog_100_tables_ns` : `model_catalog` + `canonical` + `hash`
  (crée les tables dans une base SQLite mémoire puis introspecte) ;
- `catalog_direct_3_tables_ns` / `catalog_direct_100_tables_ns` : `model_catalog_direct` + `canonical` + `hash`
  (parse les DDL en mémoire, aucune base ouverte) ;
- `diff_3_tables_ns` / `diff_100_tables_ns` : `diff(cat, cat)` sur un catalogue déjà construit
  (doit renvoyer un plan vide) ;
- `crud_create_find_ns` : un `create` + `find` de `BenchUser` (`@derive(clot.Entity)`).

## Résultats observés sur cette machine

Mac mini, macOS arm64, Blood 0.0.21, test `bench` exécuté le 2026-12-24.

Mode release (`blood test bench --release`) :

| Mesure | Avant (WP-4.5) | Après (WP-5.2) |
| --- | ---: | ---: |
| catalog 3 tables (model + canonical + hash) | 169 833 ns (0,17 ms) | 166 000 ns (0,17 ms) |
| catalog 100 tables (model + canonical + hash) | 38 519 291 ns (38,52 ms) | 35 610 000 ns (35,61 ms) |
| diff(cat, cat) 3 tables | 1 791 ns (0,0018 ms) | 1 792 ns (0,0018 ms) |
| diff(cat, cat) 100 tables | 105 209 ns (0,105 ms) | 105 250 ns (0,105 ms) |
| CRUD create + find (1 entité) | 17 250 ns (0,017 ms) | 17 375 ns (0,017 ms) |

Les chiffres « Après » sont la médiane de 3 runs release sur la même machine ; la variance
observée selon la charge de la machine est de ±20 % (35–43 ms pour catalog 100 tables).

### WP-7.1 — catalogue sans replay DDL (`model_catalog_direct`)

`model_catalog_direct(tables: [clot.Table]) -> Catalog` construit le même catalogue que
`model_catalog` en parsant les DDL émis par `spatter.sqlite.create_table_sql`
(`pkg/clot/migrate/parse_sqlite_ddl.blood`) : nom de table, colonnes (type canonique,
`not_null`, `default_expr`, `pk`, `unique`), clés étrangères, index auto-générés SQLite
(`sqlite_autoindex_*`), suffixes `STRICT` / `WITHOUT ROWID`. Aucune base n'est ouverte.

| Mesure (release, médiane) | Replay SQLite (WP-5.2) | Parse direct (WP-7.1) |
| --- | ---: | ---: |
| catalog 3 tables (model + canonical + hash) | 166 000 ns (0,17 ms) | 6 708 ns (0,0067 ms) |
| catalog 100 tables (model + canonical + hash) | 35 610 000 ns (35,61 ms) | 224 500 ns (0,22 ms) |

Mesures du 2026-12-24 sur la même machine : le replay 100 tables varie avec la charge
(35–65 ms selon le run), le parse direct reste sous 0,3 ms. L'équivalence
`canonical(model_catalog_direct(tables)) == canonical(model_catalog(tables))` est prouvée par
`pkg/clot/migrate/parse_sqlite_ddl_tests.blood` sur les DDL des exemples (blog, inventory), des
cas limites (défauts avec espaces/quotes, `STRICT`, `WITHOUT ROWID`, PK/UNIQUE composites,
`AUTOINCREMENT`, FK CASCADE/SET NULL/SET DEFAULT/RESTRICT) et 64 schémas pseudo-aléatoires.

Limites explicites du parseur : `CREATE TABLE` seulement (les index explicites `CREATE INDEX`
ne font pas partie de `clot.Table.create_sql`) ; formes SQLite hors sortie spatter (tables sans
parenthèses, `SELECT ... AS`, index partiels) ignorées.

### WP-8.1 — `model_catalog_direct` chemin par défaut

`diff.plan` et le CLI (`model_catalog_of`) construisent désormais le catalogue modèle via
`model_catalog_direct` : plus aucune base SQLite mémoire n'est nécessaire pour le catalogue modèle
(`clot.cli.cmd_snapshot` n'a plus besoin de `std.sys.Clock`). `model_catalog` (replay SQLite) reste
public comme référence d'équivalence dans `parse_sqlite_ddl_tests` et les tests de convergence.

| Mesure (release, médiane, 2026-12-24) | WP-7.1 | WP-8.1 |
| --- | ---: | ---: |
| catalog 100 tables — replay (`model_catalog`) | 35 610 000 ns (35,61 ms) | 48 700 750 ns (48,70 ms) |
| catalog 100 tables — direct (`model_catalog_direct`, défaut) | 224 500 ns (0,22 ms) | 218 500 ns (0,22 ms) |
| catalog 3 tables — direct | 6 708 ns (0,0067 ms) | 6 500 ns (0,0067 ms) |
| diff(cat, cat) 100 tables | 105 250 ns (0,105 ms) | 108 958 ns (0,109 ms) |
| CRUD create + find | 17 250 ns (0,017 ms) | 17 916 ns (0,018 ms) |

Le replay reste dans la fourchette 35–65 ms selon la charge machine ; le parse direct reste
sous 0,3 ms. En dev (`./bench/run.sh --dev`, même machine) : direct 3 tables 31 500 ns,
direct 100 tables 1 468 792 ns, replay 3 tables 3 559 000 ns, replay 100 tables 1 284 942 916 ns,
`diff(cat, cat)` 100 tables 294 834 ns, CRUD 212 792 ns. En dev, le cas `bench` seul dure ~33 s
et dépasse donc le timeout par défaut de 30 s de `blood test` ; le statut CI/bench n'est pas
affecté (le job bench lancé via `bench/run.sh` passe).

Mode dev (`blood test bench --dev`) :

| Mesure | Médiane |
| --- | ---: |
| catalog 3 tables (model + canonical + hash) | 2 112 292 ns (2,11 ms) |
| catalog 100 tables (model + canonical + hash) | 778 534 250 ns (778,53 ms) |
| diff(cat, cat) 3 tables | 5 333 ns (0,0053 ms) |
| diff(cat, cat) 100 tables | 289 875 ns (0,290 ms) |
| CRUD create + find (1 entité) | 179 750 ns (0,180 ms) |

Les budgets indicatifs de la spec (diff 3 tables ≤ 10 ms, 100 tables ≤ 40 ms) sont largement
respectés pour `diff` en release comme en dev. Le bench catalogue se décompose en release
(mesures WP-5.2) en ~31 ms d'exécution des `CREATE TABLE` dans bsqlite (rechargement du schéma
à chaque DDL, coût quadratique en nombre de tables) contre ~4,4 ms d'introspection SQLite
(`PRAGMA table_info` / `index_list` / `foreign_key_list` / `index_info`) et < 0,2 ms de
`canonical`/`hash`. Les table-valued pragma functions (`pragma_table_info(...)`,
`pragma_index_list(...)`) ne sont pas supportées par le moteur bsqlite de Blood 0.0.21 : le
regroupement des PRAGMA n'est donc pas possible via l'API publique `sql`. WP-5.2 regroupe les
DDL en un seul script (`sql.exec_script`) et allège la passe d'assemblage de l'introspection.

Un garde-fou de non-régression est intégré au test `bench` (plafonds larges, release et dev) :
catalog 3 tables < 200 ms, catalog 100 tables < 1,5 s, catalog direct 3 tables < 50 ms,
catalog direct 100 tables < 100 ms, diff 3 tables < 10 ms, diff 100 tables < 40 ms, CRUD < 5 ms.

## Écart connu

`bench` est un package Blood séparé, ajouté aux membres de `workspace.blood` ; ses dépendances
(`clot`, `spatter`, `sql`, `sql.sqlite`) sont déjà verrouillées par `package.lock`.
