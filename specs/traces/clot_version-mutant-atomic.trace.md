# TLC counterexample: clot_version-mutant-atomic

- Model: `specs/clot_version.tla`
- Config: `specs/clot_version-mutant-atomic.cfg`
- Violated invariant: `CASExclusive` — `Error: Invariant CASExclusive is violated.`
- Steps: 6
- Generated from a TLC counterexample by `tools/tla/trace.sh` (sTLA+ v1.14.0 / TLC 2026.12.16).

| # | Action | Parameters | Changed variables (before -> after) |
|---|---|---|---|
| 1 | `Read` | w = 1 | `status`: `["idle", "idle"]` -> `["ready", "idle"]` |
| 2 | `Read` | w = 2 | `status`: `["ready", "idle"]` -> `["ready", "ready"]` |
| 3 | `Check` | w = 1 | `checked`: `[false, false]` -> `[true, false]` |
| 4 | `Check` | w = 2 | `checked`: `[true, false]` -> `[true, true]` |
| 5 | `CommitChecked` | w = 1 | `checked`: `[true, true]` -> `[false, true]`; `okWrites`: `[]` -> `[{"expected": 0, "newVersion": 1, "value": 1, "writer": 1}]`; `row`: `{"r1": {"value": 1, "version": 0}, "r2": {"value": 1, "version": 0}, "r3": {"value": 1, "version": 0}}` -> `{"r1": {"value": 1, "version": 1}, "r2": {"value": 1, "version": 0}, "r3": {"value": 1, "version": 0}}`; `status`: `["ready", "ready"]` -> `["done", "ready"]` |
| 6 | `CommitChecked` | w = 2 | `checked`: `[false, true]` -> `[false, false]`; `okWrites`: `[{"expected": 0, "newVersion": 1, "value": 1, "writer": 1}]` -> `[{"expected": 0, "newVersion": 1, "value": 1, "writer": 1}, {"expected": 0, "newVersion": 2, "value": 2, "writer": 2}]`; `row`: `{"r1": {"value": 1, "version": 1}, "r2": {"value": 1, "version": 0}, "r3": {"value": 1, "version": 0}}` -> `{"r1": {"value": 2, "version": 2}, "r2": {"value": 1, "version": 0}, "r3": {"value": 1, "version": 0}}`; `status`: `["done", "ready"]` -> `["done", "done"]` |
