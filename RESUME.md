# RESUME — clot (2026-12-28 Paris pause)

- **Head**: `1fdeb74` (tag `v0.15.1`) — Blood 0.0.26 upgrade; this RESUME note is the tip of `main`.
- **Release**: `v0.15.1` = `1fdeb74` (Blood 0.0.26, tag pushed). Previous: `v0.15.0` = `4fe506b`.
- **CI**: last verified run `52298691109` on `8a50b67` was **success** (8/8 incl. halyard). The `halyard` job is now disabled (`if: false`) until Captain sends the prebuilt binary installer snippet; re-enable it then.
- **Repo standard (2026-12-28)**: README badges harmonized (ci · release · MIT OR Apache-2.0 · blood 0.0.25 · 328 tests · unsafe 0 · 10 gates), dual license files `LICENSE-MIT`/`LICENSE-APACHE`, `docs/STATUS.md` (renamed from `status.md`), `docs/CLAIMS.md` added, GitHub description + `blood-lang` topic set.
- **Bench**: `./bench/run.sh --release` green on this host; numbers recorded in `bench/results.json`, `docs/benchmarks.md` and the committed rival harness `bench/rivals/` (clot query build+compile 1.38 µs, fetch100 49.5 µs, Ferrocrit 1.29+1.27 µs, 71.6 µs; clot loses PK lookup 4.25 vs 3.83 µs due to Ferrocrit's prepared-statement cache).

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

Blood 0.0.26 upgrade: check/lint/docs green, 315/315 tests, coag bumped to v0.1.1. Parked until upstream 0.0.26-compatible: `pkg/clot.cicatrix`, `pkg/clot.aorte`, `examples/bloodbank-web`, `examples/bloodbank-hyper` (details `docs/STATUS.md`).
Post-restart wave: `blood check` ok, lint 0, docs ok, 315/315 tests (+dogfood = 328), differential fuzz 1000 cases 0 failures, ORM fuzz 3×300 0 failures, coag soak 50 000 execs 0 failures. No background jobs or long installs are running.
