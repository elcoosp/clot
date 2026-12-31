# TLA+ model — version CAS, Conflict retry, savepoints

clot's concurrency guarantees are checked by in-memory SQLite tests
(`pkg/clot/concurrency_tests.blood`, `pkg/clot/disk_concurrency_tests.blood`), which pin one
interleaving at a time. `specs/clot_version.tla` enumerates the interleavings of two writers
racing on one row plus a failing savepoint around a two-row write, checked by TLC (sTLA+
v1.14.0, no JVM).

| File | Role |
|---|---|
| `specs/clot_version.tla` | model: row = (value, version), Read/Save/Conflict/Retry, savepoint begin/write/rollback/commit |
| `specs/clot_version.cfg` | main config: 2 writers, 2 values, versions 0..2, all guards `TRUE` |
| `specs/clot_version-mutant-atomic.cfg` | mutant: `AtomicCAS = FALSE` — check-then-write without atomicity; must fail |
| `specs/clot_version-mutant-increment.cfg` | mutant: `Increment = FALSE` — version not bumped on success; must fail |
| `specs/clot_version-mutant-rollback.cfg` | mutant: `Rollback = FALSE` — savepoint does not restore; must fail |
| `specs/clot_version-mutant-stale-retry.cfg` | mutant: `RetryReRead = FALSE` — retry reuses the stale payload; must fail |
| `specs/clot_version-live.cfg` | liveness config: `SPECIFICATION LiveSpec` + `PROPERTY Progress`, all guards `TRUE`; must pass |
| `specs/clot_version-mutant-live-starved.cfg` | liveness mutant: `ProgressGuard = FALSE` — a conflicted writer can never re-read/retry; temporal violation |
| `specs/clot_version-mutant-live-unfair.cfg` | liveness mutant: no fairness (`SPECIFICATION Spec`) with `PROPERTY Progress`; temporal violation |
| `specs/tla.runs` | run manifest: safety (main `ok` + four mutants) and liveness (live `ok` + two mutants) |
| `specs/trace.map` | maps each model action to its Blood call template (`Action<TAB>template with {param}`) |
| `specs/traces/clot_version-mutant-atomic.trace.md` | worked example: the `mutant-atomic` counterexample as a step table |
| `specs/traces/clot_version-mutant-atomic_test.blood` | draft Blood test skeleton replayed from that trace (not compiled) |
| `tools/tla/tlc.sh`, `tools/tla/gate.sh` | vendored pinned sTLA+ runner and gate |
| `tools/tla/trace.sh`, `tools/tla/trace2blood.py` | counterexample → trace table (+ draft test) converter |
| `gates/TLA1.json` | gate record |

## Run

```sh
tools/tla/gate.sh --json gates/TLA1.json
```

One config directly:

```sh
tools/tla/tlc.sh specs/clot_version.tla specs/clot_version.cfg
```

`tools/tla/tlc.sh` downloads the pinned sTLA+ v1.14.0 archive once into
`STLA_HOME` (default `~/.capy/work/stla-1.14.0`) and checks its sha256;
`STLA_BIN` overrides for other hosts. The gate copies each model/config into a
scratch directory, fails on zero-state runs, on a manifest without an `ok` and a
`violation` run, and on any run whose verdict differs from its expectation. The
whole gate runs in a few seconds.

## Replaying a counterexample

A mutant's counterexample can be dumped as JSON and turned into a step table plus a
draft Blood test that names the calls the interleaving exercises:

```sh
tools/tla/trace.sh specs/clot_version.tla specs/clot_version-mutant-atomic.cfg \
  --map specs/trace.map --save
```

`trace.sh` runs the pinned TLC with `-dumpTrace json` in a scratch copy (nothing is
written into the repo), then `trace2blood.py` writes into `specs/traces/`:

- `clot_version-mutant-atomic.trace.md` — steps `#`, action, parameters, and the
  variables that changed before → after; the header names the violated invariant
  (`CASExclusive`) and the TLC error line.
- `clot_version-mutant-atomic_test.blood` — a **draft** regression-test skeleton:
  `test "tla trace clot_version-mutant-atomic"`, one `// step i: Action(args)`
  comment per step, and the template from `specs/trace.map` with `{w}` substituted.
  It is not compiled and not a substitute for the invariant; fill in fixtures and
  assertions before turning it into a real test.

Drop `--save` to write to a temp directory instead (the path is printed), and
`--map` to skip the test draft. The counterexample in the committed example is
`Read(1)`, `Read(2)`, `Check(1)`, `Check(2)`, `CommitChecked(1)`, `CommitChecked(2)`:
both writers pass the non-atomic check at version 0 and both commit, so
`CASExclusive` (two saves from the same expected version) is violated.

## What is modelled

The CAS row is `"r1"` = `(value, version)`; writers `1` and `2` save their own id as
the value. The savepoint writes two other rows `"r2"` and `"r3"` so the savepoint
invariant is checked without conflating it with the CAS state; CAS writers do not
run while a savepoint is active (the savepoint holds the write path, like one
transaction's `SAVEPOINT` block).

| Action | Source in the library / mechanism |
|---|---|
| `Read(w)` | `T.find` / `T.find_or_fail` (and `_in(tx, ...)` variants): snapshot the current `version` |
| `Save(w)` | `T.save` / `T.save_in` → `save_cas_fn` / `save_cas_in_fn`; `T.patch_at` / `T.patch_at_in` → `patch_cas_fn` / `patch_cas_ts_fn` / `patch_cas_in_fn` / `patch_cas_ts_in_fn` (generated by `@clot.Entity(version: true)` in `pkg/clot/derive/entity.blood`): atomic `UPDATE ... SET version = version + 1, ... WHERE id = ? AND version = expected`; zero affected rows → `clot.Error.Conflict { expected, actual }` |
| `Conflict(w)` | the zero-row CAS result (`clot.Error.Conflict`), row unchanged; see `docs/concurrency.md` §3 |
| `RetryFresh(w)` | caller's re-read + CAS loop on `Conflict` (`find_or_fail` then `save`/`patch_at`); `clot.retry_write_backoff` (`pkg/clot/retry.blood`) retries only `sql.Error.Busy`/`Timeout`, so `Conflict` is re-read by the caller, not automatically replayed |
| `RetryStale(w)` | the documented anti-pattern: reuse the stale payload instead of re-reading after `Conflict` |
| `SpBegin` / `SpWrite` / `SpCommit` / `SpRollback` | `sql.tx` / `sql.tx_write` / `sql.InTx(tx.id())` nested transaction → `SAVEPOINT sp_N` / `RELEASE` / `ROLLBACK TO sp_N`; `sql.savepoint { ... }`; a failing block rolls back both rows (`docs/concurrency.md` §1–§2) |
| `Check(w)` / `CommitChecked(w)` | only enabled by the `AtomicCAS = FALSE` mutant: split check-then-write with no isomorphic isolation |

Guards are constants, `TRUE` in the main config; each mutant config flips one:

- `AtomicCAS` — the CAS check and the version+1 write are a single atomic UPDATE.
- `Increment` — a successful save bumps `version` by 1.
- `Rollback` — `ROLLBACK TO` restores both savepoint rows.
- `RetryReRead` — retry re-reads the fresh version instead of reusing the stale one.
- `ProgressGuard` — a conflicted writer may re-read and retry (`Read` from `conflict` and `RetryFresh`); `FALSE` starves it in `conflict` forever.

## Invariants checked (main config)

| Invariant | Statement |
|---|---|
| `TypeOK` | types/domains: versions in `0..MaxVersion`, values in `Values`, bounded `okWrites` |
| `CASExclusive` | two saves from the same expected version: at most one succeeds (all `okWrites.expected` distinct) |
| `NoLostUpdate` | the i-th successful save had `expected = i - 1` and committed as `expected + 1` with its own value; the row carries the last winner's value, never a stale overwrite |
| `VersionMonotone` | the row version grows by exactly 1 per success (`row.version = Len(okWrites)`; the i-th success has version i) |
| `RetryLinearises` | each writer succeeds at most once; when both writers complete, the final state is a serial order (version 2, value one of the two written values) |
| `RollbackAtomic` | a rolled-back savepoint leaves both savepoint rows unchanged |

## Mutant sensitivity (2026-12-31, sTLA+ v1.14.0 / TLC 2026.12.16, macOS arm64)

| Config | Expected | Violated invariant | States generated / distinct |
|---|---|---|---|
| `clot_version.cfg` | ok | — | 397 / 152 |
| `clot_version-mutant-atomic.cfg` | violation | `CASExclusive` | 143 / 64 |
| `clot_version-mutant-increment.cfg` | violation | `NoLostUpdate` | 9 / 6 |
| `clot_version-mutant-rollback.cfg` | violation | `RollbackAtomic` | 39 / 20 |
| `clot_version-mutant-stale-retry.cfg` | violation | `CASExclusive` | 75 / 38 |
| `clot_version-live.cfg` | ok | — (temporal `Progress` holds) | 397 / 152 |
| `clot_version-mutant-live-starved.cfg` | violation | `Progress` (temporal) | 295 / 152 |
| `clot_version-mutant-live-unfair.cfg` | violation | `Progress` (temporal) | 397 / 152 |

Each mutant is a regression pin: without an atomic CAS two writers both pass the
check and lose an update; without the version increment the row stays at version 0
so both writers succeed from the same expected version; without rollback the two
savepoint rows keep the failed write; without a re-read the loser overwrites the
winner from a stale expected version. TLC found invariant violations only in the
mutant configs; no defect was found in the Blood code under the bounded main model.

## Liveness (fair schedule)

`SPECIFICATION LiveSpec` is `Init /\ [][Next]_vars /\ Fairness`; the property is

```tla
Progress ==
  \A w \in Writers :
    (status[w] = "idle") ~> (status[w] = "done" \/ row[CasRow].version = MaxVersion)
```

i.e. a writer that starts idle eventually commits (`status = "done"`) or the
row reaches the version bound (after `MaxVersion` successful saves no further
`Save` is enabled). Bounds are the same tiny state space as safety: 2 writers,
2 values, `MaxVersion = 2` (TLC explores the whole graph, then checks the
strongly connected components for the temporal property; the run takes ~0.1 s).

Fairness assumptions:

- `\A w : SF_vars(ReadStep(w))` where `ReadStep(w) == Read(w) \/ RetryFresh(w)`.
  A writer in `idle` must eventually read; a writer in `conflict` must eventually
  re-read (strong fairness: `Read`/`RetryFresh` are halves of the re-read step
  and `Read` is also enabled from `conflict`).
- `\A w : SF_vars(WriteStep(w))` where `WriteStep(w) == Save(w) \/ Conflict(w)`.
  Strong fairness is needed because an open savepoint (`spActive`) briefly
  disables `Save`; the disjunction stays enabled until the writer's step lands.
- `SF_vars(SpWrite)` and `WF_vars(SpEnd)` with `SpEnd == SpRollback \/ SpCommit`:
  a savepoint that is open eventually writes and ends, so `spActive` cannot be
  held forever to starve `Save`.

Why the mutants fail:

- `mutant-live-starved` sets `ProgressGuard = FALSE`, disabling `RetryFresh`
  and the re-read `Read` from `conflict`. Writer 2 wins the CAS; writer 1 falls
  into `conflict` and has no enabled step left, so `row.version` stays 1
  (`< MaxVersion`) and `status[1] /= "done"`. Fairness cannot help a disabled
  guard; TLC reports `Error: Temporal property Progress was violated.`
- `mutant-live-unfair` keeps every guard `TRUE` but uses the plain safety
  `SPECIFICATION Spec` without `Fairness`. The stuttering run (no action ever
  taken) satisfies `Spec`, leaves every writer `idle`, and violates `Progress`.

Under `clot_version-live.cfg` TLC checks the temporal property over the fair
runs and reports no error, so the retry/read/save protocol is starvation-free
under the stated fairness assumptions and bounds.

## What the model does not prove

- **Not a proof of the implementation.** It is an exhaustive model check of a
  small abstract protocol, not extracted from the Blood code. The bounds are 2
  writers, 2 values and versions 0..2 (`MaxVersion = 2`, a config change).
- **No blind `patch` / `patch_in`** (documented as no CAS, no version increment);
  the model only covers the `version: true` CAS paths.
- **No SQLite busy/lock contention.** `sql.Error.Busy` / `sql.Error.Timeout`
  and `clot.retry_write_backoff`'s backoff delay shape are covered by
  `pkg/clot/concurrency_tests.blood` (clock tests), not here. `Conflict` is never
  retried by `retry_write_backoff`.
- **No multi-row CAS with mixed outcomes** beyond the savepoint slice; both
  savepoint rows are restored as a unit and CAS writers are serialized against
  an active savepoint.
- **Liveness only under fairness and bounds.** `Progress` holds under the
  `SF_vars`/`WF_vars` fairness of `LiveSpec` and the tiny bounds (2 writers,
  `MaxVersion = 2`); it says nothing about real backoff timing or a writer
  starved by external SQLite `Busy`/`Timeout` (not modelled).
- **Not an invariant registry.** clot has no `inv.toml`/`inv.json`/CLAIMS
  invariant registry (only the claim-evidence table in `docs/CLAIMS.md`), so no
  T2 ids were added; the owner can hook the modelled ids (`CASExclusive`,
  `NoLostUpdate`, `VersionMonotone`, `RetryLinearises`, `RollbackAtomic`) into
  whichever registry is adopted, with mechanism "TLA model + mutants:
  `specs/clot_version.tla`".
- **sTLA+ is a translated TLC**, not a verified checker; this is T2 (bounded
  exhaustive) evidence, not a T0 kernel proof.
