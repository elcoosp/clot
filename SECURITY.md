# Security policy

## Supported versions

clot is pre-1.0 (0.x): only the latest tagged release on `main` receives security fixes. Older
tags and branches are unsupported. The toolchain version is pinned in `workspace.blood` (currently
Blood `0.0.23`); fixes ship against that pin.

## Scope

In scope:

- `pkg/clot` (ORM runtime, `clot.migrate`, derivers, `int_to_str` / introspection helpers);
- `pkg/clot.cli` (CLI library and commands);
- the `clot.migrate.scaffold_sqlite` scaffold code generator;
- the repository's own tooling: `.github/workflows/*`, `tools/*.sh`, `bench/run.sh`, `fuzz/run.sh`.

See [`docs/security.md`](docs/security.md) for the threat model, guarantees, and accepted limits
(bound values, quoted identifiers, destructive SQL marker, scaffold escaping, observability layers,
CLI output escaping).

## Reporting a vulnerability

Please do not open a public issue, discuss the bug in a pull request, or post it on social media.

Use GitHub's **private vulnerability reporting** on this repository: *Security* tab → *Report a
vulnerability*. This opens a private advisory visible only to the maintainers.

Include, when you can:

- the affected version or commit (and the Blood toolchain version);
- a minimal reproduction: model/migration input, generated SQL or CLI invocation, observed output;
- the impact you observed (data leak, SQL injection, code injection through a scaffold, CI
  privilege escalation, …);
- any suggested fix or mitigation.

Process: a maintainer acknowledges the report privately, triages it, and keeps the advisory
updated with a fix plan and a disclosure timeline. Please keep details private until a fixed
release is published and the advisory is made public; credited reporters are mentioned unless they
prefer otherwise.

## Out of scope

- **PostgreSQL support is development-only**: the `sql.pg` / `pg` stack inherits the toolchain's
  unaudited crypto and TLS code. The `pg` CI job exercises a throwaway local `postgres:18-alpine`
  service; do not run it against data you care about.
- **`examples/bloodbank-hyper`** is a standalone demo pinned to Blood `0.0.22` with a vendored,
  unmodified copy of `clot` and `bloodbank-shared`. It is not a workspace member, is not built or
  tested in CI, and is not supported; report findings in it only if they also affect the root
  workspace on `0.0.23`.
- SQL files and DDL passed to `clot migrate` / `create_sql` are executed as-is: reviewing them is
  the operator's responsibility.
- Vulnerabilities in third-party dependencies (`sql`, `spatter`, `bsqlite`, `hyper`, …) should be
  reported to the upstream project; we will pick up fixes through the package lock.
- Missing hardening that is already listed as an accepted limitation in `docs/security.md`
  (no encryption at rest, no authentication/authorization, local path handling of `--db` / `--dir`).

## Supply chain

CI actions are pinned to full commit SHAs (tag in a trailing comment) and refreshed by
`.github/dependabot.yml`. Workflows run with `permissions: contents: read`, no workflow reads a
repository secret, and `run:` scripts do not interpolate `${{ … }}` expressions. The Blood
installer is fetched from the mutable `v0.0.23` tag URL because the toolchain pin is a contract;
a `Verify Blood version` step fails the job if the installed toolchain differs from
`workspace.blood`.
