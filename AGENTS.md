# AGENTS.md — clot

## Quick map

- [`docs/architecture.md`](docs/architecture.md) — layers, invariants, module map, ADRs, extension points.
- [`docs/contributing.md`](docs/contributing.md) — dev loop, 10 gates, ownership, PR contract, adding a derive, toolchain pitfalls.
- [`docs/spec.md`](docs/spec.md) · [`docs/contracts.md`](docs/contracts.md) · [`docs/roadmap.md`](docs/roadmap.md) · [`docs/status.md`](docs/status.md).
- [`docs/usage.md`](docs/usage.md) · [`docs/cookbook.md`](docs/cookbook.md) · [`skills/clot/SKILL.md`](skills/clot/SKILL.md).

The 5 useful commands:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                                                      # type + ownership, whole workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test                   # 0 findings
blood test pkg/clot -k "<pattern>"                               # targeted tests
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench   # full suite
sh tools/check_refusals.sh                                       # derive refusals (compile-fail)
```

## Commands

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                                                     # type + ownership, whole workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test                  # lint, zero warnings
blood test pkg/clot -k "<pattern>"                              # targeted tests
blood test pkg/clot pkg/clot.cli pkg/clot.test                  # full suite
blood run clot.cli.main -- <args>                               # CLI (when it exists)
```

Toolchain: Blood **0.0.23** (pinned in `workspace.blood`). `blood` installs via
`curl -fsSLO https://github.com/anomalyco/blood/raw/v0.0.23/tools/install/install.sh && sh install.sh --version 0.0.23`.
Do not change the toolchain version without a "contract" PR.

## Reading order (before coding)

1. `docs/spec.md` — the law: API, semantics, invariants, gates.
2. `docs/contracts.md` — frozen signatures.
3. `docs/roadmap.md` — your WP, its files, its dependencies, its gate.
4. `docs/migrations.md` — migration policy.
5. `skills/clot/SKILL.md` — recipes.

## Non-negotiable rules

- **Only edit files in your work package** (ownership map in `docs/roadmap.md` §1).
  A contract change is a "contract" PR, not a wild edit.
- **Use only the public API** of `spatter` and `sql`: never `sql.internal.*`, never `spatter.internal.*`
  outside what is `pub`. `rg '\.internal\.' pkg/clot` must stay clean.
- **No `DROP`, `RENAME`, `TRUNCATE`, `DELETE` generated** by `generate`/`plan` without an explicit marker.
- **No hand-written SQL** when spatter produces it: `spatter.select/insert/update/delete`.
- Blood: `//` and `///` only, no `;`, `fn f(x: T) -> U needs { S } fails { E }`, no imports
  (full paths `spatter.select`, `sql.Db`, `clot.Error`).
- Base errors: `fails { sql.Error }` as-is, never wrapped.
- Explicit `.clone()`, no view leak (`view str` → `.to_owned()`), `move` params when consuming them.
- Tests in `*_tests.blood`; `provide { std.sys.Clock.Fixed, sql.sqlite.Memory }` for DB tests.
- Zero un-tracked `todo`: a gap is a `fail clot.Error.Usage` or an issue in the final report.

## Code conventions

- `namespace clot` / `namespace clot.migrate` / `namespace clot.cli`.
- `pub` on everything exported, `priv` on helpers.
- Array bounds: `u64`, indexes `0u64..n`, suffixed literals (`0i64`, `1u64`) as in `pkg/sql`.
- One file = one namespace = one topic; ≤ 400 lines outside tests per PR.

## Definition of Done (each WP)

- `blood check` green, `blood lint` zero warnings, `blood test` green on your files.
- Tests added (unit + in-memory SQLite integration when there is SQL).
- Goldens / refusal tests updated where relevant.
- Final report: WP, files touched, commands run + result, gaps/limits, commit SHA.
