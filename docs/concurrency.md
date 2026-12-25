# Concurrency, transactions, and retries — clot

> Verified against Blood 0.0.23, `pkg/sql` and `sql.sqlite` from the toolchain.
> Examples compiled and executed by `pkg/clot/concurrency_tests.blood`
> (`blood test pkg/clot -k "concurrency:"`). Real file-backed WAL evidence lives in
> `pkg/clot/disk_concurrency_tests.blood` (`blood test pkg/clot -k "disk concurrency"`).

## 1. clot model

- **No global state**: an entity is an ordinary struct; `T.query()`, `T.create()`,
  `T.find()`, etc. are static functions with no registry or global cache.
  Database access goes only through the `sql.Db` capability (typed in `needs`).
- **Linear, scoped transactions**: `sql.tx` / `sql.tx_write` / `sql.tx_retry_write`
  open a transaction whose `sql.Tx` handle is `linear`. A `defer` rolls back
  if the exit is not a successful commit; a `fail` or a `?` propagates the error and cancels everything.
- **Two ways to write inside a transaction**:
  1. the `_in(tx, ...)` variants emitted by `@derive(clot.Entity)` (`create_in`, `patch_in`,
     `find_in`, `patch_at_in`, `save_in`, `page_in`, …);
  2. `provide { sql.InTx(tx.id()) } { ... }` to reuse existing `needs { sql.Db }` helpers
     without changing their signature.
- **`InTx` = savepoints**: under `provide { sql.InTx(tx.id()) }`, a nested
  `sql.tx()`/`sql.tx_write()` (called from a `needs { sql.Db }` helper) becomes a `SAVEPOINT sp_N` /
  `RELEASE` / `ROLLBACK TO`. `sql.savepoint { ... }` exposes the same mechanism. Raw SQL that
  touches an active savepoint is rejected (`sql.Error.Usage`), and a failed savepoint rollback
  poisons the `InTx` (`sql.Error.Transaction`).
- **Optimistic CAS via `version`**: with `@clot.Entity(version: true)`, `save` and `patch_at`
  compare the expected version to the version in the database and increment `version` on success.
  `patch`/`patch_in` remain blind writes (no CAS, no version increment):
  reserve them for fields without concurrency concerns.
- **`clot.Error.Conflict { expected, actual }`** is a typed value, not a `sql.Error`:
  `expected` is the submitted version, `actual` the current version read from the database.

## 2. Multi-operation transaction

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
// commit: all 3 rows and the patch are visible after the block
```

Rollback on `fail`: everything done in the block is undone, nothing is visible afterwards.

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

Tests: `concurrency: multi-operation transaction — … — commit` and
`… — rollback sur fail → rien de visible`.

## 3. Version CAS and `Conflict`

Two reads of the same product see the same version; the first writer wins, the second
fails with `Conflict`:

```blood
let read_a = ConcProduct.find_or_fail(created.id)?
let read_b = ConcProduct.find_or_fail(created.id)?
assert read_a.version == 0i64 && read_b.version == 0i64

// First writer (CAS): moves from version 0 to 1.
let won = ConcProduct.patch_at(read_a.id, read_a.version, .{ name: .Set("v1") })?
assert won.version == 1i64

// Second writer with the stale version: Conflict expected.
let conflict: bool = try {
    let _ = ConcProduct.patch_at(read_b.id, read_b.version, .{ name: .Set("v2") })?
    false
} catch {
    clot.Error.Conflict { expected, actual } => expected == 0i64 && actual == 1i64
    _ => ?
}
assert conflict
```

The corresponding test also exercises the same race with `save(row)`: the first committed
save succeeds, the second (stale version 0) returns `Conflict { expected: 0, actual: 1 }`.

`patch_at(id, expected_version, patch)` follows the same rule and returns the same `Conflict`.

**What to do on `Conflict`?**

- re-read the row (`find_or_fail`), reapply the business logic on the fresh version, then
  rewrite with CAS — possibly in a bounded loop;
- or surface `Conflict` to the caller (UI, job) as an update refusal;
- do not reuse the same stale payload: no automatic retry of `Conflict` is done
  by `tx_retry_write` (it only retries `Busy`/`Timeout`).

Test: `concurrency: version CAS — two reads, stale save then save/patch_at → Conflict expected/actual`.

## 4. `Busy` / `Timeout` retries

`sql.is_retryable(err)` is true only for `sql.Error.Busy` and `sql.Error.Timeout`.
The helpers `sql.tx_retry`, `sql.tx_retry_write` (mode `Immediate`, recommended for SQLite
writes) and `sql.tx_retry_with(mode, attempts, body)` retry `begin`, `body`, and `commit`
up to `attempts` total attempts, with no backoff (immediate; use `clot.retry_write_backoff` below
for bounded exponential backoff). An `attempts == 0` fails with
`sql.Error.Usage` without touching the database. A `commit` in `Timeout` replays the `body`: retried
bodies must be idempotent. Non-retryable errors (`Conflict`, `UniqueViolation`,
`Usage`, …) are not retried.

```blood
let tries = 0u64
let made_id = sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    tries += 1u64
    if tries == 1u64 {
        Result.Err(sql.Error.Busy)      // scripted transient failure
    } else {
        try {
            let row = ConcProduct.create_in(tx, .{ sku: "RETRY-1", name: "Retry" })?
            row.id
        }
    }
})?
assert tries == 2u64
```

After exhaustion, the last retryable error propagates (`Busy` in the example) and no partial
write is committed:

```blood
let res = try sql.tx_retry_write(3u64, |mut tx: sql.Tx| -> Result<i64, sql.Error> {
    let _ = try ConcProduct.create_in(tx, .{ sku: "RETRY-X", name: "X" })
    Result.Err(sql.Error.Busy)
})
assert res.err() == Option.Some(sql.Error.Busy)
```

Tests: `concurrency: tx_retry_write — Busy au 1er essai puis commit au 2e` and
`… — retry exhaustion returns Busy without partial commit`.

### Bounded exponential backoff (`clot.retry_write_backoff`)

`sql.tx_retry_write` retries immediately. For write contention where hammering the lock is
undesirable, `clot.retry_write_backoff(attempts, base_ms, max_ms, body)` wraps a one-attempt write
closure with a bounded exponential backoff: before retry `k` (1-based) it sleeps
`min(max_ms, base_ms * 2^(k-1))` milliseconds through `std.sys.Clock.sleep`, and retries only on
`sql.Error.Busy` / `sql.Error.Timeout`:

```blood
let made_id = clot.retry_write_backoff(5u64, 10u64, 50u64, || {
    try {
        sql.tx_write() { mut tx =>
            ConcProduct.create_in(tx, .{ sku: "BACKOFF-1", name: "Backoff" })?.id
        }?
    }
})?
```

- `attempts` is the total number of attempts (including the first); `0` fails with
  `sql.Error.Usage` without calling `body` or the clock.
- `body` returns `Result<T, sql.Error>` (`try { ... }`) and runs one complete transaction: each
  attempt must open a **fresh** transaction (`sql.tx_write` in `Immediate` mode, or
  `sql.tx_retry_write(1u64, ..)`) and must be idempotent, since a `commit` `Timeout` retries it.
- Non-retryable errors (`Conflict`, `UniqueViolation`, `Usage`, …) propagate after the first
  attempt with no sleep; errors outside `sql.Error` (`fails E`) propagate untouched.
- Delays are capped at `max_ms`; `base_ms == 0` or `max_ms == 0` gives immediate retries.
- The sleep uses the ambient `std.sys.Clock`. Tests provide `std.sys.Clock.Fixed` (instant) or
  `std.sys.Clock.Test` (`set_step` + `reading()`), which makes the exact delay shape observable.

Tests: `concurrency: retry_write_backoff — Busy ×3 then success, capped exponential shape`,
`… — exhaustion returns last error without partial commit`, `… — Conflict is not retried and never sleeps`,
`… — attempts 0 fails Usage without touching the DB`, `… — immediate success never sleeps`.

## 5. SQLite: a single writer

- SQLite (file or `sql.sqlite.Memory`) has **only one writer at a time**. The `sql.sqlite` pool
  serializes writes and applies a busy timeout (`MemoryWith(busy_ms: …)`).
- For writes, prefer `sql.tx_write` or `sql.tx_retry_write`: `Immediate` mode
  takes the write lock as early as `BEGIN`, avoiding late lock upgrades.
- Keep transactions short and do not interleave external reads and writes in the
  same block: anything that must see uncommitted state goes through `_in(tx, ...)` or `InTx`.
- Under `tx_retry_write`, `body` receives a fresh `sql.Tx` on each attempt: do not capture
  transaction identifiers across attempts.

### File-backed SQLite (`sql.sqlite.Open`)

- `sql.sqlite.Open(path, ...)` configures the file database with `journal_mode = WAL`,
  `synchronous = NORMAL`, `foreign_keys = ON`, and SQLite `busy_timeout = busy_ms`
  (default 5000 ms; `readers` adds read-only WAL connections on Linux/macOS). The pool
  releases on `provide` exit; tests use `std.r#test.TempDir` plus `defer` cleanup.
- `busy_ms` is shared by the pool checkout wait and SQLite's lock wait. At `0`, contention
  returns `sql.Error.Busy` immediately; at the default, SQLite usually waits out a short
  lock instead, so `tx_retry_write` often commits on its first attempt and retries mostly
  matter when `busy_ms` is small or a lock outlives the timeout.
- With `readers: 0` every statement uses the single writer connection: an open write
  transaction makes a concurrent read wait for the pool checkout and fail `Busy` at
  `busy_ms = 0`. With `readers > 0`, WAL snapshot reads run on separate connections and do
  not see uncommitted rows, nor block on a writer.
- Real limitations: WAL needs shared memory (`-wal`/`-shm` sidecars) and is not safe on
  network filesystems (NFS/SMB) — keep the database on a local disk; `tx_retry_write` has no
  backoff, so contention on very short `busy_ms` values can exhaust attempts; two separate
  `Open` pools on the same file contend at the SQLite lock level, not just the pool mutex.

## 6. Stress and pagination

- A single transaction can carry hundreds of inserts (looped `create_in`): test
  `concurrency: stress — 500 create_in dans une seule tx + count`.
- Keyset pagination `T.page(after, limit)` is stable and ordered by PK; a full
  read of 200 rows in pages of 25 takes 8 strictly increasing pages:
  test `concurrency: complete pagination — 200 rows, pages of 25, deterministic order`.
  `next_after` is `.None` when there are no more rows (no trailing empty page).

## 7. `tasks` / `scope`: real concurrency (`PoolTasks`) and SQLite

`pkg/clot/package.blood` declares `.Scheduler` in `test_caps`; `blood check` and `blood test`
accept it. A test therefore forces real OS tasks with
`provide { std.tasks.Tasks = std.tasks.PoolTasks }` (tests that do not force it stay on
the test VM's default).

- **Multiple writers (4 × 25)**: `scope { fork ×4 }`, each task writes 25 rows via
  `ConcProduct.create_in` in `sql.tx_retry_write(5, …)` on `sql.sqlite.Memory`. The SQLite pool
  serializes writers (Channel writer + `busy_ms` = 5000 by default): result 4 × `Ok(25)`,
  100 rows in the database, zero unrecovered failures. With this default `busy_ms`, `begin` waits for
  the lock instead of returning `Busy`: `tx_retry_write` stays active but triggers no retry;
  it is the Busy test that forces contention. `Memory` is sufficient — no WAL file is required.
- **Busy not retried**: with `sql.sqlite.MemoryWith(busy_ms: 0)`, a holder opens
  `sql.tx_write`, inserts a row, then waits (atomics `Shared`) for a contender to attempt its
  own transaction. The contender fails with `sql.Error.Busy` without retry; its row is not
  committed, total = 1. Deterministic: the holder only releases the lock after the
  contender's attempt.
- **Concurrent CAS**: two `patch_at(id, 0, …)` tasks in `PoolTasks` → exactly one wins
  (version 0 → 1), the other returns `Conflict { expected: 0, actual: 1 }`; final version = 1.
  With re-read (`find_or_fail` then `patch_at` after `Conflict`, bounded loop), both
  tasks succeed and the final version is 2 (incremented once per successful write).

What is truly concurrent: the four `PoolTasks` tests (OS threads, `fork`, atomic
barrier, contention on the SQLite pool). The historical `tasks/scope` test remains on
`Tasks.Deterministic` (inline, deterministic order) to verify that `scope/fork` compiles and
shares the `sql.Db`. `sql.sqlite.Open` / `MemoryWith(busy_ms: …)` expose the same pool.

### File-backed WAL evidence (WP-17.2)

`pkg/clot/disk_concurrency_tests.blood` repeats the contested paths on a real temporary
SQLite file (WAL, `synchronous = NORMAL`, `defer` cleanup):

- **Schema + idempotence**: `Open(..., readers: 1)` reports `journal_mode = wal` and
  `synchronous = 1`; `create_table_sql()` (which emits `CREATE TABLE IF NOT EXISTS`) is
  applied twice per connection across three reopenings and the committed row survives.
- **PoolTasks writers**: 4 tasks × 25 `create_in` inside `tx_retry_write(5)` on one `Open`
  pool → 4 × `Ok(25)`, 100 rows, every worker's last SKU present.
- **Read/write Busy at the pool**: `Open(busy_ms: 0)` (no extra readers), a writer holds
  `tx_write`, a concurrent reader fails `Busy`; only the holder's row is committed.
- **Two connections, write lock contention**: two independent `Open` pools on the same file
  both with `busy_ms: 0`; holder keeps `tx_write` open, contender's `tx_write`/insert fails
  `Busy`, no partial commit, holder's row remains visible to a third connection.
- **Rollback visibility**: holder opens `tx_write`, inserts an uncommitted row, observer on
  a second `Open(..., readers: 1)` connection sees 0 rows, holder fails with
  `sql.Error.Usage` → rollback; a third connection sees 0 rows.
- **CAS across connections**: two independent `Open` pools both read version 0, synchronize
  on an atomic barrier, then call `patch_at(id, 0, …)`; exactly one wins (version 1), the
  other returns `Conflict { expected: 0, actual: 1 }`, and the stored name matches the
  winner.

```blood
provide { std.sys.Clock.Fixed, sql.sqlite.Memory, std.tasks.Tasks = std.tasks.PoolTasks } {
    let (r1, r2) = conc_counts_two()   // scope { fork { count } ; fork { count } }
    assert r1 == Result.Ok(10u64) && r2 == Result.Ok(10u64)
}
```

## 8. PostgreSQL and pooling

For PostgreSQL (`sql.pg`, dev-only v1), the connection pool (`pkg/pool`) provides one
connection per transaction: `sql.Db.begin/commit/rollback` and therefore `sql.tx` /
`tx_retry_write` work on top of the pool with no state shared between transactions.
The same rules apply: scoped transaction, CAS via `version`, retry on
`Busy`/`Timeout` (e.g. PG-side deadlock/serialization translated into `sql.Error.Busy`/`Timeout`
by the adapter), and never a `sql.Tx` handle shared between tasks.

## 9. Test summary

| Test (`pkg/clot/concurrency_tests.blood`) | What it proves |
|---|---|
| transaction multi-operation — commit | `create_in` ×3, `patch_in`, `find_in` committed together |
| transaction multi-operation — rollback | `fail` in `sql.tx` ⇒ no visible row |
| tx_retry_write — Busy au 1er essai | transparent retry, commit on 2nd attempt |
| tx_retry_write — exhaustion | last retryable error returned, no partial commit |
| retry_write_backoff — Busy ×3 then success | capped delays 10/20/40 ms observed via `Clock.Test`, commit on 4th attempt |
| retry_write_backoff — exhaustion | last retryable error (`Timeout`) returned, delays capped at `max_ms` (10/20/25 ms), no partial commit |
| retry_write_backoff — Conflict non retryable | single attempt, no sleep, `Conflict` propagated |
| retry_write_backoff — attempts 0 | `sql.Error.Usage`, body never called, clock untouched |
| retry_write_backoff — immediate success | single attempt, no sleep |
| version CAS — stale save/patch_at | exact `Conflict { expected, actual }`, winner's value preserved |
| stress — 500 create_in | 500 inserts in a single tx + count |
| pagination 200 / 25 | 8 pages, 200 strictly increasing ids |
| tasks/scope — deux lectures | `scope { fork }` compiles and reads the same state 2× (Tasks.Deterministic) |
| PoolTasks — 4 writers × 25 | 4 real tasks write 100 rows via `tx_retry_write(5)`, 0 failures |
| PoolTasks — CAS concurrent deux `patch_at(v0)` | 1 winner (version 1), 1 `Conflict { 0, 1 }`, final version 1 |
| PoolTasks — CAS concurrent avec relecture | both write, final version 2 |
| PoolTasks — Busy sans retry | `MemoryWith(busy_ms: 0)`, contender fails with `Busy`, no partial commit |
| disk: WAL + idempotent schema | real file, `journal_mode = wal`, repeated `IF NOT EXISTS` DDL across reopens |
| disk: PoolTasks 4 writers × 25 | 4 real tasks write 100 rows on a WAL file under `tx_retry_write(5)` |
| disk: read/write Busy | `Open(busy_ms: 0)`, writer holds tx, reader fails `Busy`, no partial commit |
| disk: two connections Busy | two `Open` pools, holder lock, contender fails `Busy`, no partial commit |
| disk: rollback visibility | uncommitted row invisible to second WAL reader; rollback leaves 0 rows |
| disk: CAS two connections | 1 winner (version 1), 1 `Conflict { 0, 1 }`, winner's name preserved |
