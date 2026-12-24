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

| Mesure | Médiane |
| --- | ---: |
| catalog 3 tables (model + canonical + hash) | 169 833 ns (0,17 ms) |
| catalog 100 tables (model + canonical + hash) | 38 519 291 ns (38,52 ms) |
| diff(cat, cat) 3 tables | 1 791 ns (0,0018 ms) |
| diff(cat, cat) 100 tables | 105 209 ns (0,105 ms) |
| CRUD create + find (1 entité) | 17 250 ns (0,017 ms) |

Mode dev (`blood test bench --dev`) :

| Mesure | Médiane |
| --- | ---: |
| catalog 3 tables (model + canonical + hash) | 2 112 292 ns (2,11 ms) |
| catalog 100 tables (model + canonical + hash) | 778 534 250 ns (778,53 ms) |
| diff(cat, cat) 3 tables | 5 333 ns (0,0053 ms) |
| diff(cat, cat) 100 tables | 289 875 ns (0,290 ms) |
| CRUD create + find (1 entité) | 179 750 ns (0,180 ms) |

Les budgets indicatifs de la spec (diff 3 tables ≤ 10 ms, 100 tables ≤ 40 ms) sont largement
respectés pour `diff` en release comme en dev. Le coût dominant du bench catalogue est
l'introspection SQLite (`PRAGMA table_info` / `index_list` / `foreign_key_list`) et non
`canonical`/`hash`.

## Écart connu

`bench` est un package Blood séparé, ajouté aux membres de `workspace.blood` ; ses dépendances
(`clot`, `spatter`, `sql`, `sql.sqlite`) sont déjà verrouillées par `package.lock`.
