# Security policy

## Supported versions

clot is pre-1.0 (0.x): only the latest tagged release on `main` receives security fixes.

## Threat model and guarantees

See [`docs/security.md`](docs/security.md) for the threat model, guarantees, and limits
(bound values, quoted identifiers, destructive SQL marker, scaffold escaping, observability).

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub's private vulnerability
reporting on this repository (Security tab → "Report a vulnerability"). Include the affected
version, a minimal reproduction, and the impact you observed.

## Out of scope

- PostgreSQL engine support is development-only: the toolchain's crypto/TLS code is not audited.
- SQL files and DDL passed to `clot migrate` / `create_sql` are executed as-is: reviewing them is
  the operator's responsibility.
