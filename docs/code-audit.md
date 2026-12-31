# Full production-code audit (WP-20.6)

Scope: every production `.blood` file under `pkg/clot/**`, `pkg/clot.cli/**`, `pkg/clot.test/**`,
`examples/bloodbank-shared`, `examples/bloodbank-bloody`, `examples/bloodbank-web`,
`examples/bloodbank-hyper` (vendor excluded), plus the two non-Blood production assets of
`bloodbank-web` (`assets/app.js`, `mock_api.py`). Tests, docs and vendored code were read only for
context. Line numbers refer to commit `1c6513f`.

Severity: **High** = security / codegen injection or wrong data; **Medium** = correctness defect;
**Low** = robustness, consistency, stale comment/dead code; **Info** = acceptable, documented.

## Resolution (v0.12.0)

Fixed in the 0.12.0 hardening release: scaffold `$` escaping (High, +test), strict `catalog_from_ddl`
(Medium, +test), `clot generate` version-limit guard, `clot doctor` version, `sqlite_%` LIKE escape,
`bloodbank.expiring_within` day clamp, hyper API filter validation + SQL-side transfusion filters, and
mock API parity (expired/group checks; already fixed in wave 20).
Also fixed in 0.12.1: `diff` rename FK/index rewrite, CLI stdout-failure exit code, `generate` no-changes
exit 0, `introspect_pg` env access, `ddl_take_kw` lookahead, `ContractErrors` `Content-Type` stripping and
the atomic transfusion timestamp (`bloodbank.transfuse_at`). Already singular error lines (`load_files`
no longer prints). `verify` file-level problems now carry their own `ProblemKind.InvalidMigration` (0.12.2). All wave-20 audit
findings are closed.

## Findings

- `pkg/clot/relations.blood:189-216` — **Medium** — `rel_group` (has_many/has_one) indexes parents by id in `pos` keeping only the first index, so a duplicated parent in `parents` (`R.load([p, p])`) gets an empty relation list for every duplicate (reproduced: `RelUserRels.load([u, u])` → `loaded[1].rels.posts.len() == 0`); fix: after grouping/truncation, copy `out[first]` to each `out[i]` whose parent id maps to an earlier index (`first != i`).
- `pkg/clot/relations.blood:301-306,330-338,364-372` — **Medium** — `rel_many_to_many` has the same first-index-only `pos` map, so duplicate parents lose all `many_to_many` targets; fix: mirror the finished `out[first]` into each duplicate parent index after the fill loop.
- `pkg/clot/migrate/scaffold.blood:217-233` — **High** — `attr_escape` escapes `\`, `"`, newline and CR but not `$`; generated attributes are Blood string literals where `$` starts interpolation (cf. `gen.blood`/`gen_tests.blood`, which emit `$$$$` for a literal `$`), so an untrusted table/column/default/FK name containing `${...}` breaks out of the literal in the scaffold (threat model §`introspect` scaffold); fix: escape `b == 36u8` as `"$$$$"` and add a scaffold test with a `$` in a table name/default.
- `pkg/clot/migrate/parse_sqlite_ddl.blood:835-842` — **Medium** — `catalog_from_ddl` silently drops a table whose `create_sql` `ddl_parse_one` cannot parse (e.g. leading `--` comment, `CREATE TEMP TABLE`, or any unrecognized form); `plan`/`generate` then report "no changes" for a table that is never created, unlike the replay path `model_catalog` which fails loudly; fix: report a problem (or fail with `sql.Error.Usage`) when a provided table parses to `None`.
- `pkg/clot/migrate/diff.blood:57-91` — **Low** — a `--rename` updates `tcols` but not `tt.fks`/`tt.indexes`, so the same plan still reports stale `ForeignKeyChanged` problems and re-emits `CREATE INDEX` for indexes whose target columns were renamed (and a rename step is withheld whenever any problem exists); fix: rewrite `tt` column references (`fks.from`, `indexes.columns`) from `r.from` to `r.to` as part of the rename application.
- `pkg/clot/entity.blood:355,364` — **Low** — `clot.internal.page` computes `limit + 1u64`; with `limit == u64::MAX` the addition wraps to 0, returning an empty page instead of all rows; fix: `let fetch: u64 = if limit == 18446744073709551615u64 { limit } else { limit + 1u64 }` and use `fetch` in both `.limit(...)` calls.
- `examples/bloodbank-shared/src/operations.blood:172` — **Low** — `days.to_i64()` is an unchecked u64→i64 conversion in the public `expiring_within(days: u64)`: a value > `i64::MAX/86_400_000` can wrap the cutoff negative and silently return the wrong set; fix: bound `days` before converting (e.g. clamp at 365 000 days) or make the signature reject out-of-range values.
- `pkg/clot/migrate/files.blood:98-109,112-118` — **Low** — versions are four digits: `next_version` on a `9999_*` migration returns 10000 and `file_name` wraps it to `0000_*`, producing an out-of-order/duplicate version; fix: refuse `version > 9999`/`next_version > 9999` (`clot.Error.Usage`) or widen the filename format.
- `pkg/clot/cli/cmd_generate.blood:23-26` — **Low** — `generate` with an up-to-date schema prints "no changes" and exits 1, while `plan` returns 0 and the exit-code contract reserves 1 for blocked/problem; fix: return 0 (add a test) or document the intentional difference.
- `pkg/clot/cli/cmd_generate.blood:47-72` — **Low** — the migration `.sql` is written before the generated module; if the `--gen` write fails, the migration file stays and exit is 1 (partial state), and the `exists` check before `write` is TOCTOU; fix: write the gen file first or remove the new file on failure, and document/handle the non-exclusive write.
- `pkg/clot/cli/cmd_doctor.blood:6` — **Low** — prints `clot 0.1.0` while both packages declare `version: "0.11.0"`; fix: print `0.11.0` (single constant, update the test if needed).
- `pkg/clot/cli/ctx.blood:5-18` plus `cmd_generate.blood:7-12`, `cmd_migrate.blood:6-11`, `cmd_check.blood:6-11`, `cmd_verify.blood:5-10`, `ctx.blood:69-74` — **Low** — `load_files` prints "unable to read migrations…" and then every caller prints a second error for the same failure; fix: make `load_files` return `Option.None` silently and keep the caller's message.
- `pkg/clot/cli/ctx.blood:97-107` (callers `cmd_plan.blood:12-14`, `cmd_verify.blood:16-20`, `cmd_generate.blood:73-74`, `cmd_migrate.blood:29,48`, `cmd_snapshot.blood:50`) — **Low** — `write_out` returns `bool` on stdout failure but every caller discards it, so a broken pipe/write error still exits 0; fix: propagate `false` as exit 1.
- `pkg/clot/cli/ctx.blood:22-24` (callers `ctx.blood:76-82`, `cmd_check.blood:13-19`, `cmd_generate.blood` via `plan_against_replay`, `cmd_verify.blood:26-32`) — **Low** — `model_catalog_of` always returns `Option.Some(model_catalog_direct(...))`; every `Option.None` branch is dead code; fix: return `clot.migrate.Catalog` directly and delete the branches.
- `pkg/clot/cli/ctx.blood:27-42,45-57` — **Low** — `replay_catalog` and `live_catalog_of` collapse every failure to a generic string (the detailed `sql.Error` is swallowed, and callers add a second generic line); acceptable for secret safety, but the duplicate message is confusing; fix: keep one message per failure (see previous finding) and optionally include an error *tag* without SQL/values.
- `pkg/clot/migrate/verify.blood:40-47` — **Low** — all file-level problems (malformed name, order, empty file, missing marker) are reported as `ProblemKind.NeedsRewrite`, indistinguishable from diff problems in `--json`; fix: add a dedicated kind (contract change) or document the mapping.
- `pkg/clot/migrate/introspect_sqlite.blood:155` — **Low** — `name NOT LIKE 'sqlite_%'` treats `_` as a LIKE wildcard, so a user table named `sqliteX` is excluded from introspection; fix: filter in code with `starts_with("sqlite_")` or add `ESCAPE`.
- `pkg/clot/migrate/introspect_pg.blood:60-65` — **Low** — declares `needs { std.sys.Env }` but reads the variable through `std.os.env_bytes`, unlike `std.sys.Env.var` used elsewhere; fix: use the `std.sys.Env` API (or drop the misleading need).
- `pkg/clot/migrate/parse_sqlite_ddl.blood:81-87` — **Low** — `ddl_take_kw` advances `sc.i` even when the keyword does not match; `ddl_parse_one:694` calls it speculatively for `ROWID`, consuming a following token on failure; fix: restore `sc.i` when returning `false`.
- `pkg/clot/derive/entity.blood:3-14` — **Low** (stale comment) — module doc claims it emits `delete`/`update` (actual names are `destroy`/`save`) and that the runtime always targets SQLite (it is parameterized by the `dialect` attribute); fix the header comment.
- `pkg/clot/migrate/gen.blood:4-6` — **Low** (stale comment) — says `$` → `$$`, while the implementation and `gen_tests.blood` use `$$$$`; fix the comment.
- `examples/bloodbank-bloody/src/types.blood:31-33` — **Low** (stale comment) — `NoSuchDonor` is documented as "No alive donor has this id", but soft-deleted donors map to `DonorDeleted`; only a missing id maps to `NoSuchDonor`; fix the wording.
- `examples/bloodbank-bloody/src/donors.blood:37-46` (same in `patients.blood:18-22`, `units.blood:44-56`, `types.blood:95-103`) — **Low** — the bloody API accepts blank/oversized `name`/`email`/`code` strings (no trim/length checks), unlike the hyper API which validates them; fix: share the validation rules or document the divergence.
- `examples/bloodbank-bloody/src/units.blood:76-95` — **Low** — `get_stock` ran two independent queries (`stock_by_group` then `list_units("available")`) and summed volume in memory from all available units; two concurrent writers could make counts and volume disagree; fixed 2026-12-31: one `list_units("available")` read computes both count and volume together.
- `examples/bloodbank-hyper/src/api.blood:180-193` — **Low** — `units(status, blood_group)` passes query values straight through: an unknown status/group returns `200 []`, while the bloody API returns 422; fix: validate with `bloodbank.is_valid_status` / `is_valid_blood_group` and fail `ApiError.Validation`.
- `examples/bloodbank-hyper/src/api.blood:249-267` — **Low/Medium** — `transfusions(patient_id, unit_id)` loads every transfusion into memory and filters in Blood; unbounded growth and wasted I/O; fix: add `.filter(...patient_id.eq(id))` / `.filter(...unit_id.eq(id))` to the query when the option is `Some`.
- `examples/bloodbank-hyper/src/api.blood:280-283` — **Low** — a body-supplied `transfused_at` is applied by a second `patch` outside the transfusion transaction; if it fails, the unit is already transfused and the API answers 500; fix: either ignore the field (as the bloody DTO comment says) or pass the timestamp into the transaction.
- `examples/bloodbank-web/mock_api.py:91-106` — **Low** — mock diverges from both real backends: `stock()` counts available-but-expired units, `expiring()` includes already-expired units (`expires_at > now` missing); fix: add `u["expires_at"] > now_ms()` in both.
- `examples/bloodbank-web/mock_api.py:265-291` — **Low** — `create_unit` does not enforce that the unit's `blood_group` equals the donor's group (real backends answer 422); fix: compare `donor["blood_group"]` and return 422 on mismatch.
- `examples/bloodbank-web/mock_api.py:293-320` — **Low** — `create_transfusion` does not check `expires_at` (real backends answer 409 for an expired unit), and `do_GET:197-202` ignores `blood_group` on `/units`; fix: reject `unit["expires_at"] <= now_ms()` with 409 and filter `/units` by group.
- `examples/bloodbank-web/mock_api.py:170-172` — **Info/Low** — `body()` reads `Content-Length` bytes with no upper bound (demo server only); fix: cap the request body size if the mock is ever exposed.
- `examples/bloodbank-hyper/src/models.blood:137-158` — **Low** — `ContractErrors` rewrites the body but copies `answer.headers` unchanged while also setting `content_type`, so an original `Content-Type: application/problem+json` header can survive next to the new JSON content type; fix: strip any content-type header when rebuilding the response.

## Verified clean (no finding)

- `pkg/clot/retry.blood`: backoff arithmetic is overflow-checked; retry counts, delay caps and zero-attempt usage are covered by `concurrency_tests.blood`.
- `pkg/clot/observe.blood` / `observer.blood`: identifiers quoted, table extraction never logs values; metrics counting occurs before delegation (documented), reset/snapshot are coherent; `Noop` adds no state.
- `pkg/clot/entity.blood` runtime helpers: parameterized queries, CAS conflict reads (`Conflict` vs `NotFound`), `page` keyset ordering and `limit == 0` (except the extreme `limit + 1` above), `soft_delete` idempotence (`deleted_at IS NULL`), `_in` variants rebind via `sql.InTx`.
- `pkg/clot/derive/entity.blood` / `soft_delete.blood`: attribute validation (dialect, timestamps/version fields, conflict fields, `find_by`, `soft_delete: true` refusal), null/option mirror generation, upsert exclusions (`created_at`/pk/conflict), `save`/`patch_at` CAS plumbing; only the stale module comment found.
- `pkg/clot/derive/relations.blood`: identifier checks for `order`/`via`/`from`/`to`, fk existence and key-type checks, `limit >= 0`, empty-parent short-circuit, chunk/bounded generation.
- `pkg/clot/relations.blood`: window query alias collision handling, parameter binding, chunking, deterministic ordering (except duplicate-parent grouping above); fk hazard SQL is quoted through `spatter.SqlWriter`.
- `pkg/clot/migrate/catalog.blood`, `files.blood`, `verify.blood`, `props.blood`, `scaffold.blood`, `introspect_sqlite.blood`, `introspect_pg.blood`: canonical ordering/hashing, destructive lexical detector (comments/literals skipped, documented PG `$$` limitation), filename validation/duplicate detection, quote_ident escaping, type canon, same-column unique detection. Findings above are the exceptions.
- `pkg/clot/migrate/parse_sqlite_ddl.blood`: checked against live SQLite PRAGMAs for strict / WITHOUT ROWID / rowid-alias PKs (not_null, autoindex names, column order); parser matches the runtime introspection on those cases (differential tests also cover it).
- `pkg/clot.cli/**`: option/command combination validation in `parse_args`, rename spec grammar, JSON/safe-text escaping (C0/DEL), SQL failure messages never echo SQL/values, `sql.egg` transaction use in migrate, snapshot determinism. Only the low findings above.
- `pkg/clot.test/test.blood`: install loop and query-budget assertions are consistent with the documented pattern.
- `examples/bloodbank-shared`: compatibility matrix (ABO/Rh logic), stock/expiry predicates consistent between `stock_by_group`, `check_releasable` and `expiring_within`, transactional transfuse/create_unit rollback behavior, alive/soft-delete filtering, deterministic orderings; only the `days` conversion above.
- `examples/bloodbank-web` (BloodX `web.blood` + `assets/app.js`): DOM text set through `textContent` (no HTML injection), asset path validation rejects separators and `..`, form validation mirrors API constraints, fetch error extraction doesn't lose `{error}`; mock divergences listed above.
- `examples/bloodbank-hyper` (excluding `vendor/`): DTO/view mappings match the shared entities, validation trims/length-checks, error mapping aligns with `api_tests.blood` expectations, per-request SQLite open documented; findings above.
- `examples/bloodbank-bloody`: error enum/status mapping, `defer pool.close()` in introspect, `bloody.Route` coverage of every handler, soft-delete/expiry/incompatibility mapping.
- `examples/bloodbank-deploy`: not Blood; out of scope (no `.blood` files).

## Suggested patches

The production files with findings are all in the scopes likely touched by other wave-20 workstreams
(`pkg/clot` core/migrate/cli, `examples/**`), so this audit only adds this document; the patches below
are the exact changes for a follow-up or the owning agent.

### Relations duplicate parents

```diff
--- a/pkg/clot/relations.blood
+++ b/pkg/clot/relations.blood
@@ rel_group
     for i in 0..n {
         out[i].reverse()
         if lim > 0u64 && out[i].len() > lim {
             out[i].truncate(lim)
         }
     }
+    for i in 0..n {
+        let id: i64 = clot.InternalPk.pk_value(parents[i])
+        match pos.lookup(id) {
+            .Some(first) => if first != i { out[i] = out[first].clone() },
+            .None => {},
+        }
+    }
     out
 }
@@ rel_many_to_many
     for pi in 0..n {
         for k in 0..per_parent_to[pi].len() {
             let to_id: i64 = per_parent_to[pi][k]
             match by_pk.lookup(to_id) {
                 .Some(row) => out[pi].push(row.clone()),
                 .None => {},
             }
         }
     }
+    for i in 0..n {
+        match pos.lookup(ids[i]) {
+            .Some(first) => if first != i { out[i] = out[first].clone() },
+            .None => {},
+        }
+    }
     out
 }
```

### `attr_escape` dollar interpolation

```diff
--- a/pkg/clot/migrate/scaffold.blood
+++ b/pkg/clot/migrate/scaffold.blood
@@
         if b == 92u8 {
             std.text.push(mut out, "\\\\")
         } else if b == 34u8 {
             std.text.push(mut out, "\\\"")
+        } else if b == 36u8 {
+            std.text.push(mut out, "$$$$")
         } else if b == 10u8 || b == 13u8 {
```

Test to add in `scaffold_tests.blood`: a `TableCat` named `weird$table` (or a default `'${x}'`) renders
`weird$$$$table` and does not contain `${`.

### `catalog_from_ddl` must not silently skip tables

Change `catalog_from_ddl` to `-> Catalog fails { sql.Error }` and replace the `Option.None => {}`
arm in `catalog_from_ddl` (line 840) with `Option.None => fail sql.Error.Usage`; propagate through
`model_catalog_direct` and its `clot.cli` callers.

### Small one-liners

```diff
--- a/pkg/clot/entity.blood
+++ b/pkg/clot/entity.blood
@@ clot.internal.page
     if limit == 0u64 {
         return clot.Page<T> { items: [], next_after: .None }
     }
+    let fetch: u64 = if limit == 18446744073709551615u64 { limit } else { limit + 1u64 }
     ...
-            .limit(limit + 1u64)
+            .limit(fetch)
...
-            .limit(limit + 1u64)
+            .limit(fetch)
```

```diff
--- a/pkg/clot.cli/cmd_doctor.blood
+++ b/pkg/clot.cli/cmd_doctor.blood
@@
-    write_out("clot 0.1.0\n")
+    write_out("clot 0.11.0\n")
```

```diff
--- a/pkg/clot.cli/ctx.blood
+++ b/pkg/clot.cli/ctx.blood
@@ load_files
     } catch {
-        _ => {
-            std.sys.Stdio.eprintln("clot: unable to read migrations in ${safe_text(dir)}")
-            Option.None
-        }
+        _ => Option.None,
     }
```

```diff
--- a/pkg/clot/migrate/parse_sqlite_ddl.blood
+++ b/pkg/clot/migrate/parse_sqlite_ddl.blood
@@ ddl_take_kw
 priv fn ddl_take_kw(mut sc: DdlScan, kw: str) -> bool {
     ddl_skip_ws(mut sc)
+    let save: u64 = sc.i
     let end: u64 = ddl_word_end(sc.s, sc.i)
     let ok: bool = ddl_kw_eq(sc.s, sc.i, end, kw)
-    sc.i = end
+    if ok { sc.i = end } else { sc.i = save }
     ok
 }
```

```diff
--- a/pkg/clot/migrate/introspect_sqlite.blood
+++ b/pkg/clot/migrate/introspect_sqlite.blood
@@
-    let masters: Vec<MasterRow> = sql"SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name".query_as<MasterRow>()?
+    let masters: Vec<MasterRow> = sql"SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name".query_as<MasterRow>()?
@@
     for i in 0u64..masters.len() {
+        if masters[i].name.starts_with("sqlite_") { continue }
         tables.push(build_table(masters[i].name.clone())?)
     }
```

```diff
--- a/examples/bloodbank-shared/src/operations.blood
+++ b/examples/bloodbank-shared/src/operations.blood
@@ expiring_within
-    let cutoff = now + days.to_i64() * 86_400_000i64
+    let bounded: u64 = if days > 365000u64 { 365000u64 } else { days }
+    let cutoff = now + bounded.to_i64() * 86_400_000i64
```

```diff
--- a/examples/bloodbank-hyper/src/api.blood
+++ b/examples/bloodbank-hyper/src/api.blood
@@ fn units
     fn units(status: Option<str>, blood_group: Option<str>) -> Vec<UnitDto> fails { ApiError } {
+        match status { .Some(s) => if !bloodbank.is_valid_status(s) { fail ApiError.Validation }, .None => {} }
+        match blood_group { .Some(g) => if !bloodbank.is_valid_blood_group(g) { fail ApiError.Validation }, .None => {} }
         try {
```
```diff
@@ fn transfusions
-                let rows = all_transfusions()?
-                let out: Vec<TransfusionDto> = []
-                for i in 0u64..rows.len() {
-                    let t = rows[i].clone()
-                    let keep_patient = match patient_id { .Some(id) => t.patient_id == id, .None => true }
-                    let keep_unit = match unit_id { .Some(id) => t.unit_id == id, .None => true }
-                    if keep_patient && keep_unit {
-                        out.push(transfusion_view(t))
-                    }
-                }
+                let q1 = match patient_id {
+                    .Some(id) => bloodbank.Transfusion.query().filter(bloodbank.Transfusion.cols().patient_id.eq(id)),
+                    .None => bloodbank.Transfusion.query(),
+                }
+                let q2 = match unit_id {
+                    .Some(id) => q1.filter(bloodbank.Transfusion.cols().unit_id.eq(id)),
+                    .None => q1,
+                }
+                let rows = q2.order_by([
+                    bloodbank.Transfusion.cols().transfused_at.desc(),
+                    bloodbank.Transfusion.cols().id.desc(),
+                ]).all()?
+                let out: Vec<TransfusionDto> = []
+                for i in 0u64..rows.len() {
+                    out.push(transfusion_view(rows[i].clone()))
+                }
                 out
```

```diff
--- a/examples/bloodbank-web/mock_api.py
+++ b/examples/bloodbank-web/mock_api.py
@@ stock
         rows = []
+        now = now_ms()
         for group in GROUPS:
-            available = [u for u in self.units if u["blood_group"] == group and u["status"] == "available"]
+            available = [u for u in self.units if u["blood_group"] == group and u["status"] == "available" and u["expires_at"] > now]
@@ expiring
     def expiring(self, days: int) -> list[dict]:
-        limit = now_ms() + days * DAY_MS
+        now = now_ms()
+        limit = now + days * DAY_MS
         return sorted(
-            (u for u in self.units if u["status"] == "available" and u["expires_at"] <= limit),
+            (u for u in self.units if u["status"] == "available" and u["expires_at"] > now and u["expires_at"] <= limit),
@@ create_unit
         donor = next((d for d in STORE.donors if d["id"] == donor_id), None)
         if donor is None:
             return self.error(422, "donor_id does not name an existing donor")
+        if donor["blood_group"] != group:
+            return self.error(422, "the unit blood_group must match the donor blood_group")
@@ do_GET /units
             if path == "/units":
                 units = list(STORE.units)
                 status = (query.get("status") or [None])[0]
                 if status:
                     units = [u for u in units if u["status"] == status]
+                group = (query.get("blood_group") or [None])[0]
+                if group:
+                    units = [u for u in units if u["blood_group"] == group]
```
