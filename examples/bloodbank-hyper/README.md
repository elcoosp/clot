# Blood Bank on hyper-blood

The Blood Bank JSON API on [hyper-blood](https://github.com/tunnckoCoreHQ/hyper-blood) `v0.4.0`,
backed by the shared data layer `bloodbank` and the clot ORM. It implements the API contract of
the shared BloodX frontend (`examples/bloodbank-web/README.md`, "API contract").

## Works on Blood 0.0.22 only

hyper-blood `v0.4.0` (commit `42c855e62950ea9d9e7e3f002bc53f50b1dc740f`) compiles on Blood
**0.0.22**, not **0.0.23**. Blood 0.0.23 moved HTML to the separate `html` package
(`http.HtmlBuf` is gone), and hyper-blood tracks that as
[issue #139](https://github.com/tunnckoCoreHQ/hyper-blood/issues/139).

This folder is therefore a **self-contained mini-workspace pinned to 0.0.22** and is not a
member of the root clot workspace (which stays on 0.0.23 and stays green):

- `workspace.blood` here sets `toolchain: "0.0.22"` and `members: [".", "vendor/..."]`.
- The root `workspace.blood` must **not** list `examples/bloodbank-hyper` as a member.

Blood refuses workspace members or `.Path` dependencies outside the checkout root (symlinks are
refused too), so the shared packages are copied under `vendor/`:

| Path | Source | Notes |
| --- | --- | --- |
| `vendor/bloodbank-shared` | `examples/bloodbank-shared` | library source, tests removed |
| `vendor/clot` | `pkg/clot` | library source, tests removed, batch paths in `package.blood` point at `vendor/clot/...` |
| `vendor/clot.test` | `pkg/clot.test` | test harness |

The library sources are unmodified and compile on 0.0.22 as-is. Only the vendored test files were
removed because `vendor/clot/disk_concurrency_tests.blood` uses closure syntax that 0.0.22
rejects; those tests are covered in the root workspace on 0.0.23. Keep these copies in sync with
`examples/bloodbank-shared`, `pkg/clot` and `pkg/clot.test`.

## Build, test and serve

Run every command from `examples/bloodbank-hyper` with the 0.0.22 toolchain:

```sh
export PATH="$HOME/.blood/toolchains/v0.0.22:$PATH"
# or: export BLOOD_TOOLCHAIN=0.0.22   (and keep the normal ~/.blood/bin on PATH)
blood toolchain install 0.0.22        # once per machine (already installed here)

blood pkg update                      # writes package.lock (hyper 0.4.0 + 17 deps)
blood check                           # ok: check
blood lint .                          # 0 findings for bloodbank_hyper
blood test .                          # 5 route tests, all pass

blood build bloodbank_hyper.main --dev -o /tmp/bloodbank-hyper-bin
DATABASE=/tmp/bloodbank-hyper.db PORT=18090 /tmp/bloodbank-hyper-bin serve
```

- `hyper.cli.run` starts a child process for `serve` (it restarts the server after a trap);
  add `--children 0` to run it in the current process.
- **`hyper.cli.run` reads the port from `--port` / `-p`, then the `PORT` environment variable,
  then the default (8080).** The command above was verified with `PORT=18090` and no `--port`.
- `DATABASE` selects the SQLite file (`bloodbank.db` in the current directory by default).
- Other CLI commands work offline: `routes`, `openapi`, `mcp`, `security` (prefix them with
  `DATABASE=/tmp/x.db` because `main` installs the schema before `hyper.cli.run`).

From the repository root, keep verifying the 0.0.23 workspace:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                           # root workspace, 0.0.23: ok
```

## Layout

```
workspace.blood      nested 0.0.22 workspace (this folder + vendor/)
package.blood        hyper (git v0.4.0), bloodbank, clot, sql, sql.sqlite; clot.test test dep
package.lock         lock for the nested workspace (0.0.22 stdlib refs)
src/main.blood       main: SQLite file, schema install, CORS config, hyper.cli.run
src/api.blood        @derive(hyper.Api) service, BloodBankLive layer, stock/transfusion helpers
src/models.blood     DTOs, request schemas, ApiError (hyper.Failure), ContractErrors plugin
src/api_tests.blood  hyper.testing route tests
vendor/              unmodified library copies of bloodbank-shared, clot, clot.test
```

## Routes and statuses

| Method | Path | Success | Failures |
| --- | --- | --- | --- |
| GET | `/health` | `200 {"status":"ok","service":"bloodbank-hyper"}` | |
| GET | `/donors` (`?blood_group=`) | `200 [Donor]` (alive only) | |
| POST | `/donors` `{name,email,blood_group,phone?}` | `201 Donor` | `409 email_taken`, `422 validation_failed` |
| GET | `/patients` | `200 [Patient]` (alive only) | |
| POST | `/patients` `{name,blood_group,hospital?}` | `201 Patient` | `422 validation_failed` |
| GET | `/units` (`?status=&blood_group=`) | `200 [BloodUnit]` | |
| POST | `/units` `{code,donor_id,blood_group,component,volume_ml,collected_at,expires_at}` | `201 BloodUnit` (starts `available`) | `409 code_taken`, `422 validation_failed` (unknown donor, group mismatch, bad component/expiry/volume) |
| GET | `/stock` | `200 [{blood_group,units,volume_ml}]` (8 groups, `available` and not expired) | |
| GET | `/expiring?days=7` | `200 [BloodUnit]`, soonest first (default 7, range 1..365) | `422 validation_failed` |
| GET | `/transfusions` (`?patient_id=&unit_id=`) | `200 [Transfusion]`, newest first (`transfused_at DESC, id DESC`) | |
| POST | `/transfusions` `{unit_id,patient_id,transfused_at?,notes?}` | `201 Transfusion`; marks the unit `transfused` | `404 not_found`, `409 unit_unavailable`/`unit_expired`, `422 incompatible`/`validation_failed` |

Shapes match the web contract: bare arrays, epoch-millisecond `i64` timestamps, `Option` fields
as `null`. DTOs mirror the shared entities (`Donor` with `version`/`deleted_at`, `Patient`
without `version` as in the frontend README, `Transfusion {id,unit_id,patient_id,transfused_at,notes}`).

Input schemas (`NewDonor`, `NewPatient`, `NewUnit`, `NewTransfusion`) derive `hyper.Schema`.
Required fields are `Option` in the schema so missing/blank values reach the layer and fail with
`422 validation_failed`; a wrong JSON type (for example `"volume_ml": "abc"`) or malformed JSON is
rejected earlier by hyper with `400 validation_failed` / `invalid_json`.

### Error bodies

hyper answers failures as RFC 9457 `application/problem+json` (`title`, `status`, `detail`,
`code`). The `ContractErrors` plugin rewrites those answers to the shared frontend contract:

```json
{"error":"A donor with this email already exists.","code":"email_taken","status":409}
```

`error` is `detail` (or `title` when `detail` is empty), and `code`/`status` keep the stable
hyper problem fields. The shared BloodX frontend reads `body.error` first, so both shapes work.

## CORS

`web_cors()` in `src/main.blood` allows the shared BloodX frontend origins:

- `http://127.0.0.1:18000`, `http://localhost:18000` (the static server in `bloodbank-web/README.md`)
- `http://127.0.0.1:5173`, `http://localhost:5173` (dev server)
- `http://127.0.0.1:8080`, `http://localhost:8080` (default API base)
- `http://127.0.0.1:18080`, `http://localhost:18080` (mock API port)

Preflight `OPTIONS` answers `204` with `Access-Control-Allow-Origin` for those origins and
`Vary: Origin` on every answer.

## SQLite: opened per request

The layer opens the SQLite file **per request** with `sql.sqlite.Open(db_path, .{})` (WAL,
`foreign_keys = ON`, `busy_ms = 5000`); `main` also opens it once at startup to run
`bloodbank.tables()` (`CREATE TABLE IF NOT EXISTS ...`).

Reason: Blood 0.0.22's `sql.Db` is a non-`shareable` service, while hyper's API layers implement
`shareable service hyper.App` and are called from parallel workers. The compiler rejects a
shareable layer with `needs { sql.Db }` ("mark sql.Db shareable too, or drop shareable"). The
supported escape is to provide `sql.sqlite.Open` inside each operation, so each request has its
own connection and no mutable state is shared across workers. The trade-off is one open/close per
request; for this demo's data size it is fine, and it matches the "opened per request" option in
the work package. Tests use a per-test SQLite file under the package folder so state persists
between `hyper.testing` requests in the same test.

The shared `bloodbank` functions do the work: `create_donor`, `list_donors`, `create_patient`,
`list_patients`, `create_unit`, `list_units`, `stock_by_group`, `expiring_within`, `transfuse`,
`compatible`. `/stock` needs the total volume per group as well as the count, so it queries
`bloodbank.BloodUnit` (the shared entity's public query API) once; `/transfusions` lists all
transfusions with `bloodbank.Transfusion` ordered newest first. `POST /transfusions` calls
`bloodbank.transfuse` (transaction, compatibility matrix, unit status), then patches
`transfused_at` when the client supplies it.

## Verified on this machine (macOS arm64, Blood 0.0.22)

```sh
$ blood pkg update
pkg: updated lockfile (17 change(s))
$ blood check
ok: check
$ blood test .
ok listed=0 picked=5 executed=5 passed=5 failed=0 skipped=0 refused=0
```

Real server run with `DATABASE=/tmp/bloodbank-hyper-live.db PORT=18090`:

```sh
$ curl -s http://127.0.0.1:18090/health
{"status":"ok","service":"bloodbank-hyper"}

$ curl -s -X OPTIONS http://127.0.0.1:18090/donors \
    -H 'Origin: http://127.0.0.1:18000' \
    -H 'Access-Control-Request-Method: POST' -i
HTTP/1.1 204 No Content
Access-Control-Allow-Origin: http://127.0.0.1:18000

$ curl -s -X POST http://127.0.0.1:18090/donors -H 'Content-Type: application/json' \
    -d '{"name":"Ada Lovelace","email":"ada@example.org","blood_group":"O-","phone":"+33 6 00 00 00 01"}'
201 {"id":1,"name":"Ada Lovelace","email":"ada@example.org","blood_group":"O-","phone":"+33 6 00 00 00 01","last_donation_at":null,"created_at":1798228238401,"updated_at":1798228238401,"version":0,"deleted_at":null}

$ curl -s -X POST http://127.0.0.1:18090/donors -H 'Content-Type: application/json' \
    -d '{"name":"Ada Clone","email":"ada@example.org","blood_group":"A+"}'
409 {"error":"A donor with this email already exists.","code":"email_taken","status":409}

$ curl -s 'http://127.0.0.1:18090/stock'
200 [{"blood_group":"A+","units":0,"volume_ml":0},...,{"blood_group":"O-","units":2,"volume_ml":650}]

$ curl -s -X POST http://127.0.0.1:18090/transfusions -H 'Content-Type: application/json' \
    -d '{"unit_id":3,"patient_id":2}'
422 {"error":"The unit and patient blood groups are incompatible.","code":"incompatible","status":422}

$ curl -s -X POST http://127.0.0.1:18090/transfusions -H 'Content-Type: application/json' \
    -d '{"unit_id":3,"patient_id":1,"transfused_at":1700000000000,"notes":"round two"}'
201 {"id":2,"unit_id":3,"patient_id":1,"transfused_at":1700000000000,"notes":"round two"}

$ curl -s http://127.0.0.1:18090/transfusions
200 [{"id":1,"unit_id":2,"patient_id":2,"transfused_at":1798228239004,"notes":null},{"id":2,"unit_id":3,"patient_id":1,"transfused_at":1700000000000,"notes":"round two"}]
```

`bloodbank-hyper-bin routes` lists all 11 operations; `openapi` prints OpenAPI 3.1.

## Re-enabling on Blood 0.0.23

When hyper-blood ships a tag that compiles on 0.0.23 (issue #139 fixed):

1. Change the `hyper` tag in `package.blood` and add the package to the root `workspace.blood`
   members with hyper's grants (see the root grant block: `hyper`, `hyper http schedule`,
   `hyper tls`, `hyper http tls.io`); drop the nested workspace and `vendor/`.
2. `blood pkg update`, `blood check`, `blood test`.

Until then this folder must stay outside the root workspace so `blood check` on 0.0.23 remains
green.
