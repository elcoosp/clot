# Contributing to clot

> For humans and agents alike. The law is [`docs/spec.md`](spec.md), the frozen signatures
> [`docs/contracts.md`](contracts.md), the current state [`docs/STATUS.md`](STATUS.md) and the WPs
> [`docs/roadmap.md`](roadmap.md). Code overview: [`docs/architecture.md`](architecture.md).

## 1. Prerequisites and commands

Blood toolchain **0.0.30**, pinned in `workspace.blood` (gate G10). Do not change the version without
a "contract" PR.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
blood check                                                     # types + ownership, whole workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench   # 0 findings expected
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory   # suite (excluding bench)
```

Installing Blood if needed (pinned ref and version must match `workspace.blood`):
`curl -fsSLO https://github.com/anomalyco/blood/raw/v0.0.30/tools/install/install.sh && sh install.sh --version 0.0.30`
then check with `blood --version` (expects `blood 0.0.30`).

Helper scripts (all run by CI or usable locally):

```sh
sh tools/check_refusals.sh       # compile-fail harness refusals/ (11 cases + control)
./bench/run.sh                   # release bench -> bench/results.json
./bench/run.sh --dev             # dev bench
./fuzz/run.sh                    # convergence fuzz (24 seeds, ~46 s in dev)
```

CI: `.github/workflows/ci.yml` — all jobs are blocking:

| Job | Command | Timeout |
|---|---|---|
| `check` | `blood check` + `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench` | 10 min |
| `test` | `blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory` (bench has its own job) | 20 min |
| `pbt` | `blood test pkg/clot -k "P-"` then `blood test pkg/clot -k convergence` | 15 min |
| `refusals` | `sh tools/check_refusals.sh` (compile-fail `refusals/*`, 11 cases + control) | 10 min |
| `pg` | `postgres:18-alpine` service, `PG_URL` on `127.0.0.1:5432`, `blood test pkg/clot -k "pg integration"` | 10 min |
| `bench` | `./bench/run.sh --quick` (20 iterations) | 10 min |
| `docs` | `sh tools/check_docs.sh` (stale API patterns + cited paths) | 5 min |
| `fuzz` | `python3 fuzz/differential.py --cases 500 --seed 1` + `python3 fuzz/orm_differential.py --steps 300 --seed 1,2,3` | 15 min |
| `halyard` | `halyard plan --format json` (dogfood plan, uploaded artifact) | 10 min |

Every job starts with `actions/checkout` pinned to a full commit SHA (`v7` tag in a trailing comment),
with `persist-credentials: false` so the workflow token is not left in `.git/config`. The Blood install
step downloads the installer from the pinned `v0.0.30` tag, installs with `--version 0.0.30`, and is
followed by a `Verify Blood version` step that parses `toolchain` from `workspace.blood` and asserts
`blood --version` reports it. The jobs that
run Blood then call `blood pkg fetch` right after installing the toolchain: on a fresh runner the package
provenance receipts are not cached yet, and `blood pkg fetch --frozen` fails in that state
(`missing or invalid package provenance receipt`). The `check` job then runs `blood pkg lock --frozen`
and `git diff --exit-code -- package.lock` so lockfile drift fails the build once receipts exist.
`.github/workflows/clot.yml` covers the `examples/ci` example (job `migrate-check`, 15 min timeout).
`.github/workflows/bench.yml` is informational and non-blocking (no `push`/`pull_request` trigger): it
runs the full release bench (`./bench/run.sh`, 200 iterations) on `workflow_dispatch` and weekly
(Monday 04:17 UTC), and uploads `bench/results.json` as the `bench-results` artifact
(`actions/upload-artifact` pinned to a full commit SHA, `v7` tag in a trailing comment). All three
workflows share the same Blood install snippet.

All three workflows declare `permissions: contents: read` at the top level (least privilege) and a
`concurrency` group keyed on workflow + ref. `ci.yml` and `clot.yml` cancel superseded runs on pull
requests and non-`main` branches (never on `main` or tags); `bench.yml` keeps runs serialized
(`cancel-in-progress: false`). On failure, the `test`, `pg` and `bench` jobs of `ci.yml` upload their
step output (`test-output.log`, `pg-test-output.log`, `bench-output.log` + `bench/results.json`) as
artifacts via `actions/upload-artifact` (pinned SHA). No `run:` step interpolates `${{ … }}` values
(only `github.workflow` / `github.ref` in `concurrency`); untrusted input would be passed through `env:`.

Supply chain: `.github/dependabot.yml` opens a weekly grouped PR for the `github-actions` ecosystem so
the pinned SHAs are refreshed (the trailing `# vN` comment tells Dependabot which tag the SHA
corresponds to). The Blood installer is the one mutable reference: it is fetched from the moving
`v0.0.30` tag URL (not a SHA) because the toolchain pin is a contract (G10) and the tag is the
documented install entry point; `Verify Blood version` catches a mismatched install. The `pg` job uses
a throwaway local `postgres:18-alpine` service with a fixed dev password; no repository or
environment secret is read by any workflow, so workflow logs contain no secret material.

`examples/bloodbank-hyper` is parked out of the root workspace: hyper-blood v0.9.0 cannot satisfy
Blood 0.0.30's shareable-service wiring for its SQLite-backed API yet (see `docs/STATUS.md`).

## 2. Development loop

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint pkg/clot pkg/clot.cli pkg/clot.test
blood test pkg/clot -k "<pattern>"        # targeted iteration on a test name
```

- `-k` accepts a pattern, **not** alternation (`P-|convergence` does not work: run it twice).
- DB tests: `provide { std.sys.Clock.Fixed, sql.sqlite.Memory }`; query budget:
  `provide { sql.QueryBudget(N) }` + `clot.test.assert_queries(N)`.
- CLI tests: `provide { std.sys.Clock.Fixed, std.sys.MemFs, std.sys.Stdio.Capture }`.
- New tests: sibling `*_tests.blood` of the tested file, in the package.
- Derive refusal: add a case in `refusals/<case>/main.blood` with `/// expect: <pattern>`
  (a `rejected derive_attr` diagnostic is required), then `sh tools/check_refusals.sh`.

## 3. The 10 gates (spec §7)

| Gate | Requirement | Where it is verified |
|---|---|---|
| G1 | `blood check` + `blood lint pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory bench` zero findings | CI job `check` |
| G2 | `blood test` green on `pkg/clot pkg/clot.cli pkg/clot.test examples/blog examples/inventory` (+ `bench`) | CI jobs `test` and `bench` |
| G3 | Migration goldens (≥ 40 scenarios) byte-for-byte identical | `fixtures/` (50 scenarios) + `pkg/clot.cli/fixtures_tests.blood` (`sh fixtures/regen.sh` regenerates) + `migrate/diff_tests`, `files_tests` |
| G4 | No `DROP`/`RENAME`/`TRUNCATE`/`DELETE` in generated SQL outside the marker | `migrate/diff_tests`, `props_tests`, `cli_tests`, `verify` |
| G5 | `rg "sql\.internal\." pkg/clot` = 0 | review / CI |
| G6 | One `QueryBudget` test per loader (1 req/relation, 2 for M2M, 0 if `parents` empty) | `derive/relations_tests`, `pbt_tests` |
| G7 | `pkg/verify.property` properties green | `blood test pkg/clot -k P-` (job `pbt`, blocking) |
| G8 | README examples compiled as tests | `examples/blog`, `examples/inventory`, `bench` |
| G9 | Bench: diff 3 tables ≤ 10 ms; 100 tables ≤ 40 ms | CI job `bench` (`./bench/run.sh --quick`) + guards in `bench_tests` |
| G10 | Toolchain `0.0.30` pinned | `workspace.blood` |

A WP is Done only if G1, G2, G4, G5 and the added tests are green; explicitly report any
unverified gate. CI runs the real PostgreSQL test (`pg integration`) in the `pg` job
with a `postgres:18-alpine` service; locally, that test remains a no-op without `PG_URL`.

## 4. File ownership map

Source: `docs/roadmap.md` §1 (frozen at M0). Edit only the files of your WP; a file outside the
list must be requested through the parent WP.

| File | Owner |
|---|---|
| `pkg/clot/entity.blood`, `derive/entity.blood`, `stamp.blood` | WP-1.1 |
| `pkg/clot/relations.blood`, `derive/relations.blood` | WP-3.1 |
| `pkg/clot/derive/soft_delete.blood` | WP-5.4 |
| `pkg/clot/migrate/catalog.blood`, `introspect_sqlite.blood`, `parse_sqlite_ddl.blood` | WP-2.1 / WP-7.1 |
| `pkg/clot/migrate/diff.blood`, `props.blood` | WP-2.2 |
| `pkg/clot/migrate/files.blood`, `gen.blood`, `verify.blood` | WP-2.3 |
| `pkg/clot/migrate/introspect_pg.blood` | WP-4.1 |
| `pkg/clot/migrate/scaffold.blood` | WP-6.1 |
| `pkg/clot.cli/main.blood` | WP-2.4 |
| `pkg/clot.cli/cmd_*.blood` | WP-2.4 / 2.5 / 2.6 / 6.1 |
| `pkg/clot.test/*` | WP-1.3 |
| `docs/contracts.md`, `docs/migrations.md`, `skills/clot/SKILL.md` | architect (M0) then WP-4.4 |
| `examples/*`, `bench/*`, `fuzz/*` | WP-4.3 / WP-4.5 |
| `docs/architecture.md`, `docs/contributing.md`, `AGENTS.md` | WP-8.2 |

*Single-writer* files: `docs/contracts.md`, `pkg/clot/entity.blood`,
`pkg/clot/migrate/catalog.blood`, `pkg/clot/migrate/diff.blood`, `pkg/clot.cli/main.blood`.

## 5. "Contract" PR process

A signature in `docs/contracts.md` (or `docs/spec.md` §4) is frozen. To change it:

1. Open a dedicated PR titled `contract: …` before any code.
2. In it, change `docs/contracts.md` (and `docs/spec.md` §4 if the spec is affected), dating the
   revision and explaining the constraint (e.g. toolchain 0.0.21).
3. Update the impacted tests/goldens in the same PR and list the dependent WPs.
4. After architect review and merge, code the WP against the new surface.

Ordinary PR rules: 1 PR = 1 WP, ≤ 400 lines excluding tests, the message cites the WP and the verified
gate. No untracked `todo`: a gap = `fail clot.Error.Usage` or an issue in the report.

## 6. Adding a `@derive` output

Derivers are compile-time functions (`std.meta`) declared with `@deriver(...)` on a trait
in `pkg/clot/entity.blood` and implemented in `pkg/clot/derive/*.blood`.

1. Add the output to the `outputs:` list of the relevant `@deriver` and any runtime symbol in `uses:`.
2. Write the runtime helper in `pkg/clot/entity.blood` (namespace `clot.internal.*`) or
   `pkg/clot/relations.blood` depending on the topic.
3. Emit the function in `derive/<file>.blood` (`build_*_plan` + `std.meta.Item.Fn`), respecting the
   `needs` (`sql.Db`, `std.sys.Clock` if timestamps) and `fails` (`sql.Error`,
   `clot.Error` if CAS).
4. Add validation/refusal (`std.meta.Refused { field, reason }`) if the attribute can be invalid.
5. Test in the sibling `*_tests.blood`, complete `docs/contracts.md` (contract PR) and, if it is
   a refusal, `refusals/`.

Known pitfalls (toolchain 0.0.21):

- **Static outputs**: `outputs` only accepts fixed names (`{T}.create`, `{T}.ClotNew`…) —
  no dynamic name like `find_by_<field>`. Hence `ClotNew`/`ClotPatch` instead of `T.New`/`T.Patch`.
- **Unreadable dialect**: the deriver does not know the dialect of `T.table()`; emitted helpers
  target SQLite (`spatter.sqlite.Sqlite`). Do not claim to generate PostgreSQL in a deriver.
- **spatter collision**: spatter already emits `T.update()`/`T.delete()` — clot emits `save`/`destroy`.
- **Quirk 2 `main` / bloodborm**: a package that contains a `main` and imports `sql.sqlite` at the
  same time as another `main` fails (`unsupported generics`). The CLI is therefore a separate package
  (`pkg/clot.cli`) and the app carries `main()`; never merge CLI and entities into one package.
- **`std.meta` does not name another derive's companion types**: go through clot mirrors or
  through traits (`spatter.InsertRow`, `spatter.PatchRow`).
- **Deriver budget**: `@budget(max_steps: …)` on the deriver function; overly greedy emission must be
  split.

## 7. Structuring a WP for an agent

Always in a separate worktree (do not edit the main checkout while another WP is running):

```sh
git -C /Users/adm/Documents/Repos/clot worktree add ~/.capy/worktrees/w8-<slug> -b w8-<slug> main
cd ~/.capy/worktrees/w8-<slug>
```

1. Read `AGENTS.md`, `docs/STATUS.md`, `docs/contracts.md`, the WP section in `docs/roadmap.md`
   and the relevant code/tests.
2. Edit **only** the WP files. Never commit `.blood/` (already ignored).
3. Verify: `blood check`, `blood lint` on the touched packages (0 findings), `blood test` on those
   packages (and `examples/blog`/`bench` if impacted).
4. Commit on the branch (`git add -A && git commit`), without push or merge; leave it to the parent
   to open the PR.
5. Report: WP, modified files, commands run + results, gaps/limits, commit SHA.

## 8. Toolchain pitfalls

- **bsqlite 0.0.21 does not accept table-valued pragma functions** (`pragma_table_info(...)`,
  `pragma_index_list(...)`): introspection goes through classic `PRAGMA` (one query per
  metadata item) and DDLs are executed in a single `exec_script`. Do not try to group the
  PRAGMAs; `model_catalog_direct` (DDL parser) bypasses replay when possible.
- **`blood lint`**: zero findings required on `pkg/clot pkg/clot.cli pkg/clot.test`; `blood lint --fix`
  exists. Recurring advice: unnecessary clones, `Copy` drift, `for` loops without `else`, internal
  variable names too close. Fix the code, never disable a lint.
- **`-k` without alternation**: one expression per invocation (hence two CI steps for `P-` and
  `convergence`).
- **Test capabilities**: `pkg/clot` does not have `.Scheduler` in `test_caps` → concurrency tests
  use `std.tasks.Tasks.Deterministic`, not `PoolTasks`.
- **PostgreSQL**: `pg integration` is a no-op without `PG_URL`; in CI it runs against the
  `postgres:18-alpine` service of the `pg` job (local Docker recipe in `docs/STATUS.md`). `sql.pg`/`pg`
  inherit unaudited crypto → dev-only.
- **Blood syntax**: `//`/`///` only, no trailing `;` on statements, no `import` (full paths),
  `needs { … } fails { … }`, explicit `.clone()` (`view str` → `.to_owned()`), `move` on
  consumed parameters.
- **Slow tests**: `convergence_tests` ≈ 46 s in dev; do not include it in a broad `-k` loop.
- **`.blood/`** is a local cache: ignored by git, never add or commit it.
