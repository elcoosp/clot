# bloodbank-bloody — Blood Bank API on bloodyapi

Complete Blood Bank JSON API served by [bloodyapi](https://github.com/onurceri/bloodyapi) tag
`v0.5.0` on Blood **0.0.23**, backed by the shared `bloodbank` data layer
(`examples/bloodbank-shared`) and serving the shared BloodX frontend
(`examples/bloodbank-web`).

bloodyapi v0.5.0 declares Blood 0.0.19; no code changes were needed to compile and run it on
0.0.23. The dependency is pinned by git tag, so `blood pkg update` always fetches the same
revision.

## Layout

```
package.blood                  deps: bloody (git v0.5.0), bloodbank (workspace), http/sql/sql.sqlite
src/main.blood                 routes, schema setup (bloodbank.tables()), server entry `main`
src/types.blood                ApiError (HTTP statuses), JSON DTOs, entity→DTO conversions
src/donors.blood               GET /health, GET/POST /donors
src/patients.blood             GET/POST /patients
src/units.blood                GET/POST /units, GET /stock, GET /expiring
src/transfusions.blood         GET/POST /transfusions
src/web.blood                  StaticFiles layer: `/` and `/assets/{name}` from WEB_DIR
src/guard.blood                Guard layer: `Content-Type: application/json` on writes (415) + nosniff
src/donors_tests.blood         health, donors, patients, CORS preflight (in-memory SQLite)
src/api_tests.blood            units, stock, expiring, transfusions happy + refusal paths
src/security_tests.blood       adversarial input, limits, CORS, guard and static traversal tests
web/index.html                 placeholder served when WEB_DIR has no bundle
```

## Commands

Run from the repository root unless noted (Blood 0.0.23 comes from `workspace.blood`):

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch                           # once, if a package receipt error appears
blood check                               # whole workspace
blood lint examples/bloodbank-bloody      # 0 findings
blood test examples/bloodbank-bloody      # in-memory SQLite through http.call
```

Serve it (from this folder so the defaults resolve):

```sh
cd examples/bloodbank-bloody
PORT=8083 DATABASE=./bloodbank.db blood run bloodbank_bloody.main
```

Environment variables read by `main`:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | listen port (bloody's `bloody.serve`) |
| `HOST` | `127.0.0.1` | `127.0.0.1` or `0.0.0.0` only |
| `DATABASE` | `bloodbank.db` | SQLite file, relative to the working directory; the shared `bloodbank.tables()` DDL runs at start (`CREATE TABLE IF NOT EXISTS`) |
| `CORS_ORIGINS` | `*` | comma-separated allowed origins for `bloody.Cors`; `*` allows any origin (local dev) |
| `WEB_DIR` | `../bloodbank-web/dist` | folder holding the built frontend `index.html` and optional `assets/` |

No migrations are duplicated here: the schema source of truth is `bloodbank.tables()` from the
shared package, executed at startup. Delete `bloodbank.db` to start from an empty database.

## Frontend

Build the shared BloodX frontend into `examples/bloodbank-web/dist` (gitignored), then serve the
API and open `http://127.0.0.1:8083/`:

```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC=/path/to/wasi-capable-clang      # e.g. /opt/homebrew/opt/llvm/bin/clang
export BLOOD_WASM_LD=/path/to/wasm-ld            # e.g. Rust's rust-lld under the name wasm-ld
cd examples/bloodbank-web
python3 build.py                                 # writes dist/index.html (+ dist/engine.wasm)
cd ../bloodbank-bloody
PORT=8083 DATABASE=./bloodbank.db blood run bloodbank_bloody.main
```

The bundle inlines CSS, JS and WASM into one `dist/index.html`, so the page calls the API on its
own origin (`http://127.0.0.1:8083`) with no `?api=` parameter needed. To point a separately
hosted frontend at this API, pass the API base in the URL or in `config.js`:

```
http://127.0.0.1:8083/?api=https://bloodbank-api.example
```

`StaticFiles` serves `/` from `WEB_DIR/index.html` (falling back to the placeholder
`web/index.html` when the bundle is absent) and `/assets/{name}` from `WEB_DIR/assets/` with
path-traversal checks, a MIME type by extension and 404 when the file is missing. CORS is applied
to all API routes, including preflight `OPTIONS` and error responses.

## API contract

All success bodies are JSON; collection endpoints return bare arrays and timestamps are Unix epoch
milliseconds (`i64`). Errors use RFC 9457 problem details with the status the caller should use:

```json
{"title":"Conflict","status":409,"code":"email_taken","detail":"A donor with this email already exists."}
```

The web client reads `detail`; the stable `code` is what clients should branch on.

| Method | Path | Request body | Success | Refusals |
|---|---|---|---|---|
| GET | `/health` | — | `200 "ok"` | |
| GET | `/donors` | optional `?blood_group=` | `200 [Donor]` | `422 invalid_blood_group` |
| POST | `/donors` | `{name, email, blood_group, phone?}` | `201 Donor` | `409 email_taken`, `422 invalid_blood_group`, `422 bad_input` |
| GET | `/patients` | — | `200 [Patient]` | |
| POST | `/patients` | `{name, blood_group, hospital?}` | `201 Patient` | `422 invalid_blood_group`, `422 bad_input` |
| GET | `/units` | optional `?status=` and `?blood_group=` | `200 [BloodUnit]` | `422 invalid_status`, `422 invalid_blood_group` |
| POST | `/units` | `{code, donor_id, blood_group, component, volume_ml, collected_at, expires_at}` | `201 BloodUnit` | `409 code_taken`, `422 no_such_donor`, `422 blood_group_mismatch`, `422 invalid_component`, `422 invalid_volume`, `422 invalid_expiry`, `422 donor_deleted`, `409 conflict` |
| GET | `/stock` | — | `200 [{blood_group, units, volume_ml}]` | all 8 groups, canonical order, `available` and non-expired only |
| GET | `/expiring` | optional `?days=7` | `200 [BloodUnit]` | `422 invalid_days` (must be 1..365), `422 bad_input` |
| GET | `/transfusions` | — | `200 [Transfusion]` | newest first |
| POST | `/transfusions` | `{unit_id, patient_id, transfused_at?, notes?}` | `201 Transfusion` | `404 not_found` (unit or patient), `409 unit_unavailable`, `409 unit_expired`, `422 incompatible`, `422 patient_deleted`, `409 conflict` |

`POST /transfusions` accepts `transfused_at` for contract compatibility but records the server's
clock (the shared `bloodbank.transfuse` operation owns the timestamp). A successful transfusion
marks the unit `transfused` in the same transaction; a refusal leaves the unit available and adds
no transfusion row. `POST /units` validates the donor exists and is alive, matches its blood
group, requires `volume_ml > 0`, `expires_at > collected_at`, and bumps the donor's
`last_donation_at` in the same transaction.

Blood group values: `A+ A- B+ B- AB+ AB- O+ O-`. Component values: `whole`, `plasma`,
`platelets`. Statuses: `available`, `reserved`, `transfused`, `expired`. Compatibility follows the
standard RBC matrix (O- universal donor, AB+ universal recipient) via `bloodbank.compatible`.

Entities (JSON DTOs mirror the shared entities):

- `Donor {id, name, email, blood_group, phone|null, last_donation_at|null, created_at, updated_at, version, deleted_at}`
- `Patient {id, name, blood_group, hospital|null, created_at, updated_at, version, deleted_at}`
- `BloodUnit {id, code, donor_id, blood_group, component, volume_ml, collected_at, expires_at, status, created_at, updated_at, version}`
- `Transfusion {id, unit_id, patient_id, transfused_at, notes|null, created_at, updated_at}`
- `Stock {blood_group, units, volume_ml}`

`GET /transfusions` reads the shared `bloodbank.Transfusion` entity directly (the shared package
exposes `history_for_patient` but no list-all operation).

## Error mapping

Route handlers translate the shared errors into the `ApiError` enum (`@derive(bloody.Error)`), so
each refusal has a stable code and HTTP status:

| Shared error | HTTP |
|---|---|
| `sql.Error.NotFound` | `404 not_found` on transfusions; `422 no_such_donor` on `POST /units` |
| `sql.Error.UniqueViolation` | `409 email_taken` (donors), `409 code_taken` (units) |
| `clot.Error.Conflict` | `409 conflict` |
| `bloodbank.Error.InvalidBloodGroup/Component/Volume/Expiry` | `422` |
| `bloodbank.Error.BloodGroupMismatch`, `DonorDeleted`, `PatientDeleted` | `422` |
| `bloodbank.Error.Incompatible` | `422 incompatible` |
| `bloodbank.Error.UnitUnavailable`, `UnitExpired` | `409` |
| any other `sql.Error` | `500` via bloody's generic failure handler (reason logged to stderr) |

Malformed JSON, missing required fields and wrong field types are answered by bloody's route
derive as `422 bad_input` before the handler runs.

## Verification

- `blood check`, `blood lint examples/bloodbank-bloody` (0 findings) and
  `blood test examples/bloodbank-bloody` (7 tests) are green.
- The real server was exercised with `curl` against `PORT=18083 DATABASE=/tmp/bloodbank-w19.db`
  for every endpoint (happy paths, duplicate email/code, unknown group/donor, incompatible,
  unavailable unit, missing unit, invalid filters, `OPTIONS` preflight, `/` and `/assets`).
- The built `examples/bloodbank-web/dist/index.html` was loaded in headless Chrome against the
  real server (`?api=http://127.0.0.1:18083`): the dashboard rendered donor/unit counts, the stock
  table for all 8 groups and the expiring list from live API data.

## Input guards and limits

- `POST`/`PUT`/`PATCH` require `Content-Type: application/json` (any charset parameter) or answer `415 unsupported_media_type`; every API answer carries `X-Content-Type-Options: nosniff`.
- The `http` server caps request bodies at 1 MiB (`413`). Field limits enforced in the shared `bloodbank` package map to `422 bad_input`: name ≤ 200 bytes, email ≤ 254 (single `@`, domain with a dot), phone ≤ 40, unit code ≤ 60, hospital ≤ 120, notes ≤ 500; values must be non-empty and free of C0/DEL control bytes.
- Client-supplied `id` / `version` / `deleted_at` / `created_at` keys are ignored; only the declared request DTO fields reach the operations.
- `/assets/{name}` accepts flat `[A-Za-z0-9._-]{1,128}` names only (no leading dot, no `..`, encoded slashes refused by the strict router); missing or unsafe names answer `404`.
- `CORS_ORIGINS` defaults to `*` (uncredentialed wildcard, no `Vary`); an explicit comma allow-list reflects only listed origins with `Vary: Origin` and denies others, including preflight and error answers.
- Full guarantees are in `docs/security.md` (Blood Bank examples section).

## Limits

- bloodyapi is pre-alpha and its own README flags Blood crypto/TLS as unaudited; not production.
- Requests are handled one at a time; no built-in rate limiting or auth (all endpoints are public).
- No `reserved` transition endpoint is exposed: the contract only reserves units internally via
  `bloodbank.reserve_unit`, which this API does not route.
- `/assets/*` is a plain static route; the current BloodX build inlines its CSS/JS/WASM into one
  HTML file, so a bundled frontend only requests `/`.
- SQLite runs in its default rollback-journal mode with `PRAGMA synchronous = FULL`; a single
  writer is assumed.
