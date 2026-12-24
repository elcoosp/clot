# Concurrence, transactions et retries — clot

> Vérifié contre Blood 0.0.21, `pkg/sql` et `sql.sqlite` de la toolchain.
> Exemples compilés et exécutés par `pkg/clot/concurrency_tests.blood`
> (`blood test pkg/clot -k "concurrency:"`).

## 1. Modèle clot

- **Pas d'état global** : une entité est un struct ordinaire ; `T.query()`, `T.create()`,
  `T.find()`, etc. sont des fonctions statiques sans registre ni cache global.
  L'accès à la base passe uniquement par la capability `sql.Db` (typée dans `needs`).
- **Transactions linéaires et scoped** : `sql.tx` / `sql.tx_write` / `sql.tx_retry_write`
  ouvrent une transaction dont le handle `sql.Tx` est `linear`. Un `defer` fait le rollback
  si la sortie n'est pas un commit réussi ; un `fail` ou un `?` propage l'erreur et annule tout.
- **Deux façons d'écrire dans une transaction** :
  1. les variantes `_in(tx, ...)` émises par `@derive(clot.Entity)` (`create_in`, `patch_in`,
     `find_in`, `patch_at_in`, `save_in`, `page_in`, …) ;
  2. `provide { sql.InTx(tx.id()) } { ... }` pour réutiliser des helpers `needs { sql.Db }`
     existants sans changer leur signature.
- **`InTx` = savepoints** : sous `provide { sql.InTx(tx.id()) }`, un `sql.tx()`/`sql.tx_write()`
  imbriqué (appelé depuis un helper `needs { sql.Db }`) devient un `SAVEPOINT sp_N` /
  `RELEASE` / `ROLLBACK TO`. `sql.savepoint { ... }` expose la même mécanique. Un SQL brut qui
  touche un savepoint actif est refusé (`sql.Error.Usage`), et un échec de rollback de savepoint
  empoisonne l'`InTx` (`sql.Error.Transaction`).
- **CAS optimiste par `version`** : avec `@clot.Entity(version: true)`, `save` et `patch_at`
  comparent la version attendue à la version en base et incrémentent `version` en cas de succès.
  `patch`/`patch_in` restent des écritures aveugles (pas de CAS, pas d'incrément de version) :
  à réserver aux champs sans enjeu de concurrence.
- **`clot.Error.Conflict { expected, actual }`** est une valeur typée, pas une `sql.Error` :
  `expected` est la version soumise, `actual` la version courante lue en base.

## 2. Transaction multi-opérations

```blood
let (ids, patched, seen) = sql.tx() { tx =>
    let a = ConcProduct.create_in(tx, .{ sku: "TX-A", name: "A" })?
    let b = ConcProduct.create_in(tx, .{ sku: "TX-B", name: "B" })?
    let c = ConcProduct.create_in(tx, .{ sku: "TX-C", name: "C" })?
    let p = ConcProduct.patch_in(tx, b.id, .{ name: .Set("B*") })?
    let found = ConcProduct.find_in(tx, p.id)?
    let was_seen: bool = match found {
        .Some(row) => row.id == p.id && row.name == "B*",
        .None => false,
    }
    ([a.id, b.id, c.id], p.name, was_seen)
}?
// commit : les 3 lignes et le patch sont visibles après le bloc
```

Rollback sur `fail` : tout ce qui a été fait dans le bloc est défait, rien n'est visible après.

```blood
let res = try sql.tx() { tx =>
    let a = ConcProduct.create_in(tx, .{ sku: "RB-A", name: "A" })?
    let b = ConcProduct.create_in(tx, .{ sku: "RB-B", name: "B" })?
    let c = ConcProduct.create_in(tx, .{ sku: "RB-C", name: "C" })?
    let _ = ConcProduct.patch_in(tx, b.id, .{ name: .Set("B*") })?
    if a.id + b.id + c.id > 0i64 { fail sql.Error.Usage }
    a.id
}
assert res is .Err(sql.Error.Usage)
assert ConcProduct.query().all()?.len() == 0u64
```

Tests : `concurrency: transaction multi-opérations — … — commit` et
`… — rollback sur fail → rien de visible`.

## 3. Version CAS et `Conflict`

Deux lectures du même produit voient la même version ; le premier écrivain gagne, le second
échoue en `Conflict` :

```blood
let read_a = ConcProduct.find_or_fail(created.id)?
let read_b = ConcProduct.find_or_fail(created.id)?
assert read_a.version == 0i64 && read_b.version == 0i64

// Premier écrivain (CAS) : passe de la version 0 à 1.
let won = ConcProduct.patch_at(read_a.id, read_a.version, .{ name: .Set("v1") })?
assert won.version == 1i64

// Second écrivain avec la version périmée : Conflict attendu.
let conflict: bool = try {
    let _ = ConcProduct.patch_at(read_b.id, read_b.version, .{ name: .Set("v2") })?
    false
} catch {
    clot.Error.Conflict { expected, actual } => expected == 0i64 && actual == 1i64
    _ => ?
}
assert conflict
```

Le test correspondant exerce aussi la même course avec `save(row)` : la première sauvegarde
commitée passe, la seconde (version 0 périmée) rend `Conflict { expected: 0, actual: 1 }`.

`patch_at(id, expected_version, patch)` suit la même règle et renvoie le même `Conflict`.

**Que faire sur `Conflict` ?**

- relire la ligne (`find_or_fail`), réappliquer la logique métier sur la version fraîche, puis
  réécrire en CAS — éventuellement dans une boucle bornée ;
- ou remonter `Conflict` à l'appelant (interface, job) comme refus de mise à jour ;
- ne pas réutiliser le même payload périmé : aucune retry automatique de `Conflict` n'est faite
  par `tx_retry_write` (il ne retente que `Busy`/`Timeout`).

Test : `concurrency: version CAS — deux lectures, save puis save/patch_at périmés → Conflict`.

## 4. Retries `Busy` / `Timeout`

`sql.is_retryable(err)` est vrai pour `sql.Error.Busy` et `sql.Error.Timeout` uniquement.
Les helpers `sql.tx_retry`, `sql.tx_retry_write` (mode `Immediate`, recommandé pour les écritures
SQLite) et `sql.tx_retry_with(mode, attempts, body)` retentent `begin`, `body` et `commit`
jusqu'à `attempts` tentatives totales, sans backoff (immédiat). Un `attempts == 0` échoue
`sql.Error.Usage` sans toucher la base. Un `commit` en `Timeout` rejoue le `body` : les corps
retentés doivent être idempotents. Les erreurs non retryables (`Conflict`, `UniqueViolation`,
`Usage`, …) ne sont pas retentées.

```blood
let tries = 0u64
let made_id = sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    tries += 1u64
    if tries == 1u64 {
        Result.Err(sql.Error.Busy)      // échec transitoire scripté
    } else {
        try {
            let row = ConcProduct.create_in(tx, .{ sku: "RETRY-1", name: "Retry" })?
            row.id
        }
    }
})?
assert tries == 2u64
```

Après épuisement, la dernière erreur retryable remonte (`Busy` dans l'exemple) et aucun écrit
partiel n'est commité :

```blood
let res = try sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    let _ = try ConcProduct.create_in(tx, .{ sku: "RETRY-X", name: "X" })
    Result.Err(sql.Error.Busy)
})
assert res.err() == Option.Some(sql.Error.Busy)
```

Tests : `concurrency: tx_retry_write — Busy au 1er essai puis commit au 2e` et
`… — épuisement des tentatives rend Busy sans commit partiel`.

## 5. SQLite : un seul writer

- SQLite (fichier ou `sql.sqlite.Memory`) n'a **qu'un writer à la fois**. Le pool
  `sql.sqlite` sérialise les écritures et applique un busy timeout (`MemoryWith(busy_ms: …)`).
- Pour les écritures, préférer `sql.tx_write` ou `sql.tx_retry_write` : le mode `Immediate`
  prend le verrou d'écriture dès `BEGIN`, ce qui évite les promotions de verrou tardives.
- Garder les transactions courtes et ne pas entrelacer lectures externes et écritures dans un
  même bloc : tout ce qui doit voir l'état non commité passe par `_in(tx, ...)` ou `InTx`.
- Sous `tx_retry_write`, le `body` reçoit un `sql.Tx` neuf à chaque tentative : ne pas capturer
  d'identifiants de transaction entre essais.

## 6. Stress et pagination

- Une seule transaction peut porter des centaines d'inserts (`create_in` en boucle) : test
  `concurrency: stress — 500 create_in dans une seule tx + count`.
- La pagination keyset `T.page(after, limit)` est stable et ordonnée par PK ; une lecture
  complète de 200 lignes par pages de 25 fait 8 pages strictement croissantes :
  test `concurrency: pagination complète — 200 lignes, pages de 25, ordre déterministe`.
  `next_after` vaut `.None` quand il n'y a plus de lignes (pas de page vide finale).

## 7. `tasks` / `scope` : vraie concurrence (`PoolTasks`) et SQLite

`pkg/clot/package.blood` déclare `.Scheduler` dans `test_caps` ; `blood check` et `blood test`
l'acceptent. Un test force donc des tâches OS réelles avec
`provide { std.tasks.Tasks = std.tasks.PoolTasks }` (les tests qui ne le forcent pas restent sur
le défaut de la VM de test).

- **Writers multiples (4 × 25)** : `scope { fork ×4 }`, chaque tâche écrit 25 lignes via
  `ConcProduct.create_in` dans `sql.tx_retry_write(5, …)` sur `sql.sqlite.Memory`. Le pool SQLite
  sérialise les writers (Channel writer + `busy_ms` = 5000 par défaut) : résultat 4 × `Ok(25)`,
  100 lignes en base, zéro échec non récupéré. Avec ce `busy_ms` par défaut, `begin` attend le
  verrou au lieu de rendre `Busy` : `tx_retry_write` reste actif mais ne déclenche aucun retry ;
  c'est le test Busy qui force la contention. `Memory` suffit — aucun fichier WAL n'est requis.
- **Busy non retenté** : avec `sql.sqlite.MemoryWith(busy_ms: 0)`, un holder ouvre
  `sql.tx_write`, insère une ligne, puis attend (atomics `Shared`) qu'un contender tente sa
  propre transaction. Le contender échoue `sql.Error.Busy` sans retry, sa ligne n'est pas
  commitée, total = 1. Déterministe : le holder ne relâche le verrou qu'après la tentative du
  contender.
- **CAS concurrent** : deux tâches `patch_at(id, 0, …)` en `PoolTasks` → exactement une gagne
  (version 0 → 1), l'autre rend `Conflict { expected: 0, actual: 1 }` ; version finale = 1.
  Avec relecture (`find_or_fail` puis `patch_at` après `Conflict`, boucle bornée), les deux
  tâches réussissent et la version finale vaut 2 (incrémentée une fois par écriture réussie).

Ce qui est réellement concurrent : les quatre tests `PoolTasks` (threads OS, `fork`, barrière
atomique, contention sur le pool SQLite). Le test historique `tasks/scope` reste en
`Tasks.Deterministic` (inline, ordre déterministe) pour vérifier que `scope/fork` compile et
partage le `sql.Db`. `sql.sqlite.Open` / `MemoryWith(busy_ms: …)` exposent le même pool.

```blood
provide { std.sys.Clock.Fixed, sql.sqlite.Memory, std.tasks.Tasks = std.tasks.PoolTasks } {
    let (r1, r2) = conc_counts_two()   // scope { fork { count } ; fork { count } }
    assert r1 == Result.Ok(10u64) && r2 == Result.Ok(10u64)
}
```

## 8. PostgreSQL et pool

Pour PostgreSQL (`sql.pg`, dev-only v1), le pool de connexions (`pkg/pool`) fournit une
connexion par transaction : `sql.Db.begin/commit/rollback` et donc `sql.tx` /
`tx_retry_write` fonctionnent au-dessus du pool sans état partagé entre transactions.
Les mêmes règles s'appliquent : transaction scoped, CAS via `version`, retry sur
`Busy`/`Timeout` (ex. deadlock/serialization côté PG traduits en `sql.Error.Busy`/`Timeout`
par l'adaptateur), et jamais de handle `sql.Tx` partagé entre tasks.

## 9. Récapitulatif des tests

| Test (`pkg/clot/concurrency_tests.blood`) | Ce qui est prouvé |
|---|---|
| transaction multi-opérations — commit | `create_in` ×3, `patch_in`, `find_in` commités ensemble |
| transaction multi-opérations — rollback | `fail` dans `sql.tx` ⇒ aucune ligne visible |
| tx_retry_write — Busy au 1er essai | retry transparent, commit au 2e essai |
| tx_retry_write — épuisement | dernière erreur retryable rendue, aucun commit partiel |
| version CAS — save/patch_at périmés | `Conflict { expected, actual }` exact, valeur du gagnant conservée |
| stress — 500 create_in | 500 inserts dans une seule tx + count |
| pagination 200 / 25 | 8 pages, 200 ids strictement croissants |
| tasks/scope — deux lectures | `scope { fork }` compile et lit 2× le même état (Tasks.Deterministic) |
| PoolTasks — 4 writers × 25 | 4 tâches réelles écrivent 100 lignes via `tx_retry_write(5)`, 0 échec |
| PoolTasks — CAS concurrent deux `patch_at(v0)` | 1 gagnant (version 1), 1 `Conflict { 0, 1 }`, version finale 1 |
| PoolTasks — CAS concurrent avec relecture | les deux écrivent, version finale 2 |
| PoolTasks — Busy sans retry | `MemoryWith(busy_ms: 0)`, contender échoue `Busy`, aucun commit partiel |
