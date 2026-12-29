# clot vs the ORM competition

Reproducible same-host comparison against [Ferrocrit](https://github.com/ssraavi/Ferrocrit)
(Blood 0.0.26, release, single-threaded SQLite Memory).

```sh
sh bench/rivals/run.sh
```

The harness copies [`rivals_probe_tests.blood`](../../bench/rivals/rivals_probe_tests.blood) into `bench/src` for the
run, then clones Ferrocrit at `cf51624deb782a80df9792151263c4489e06c1c8`, refreshes its lock for the
local Blood 0.0.26 toolchain (`BLOOD_TOOLCHAIN=local blood pkg update`) and runs
`blood run --release bench.micro.main`. The script removes both temporary files afterwards.
It needs `git`, `curl`-less network access to GitHub and Blood 0.0.26.

Host for the recorded run: Mac mini Apple M4, macOS `Darwin 25.6.0` arm64, load average ≈ 49
(shared host; treat p50 as indicative). Recorded 2026-12-28; **superseded, see the 2026-12-29 note below.**

| Operation | clot | spatter (pinned dependency) | Ferrocrit |
| --- | ---: | ---: | ---: |
| query build + compile (2 filters, order, limit) | 1.38 µs | 2.13 µs | 1.29 µs build + 1.27 µs compile |
| fetch 100 rows | 49.5 µs | — | 71.6 µs |
| get by PK | 4.25 µs (`bench/results.json` `crud.find`) | — | 3.83 µs |
| migration diff, 100 equal tables | 8.4 µs | 1 604 µs (spatter `main`, ad-hoc) | no schema diff (hand-written up/down migrations) |

Honest reading:

- **We win** query build + compile, 100-row fetch (1.45×), and migration diff by design (Ferrocrit
  has no schema diff or never-drop planner; clot's diff is ~2.5 µs p50 in `bench/results.json`).
- **We lose** single-row PK lookup by ~10–35% (4.25 µs vs 3.14–3.83 µs across two runs).
  Ferrocrit's private `ferro.sqlite` driver keeps 64 prepared statements per connection; clot uses
  the toolchain's `sql.sqlite`, which has no prepared-statement cache. That is the one feature worth
  stealing and the known-limit entry stays in `docs/STATUS.md` until `sql.sqlite` exposes `prepare`.
- `rvcas/spatter` is not a rival: it is the query builder clot already depends on (pinned
  `b8f8e0887ccedbe675e6743bdd0e703091c1d7c8`). Its newer `main` adds a migration diff that is slower
  and has no never-drop guarantees; clot keeps its own planner.

## 2026-12-29 reproducibility note

Ferrocrit `cf51624deb782a80df9792151263c4489e06c1c8` no longer compiles under Blood 0.0.26
(`[access] rejected view_escapes ... ferro.orm.QuerySet.create`), so a same-toolchain 0.0.26 ABBA is
not possible. The Perf Demon thread ran single loaded runs instead:

- clot @ 0.0.26, load1 40.67 → 28.67: query build+compile 2.87 µs, spatter build+compile 1.53 µs,
  diff_100 3.25 µs, fetch 100 rows 168.8 µs.
- Ferrocrit @ cf51624 on 0.0.25, load 20–25: queryset_build 411.9 ns, compile 292.8 ns,
  fetch 100 rows 20.06 µs, get_by_pk 775.3 ns — 3–5× faster than the 2026-12-28 table above, so
  those recorded Ferrocrit numbers are not reproducible and must not be published.

To produce a valid comparative claim, run both sides on 0.0.25 with 5-pair ABBA: clot at tag
`v0.15.0` (`4fe506b`) and Ferrocrit at `cf51624`. The harness is fine; the toolchain must match.

## ABBA result — both sides on Blood 0.0.25 (2026-12-29, Perf Demon)

A = clot tag `v0.15.0` (`4fe506b`), B = Ferrocrit `cf51624`, 5 ABBA blocks (9 usable A / 9 B samples),
load1 15.84 → 14.4 with a spike to 35 mid-run. Ratios only (absolute numbers need a quiet host):

| Operation | clot median | Ferrocrit median | Result |
| --- | ---: | ---: | --- |
| query build + compile | 1 453 ns | 216 + 197 = ~423 ns | **clot 3.44× slower** (per-pair 1.87–5.45×) |
| fetch 100 rows | 19 554 ns | 13 745 ns | **clot 1.52× slower** (per-pair 0.61–1.76×) |
| get by PK | pending probe (see below) | 555.5 ns | pending |
| migration diff, 100 equal tables | 2 489 ns | no schema diff | clot by design |

The pinned spatter dependency compiled the same query in 1 394 ns, so Ferrocrit's planner is the
cheapest of the three. The 2026-12-28 table above (clot ahead on build+compile and fetch) is
**superseded and must not be published**: its Ferrocrit numbers were 3–5× faster when the Perf Demon
re-ran on 0.0.25. Clot's real advantages are migration diff/never-drop planning, not raw builder speed.

A get-by-PK probe has been added to `bench/rivals/rivals_probe_tests.blood` for the next ABBA pass.
