# Benchmarks clot — rapport honnête et reproductible

Rapport d'exécution du bench `bench` (WP-9.1). Les chiffres ci-dessous sortent de
`bench/results.json` après un run réel ; ils ne sont pas estimés. Pour re-mesurer :

```sh
./bench/run.sh            # release, 200 itérations (défaut)
./bench/run.sh --quick    # release, 20 itérations (~1 s)
./bench/run.sh --dev      # non optimisé, indicatif uniquement
```

## Conditions exactes du run

| Élément | Valeur |
| --- | --- |
| Machine | Mac mini Apple M4 (`cpu: Apple M4`) |
| OS / arch | macOS `Darwin 25.6.0`, `arm64` |
| Toolchain | Blood `0.0.21` (`blood test bench --release`) |
| Backing store | SQLite **Memory** (aucune I/O disque, pas de WAL, pas de fsync) |
| Concurrence | mono-thread, une base Memory fraîche par scénario |
| Itérations | 200 pour les scénarios légers ; 50 pour `create_many500` et `relations.load1000` ; 10 pour la baseline replay 100 tables |
| Warmup | 5 itérations (non enregistrées) avant chaque série |
| Horloge | `std.sys.Clock.now()` (ns monotone) |
| Date du run | 2026-12-24 |

Méthode : chaque échantillon chronomètre **une** opération ; aucun état n'est réutilisé entre
itérations (emails/ids uniques pour les écritures, dataset seedé une fois pour les lectures).
Les percentiles sont au rang le plus proche : `p95 = sorted[ceil(0.95 * n) - 1]` ; `p50` est la
médiane. Les baselines sont mesurées dans le même binaire, sur la même machine, dans une base
Memory distincte, avec la même boucle warmup + itérations.

## Résultats (release, 2026-12-24)

Unités : nanosecondes. `ratio` = p50 scénario / p50 baseline (1.00 = neutralité ; < 1 = clot
plus rapide que la baseline).

| Scénario | iters | min | p50 | p95 | max | Baseline | baseline p50 | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `crud.create` (1 ligne) | 200 | 9 084 | 9 334 | 9 792 | 29 708 | `spatter.insert(...).values(...).returning_one()` | 9 167 | 1.02 |
| `crud.find` (par pk) | 200 | 6 916 | 7 208 | 7 375 | 7 500 | `spatter.select(...).filter(pk.eq).opt()` | 7 125 | 1.01 |
| `crud.find` — baseline alternative | 200 | 5 875 | 6 166 | 6 333 | 6 542 | `sql.query_opt` (SELECT brut, sans query builder) | — | 1.17 |
| `crud.patch` (1 colonne) | 200 | 8 958 | 9 209 | 9 417 | 9 750 | `spatter.update(...).set(...).returning_one()` | 9 250 | 1.00 |
| `crud.page25` (keyset, 1000 lignes seedées) | 200 | 12 125 | 12 375 | 12 667 | 13 958 | `spatter.select().order(pk).limit(26).all()` | 12 333 | 1.00 |
| `crud.create_many500` (500 lignes) | 50 | 499 667 | 519 542 | 599 750 | 663 500 | `spatter.insert(...).values_many(...).returning_rows()` | 515 167 | 1.01 |
| `relations.load1000` (1000 parents × 2 enfants) | 50 | 10 726 834 | 10 801 583 | 12 265 834 | 17 957 083 | N+1 naïf : 1 SELECT par parent (1000 requêtes) | 61 865 042 | 0.17 |
| `migrate.catalog_direct_3` (parse+canonical+hash) | 200 | 6 291 | 6 500 | 6 792 | 13 833 | replay SQLite `model_catalog` | 160 500 | 0.04 |
| `migrate.catalog_direct_100` (parse+canonical+hash) | 200 | 212 250 | 217 209 | 260 125 | 533 541 | replay SQLite `model_catalog` (10 iters) | 36 450 791 | 0.01 |
| `migrate.diff_100` (`diff(cat, cat)`, plan vide) | 200 | 104 834 | 112 875 | 192 292 | 242 208 | — (pas de baseline équivalente) | — | — |
| `migrate.canonical_hash_100` | 200 | 94 250 | 98 542 | 167 709 | 194 125 | `canonical` seul (composant, pas un ORM) | 45 167 | 2.18 |
| `observe.find_logqueries` (`clot.LogQueries` + log silencieux) | 200 | 6 583 | 6 875 | 7 125 | 9 250 | `find` sans la couche | 7 000 | 0.98 |

Lecture :

- **CRUD** : l'ORM est dans le bruit de mesure de spatter direct (ratio 1.00–1.02) ; `find` paye
  ~17 % de plus que le `SELECT` brut `sql.query_opt` (décodeur `sql.Row` générique + couche
  spatter vs décodage direct du modèle). `create_many` de 500 lignes ≈ 0,52 ms, soit ~1,0 µs/ligne.
- **Relations** : `R.load` sur 1000 parents tient en 2 requêtes `IN` chunkées (500 parents par
  chunk) et coûte ~10,8 ms ; le N+1 naïf (1000 SELECT) coûte ~61,9 ms, soit **~5,7× plus lent**.
  Le ratio 0.17 est le message : le chargement batché élimine le coût d'aller-retours par parent.
  À noter : la baseline N+1 ne regroupe pas les résultats en `Vec<Vec<_>>` ; elle est donc
  optimiste (elle ne paye pas le groupement que fait `R.load`).
- **Migrations** : `model_catalog_direct` (parse DDL, chemin par défaut) est ~25× plus rapide que
  le replay SQLite pour 3 tables et ~168× pour 100 tables (36,5 ms → 0,217 ms). `canonical` +
  `hash` sur un catalogue 100 tables pré-construit coûte ~99 µs ; le hash seul (différence avec
  `canonical` seul) représente ~53 µs. `diff(cat, cat)` sur 100 tables reste ~0,11 ms.
- **Observabilité** : `clot.LogQueries` avec un sink silencieux ajoute moins d'1 µs au `find`
  (~-0,2 µs ici, dans le bruit) ; le coût réel dépend du sink `std.Log` configuré.

## Limites explicites

- **Pas de latence disque** : tout est SQLite Memory. Aucun chiffre ne couvre WAL, fsync, cache
  froid, ou une base sur disque. En production SQLite sur disque ou PostgreSQL, la latence
  réseau/disque domine et ces ratios ne s'appliquent pas.
- **Pas de réseau PG** : aucun scénario PostgreSQL ; pas de pool, pas de TLS, pas de contention.
- **Pas de comparaison inter-ORM** : les baselines sont spatter/sql Blood dans le même binaire.
  Aucun chiffre d'un autre ORM (autre langage, autre moteur) n'a été re-mesuré ici.
- **Mono-thread** : aucune mesure de concurrence, de contention writers, ni de scheduling.
- **Micro-benchmarks** : taux d'horloge ~ns, machine partagée, charge OS variable. Les `max` et
  parfois `p95` portent des pics (ex. `crud.create` max 29,7 µs, `diff_100` p95 192 µs contre
  p50 113 µs) ; `p50` est la métrique stable, `min` la borne basse optimiste. Sur un run antérieur
  de contrôle (5 itérations) les p50 étaient dans la même fourchette.
- **Itérations par scénario** : 200/50/10 ne sont pas homogènes (les scénarios coûteux sont
  réduits pour rester sous 30 s) ; le nombre réel est dans `bench/results.json`.
- **Métadonnées d'environnement** : Blood 0.0.21 n'expose pas `uname` ; `bench/run.sh` injecte
  `CLOT_BENCH_OS/ARCH/CPU` via `std.os.env`. Lancé sans `run.sh`, ces champs valent `unknown`.
- **Stabilité observée** : un re-run immédiat du même binaire, alors que la machine tournait
  d'autres processus `blood` (load average ~18–27), a donné des p50 dégradés et non
  reproductibles (`crud.page25` 29 µs de baseline contre 12,3 µs, `create_many500` 1,0 ms contre
  0,52 ms, `relations.load1000` 29 ms contre 10,8 ms, `observe.find_logqueries` 16 µs contre
  6,9 µs). Ces valeurs de re-run ne sont pas retenues : le tableau ci-dessus correspond au run
  de référence à charge plus faible (~14,9 s de build+test, même binaire). Pour toute comparaison
  sérieuse, re-mesurer à vide sur la même machine avec `./bench/run.sh` et comparer `p50`.

## Comparaison « weak » (chiffres publiés d'un autre outil, non re-mesurés)

bloodbORM publie des chiffres de génération/migration (ex. ~21 ms pour 100 tables via sqldef)
dans ses propres conditions (son propre matériel, son propre parseur/outil externe, sessions
différentes). Ce ne sont **pas** des mesures de clot et ils n'ont pas été reproduits ici : la
seule comparaison honnête possible est de re-mesurer les deux outils sur la même machine, ce que
ce WP n'a pas fait. À ne pas citer comme un écart de performance.

## Baseline de non-régression

Le test `bench` garde des plafonds larges sur les p50 (`catalog_direct_100 < 100 ms`,
`diff_100 < 40 ms`, `crud.create < 5 ms`). Le détail par itération et les baselines sont dans
`bench/results.json` (format stable, voir `bench/README.md`).
