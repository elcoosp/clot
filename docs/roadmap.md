# clot — Roadmap & battle plan (agent swarm)

> Companion to `spec.md` (the spec is the law; this document says **who does what, when, in what order and with which gates**).
> Assumption: 6 to 8 agents in parallel, Blood toolchain 0.0.21, frozen `rvcas/spatter` + `pkg/sql` base.

---

## 0. Progress status (updated 2026-12-24)

- **M0** done (commit `97b32bf`, frozen docs + dated revisions in `docs/contracts.md`).
- **M1** done: WP-1.1 `clot.Entity` derive (query/find/create/create_many/patch/page/alive/soft_delete/restore/TableDef),
  WP-1.1b (`save/destroy/patch_at/upsert/version/_in(tx)`), WP-1.3 `clot.test` harness.
- **M2** done (SQLite): WP-2.1 catalog + hash, WP-2.2 diff + properties, WP-2.3 files/gen/verify,
  WP-2.4/2.5 CLI `clot.cli.run` (plan/generate/migrate/check/verify/snapshot/doctor).
- **M3** done: WP-3.1 `@derive(clot.Relations)` + batched loaders (4 kinds, chunk 500, `QueryBudget`).
- **M4** partial: WP-4.3/4.4 `examples/blog` example + README + skill with 8 recipes.
  Remaining: WP-4.1 PostgreSQL (shadow schema), WP-4.5 pbt `pkg/verify` + fuzz 3000, bench.
- **Contract revisions** (see `docs/contracts.md`): `update/delete` → `save/destroy` (spatter collision),
  `T.ClotNew`/`T.ClotPatch` payloads, `_parent` sentinel in relations structs, SQLite target for v1.
- **Wave 4** (24/12 morning): WP-4.1 `introspect_pg` + `sql.Recorder` tests (real PG to be wired via `sql.pg`),
  WP-4.5a pbt `pkg/verify` (6 properties P-diff/safety/create/catalog/pagination/loader), WP-4.5b convergence
  fuzz (24 seeds) + bench (`bench/`, numbers in `bench/README.md`), WP-2.6 CLI `--rename table.from:to`
  + `pkg/clot.cli` lint at 0 warnings.
- **Wave 5** (24/12): WP-5.4 separate `@derive(clot.SoftDelete)` (Entity no longer emits alive/soft_delete/restore;
  `soft_delete: true` refused on Entity with a migration message); WP-5.1 real PostgreSQL integration validated
  against PG 16 (Docker, test gated by `PG_URL`, `sql.pg` as test_dep + grants); WP-5.3 `CHANGELOG.md`, 2-job CI
  (main + pbt/fuzz), `docs/STATUS.md`, README v0.1.0; WP-5.2 perf: bsqlite 0.0.21 does not support
  table-valued pragma functions → batching impossible; `model_catalog(100 tables)` cost dominated by the
  `CREATE TABLE` statements (~30.6 ms) ahead of introspection (~4.4 ms); DDL grouped into a single `exec_script`, 36.8 → 35.6 ms.
  Local tag `v0.1.0` placed on this commit.
- **Wave 6** (24/12): WP-6.1 `clot introspect --db PATH [--out FILE]` (scaffold Blood entities from an existing
  SQLite database, `scaffold_sqlite(cat)`); WP-6.2 `examples/inventory` (version/soft-delete/pagination/tx) and
  `examples/ci` + `.github/workflows/clot.yml`; WP-6.3 lint with zero findings across the whole workspace; WP-6.4
  compile-fail harness `refusals/` (9 cases + control) + `tools/check_refusals.sh` + CI job `refusals`.
- **Wave 7** (24/12): WP-7.1 `catalog_from_ddl` / `model_catalog_direct` (spatter DDL parser, equivalence proven
  on 64 random schemas + edge cases; **0.22 ms** for 100 tables vs 35.6 ms by replay); WP-7.2
  concurrency/tx/retry tests (`concurrency_tests.blood`) + `docs/concurrency.md`; WP-7.3 API audit (Error reduced to
  `Conflict|Usage`, orphans removed, exact `docs/contracts.md`); WP-7.4 `docs/cookbook.md` (12 recipes) +
  `docs/usage.md`.
- **Wave 8** (24/12): WP-8.1 `model_catalog_direct` as default in `diff.plan` and the CLI (0.22 ms / 100 tables);
  WP-8.2 `docs/architecture.md` + `docs/contributing.md` + quick map AGENTS.md; WP-8.3 `clot.LogQueries` layer
  + `docs/observability.md`. Release **v0.2.0**.
- **Wave 9** (24/12, "production ready"): WP-9.1 honest benchmark (11 scenarios, p50/p95, baselines,
  `docs/benchmarks.md`: create 9.3 µs, find 7.0 µs, load 1000 parents 10.4 ms vs N+1 59.0 ms, direct catalog
  100 tables 0.217 ms vs replay 34.6 ms); WP-9.2 audit on 12 axes (`docs/production-readiness.md`, fix `page(limit 0)`);
  WP-9.3 end-to-end SQLite file (WAL, generate/migrate/check, drift); WP-9.4 security (fix scaffold injection
  with multi-line `DEFAULT`, 17 adversarial tests, `docs/security.md`). Release **v0.3.0**.
- **Wave 10** (24/12, closing audit gaps): WP-10.1 spec ↔ code convergence + `tools/check_docs.sh`;
  WP-10.2 CI with 7 blocking jobs (including PG 16 and quick bench); WP-10.3 differential fuzz with sqlite3
  (`fuzz/differential.py`, 1000 cases × 3 seeds + 5000 cases, 0 divergence); WP-10.4 `PoolTasks` concurrency
  (4 writers × 25, CAS, Busy). Release **v0.4.0**.
- **Wave 11** (24/12): WP-11.1 dialect-generic entities (runtime `clot.internal.<op><D, T, …>`,
  attribute `dialect: "sqlite" | "pg"`, entity/soft_delete/relations derivers, PG tests with `Recorder` +
  real `PG_URL` integration; PG remains dev-only); WP-11.2 golden SQL (16 tests: 13 entities + 3 relations,
  exact text + typed binds + hostile value); WP-11.3 extended DDL fuzz (STRICT, WITHOUT ROWID, CHECK, composite
  PKs, AUTOINCREMENT, 0 failures over 5000 cases) and real fix for PK index naming with `WITHOUT ROWID`
  INTEGER in `catalog_from_ddl`. Release **v0.5.0**.
- **Wave 12** (24/12): WP-12.1 `has_many` per-parent `LIMIT` in SQL via `ROW_NUMBER() OVER (PARTITION BY fk ORDER BY ...)`
  (sqlite + pg, chunk 500, 0 limit = previous SQL, golden + chunking/tie tests + PG recorder test); WP-12.2 G3
  migration golden fixtures (50 scenarios, byte-for-byte text + JSON, `fixtures/regen.sh`,
  `pkg/clot.cli/fixtures_tests.blood`); WP-12.3 `clot.Observer` (Noop/Metrics) with `ObserverCtrl` snapshot/reset.
  Release **v0.6.0**.
- **Wave 13** (24/12): WP-13.1 `has_one` per-parent `LIMIT 1` via the window function (sqlite + pg, golden +
  chunking/tie tests + PG recorder test); WP-13.2 migration hot-path micro-optimizations (zero-alloc DDL
  keywords, no clones in `catalog_from_ddl`, `diff` equal-catalog fast path + index topo order, allocation-free
  `canonical`; measured in `docs/benchmarks.md`); WP-13.3 production-readiness re-audit (12 axes, v0.6.0
  evidence) + MIT `LICENSE-MIT` + `SECURITY.md` + docs-drift fixes. Release **v0.7.0**.
- **Wave 14** (24/12): WP-14.1 realistic workload benchmarks (9-step blog + stock loop ORM vs hand-written
  baseline, memory + file WAL, `plan_blog`, `workloads` in `results.json`, README Benchmarks section,
  `docs/benchmarks.md` updated); WP-14.2 CI polish (`clot.yml` timeouts, informational `bench.yml` with
  artifact upload, `actions/upload-artifact@v7`); WP-14.3 API tiers (Stable/Experimental/Internal) and
  compatibility policy in `contracts.md`/`spec.md`/`architecture.md`. Release **v0.8.0**.
- **Wave 15** (25/12): toolchain upgrade **Blood 0.0.21 → 0.0.23** (`workspace.blood`, refreshed
  `package.lock`, `.Process`/`.Tty` capability grants for `sql.sqlite`, version strings in doctor/bench/refusals,
  docs); full verification on 0.0.23 (209 tests, refusals, fuzz 500 cases, PG 18 integration) and a fresh
  bench run documented in `docs/benchmarks.md` + README. Release **v0.9.0**.
- **Wave 16** (25/12): WP-16.1 `clot introspect --pg URL` (experimental PG CLI path, URL never echoed, gated
  integration test); WP-16.2 `clot.retry_write_backoff` bounded exponential backoff helper; WP-16.3 pinned
  Blood installer + version assertion in CI.
- **Wave 17** (25/12, hardening swarm): WP-17.1 runtime hot-path allocations; WP-17.2 file-backed WAL
  concurrency suite; WP-17.3 property tests 150–250 trials (+2 new properties); WP-17.4 security round 2
  (relations identifier refusals, ROW_NUMBER alias collision, hex_digit JSON escape bug, safe_text CLI
  errors); WP-17.5 ORM differential fuzz (4 000 ops, 10 seeds, 0 divergences); WP-17.6 CI/CD hardening
  (permissions, concurrency, frozen lock, failure artifacts). Release **v0.10.0**.
- **Wave 18** (25/12, Blood Bank demo): WP-18.1 shared data layer (`examples/bloodbank-shared`, 10 tests);
  WP-18.2 hyper-blood spike (v0.4.0 blocked on 0.0.23 by upstream #139, works on 0.0.22); WP-18.3
  bloodyapi spike (works on 0.0.23, 2 route tests); WP-18.4 BloodX shared frontend shell (WASM → one
  `index.html`, headless Chrome E2E against the mock); WP-18.5 Vercel research + prototype (static
  frontend, Container Dockerfile, Node wrapper fallback).
- **Wave 19** (25/12): WP-19.1 full Blood Bank API on bloodyapi (11 routes, shared layer, static
  frontend, 7 tests, live curl checked); WP-19.2 full Blood Bank API on hyper-blood in a 0.0.22
  mini-workspace (11 operations, 5 tests, vendored `clot`/`bloodbank`). Release **v0.11.0**.
- **Wave 20** (26/12, hardening swarm): WP-20.1 core adversarial tests + `page` overflow and duplicate
  relation parents fixes; WP-20.2 CLI adversarial tests + error paths; WP-20.3 Blood Bank security hardening
  (field validation caps, API/mock alignment, `security_tests`); WP-20.4 migration parser hardening (hostile
  `sql_type`/`default_expr` refused as blocking); WP-20.5 zero-allocation observer scanner + backoff
  arithmetic + `docs/performance-audit.md`; WP-20.6 static audit `docs/code-audit.md` (33 findings);
  WP-20.7 CI actions pinned to SHAs + dependabot + `SECURITY.md`. Release **v0.12.0** (fixes applied for the
  scaffold `$` escape, strict `catalog_from_ddl`, doctor version, version-limit guard).
- **Wave 21** (26/12): remaining audit items — `diff` rename rewrites FK/index references, CLI exit code on
  stdout write failure, `generate` no-changes exit 0 (+test), `PG_URL` read through `std.sys.Env`,
  `ddl_take_kw` lookahead fix, atomic transfusion timestamp (`bloodbank.transfuse_at`) and `Content-Type`
  stripping in the hyper problem rewrite. Release **v0.12.1**.
- **Wave 22** (26/12): `ProblemKind.InvalidMigration` for `verify` file problems (contract change) — the last
  wave-20 audit item. Release **v0.12.2**.
- **Wave 23** (26/12): hyper-blood v0.5.0 unblocks 0.0.23 — `examples/bloodbank-hyper` joins the root
  workspace, nested 0.0.22 workspace and `vendor/` removed. Release **v0.12.3**.
- **Wave 24** (27/12): toolchain upgrade **Blood 0.0.23 → 0.0.25** (contract), lock refresh, aorte dep on its
  0.0.25 commit, version/doc sweep. Release **v0.13.0**.
- **Wave 25** (27/12): coag dogfooding — `pkg/clot.fuzz` (scaffold / diff / migration-file targets),
  CI gate + ratchet, `ledger/clot.jsonl`, README Fuzzing section; first campaign found and fixed the
  UTF-8 boundary trap in `attr_escape`. Release **v0.14.0**.
- **Wave 26** (27/12): cicatrix adapter (`pkg/clot.cicatrix`), external-consumer caps fix
  (`clot` and `clot.test` grant `.Clock, .Env, .Fs`), cookbook note on queries inside `sql.tx()`.
  Release **v0.15.0**.
- Next: real Vercel
  deployment of the Container build; prepared-statement reuse for repeated queries; coverage evaluation.

## 1. Swarm working principles

1. **Contract-first**: the signatures in `docs/contracts.md` (spec §4) are frozen at M0. An agent that wants to
   change them opens a "contract" PR (architect review) before coding. No agent modifies a signature
   in a file that is not in its ownership list.
2. **Vertical slices**: one WP = one end-to-end visible capability (derive + runtime + tests + golden + doc).
3. **Disjoint files**: each WP explicitly owns its files (table in §2). No shared file
   is edited by two agents; the files `contracts.md`, `entity.blood`, `migrate/catalog.blood`,
   `migrate/diff.blood`, `clot.cli/main.blood` are *single-writer*.
4. **PR = 1 WP, ≤ 400 lines excluding tests**; the PR message cites the WP and the gate.
5. **Local loop**: `blood check && blood lint pkg/clot && blood test pkg/clot -k <topic>` before pushing.
6. **Definition of Done** for a WP: code + tests + golden + up-to-date doc + spec gates G1–G10 green +
   zero untracked `todo`. No "I'll finish it later".
7. **No upstream fork**: any gap in spatter is first a patch proposed as an upstream PR with a
   local workaround in `pkg/clot/deps.blood`.

### File ownership map (frozen at M0)

| File | Owner |
|---|---|
| `pkg/clot/entity.blood`, `derive/entity.blood`, `stamp.blood` | WP-1.1 |
| `pkg/clot/relations.blood`, `derive/relations.blood` | WP-3.1 |
| `pkg/clot/migrate/catalog.blood`, `introspect_sqlite.blood` | WP-2.1 |
| `pkg/clot/migrate/diff.blood`, `props.blood` | WP-2.2 |
| `pkg/clot/migrate/files.blood`, `gen.blood`, `verify.blood` | WP-2.3 |
| `pkg/clot/migrate/introspect_pg.blood` | WP-4.1 |
| `pkg/clot.cli/main.blood` | WP-2.4 |
| `pkg/clot.cli/cmd_*.blood` | WP-2.4 / 2.5 |
| `pkg/clot.test/*` | WP-1.3 |
| `docs/contracts.md`, `docs/migrations.md`, `skills/clot/SKILL.md` | architect (M0) then WP-4.4 |
| `examples/*`, `bench/*`, `fuzz/*` | WP-4.3 / WP-4.5 |

---

## 2. Overview (dependencies)

```mermaid
flowchart LR
  subgraph M0[M0 · Contract · D0-D2]
    A0[scaffold + CI + contracts.md + empty goldens]
  end
  subgraph M1[M1 · Entity · D3-D8]
    A1[WP-1.1 Entity derive]
    A2[WP-1.2 runtime: stamp/version/soft/paginate]
    A3[WP-1.3 clot.test harness]
  end
  subgraph M2[M2 · Migrations · D5-D11]
    B1[WP-2.1 SQLite catalog]
    B2[WP-2.2 diff+plan+props]
    B3[WP-2.3 files/gen/verify]
    B4[WP-2.4 CLI]
  end
  subgraph M3[M3 · Relations · D8-D13]
    C1[WP-3.1 Relations derive + loaders]
    C2[WP-3.2 pagination + QueryBudget tests]
  end
  subgraph M4[M4 · Hardening · D12-D18]
    D1[WP-4.1 PG + shadow schema]
    D2[WP-4.2 observability + API docs]
    D3[WP-4.3 examples + bench]
    D4[WP-4.4 skill + llms.txt + README]
    D5[WP-4.5 fuzz + pbt + stress]
  end
  subgraph M5[M5 · Release · D19-D21]
    E1[tag v1.0.0 + changelog + release notes]
  end
  M0 --> M1
  M0 --> M2
  M1 --> M3
  M2 --> M4
  M3 --> M4
  M4 --> M5
```

---

## 3. M0 — Contract & foundations (D0–D2)

**Goal**: 6 agents can code in parallel without stepping on each other as early as D3.

| WP | Content | Output | Dep |
|---|---|---|---|
| **WP-0.1** scaffold | `pkg/clot/package.blood` (`caps: []`, spatter/sql deps), `pkg/clot.cli`, `pkg/clot.test`, `workspace.blood` (toolchain `0.0.21`), `.github/workflows/ci.yml` (check, lint, test), `Makefile`/scripts | `blood check` green on the shells | — |
| **WP-0.2** contracts | `docs/contracts.md` (copy of spec §4), `pkg/clot/entity.blood`: `Error`, `Page`, `With`, `Table`, `Plan`, `Step`, `Problem`, `ProblemKind`, `TableDef` (stubs), `entity.blood` attribute stubs `EntityAttrs` | file + `blood check` green | 0.1 |
| **WP-0.3** fixtures | 12 reference mini-schemas (1 table, 2 tables with FK, unique, default, nullable, rename hint, added column…) + expected `plan.json` goldens (empty at first, filled in M2) | versioned `fixtures/` | 0.2 |
| **WP-0.4** docs | `README.md` (vision + 3 examples), `skills/clot/SKILL.md` skeleton (8 headings), `docs/migrations.md` (policy) | files | 0.2 |

**M0 Gate**: `blood check` + `blood lint` + `blood test` green on the stubs; the spec and `docs/contracts.md` are
labelled `frozen` (any change = contract PR); 3 agents can work in parallel without file conflicts.
**Go/No-go**: if `@derive` on a struct that already derives spatter does not compile → switch design
(`@derive(spatter.x.Table, clot.Entity)` → `clot` with vendored spatter) **before** M1.

---

## 4. M1 — Core entity (D3–D8)

**Goal**: `User.create / find / patch / update / delete / upsert / page` on SQLite with timestamps, version,
soft-delete, proven by tests and `QueryBudget`.

| WP | Content | Files | Dep | Parallel with |
|---|---|---|---|---|
| **WP-1.1** `clot.Entity` derive | `@deriver(clot.derive_entity, attrs: clot.EntityAttrs, outputs: […], uses: […])`; emitting the 16 functions + `_in` variants; validations/refusals `{field, reason}`; `impl clot.TableDef`; the 3 flags (timestamps/version/soft_delete) | `derive/entity.blood` | M0 | 1.2, 1.3, 2.x |
| **WP-1.2** runtime | `clot.now_ms` (`std.sys.Clock.wall().ns / 1_000_000`); `clot.internal.opts_*` helpers used by generated code (no unspecified public API); `Conflict` semantics; `Page`; `upsert` excluded columns | `stamp.blood`, `entity.blood` (runtime parts) | 0.2 | 1.1, 1.3 |
| **WP-1.3** harness | `pkg/clot.test`: `install(tables: [clot.Table])`, `assert_queries(n, f)` (`sql.QueryBudget` wrapper), fixture builders | `pkg/clot.test/*` | 0.2 | 1.1 |
| **WP-1.4** entity tests | `*_tests.blood` CRUD/patch/upsert/page/version/soft/timestamps; error cases (`UniqueViolation`, `NotFound`, `Conflict`); query budget | `tests/*` | 1.1/1.2 | 2.x |
| **WP-1.5** API goldens | deriver refusal tests (`refusals/*`): every bad attribute combination must be refused with the right `field` | `tests/refusals_*` | 1.1 | — |

**M1 Gate**: G1/G2/G5/G6/G8 green; all CRUD scenarios of `examples/blog` pass in memory;
`rg "INSERT INTO|UPDATE |DELETE FROM" pkg/clot/derive pkg/clot/*.blood` → no hand-written SQL outside
helpers (everything goes through spatter); audit: no generated function fails with anything other than `sql.Error`
or `clot.Error`.

---

## 5. M2 — Migrations (D5–D11, starts as soon as M0 is frozen)

**Goal**: `clot plan|generate|migrate|check|verify|snapshot` working on SQLite, zero generated `DROP`/`RENAME`,
stable goldens, differential fuzz.

| WP | Content | Files | Dep | Parallel with |
|---|---|---|---|---|
| **WP-2.1** SQLite catalog | execute `create_sql` in `Memory`, introspect (`pragma table_info`, `foreign_key_list`, `index_list`, `sqlite_master`), sorted canonical `Catalog`, SHA-256 `hash` | `migrate/catalog.blood`, `introspect_sqlite.blood` | M0 | M1 |
| **WP-2.2** diff | `diff.blood`: §5.3 rules, `Plan`, `Problem`; `props.blood`: pure invariants (P1, P2, P5) testable with `pkg/verify` | `migrate/diff.blood`, `migrate/props.blood` | 2.1 | M1 |
| **WP-2.3** files | parse/write `NNNN_name.sql`, `-- clot: destructive` marker, `migrations.gen.blood` rendering, `verify_files` | `migrate/files.blood`, `gen.blood`, `verify.blood` | 2.2 | 2.4 |
| **WP-2.4** CLI | `clot.cli/main.blood` + `cmd_plan`, `cmd_migrate`, `cmd_check`; flags `--json`, `--db`, `--dir`, `--dry-run`, `--allow-destructive`, exit 0/1/2 | `clot.cli/cmd_plan.blood`, `cmd_migrate.blood`, `cmd_check.blood`, `main.blood` | 2.2 | 2.3 |
| **WP-2.5** CLI gen/verify/snapshot | `cmd_generate`, `cmd_verify`, `cmd_snapshot`, `cmd_doctor` | `clot.cli/cmd_generate.blood`, `cmd_verify.blood`, `cmd_doctor.blood` | 2.3 | 2.4 |
| **WP-2.6** fuzz | port of `bloodborm/fuzz/fuzz.py` to Golang? NO: rewritten in Blood (`fuzz/fuzz.blood`) — schema generator + comparison against the `sqlite3` CLI; nightly CI ≥ 3000 cases | `fuzz/*` | 2.2 | M4 |

**M2 Gate**: G3 (≥ 40 byte-identical goldens), G4 (no destructive keyword outside a marker), G9 (bench diff 3 tables
≤ 10 ms, 100 tables ≤ 40 ms), G7 (P1/P2/P5 green), exit codes tested, `schema.lock.json` stable over 3 runs.
**Go/No-go**: if `bsqlite` introspection lacks a PRAGMA → fallback to parsing `sqlite_master.sql` (documented,
limited to the SQLite dialect) before M4.

---

## 6. M3 — Relations (D8–D13)

**Goal**: `UserRels.load(users)` — 1 query per relation, never N+1, 4 kinds, chunking, `QueryBudget` proven.

| WP | Content | Files | Dep | Parallel with |
|---|---|---|---|---|
| **WP-3.1** derive + loaders | `@derive(clot.Relations)`; emitting `R.load(parents)`; 4 kinds; chunking by `D`; CRUOR-side sort + limit; `With<M, R>` | `derive/relations.blood`, `relations.blood` | M1 (entities) | 3.2, M2 |
| **WP-3.2** cost tests | `QueryBudget` per loader (0 / 1 / 2 queries), empty parents, 1000 parents, missing keys, deterministic order, M2M | `tests/relations_*` | 3.1 | M2 |
| **WP-3.3** loader pbt | `verify.property`: `len(With) == len(parents)`, equivalence with naive queries, M2M without duplicates | `tests/relations_pbt` | 3.1 | — |

**M3 Gate**: G6 green for all 4 kinds; no `sql.load_many*` needed; a non-regression test fails if
someone adds a per-parent query loop (budget).

---

## 7. M4 — Hardening & v1.0-rc (D12–D18)

**Goal**: ready for SQLite prod, PG dev-only, observability, docs, examples, bench.

| WP | Content | Files | Dep |
|---|---|---|---|
| **WP-4.1** Postgres | `introspect_pg.blood`, shadow schema (`CREATE SCHEMA …` + drop), parity tested on `sql.pg` behind a CI flag (`PG_URL`), unaudited warning everywhere | `migrate/introspect_pg.blood`, pg tests | M2 |
| **WP-4.2** observability & API | doc that the `sql.SlowLog`/`QueryBudget`/`Recorder` layers cover clot; `clot.Observer` option (Noop/Log) behind a feature (v1.1); finalized `docs/contracts.md` | `observability.md`, docs | M1/M3 |
| **WP-4.3** examples & bench | `examples/blog`, `examples/inventory`, `examples/ci`; `bench/` (diff 3/100 tables, CRUD, loader 1k) + results README | examples, bench | M2/M3 |
| **WP-4.4** agent DX | `skills/clot/SKILL.md` (8 recipes), `llms.txt`, final `README.md` (examples compiled as tests) | docs | M1–M3 |
| **WP-4.5** quality | full P1–P5 pbt (≥ 200 trials), stress (10k parents, 4 tasks, Busy), fuzz 3000 cases, `@budget` check, security review (identifiers, injection) | tests, `fuzz/` | M2/M3 |

**M4 Gate**: G1–G10 all green; `blood test pkg/clot pkg/clot.cli` < 60 s; zero lint warning;
bench within budget; doc reviewed; 1 "adversarial" review (an agent tries to generate a DROP via the diff and to
trigger an N+1 via a loader — both must be impossible/blocked).

---

## 8. M5 — v1.0 (D19–D21)

- Tag `v1.0.0`, CHANGELOG (Keep a Changelog), release notes.
- API freeze (`docs/contracts.md` = reference), compatibility policy (stable/experimental tiers).
- `blood pkg add github:…/clot@v1.0.0` documented; clean install test (clean clone, `blood pkg fetch`,
  `blood build clot.cli.main`).
- Issue tracker labelled `good-first-task` for 5 foxes.

**Release gate**: a "fresh" agent clones the repository, reads only `README.md` + `skills/clot/SKILL.md`,
and writes in < 30 min a CRUD app with a migration, relations and a test — without asking a question.

---

## 9. Post-v1 backlog (v1.1 / v2)

| Priority | Topic | Why |
|---|---|---|
| P0 | `clot introspect --db app.db > models.blood` (scaffold from an existing database) | brownfield adoption |
| P0 | `LATERAL`/window loaders for portable per-parent `limit` | exact SQL parity |
| P1 | `clot.Observer` service (Noop/Log/Metrics) | product observability |
| P1 | `clot verify-queries` (replay golden queries against a scratch DB, sqlc `verify` style) | anti-breaking-change CI |
| P1 | Blood data migrations (`migrations/*.blood` calling `sql.tx_write`) | data evolution |
| P2 | `clot explain <fn>` (SQL generated by a derived function) | agent DX |
| P2 | `sql.Row` support for refined types (contribution to `pkg/sql`) | `type Email = str where …` as a column |
| P2 | experimental MySQL | via spatter.mysql |
| P3 | multi-tenant (schema per tenant) | SaaS |

---

## 10. Go/no-go risks (per milestone)

| Milestone | Risk | Decision if red |
|---|---|---|
| M0 | double `@derive` on a spatter struct | vendor a minimal spatter layout in `pkg/clot` or upstream patch; freeze the design before M1 |
| M1 | `std.meta` quotas (budget) on emitting 16 fns × entity | decouple: `clot.Entity` emits the minimum (create/find/patch/delete); `clot.Timestamps`/`clot.SoftDelete` = separate derives, opt-in for the user |
| M2 | `bsqlite` does not answer introspection `PRAGMA`s | bounded parsing of `sqlite_master` SQL + supported DDL list |
| M3 | `@derive(clot.Relations)` cannot read the target type | fallback attribute `model: "Post"` + resolution by emitted identifier (same mechanism as `parent`) |
| M4 | unaudited PG crypto blocks prod | communicate "v1.0 = SQLite production; PG dev-only" from the README |
| M5 | zero adoption | success is measured by the gate's "fresh agent" test; otherwise focus docs/examples |

---

## 11. Estimates & staffing

| Milestone | Duration | Agents | Max parallel WPs |
|---|---|---|---|
| M0 | 2 d | 2 | 2 |
| M1 | 5 d | 4 | 4 |
| M2 | 6 d | 4 | 4 |
| M3 | 4 d | 3 | 3 |
| M4 | 5 d | 5 | 5 |
| M5 | 2 d | 1 | 1 |
| **Total** | **≈ 4 calendar weeks** | 6–8 | 5 |

Critical path: M0 → M1 → M3 → M4 → M5. M2 can start as soon as M0 and overlap M1.
Secondary critical path: `WP-2.1 catalog` → `WP-2.2 diff` → `WP-2.4 CLI`.
