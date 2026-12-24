# Bench

Bench Blood publiable et reproductible : CRUD/relations/migrations/observabilité avec baselines
Blood équivalentes, warmup + N itérations, rapport min / p50 / p95 / max, et `bench/results.json`.
Le rapport lisible avec les chiffres du dernier run est [`docs/benchmarks.md`](../docs/benchmarks.md).

## Lancer

```sh
./bench/run.sh              # release, 200 itérations (défaut)
./bench/run.sh --quick      # release, 20 itérations (~1 s), pour CI / itérations rapides
./bench/run.sh --dev        # variantes non optimisées, indicatif seulement
CLOT_BENCH_ITERS=500 ./bench/run.sh   # N personnalisé
```

`run.sh` exporte `CLOT_BENCH_MODE`, `CLOT_BENCH_OS`, `CLOT_BENCH_ARCH` et `CLOT_BENCH_CPU`
(`uname`, `sysctl machdep.cpu.brand_string`) puis lance `blood test bench --release --show-output`.
Sans `run.sh`, `blood test bench --release --show-output` marche aussi mais les champs
d'environnement valent `unknown`.

Le test unique `bench/src/bench_tests.blood` (package `bench`, release) écrit
`bench/results.json` et imprime le tableau. Le run release complet (200 itérations) dure ~5 s de
test (compilation incluse ~15 s sur Mac mini M4) ; le bench n'est pas lancé par la CI principale
(`blood test ... bench` reste dans le job, le mode `--quick` est recommandé pour un job bench dédié).

## Scénarios et baselines

Chaque scénario a sa propre base `sql.sqlite.Memory` fraîche, un warmup de 5 itérations (non
enregistrées), des ids/emails uniques (aucun reset), et chronomètre une opération par échantillon
avec `std.sys.Clock.now()` (ns monotone). p95 = rang le plus proche (`ceil(0.95 * n)`).

| Scénario | Mesure clot | Baseline Blood |
| --- | --- | --- |
| `crud.create` | `T.create(.{ ... })` | `spatter.insert(T.table()).values(.{ ... }).returning_one()` |
| `crud.find` | `T.find(id)` | `spatter.select(T.table()).filter(pk.eq(id)).opt()` ; `baseline_1` = `sql.query_opt` (SELECT brut) |
| `crud.patch` | `T.patch(id, .{ name: .Set(...) })` | `spatter.update(T.table()).set(...).filter(pk.eq(id)).returning_one()` |
| `crud.page25` | `T.page(.None, 25)` (1000 lignes seedées) | `spatter.select(...).order(pk.asc()).limit(26).all()` |
| `crud.create_many500` | `T.create_many(500 rows)` | `spatter.insert(...).values_many(...).returning_rows()` |
| `relations.load1000` | `R.load(1000 parents)` (`has_many`, 2 posts/parent) | N+1 : 1 SELECT par parent (1000 requêtes) |
| `migrate.catalog_direct_3` / `_100` | `model_catalog_direct` + `canonical` + `hash` | replay SQLite `model_catalog` + `canonical` + `hash` |
| `migrate.diff_100` | `diff(tables, cat, cat, [])` (plan vide) | — (pas de baseline équivalente) |
| `migrate.canonical_hash_100` | `canonical(cat)` + `hash(cat)` | `canonical(cat)` seul |
| `observe.find_logqueries` | `find` dans `clot.LogQueries` + sink silencieux | `find` sans la couche |

Itérations : `CLOT_BENCH_ITERS` (défaut 200) pour les scénarios légers ; 1/4 (min 10 et ≤ N) pour
`crud.create_many500` et `relations.load1000` ; 10 itérations pour la baseline replay 100 tables
(elle ouvre une base Memory par itération). Les plafonds de non-régression portent sur les p50.

## Format de `bench/results.json`

```json
{
  "env": {
    "blood_version": "0.0.21", "date": "2026-12-24", "mode": "release",
    "os": "Darwin 25.6.0", "arch": "arm64", "cpu": "Apple M4",
    "iterations_default": 200, "warmup": 5,
    "heavy_iterations": 50, "warmup_heavy": 5,
    "backing_store": "sqlite.Memory", "threads": 1
  },
  "scenarios": {
    "crud.create": {
      "iterations": 200, "min_ns": 9084, "p50_ns": 9334, "p95_ns": 9792, "max_ns": 29708,
      "baseline_0_name": "spatter.insert.returning_one",
      "baseline_0_iterations": 200,
      "baseline_0_min_ns": 8900, "baseline_0_p50_ns": 9167,
      "baseline_0_p95_ns": 9500, "baseline_0_max_ns": 12000,
      "baseline_0_ratio_p50_x100": 102
    }
  }
}
```

`baseline_<j>_ratio_p50_x100` est le ratio p50 scénario / p50 baseline en centièmes (102 = 1.02).
Les noms de scénarios et les clés sont stables ; un scénario sans baseline n'a pas de clés
`baseline_*`. `env.os/arch/cpu` viennent des variables injectées par `run.sh` (Blood 0.0.21
n'expose pas `uname`) ; sans `run.sh` ils valent `unknown`.

## Limites

Le bench mesure uniquement SQLite Memory mono-thread dans le binaire Blood release : il ne mesure
ni la latence disque/WAL/fsync, ni le réseau/pool PostgreSQL, ni la concurrence, ni aucun autre
langage/ORM. Voir [`docs/benchmarks.md`](../docs/benchmarks.md) pour les chiffres du dernier run,
l'analyse honnête des écarts et les limites détaillées.

## Écart connu

`bench` est un package Blood séparé, membre de `workspace.blood` ; ses dépendances (`clot`,
`spatter`, `sql`, `sql.sqlite`) sont verrouillées par `package.lock`. Si `blood test` dépasse son
timeout de 30 s en dev (l'exécution non optimisée est beaucoup plus lente), utiliser `--quick` ou
le mode release de `run.sh`.
