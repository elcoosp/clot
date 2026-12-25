# bloodbank-bloody — Blood Bank API on bloodyapi

Spike that proves [bloodyapi](https://github.com/onurceri/bloodyapi) tag `v0.5.0` builds and serves
the Blood Bank API on this machine with Blood **0.0.23** (macOS arm64).

bloodyapi v0.5.0 declares Blood 0.0.19; no code changes were needed to compile and run it on 0.0.23.
The dependency is pinned by git tag, so `blood pkg update` always fetches the same revision.

## Layout

```
package.blood        deps: bloody (git v0.5.0), http/sql/sql.sqlite (.Blood)
src/main.blood       routes, layer, migrations (donors table), server entry `main`
src/donors.blood     Donor structs, DonorError (409/404), GET /health, GET/POST /donors
src/web.blood        plain http.App layer serving `web/index.html` on `/`
src/donors_tests.blood  in-memory SQLite tests through http.call (no socket)
web/index.html       placeholder for the shared BloodX bundle
```

## Commands

Run from the repository root unless noted (Blood 0.0.23 comes from `workspace.blood`):

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg update                          # refreshes package.lock (bloody v0.5.0 + .Blood 0.0.23)
blood check examples/bloodbank-bloody
blood lint examples/bloodbank-bloody
blood test examples/bloodbank-bloody
```

Serve it (from this folder so the default `WEB_DIR=web` resolves):

```sh
cd examples/bloodbank-bloody
PORT=8083 DATABASE=./bloodbank.db blood run bloodbank_bloody.main
```

Environment variables read by `main`:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | listen port (Bloody's `bloody.serve`) |
| `HOST` | `127.0.0.1` | `127.0.0.1` or `0.0.0.0` only |
| `DATABASE` | `bloodbank.db` | SQLite file; migrations run at start |
| `CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | comma-separated origins for `bloody.Cors` |
| `WEB_DIR` | `web` | folder holding `index.html` for the `/` route |

Smoke test:

```sh
curl -i http://127.0.0.1:8083/health
curl -i http://127.0.0.1:8083/donors
curl -i -X POST http://127.0.0.1:8083/donors \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","blood_group":"O-"}'
curl -s http://127.0.0.1:8083/openapi.json | head -c 400
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8083/docs
```

## What the spike verified

- `GET /health` → `200` JSON `"ok"`; `GET /donors` → `200` `{"items":[...],"next":null}`.
- `POST /donors` → `201` with the full `Donor` JSON; duplicate email → `409` problem+json
  `{"title":"Conflict","status":409,"code":"email_taken",...}`; missing field → `422` `bad_input`.
- Unknown SQL failures in `fails { sql.Error }` become `500` (reason logged to stderr); catch
  `sql.Error.UniqueViolation` to answer `409`.
- `bloody.Cors`: `OPTIONS /donors` preflight → `204` with `Access-Control-Allow-Origin` only for
  allowed origins; refusals carry the header too. Allowed request headers are fixed to
  `Authorization, Content-Type, Idempotency-Key`.
- `/openapi.json` and `/docs` are generated from the handler signatures.
- No built-in static file router: `src/web.blood` serves `web/index.html` from a plain `http.App`
  layer via `std.sys.Fs.read` + `http.Response.bytes`. That is enough for one SPA entry point;
  serve the asset bundle with a reverse proxy (Caddy/nginx) or extend the layer.
- `bloody.auth` and `bloody.once` are not wired yet. Add `bloody.once` (git tag `v0.5.0`, path
  `once`) and wrap the routes with `bloody.once.transact` as soon as a handler takes
  `_once: bloody.Once` (which itself requires a `bloody.CurrentUser`).

## Route plan for the shared Blood Bank model

Follow `AGENTS.md` from bloodyapi: structs derive `std.Json` (inputs) and `std.Json, sql.Row`
(rows); list endpoints return `bloody.Items<T>`; failures are `@derive(Copy, bloody.Error)` enums
with `@bloody.Error(status: ...)`. Handler names are the route: `get_donors_by_id` is
`GET /donors/{id}`.

| Method + path | Handler | Needs / fails | Notes |
|---|---|---|---|
| `GET /health` | `get_health` | Public | shipped |
| `GET /blood-groups` | `get_blood_groups` | Public | static list of the 8 groups |
| `GET /compatibility/{donor}/{recipient}` | `get_compatibility` | Public, 422 on unknown group | compatibility matrix |
| `GET /donors` | `get_donors` | Public, `bloody.Page` | shipped: soft-deleted excluded, `id > after` |
| `POST /donors` | `post_donors` | Public, `sql.Error.UniqueViolation` → 409 | shipped |
| `GET /donors/{id}` | `get_donors_by_id` | 404 `NoSuchDonor` | `deleted_at IS NULL` |
| `PATCH /donors/{id}` | `patch_donors_by_id` | 404 | update `name/phone/blood_group`; bump `version`, `updated_at` |
| `DELETE /donors/{id}` | `delete_donors_by_id` | 404 | soft delete: set `deleted_at`, `updated_at` |
| `GET /blood-units` | `get_blood_units` | Public, `bloody.Page`, filter query | `?blood_group=&component=&status=` |
| `POST /blood-units` | `post_blood_units` | 422 bad group/component, 409 duplicate code | FK `donor_id`; `collected_at`, `expires_at` |
| `GET /blood-units/{id}` | `get_blood_units_by_id` | 404 | |
| `PATCH /blood-units/{id}` | `patch_blood_units_by_id` | 409 `NotAvailable` | status transitions `available→reserved→transfused` |
| `GET /patients` | `get_patients` | Public, `bloody.Page` | soft-deleted excluded |
| `POST /patients` | `post_patients` | Public | |
| `GET /patients/{id}` | `get_patients_by_id` | 404 | |
| `PATCH /patients/{id}` | `patch_patients_by_id` | 404 | |
| `DELETE /patients/{id}` | `delete_patients_by_id` | 404 | soft delete |
| `GET /transfusions` | `get_transfusions` | Public, `bloody.Page` | optional `unit_id`/`patient_id` filter |
| `POST /transfusions` | `post_transfusions` | 409 `Incompatible`, 409 `UnitNotAvailable`, 404 `NoSuchUnit` | check compatibility + unit status, mark unit `transfused` in one transaction (`sql.tx`) |

Auth for the demo: keep read endpoints public and protect mutating endpoints later by taking
`user: bloody.CurrentUser` and providing `bloody.auth.SqlSessions` + `bloody.auth.routes(mut call)`
(accounts at `/users`, `/sessions`, Argon2id passwords). A simple API-key header would need a
plain `http.App` layer around the app (`bloody.Cors` is the model to copy).

## Data model mapping

`migrations()` currently creates `donors`:

```
donors(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
       blood_group TEXT NOT NULL, phone TEXT, last_donation_at INTEGER,
       created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
       version INTEGER NOT NULL DEFAULT 1, deleted_at INTEGER)
```

Add one migration per table after the current version `2` (`blood_units` with
`donor_id INTEGER NOT NULL REFERENCES donors(id)`, `patients`, `transfusions`), never edit a
migration that has run. Blood groups/components/statuses are plain `str` in JSON today; refine
them with a plain enum (`#derive(Copy, std.Json)`) once validation errors and OpenAPI enums are
needed — bloody's schema generator turns plain-name enums into `{"type":"string","enum":[...]}`.

## Limits

- bloodyapi is pre-alpha and its own README flags Blood crypto/TLS as unaudited; not production.
- Requests are handled one at a time; no built-in rate limiting or request logging.
- `bloody check` (the extra static audit) is a separate CLI built from the bloodyapi repo; not
  built or run here — `blood check` + `blood test` are the gates used in this spike.
- No auth enabled yet on this skeleton (donors endpoints are public).
