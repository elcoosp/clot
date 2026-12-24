# Observability — clot

> Verified against Blood 0.0.21, `pkg/sql` and `sql.sqlite` from the toolchain.
> `clot.LogQueries` tests: `pkg/clot/observe_tests.blood`
> (`blood test pkg/clot -k "observe:"`).

`clot` has no hard dependency on observability: nothing is installed by default, no clock is
required, and no cost is paid outside the layers provided explicitly. All
layers are optional `sql.Db` wrappers, stackable with `provide`, which wrap the
underlying `Db` without changing the entities' API or the generated SQL.

## 1. Available layers

| Layer | `needs` | Role |
| --- | --- | --- |
| `clot.LogQueries` | `sql.Db, std.Log` | Logs each SQL operation to `std.Log`, target `"clot.query"`, level `Info`. Fields: `kind`, `table` (if detectable), `param_count`. Stateless, no clock. |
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
- `sql.SlowLog` and `clot.LogQueries` do not read the SQL for gating: they compose in
  any order with `QueryBudget` and `ReadOnly`.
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
- `clot.Observer` (Noop/Metrics) remains in the v1.1 backlog: `clot.LogQueries` is the
  observability layer shipped in v0.1.
