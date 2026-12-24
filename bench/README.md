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
catalog 3 tables < 200 ms, catalog 100 tables < 1,5 s, diff 3 tables < 10 ms, diff 100 tables
< 40 ms, CRUD < 5 ms.

## Écart connu

`bench` est un package Blood séparé, ajouté aux membres de `workspace.blood` ; ses dépendances
(`clot`, `spatter`, `sql`, `sql.sqlite`) sont déjà verrouillées par `package.lock`.
