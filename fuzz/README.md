# Fuzz de convergence des migrations

Le générateur est écrit en Blood dans `pkg/clot/migrate/convergence_tests.blood` et s'exécute
comme test du package `clot` :

```sh
./fuzz/run.sh
# équivalent à : blood test pkg/clot -k convergence
```

## Ce qui est généré

Pour 24 seeds LCG fixées (`7, 11, 23, 42, ... 999983`, plus `1..61`), chaque seed construit de
façon déterministe :

- 1 à 4 tables `t0..tN` ;
- colonne `id INTEGER PRIMARY KEY` plus 1 à 3 colonnes `c0..` de type `INTEGER` / `TEXT` / `REAL` ;
- contraintes tirées parmi : nullable, nullable + `DEFAULT`, `NOT NULL DEFAULT`, `NOT NULL`
  sans défaut, `UNIQUE`, FK simple (`REFERENCES t<parent>(id) ON DELETE ... ON UPDATE ...`) vers
  une table générée avant ;
- un DDL cible partiel : certaines tables absentes, et pour les tables présentes un préfixe de
  colonnes qui conserve toutes les colonnes non ajoutables et laisse au moins une colonne
  ajoutable en fin de liste, de façon à ce que `diff` ne produise que des `CREATE TABLE` et
  des `ADD COLUMN`.

## Invariants vérifiés à chaque seed

1. `diff(tables, model_catalog, target_catalog, [])` ne produit aucun `Problem` ;
2. `P1` (aucun step destructif si problème), `P2` (pas de doublon de `CREATE`) ;
3. les steps sont exécutés sur la base SQLite mémoire cible ;
4. `canonical(applied) == canonical(model)` et `hash(applied) == hash(model)` ;
5. un second `diff(tables, model, applied, [])` est entièrement vide (`P4`).

## Résultat observé

Sur cette machine (Mac mini, macOS arm64, Blood 0.0.21), le test passe :

```text
ok listed=0 picked=1 executed=1 passed=1 failed=0 skipped=0 refused=0
```

(24 seeds, ~46 s en mode dev sur cette machine ; ce n'est pas un fuzz différentiel contre
`sqlite3` CLI — il vérifie la convergence interne `diff → apply → canonical`.)
