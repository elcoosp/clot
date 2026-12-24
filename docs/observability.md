# Observability — clot

> Verified against Blood 0.0.21, `pkg/sql` and `sql.sqlite` from the toolchain.
> `clot.LogQueries` tests: `pkg/clot/observe_tests.blood`
> (`blood test pkg/clot -k "observe:"`).
> `clot.Observer` tests: `pkg/clot/observer_tests.blood`
> (`blood test pkg/clot -k "observer:"`).

`clot` has no hard dependency on observability: nothing is installed by default, no clock is
required, and no cost is paid outside the layers provided explicitly. All
layers are optional `sql.Db` wrappers, stackable with `provide`, which wrap the
underlying `Db` without changing the entities' API or the generated SQL.

## 1. Available layers

| Layer | `needs` | Role |
| --- | --- | --- |
| `clot.LogQueries` | `sql.Db, std.Log` | Logs each SQL operation to `std.Log`, target `"clot.query"`, level `Info`. Fields: `kind`, `table` (if detectable), `param_count`. Stateless, no clock. |
| `clot.Observer(mode)` | `sql.Db` | Counts observed operations by kind and by table when `mode` is `clot.ObserverMode.Metrics`; `clot.ObserverMode.Noop` forwards without recording. Inspect via `clot.ObserverCtrl`. Per-scope, thread-safe, no clock. |
| `sql.SlowLog(threshold_ms)` | `sql.Db, std.sys.Clock, std.Log` | Emits a `Warn` event on `"sql.slow"` when a query exceeds `threshold_ms`. Fields: `op`, `sql`, `elapsed_ms`, `elapsed_ns`. |
| `sql.QueryBudget(max_queries)` | `sql.Db` | Caps the number of statements in scope (`sql.Error.Usage` on overflow). Inspect via `sql.QueryBudgetCtrl`: `used()`, `remaining()`, `limit()`. |
| `sql.ReadOnly` | `sql.Db` | Rejects writes (`Exec`, `Returning`, `exec_script`, non-`ReadOnly` transactions) with `sql.Error.Usage`. |
| `sql.Recorder(dialect)` | — | Test double `sql.Db` that records calls; inspect via `sql.RecorderCtrl` (`push_*`, `calls()`, `call_count()`, `clear_calls()`, `reset()`). |

### `clot.LogQueries` in detail

- One event per `Db.run` call, per `Db.run_batch` operation (the batch is delegated
  only once to the underlying `Db`), plus `exec_script`, `begin`, `commit`, `rollback`, and
  `run_savepoint`.
- `kind` is `query` / `exec` / `returning`, prefixed with `tx_` inside a transaction (`tx_query`,
  `tx_exec`, `tx_returning`), or `begin`, `commit`, `rollback`, `savepoint`, `exec_script`.
- `table` is extracted from the SQL when the pattern is simple: `INSERT INTO "t"`, `UPDATE "t"`,
  `DELETE FROM "t"`, `SELECT ... FROM "t"` (identifiers in quotes, brackets, or bare).
  The field is omitted if no table is detectable.
- `param_count` is the number of bound parameters; **values are never logged**
  (no secret leakage), nor is the SQL text.
- No `elapsed_ns`: for timing, stack `sql.SlowLog` (which requires a clock) or
  provide a `std.Log` of your choice. The default `std.Log` is `std.Log.Null` (no cost).

### `clot.Observer` in detail

```blood
provide { clot.Observer(clot.ObserverMode.Metrics) } {
    let _ = Note.find(1i64)?
    assert clot.ObserverCtrl.total() == 1u64
    assert clot.ObserverCtrl.count_kind("query") == 1u64
    assert clot.ObserverCtrl.count_table("notes") == 1u64
}
```

- `provide { clot.Observer(clot.ObserverMode.Metrics) }` wraps the underlying `Db`; the
  layer is per-scope (counters start at zero on entry and disappear when the block ends)
  and thread-safe (`std.sync.Mutex`).
- `provide { clot.Observer(clot.ObserverMode.Noop) }` forwards every call unchanged and
  records nothing: no allocation, no clock, no state updates.
- In `Metrics` mode every `Db` operation is counted before delegation, including calls
  rejected by an outer layer (`QueryBudget`, `ReadOnly`) or failing in the backend:
  `run` by kind (`query`, `exec`, `returning`, `tx_query`, `tx_exec`, `tx_returning`),
  each operation of `run_batch`, plus `exec_script`, `begin`, `commit`, `rollback`, and
  `run_savepoint` (kind `savepoint`).
- `table` uses the same simple 1-token detection as `clot.LogQueries`; an undetectable
  table is not recorded (`count_table("")` is always `0`), and transaction control
  operations have no table.
- `clot.ObserverCtrl` exposes `total()`, `count_kind(kind)`, `count_table(table)`,
  `snapshot()` (a `clot.ObserverSnapshot` with `total`, `by_kind`, `by_table` in
  first-seen order, each entry a `clot.ObserverCount { name, count }`) and `reset()`.
- No `elapsed_ns`: for timing, stack `sql.SlowLog` (which requires a clock).

## 2. Stacking layers

The order of `provide` determines the effective order: the innermost layer provides the `Db`
seen by the outer layers. To observe timing, budget, and logging at once:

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

In this stack, each statement goes through `QueryBudget` → `SlowLog` → `LogQueries` →
`sql.sqlite.Memory`. The budget sees the same calls as the other layers; `clot.query`
events are emitted even if an outer layer rejects or if the `Db` fails.

Common stacks:

```blood
// Read-only, without logging (e.g. reporting query)
provide { std.sys.Clock.Fixed, sql.sqlite.Memory } {
    provide { sql.ReadOnly } {
        provide { sql.QueryBudget(10u64) } {
            let rows = Note.query().all()?
        }
    }
}

// Test harness: Recorder replaces the backend, SlowLog + LogQueries remain testable
provide { std.sys.Clock.Fixed, sql.Recorder(sql.Dialect.Sqlite) } {
    sql.RecorderCtrl.push_rows(...)
    provide { sql.SlowLog(10u64) } {
        ...
    }
}
```

Ordering notes:

- `sql.ReadOnly` must wrap `sql.InTx` so that `sql.savepoint` and the `_in(tx)` variants remain
  usable; an inner `ReadOnly` rejects `Db.begin(TxMode.Deferred)`.
- `sql.SlowLog`, `clot.LogQueries` and `clot.Observer` do not read the SQL for gating: they
  compose in any order with `QueryBudget` and `ReadOnly`. The innermost `provide` is invoked
  first; put `clot.Observer(Metrics)` inside `QueryBudget`/`ReadOnly` to count calls they
  reject.
- `clot.LogQueries` does not require `std.sys.Clock`; it works under `std.Log.Null` without
  allocation when the `Info` level / `"clot.query"` target is disabled.

## 3. Capturing logs in tests

Provide a test `std.Log` layer (like `MwLogBuf` in `pkg/sql/middleware_tests.blood`)
that accumulates `(level, target, msg, fields)` in a `Mutex`, then `drain()` after the
`provide { clot.LogQueries }` block. Check the exact number of entries, `target == "clot.query"`,
`kind`, `table`, and `param_count`, and that a query outside the layer adds nothing.

## 4. Limitations

- No global `count_ops()` counter: the layer is stateless; counting events
  amounts to counting entries in the `std.Log` sink.
- No `elapsed_ns` in `clot.query`: use `sql.SlowLog` for timing.
- Table detection is deliberately simple (1-token pass): subqueries, join `FROM`,
  and aliases are not resolved; `table` is omitted or approximate in those cases.
- `clot.Observer` (Noop/Metrics) counts per scope only: there is no global counter, and
  `clot.query` event fields are not exposed through it (use `clot.LogQueries` for the
  per-query event log).
