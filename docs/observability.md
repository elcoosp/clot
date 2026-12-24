# Observabilité — clot

> Vérifié contre Blood 0.0.21, `pkg/sql` et `sql.sqlite` de la toolchain.
> Tests de `clot.LogQueries` : `pkg/clot/observe_tests.blood`
> (`blood test pkg/clot -k "observe:"`).

`clot` n'a aucune dépendance dure à l'observabilité : rien n'est installé par défaut, aucune
horloge n'est requise et aucun coût n'est payé hors des couches fournies explicitement. Toutes
les couches sont des `sql.Db` optionnelles, empilables avec `provide`, qui enveloppent le
`Db` sous-jacent sans changer l'API des entités ni le SQL généré.

## 1. Couches disponibles

| Couche | `needs` | Rôle |
| --- | --- | --- |
| `clot.LogQueries` | `sql.Db, std.Log` | Journalise chaque opération SQL dans `std.Log`, target `"clot.query"`, niveau `Info`. Champs : `kind`, `table` (si détectable), `param_count`. Sans état ni horloge. |
| `sql.SlowLog(threshold_ms)` | `sql.Db, std.sys.Clock, std.Log` | Émet un événement `Warn` sur `"sql.slow"` quand une requête dépasse `threshold_ms`. Champs : `op`, `sql`, `elapsed_ms`, `elapsed_ns`. |
| `sql.QueryBudget(max_queries)` | `sql.Db` | Plafonne le nombre de statements de la portée (`sql.Error.Usage` au dépassement). Inspection via `sql.QueryBudgetCtrl` : `used()`, `remaining()`, `limit()`. |
| `sql.ReadOnly` | `sql.Db` | Refuse les écritures (`Exec`, `Returning`, `exec_script`, transactions non `ReadOnly`) avec `sql.Error.Usage`. |
| `sql.Recorder(dialect)` | — | Double de test `sql.Db` qui enregistre les appels ; inspection via `sql.RecorderCtrl` (`push_*`, `calls()`, `call_count()`, `clear_calls()`, `reset()`). |

### `clot.LogQueries` en détail

- Un événement par appel de `Db.run`, par opération de `Db.run_batch` (le batch n'est délégué
  qu'une fois au `Db` sous-jacent), plus `exec_script`, `begin`, `commit`, `rollback` et
  `run_savepoint`.
- `kind` vaut `query` / `exec` / `returning`, préfixé `tx_` dans une transaction (`tx_query`,
  `tx_exec`, `tx_returning`), ou `begin`, `commit`, `rollback`, `savepoint`, `exec_script`.
- `table` est extraite du SQL quand le motif est simple : `INSERT INTO "t"`, `UPDATE "t"`,
  `DELETE FROM "t"`, `SELECT ... FROM "t"` (identifiants entre guillemets, crochets ou nus).
  Le champ est omis si aucune table n'est détectable.
- `param_count` est le nombre de paramètres liés ; **les valeurs ne sont jamais journalisées**
  (pas de fuite de secrets), ni le texte SQL.
- Aucun `elapsed_ns` : pour le timing, empiler `sql.SlowLog` (qui exige une horloge) ou
  fournir `std.Log` de son choix. `std.Log` par défaut est `std.Log.Null` (aucun coût).

## 2. Empiler les couches

L'ordre de `provide` détermine l'ordre effectif : la couche la plus interne fournit le `Db` que
voient les couches externes. Pour observer à la fois le timing, le budget et le journal :

```blood
provide { std.sys.Clock.Live, sql.sqlite.Memory } {
    provide { clot.LogQueries } {
        provide { sql.SlowLog(50u64) } {
            provide { sql.QueryBudget(2u64) } {
                let _ = sql.exec("CREATE TABLE notes (id INTEGER PRIMARY KEY, label TEXT)", [])?
                let created = Note.create(.{ label: "hello" })?   // returning, table notes
                let found = Note.find(created.id)?               // query, table notes
                assert found is .Some
            }
        }
    }
}
```

Dans cet empilement, chaque statement passe par `QueryBudget` → `SlowLog` → `LogQueries` →
`sql.sqlite.Memory`. Le budget voit les mêmes appels que les autres couches ; les événements
`clot.query` sont émis même si une couche externe refuse ou si le `Db` échoue.

Empilements usuels :

```blood
// Lecture seule, sans journalisation (ex. requête de reporting)
provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
    provide { sql.ReadOnly } {
        provide { sql.QueryBudget(10u64) } {
            let rows = Note.query().all()?
        }
    }
}

// Harnais de test : Recorder remplace le backend, SlowLog + LogQueries restent testables
provide { std.sys.Clock.Fixed, sql.Recorder(sql.Dialect.Sqlite) } {
    sql.RecorderCtrl.push_rows(...)
    provide { sql.SlowLog(10u64) } {
        ...
    }
}
```

Notes d'ordre :

- `sql.ReadOnly` doit envelopper `sql.InTx` pour que `sql.savepoint` et les `_in(tx)` restent
  utilisables ; un `ReadOnly` interne rejette `Db.begin(TxMode.Deferred)`.
- `sql.SlowLog` et `clot.LogQueries` ne lisent pas le SQL pour gating : ils se composent dans
  n'importe quel ordre avec `QueryBudget` et `ReadOnly`.
- `clot.LogQueries` n'exige pas `std.sys.Clock` ; il fonctionne sous `std.Log.Null` sans
  allocation quand le niveau `Info`/target `"clot.query"` est désactivé.

## 3. Capturer les logs dans les tests

Fournir une couche `std.Log` de test (comme `MwLogBuf` dans `pkg/sql/middleware_tests.blood`)
qui accumule `(level, target, msg, fields)` dans un `Mutex`, puis `drain()` après le bloc
`provide { clot.LogQueries }`. Vérifier le nombre exact d'entrées, `target == "clot.query"`,
`kind`, `table` et `param_count`, et qu'une requête hors couche n'ajoute rien.

## 4. Limites

- Pas de compteur global `count_ops()` : la couche est sans état ; compter les événements
  revient à compter les entrées du sink `std.Log`.
- Pas de `elapsed_ns` dans `clot.query` : utiliser `sql.SlowLog` pour le temps.
- Détection de table volontairement simple (passe 1 token) : sous-requêtes, `FROM` de jointure
  et alias ne sont pas résolus ; `table` est omis ou approché dans ces cas.
- `clot.Observer` (Noop/Metrics) resté au backlog v1.1 : `clot.LogQueries` est la couche
  d'observabilité livrée en v0.1.
