# Fuzz des migrations clot

## 1. Fuzz différentiel contre sqlite3 (`differential.py`)

Compare la décision de clot (`clot.migrate.model_catalog_direct` / `catalog_from_ddl` et
`clot.migrate.diff`) à la vérité du moteur SQLite (module Python `sqlite3`).

```sh
python3 fuzz/differential.py --cases 1000 --seed 1
```

Options : `--cases N` (défaut 200), `--seed S` (défaut 1). Sortie 1 si un échec, et les
10 premiers cas fautifs.

### Ce qui est généré

Pour chaque cas, un schéma SQLite aléatoire (1 à 4 tables `t0..tN`) avec :

- clés primaires : `INTEGER PRIMARY KEY`, `AUTOINCREMENT`, `TEXT PRIMARY KEY`, ou composite
  `PRIMARY KEY (a, b)` ;
- colonnes `INTEGER` / `TEXT` / `REAL` / `BLOB` avec `NOT NULL`, `DEFAULT` littéral
  (`0`, `-5`, `'x'`, `'a b'`, `''`, `'it''s'`, `1.5`, `-2.25`, `x'00'`, `x'abcd'`), `UNIQUE` ;
- clés étrangères vers une table précédente (`REFERENCES t(id)` avec ou sans colonne cible,
  `ON DELETE` / `ON UPDATE` parmi `NO ACTION`, `CASCADE`, `SET NULL`, `RESTRICT`) ;
- contraintes de table `UNIQUE(c0)` / `UNIQUE(c0, c1)` (parfois).

Puis 1 à 3 évolutions aléatoires (cible = vivant + évolutions) :

- ajout de colonne (`nullable`, `DEFAULT`, ou `NOT NULL DEFAULT`) ;
- ajout de table ;
- suppression de colonne ;
- changement de type ;
- ajout d'`UNIQUE` sur une colonne existante.

### Sonde Blood

Le côté clot est exécuté par une sonde Blood, `pkg/clot/migrate/differential_probe_tests.blood`
(test `differential probe`, no-op sans variables d'environnement) : le harnais écrit un lot de cas
dans un fichier temporaire, positionne `CLOT_PROBE_IN` / `CLOT_PROBE_OUT`, lance
`blood test pkg/clot -k "differential probe"`, et relit une ligne JSON par cas. Une seule
invocation Blood traite tout le lot (pas un processus par cas).

La sonde renvoie, par cas : le rendu canonique du catalogue direct de la cible
(`model_catalog_direct`), le rendu canonique de la base vivante (SQLite mémoire via
`live_catalog`), et le plan (`steps` avec sql/destructive/table, `problems` avec
table/column/kind/message).

### Ce qui est vérifié

1. **Équivalence du catalogue** : `canonical(catalog_from_ddl(cible))` == canonique de
   l'introspection `sqlite3` de la cible (PRAGMA `table_info`/`index_list`/`index_info`/
   `foreign_key_list` + `sqlite_master`). Même vérification pour le catalogue vivant
   (`introspect_sqlite`).
2. **Plan sans problème** : si `diff` ne renvoie aucun `Problem`, tous les steps sont non
   destructifs, et leur application à une base `sqlite3` chargée avec le schéma vivant donne
   exactement le catalogue de la cible.
3. **Plan bloquant** : si `diff` renvoie au moins un `Problem`, les catalogues `sqlite3`
   vivant et cible diffèrent réellement, et chaque problème correspond à une différence réelle
   (type, nullabilité, défaut, unique, PK, FK, colonne manquante ou réécriture requise).
4. Aucun step destructif n'est émis quand le plan bloque (P1).

### Résultats observés

Mac mini, macOS arm64, Blood 0.0.21, Python 3.9.6 / SQLite 3.51.0 (2026-12-24) :

```text
$ python3 fuzz/differential.py --cases 1000 --seed 1
cas: 1000 (seed 1) en 6.81s
catalog_from_ddl(cible) != sqlite3: 0
introspect_sqlite(vivant) != sqlite3: 0
plans sans problem: 347 (appliqués), bloquants: 653, steps: 837
échecs: 0
ok
```

Autres passes : seeds 2 et 3 (1 000 cas chacune) → 0 échec ; seed 42, 5 000 cas →
1 553 plans appliqués, 3 447 bloquants, 0 échec (~24 s).

### Limites

- Les évolutions sont un sous-ensemble volontairement restreint (pas de `RENAME`, pas de
  changement de FK, pas de table supprimée, pas de données) ; le fuzz cible le chemin
  `diff → apply → catalogue`, pas les migrations de données.
- Aucun `WITHOUT ROWID` / `STRICT` / `CHECK` / `GENERATED` / défaut entre parenthèses dans les
  schémas générés.
- Quand clot bloque, le harnais vérifie la réalité de chaque problème mais n'exécute pas de
  réécriture manuelle.
- Dépend de la toolchain Blood (test compilé à la première invocation, ~25 s à froid).

## 2. Fuzz de convergence (historique)

Le générateur Blood de `pkg/clot/migrate/convergence_tests.blood` s'exécute comme test du
package `clot` :

```sh
./fuzz/run.sh
# équivalent à : blood test pkg/clot -k convergence
```

24 seeds LCG fixées construisent 1 à 4 tables `t0..tN` (`id INTEGER PRIMARY KEY` plus 1 à 3
colonnes `INTEGER`/`TEXT`/`REAL`, contraintes nullable/DEFAULT/NOT NULL/UNIQUE/FK) et un DDL
cible partiel qui ne produit que des `CREATE TABLE` et `ADD COLUMN`. Invariants vérifiés :
`diff` sans `Problem`, P1/P2, application sur base SQLite mémoire, `canonical(applied) ==
canonical(model)`, second diff vide (P4).

Résultat observé (Blood 0.0.21) : `ok listed=0 picked=1 executed=1 passed=1 failed=0 skipped=0
refused=0` (24 seeds, ~46 s en mode dev). C'est une convergence interne, pas un différentiel
`sqlite3` — le différentiel est `differential.py` ci-dessus.
