# RESUME — clot (2026-12-28 Paris pause)

- **Head at pause**: `27c824b` (`docs: harmonize README badges, dual license, claims ledger and status name`) plus this note.
- **Release**: `v0.15.0` = `4fe506b` (tag pushed). `main` has since moved through `dd15be2` → `6fda58b` → `8a50b67`.
- **CI**: last verified run `52298691109` on `8a50b67` was **success** (8/8 incl. halyard). The `halyard` job is now disabled (`if: false`) until Captain sends the prebuilt binary installer snippet; re-enable it then.
- **Repo standard (2026-12-28)**: README badges harmonized (ci · release · MIT OR Apache-2.0 · blood 0.0.25 · 328 tests · unsafe 0 · 10 gates), dual license files `LICENSE-MIT`/`LICENSE-APACHE`, `docs/STATUS.md` (renamed from `status.md`), `docs/CLAIMS.md` added, GitHub description + `blood-lang` topic set.
- **Bench**: `./bench/run.sh --release` green on this host; numbers recorded in `bench/results.json` and `docs/benchmarks.md` (latest p50: find 4.25 µs, patch 6.54 µs, page25 10.1 µs, diff_100 2.46 µs, plan_blog 14.7 µs).

## Done since v0.15.0
- README brought to `v0.15.0` (version, 328 workspace tests); dogfood section removed per Louis.
- Read-only `halyard` CI job added to `.github/workflows/ci.yml` (non-blocking `continue-on-error`), builds `elcoosp/halyard` branch `feat/blood-ecosystem` and runs `halyard plan --format json`; artifact `halyard-plan` uploaded. Verified green on GitHub and locally: exit 0, `releases: []`, all packages `no_changes`, `bloodbank-deploy` skipped `no_version`.
- Competitor review (local only, clones in `/tmp/clot-rivals`, not committed): rvcas/spatter is already our query dependency; Ferrocrit compared on query build/compile, PK lookup, fetch 100 rows, migration diff. Details in thread report; bottom line: clot wins migration diff (~650× vs spatter main) and fetch 100 rows, Ferrocrit only wins PK lookup by 1.35× via its private prepared-statement-cache SQLite driver.

## Next steps when the Mac is back
1. `export PATH="$HOME/.blood/bin:$PATH" && blood check && blood lint pkg/clot pkg/clot.cli pkg/clot.test pkg/clot.fuzz pkg/clot.cicatrix && sh tools/check_docs.sh` (all three green after the 2026-12-28 restart; `blood test examples/blog` 7/7).
2. Optional: adopt `aorte` for `pkg/clot.cli` arg parsing (keep `clot.cli.run(tables, argv) -> u8`, exit codes 0/1/2).
3. Optional perf: add a prepared-statement cache backend (Ferrocrit-style) if `sql.sqlite` exposes it; otherwise document the limit.
4. Optional roadmap items: real Vercel deploy, prepared-statement reuse, coverage evaluation (`docs/roadmap.md` "Next").
5. Scratch cleanup: `rm -rf /tmp/clot-rivals` (halyard is installed in `~/.cargo/bin/halyard`).

No background jobs or long installs are running.
