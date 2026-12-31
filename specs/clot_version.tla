--------------------------- MODULE clot_version ---------------------------
(*
  TLA+ model of clot's optimistic CAS via row `version`, Conflict + retry,
  and savepoint rollback.

  Modelled from:
    docs/concurrency.md §1-§3
    pkg/clot/derive/entity.blood  (@clot.Entity(version: true)):
      save        -> save_cas_fn     (UPDATE ... SET version = version + 1
                                      WHERE id = ? AND version = expected;
                                      zero rows => clot.Error.Conflict)
      save_in     -> save_cas_in_fn  (same inside sql.Tx)
      patch_at    -> patch_cas_fn / patch_cas_ts_fn
      patch_at_in -> patch_cas_in_fn
      find / find_or_fail -> the re-read before a retry
      patch / patch_in -> blind write, NOT modelled (no CAS)
    pkg/clot/retry.blood
      retry_write_backoff: retries only sql.Error.Busy/Timeout; Conflict is
      not retried automatically, the caller re-reads and reapplies.
    pkg/sql transaction/savepoint:
      sql.tx / sql.tx_write / sql.InTx nested tx -> SAVEPOINT sp_N / RELEASE /
      ROLLBACK TO; a failed block rolls both rows back.

  Shape: two writers (Writers = {1, 2}) race on row "r1"; each Save writes
  the value equal to its writer id. Rows "r2" and "r3" are the two rows
  written inside the savepoint slice. The CAS row and the savepoint rows are
  disjoint so the two properties are checked without conflating their
  state: a CAS writer never runs while a savepoint is active (the savepoint
  slice holds the write path, like one transaction's SAVEPOINT block).

  Row = (value, version). Read(w) snapshots row.version into snap[w].
  Save(w, expected, value) succeeds iff row.version == expected, then sets
  value and version + 1; otherwise Conflict (recorded in status[w]).
  Retry(w) re-reads after a Conflict and saves again.

  Guards (TRUE in the main config; each mutant config switches one off):
    AtomicCAS   TRUE: check-and-increment is one atomic UPDATE (CAS).
    Increment   TRUE: a successful Save bumps version by 1.
    Rollback    TRUE: ROLLBACK TO restores both savepoint rows.
    RetryReRead TRUE: a retry re-reads the fresh version, not the stale payload.
    ProgressGuard TRUE: a conflicted writer may re-read and retry (FALSE
                        starves it forever in status "conflict").

  Safety is Spec (Init /\ [][Next]_vars). Liveness is LiveSpec: the same
  transitions under fair scheduling, checked against Progress.

  Bounds: 2 writers, 2 values, versions 0..MaxVersion (MaxVersion = 2).
*)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
  Writers,     \* writer ids, e.g. {1, 2}
  Values,      \* row values, e.g. {1, 2}
  MaxVersion,  \* state-space bound on row versions
  AtomicCAS,   \* TRUE: CAS check+write is atomic
  Increment,   \* TRUE: version increments on a successful save
  Rollback,    \* TRUE: savepoint rollback restores both rows
  RetryReRead, \* TRUE: retry re-reads the fresh version
  ProgressGuard \* TRUE: a conflicted writer may re-read and retry

Rows == {"r1", "r2", "r3"}
CasRow == "r1"
SpRows == {"r2", "r3"}

Row == [value : Values, version : 0..MaxVersion]
OkWrite == [writer : Writers, expected : 0..MaxVersion,
            newVersion : 0..MaxVersion, value : Values]

VARIABLES
  row,        \* [Rows -> Row], the stored rows
  snap,       \* [Writers -> 0..MaxVersion], last version each writer read
  status,     \* [Writers -> {"idle","ready","conflict","done"}]
  checked,    \* [Writers -> BOOLEAN], non-atomic check-then-write half-step
  okWrites,   \* Seq(OkWrite), successful saves in commit order
  spActive,   \* a savepoint is open
  spDirty,    \* the savepoint wrote its two rows
  spSnap,     \* [Rows -> Row], rows captured at SpBegin (ROLLBACK TO target)
  spOutcome   \* "none" | "committed" | "rolledback"

vars == <<row, snap, status, checked, okWrites,
          spActive, spDirty, spSnap, spOutcome>>

InitialRow == [value |-> 1, version |-> 0]
InitialRows == [r \in Rows |-> InitialRow]

TypeOK ==
  /\ row \in [Rows -> Row]
  /\ snap \in [Writers -> 0..MaxVersion]
  /\ status \in [Writers -> {"idle", "ready", "conflict", "done"}]
  /\ checked \in [Writers -> BOOLEAN]
  /\ Len(okWrites) <= MaxVersion
  /\ \A i \in 1..Len(okWrites) : okWrites[i] \in OkWrite
  /\ spSnap \in [Rows -> Row]
  /\ spOutcome \in {"none", "committed", "rolledback"}

(* Two saves from the same expected version: at most one succeeds. *)
CASExclusive ==
  \A i, j \in 1..Len(okWrites) :
    okWrites[i].expected = okWrites[j].expected => i = j

(* A successful save at expected version v commits as version v+1 with its
   own value; the row never carries a stale overwrite. *)
NoLostUpdate ==
  /\ \A i \in 1..Len(okWrites) : okWrites[i].expected = i - 1
  /\ \A i \in 1..Len(okWrites) : okWrites[i].newVersion = okWrites[i].expected + 1
  /\ \A i \in 1..Len(okWrites) : okWrites[i].value = okWrites[i].writer
  /\ Len(okWrites) > 0 => row[CasRow].value = okWrites[Len(okWrites)].value

(* The CAS row's version only grows by 1 per successful save. *)
VersionMonotone ==
  /\ \A i \in 1..Len(okWrites) : okWrites[i].newVersion = i
  /\ row[CasRow].version = Len(okWrites)

(* When the loser retries to completion, the final value/version equals one
   of the two serial orders: each writer succeeds once, final version is 2
   and the final value is one of the two written values. *)
RetryLinearises ==
  /\ \A i, j \in 1..Len(okWrites) : i /= j => okWrites[i].writer /= okWrites[j].writer
  /\ (\A w \in Writers : status[w] = "done") =>
       (Len(okWrites) = 2 /\ row[CasRow].version = 2 /\ row[CasRow].value \in Values)
  /\ \A w \in Writers : status[w] = "done" =>
       (\E i \in 1..Len(okWrites) : okWrites[i].writer = w)

(* A rolled-back savepoint leaves both savepoint rows unchanged. *)
RollbackAtomic ==
  spOutcome = "rolledback" => row = spSnap

Safety ==
  /\ TypeOK
  /\ CASExclusive
  /\ NoLostUpdate
  /\ VersionMonotone
  /\ RetryLinearises
  /\ RollbackAtomic

Init ==
  /\ row = InitialRows
  /\ snap = [w \in Writers |-> 0]
  /\ status = [w \in Writers |-> "idle"]
  /\ checked = [w \in Writers |-> FALSE]
  /\ okWrites = <<>>
  /\ spActive = FALSE
  /\ spDirty = FALSE
  /\ spSnap = InitialRows
  /\ spOutcome = "none"

(* Read(w) takes a snapshot of the CAS row's version. A conflicted writer
   needs ProgressGuard to re-read (FALSE = progress starved). *)
Read(w) ==
  /\ status[w] \in {"idle", "conflict"}
  /\ (status[w] = "idle" \/ ProgressGuard)
  /\ snap' = [snap EXCEPT ![w] = row[CasRow].version]
  /\ status' = [status EXCEPT ![w] = "ready"]
  /\ UNCHANGED <<row, checked, okWrites, spActive, spDirty, spSnap, spOutcome>>

(* Atomic Save: CAS succeeds iff row.version == expected; then value := w,
   version := version + 1 (guarded by Increment). *)
Save(w) ==
  /\ AtomicCAS
  /\ ~spActive
  /\ status[w] = "ready"
  /\ row[CasRow].version = snap[w]
  /\ row[CasRow].version < MaxVersion
  /\ row' = [row EXCEPT ![CasRow] =
       [value |-> w,
        version |-> IF Increment THEN row[CasRow].version + 1 ELSE row[CasRow].version]]
  /\ okWrites' = Append(okWrites,
       [writer |-> w, expected |-> snap[w],
        newVersion |-> row[CasRow].version + (IF Increment THEN 1 ELSE 0),
        value |-> w])
  /\ status' = [status EXCEPT ![w] = "done"]
  /\ spOutcome' = "none"
  /\ UNCHANGED <<snap, checked, spActive, spDirty, spSnap>>

(* Conflict: the expected version no longer matches the row; no change. *)
Conflict(w) ==
  /\ status[w] = "ready"
  /\ row[CasRow].version /= snap[w]
  /\ status' = [status EXCEPT ![w] = "conflict"]
  /\ UNCHANGED <<row, snap, checked, okWrites, spActive, spDirty, spSnap, spOutcome>>

(* Non-atomic mutant half-step: read the version and remember the check
   passed, without writing yet (the check-then-write window). *)
Check(w) ==
  /\ ~AtomicCAS
  /\ status[w] = "ready"
  /\ ~checked[w]
  /\ checked' = [checked EXCEPT ![w] = (row[CasRow].version = snap[w])]
  /\ status' = [status EXCEPT ![w] =
       IF row[CasRow].version = snap[w] THEN "ready" ELSE "conflict"]
  /\ UNCHANGED <<row, snap, okWrites, spActive, spDirty, spSnap, spOutcome>>

(* Non-atomic mutant half-step: write unconditionally after the check, even
   if another writer moved the row in between. *)
CommitChecked(w) ==
  /\ ~AtomicCAS
  /\ ~spActive
  /\ status[w] = "ready"
  /\ checked[w]
  /\ row[CasRow].version < MaxVersion
  /\ row' = [row EXCEPT ![CasRow] =
       [value |-> w,
        version |-> IF Increment THEN row[CasRow].version + 1 ELSE row[CasRow].version]]
  /\ okWrites' = Append(okWrites,
       [writer |-> w, expected |-> snap[w],
        newVersion |-> row[CasRow].version + (IF Increment THEN 1 ELSE 0),
        value |-> w])
  /\ status' = [status EXCEPT ![w] = "done"]
  /\ checked' = [checked EXCEPT ![w] = FALSE]
  /\ spOutcome' = "none"
  /\ UNCHANGED <<snap, spActive, spDirty, spSnap>>

(* Retry after Conflict: re-read the fresh version and save again. *)
RetryFresh(w) ==
  /\ RetryReRead
  /\ ProgressGuard
  /\ status[w] = "conflict"
  /\ snap' = [snap EXCEPT ![w] = row[CasRow].version]
  /\ status' = [status EXCEPT ![w] = "ready"]
  /\ UNCHANGED <<row, checked, okWrites, spActive, spDirty, spSnap, spOutcome>>

(* Mutant: retry reuses the stale payload (no re-read, no CAS check). *)
RetryStale(w) ==
  /\ ~RetryReRead
  /\ ~spActive
  /\ status[w] = "conflict"
  /\ row[CasRow].version < MaxVersion
  /\ row' = [row EXCEPT ![CasRow] =
       [value |-> w,
        version |-> IF Increment THEN row[CasRow].version + 1 ELSE row[CasRow].version]]
  /\ okWrites' = Append(okWrites,
       [writer |-> w, expected |-> snap[w],
        newVersion |-> row[CasRow].version + (IF Increment THEN 1 ELSE 0),
        value |-> w])
  /\ status' = [status EXCEPT ![w] = "done"]
  /\ spOutcome' = "none"
  /\ UNCHANGED <<snap, checked, spActive, spDirty, spSnap>>

(* Savepoint around a two-row write (rows "r2" and "r3"). *)
SpBegin ==
  /\ ~spActive
  /\ spActive' = TRUE
  /\ spDirty' = FALSE
  /\ spSnap' = row
  /\ spOutcome' = "none"
  /\ UNCHANGED <<row, snap, status, checked, okWrites>>

SpWrite ==
  /\ spActive
  /\ ~spDirty
  /\ row' = [row EXCEPT
       !["r2"] = [value |-> 2, version |-> 1],
       !["r3"] = [value |-> 2, version |-> 1]]
  /\ spDirty' = TRUE
  /\ spOutcome' = "none"
  /\ UNCHANGED <<snap, status, checked, okWrites, spActive, spSnap>>

SpRollback ==
  /\ spActive
  /\ spDirty
  /\ row' = IF Rollback THEN spSnap ELSE row
  /\ spActive' = FALSE
  /\ spDirty' = FALSE
  /\ spOutcome' = "rolledback"
  /\ UNCHANGED <<snap, status, checked, okWrites, spSnap>>

SpCommit ==
  /\ spActive
  /\ spDirty
  /\ spActive' = FALSE
  /\ spDirty' = FALSE
  /\ spOutcome' = "committed"
  /\ UNCHANGED <<row, snap, status, checked, okWrites, spSnap>>

Next ==
  \/ \E w \in Writers : Read(w)
  \/ \E w \in Writers : Save(w)
  \/ \E w \in Writers : Conflict(w)
  \/ \E w \in Writers : Check(w)
  \/ \E w \in Writers : CommitChecked(w)
  \/ \E w \in Writers : RetryFresh(w)
  \/ \E w \in Writers : RetryStale(w)
  \/ SpBegin
  \/ SpWrite
  \/ SpRollback
  \/ SpCommit

Spec == Init /\ [][Next]_vars

(* Liveness: under a fair schedule every writer that starts from "idle"
   eventually commits, or the row reaches the version bound. Read/Retry and
   Save/Conflict are each one half of a writer's step and stay enabled until
   taken; an open savepoint briefly disables Save, so strong fairness is used
   for both halves. A fair savepoint eventually ends, so spActive is never
   held forever. *)
ReadStep(w) == Read(w) \/ RetryFresh(w)
WriteStep(w) == Save(w) \/ Conflict(w)
SpEnd == SpRollback \/ SpCommit

Fairness ==
  /\ \A w \in Writers : SF_vars(ReadStep(w))
  /\ \A w \in Writers : SF_vars(WriteStep(w))
  /\ SF_vars(SpWrite)
  /\ WF_vars(SpEnd)

LiveSpec == Init /\ [][Next]_vars /\ Fairness

(* Progress: a writer that is idle (all writers after Init) eventually is
   done, or the row's version reaches the bound (no further save possible). *)
Progress ==
  \A w \in Writers :
    (status[w] = "idle") ~> (status[w] = "done" \/ row[CasRow].version = MaxVersion)
=========================================================================
