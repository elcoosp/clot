# Blood Bank web — shared BloodX frontend

A single-page Blood Bank UI (Dashboard, Donors, Units, Transfuse, History) rendered by
[BloodX](https://github.com/darylcecile/bloodx) and bundled into one standalone `index.html`. It
talks to the shared Blood Bank JSON API, so the same build works against the hyper-blood or
bloodyapi backend.

## Verdict on BloodX (Blood 0.0.23)

BloodX builds and runs with the pinned toolchain, with two caveats:

- Upstream targets Blood 0.0.21. With 0.0.23 the package types, tests and WASM build succeed
  against rev `0ad714a56d66c2bdd642524b9688f5b3db35a91c`; only BloodX's test-only `verify`
  dependency needed its lock ref bumped to `v0.0.23` (done in the spike copy, not in our tree).
- BloodX messages carry no event payload and WASI has no sockets. The shell, tabs and the Refresh
  action are BloodX components with typed messages (`bloodbank.web.Msg`), while `assets/app.js`
  performs `fetch` and fills the rendered tables/forms after every `bloodx:render`. Lists and form
  values are not BloodX state. This is a small, local bridge, not a framework limitation to hide.

The upstream repository has no `LICENSE` file; confirm licensing before shipping it publicly.

## Layout

| File | Role |
| --- | --- |
| `package.blood` | Blood package, entry `bloodbank.web.main`, pins the BloodX git rev. |
| `src/bloodbank/web.blood` | BloodX component: state (`tab`, `reloads`), typed messages, the view of all five pages. |
| `src/bloodbank/web_tests.blood` | Native BloodX frame tests (tab clicks, page containers). |
| `assets/app.js` | JSON API client: loads each active page, submits the forms, renders rows and toasts. |
| `assets/style.css` | Theme inlined into the standalone HTML. |
| `build.py` | Builds WASM, inlines the BloodX runtime, CSS, JS and optional `config.js` into `dist/index.html`. |
| `mock_api.py` | In-memory Python mock of the API contract with CORS and seed data. |
| `tests/app.test.mjs` | Node checks for the SPA API-base allow-list (`node --test`). |
| `dist/` | Build output (gitignored): `index.html` + `engine.wasm`. |

## Build

Prerequisites: Blood 0.0.23 (`workspace.blood`), Python 3, and a WASI-capable clang plus
`wasm-ld` — the bundle step is the same as BloodX's own `build.py`:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch                                   # once, at the workspace root
export BLOOD_CC=/path/to/wasi-sdk-35/bin/clang
export BLOOD_WASM_LD=/path/to/wasi-sdk-35/bin/wasm-ld
cd examples/bloodbank-web
python3 build.py
```

Tested on macOS arm64 (Blood 0.0.23) with Homebrew LLVM 23 (`/opt/homebrew/opt/llvm/bin/clang`)
and Rust's `rust-lld` symlinked as `wasm-ld` for `BLOOD_WASM_LD` (Homebrew's `llvm` does not
ship `wasm-ld`; `brew install lld` also provides one). `build.py` locates BloodX's `runtime.js`
from the fetched package cache (`~/.cache/blood/v1/pkgs/<hash>/`); set `BLOODX_RUNTIME` to override.

Output: `dist/index.html` (~283 KB, WASM ~190 KB before base64).

## Run locally

```sh
python3 mock_api.py --port 18080                 # or point at a real backend
python3 -m http.server 18000 --bind 127.0.0.1 --directory dist
# open http://127.0.0.1:18000/index.html?api=http://127.0.0.1:18080
```

API base resolution order in `assets/app.js`:

1. `?api=<url>` query parameter (for example `?api=https://bloodbank-api.vercel.app`),
2. `window.BLOODBANK_API`, set by an optional `config.js` that `build.py` inlines before `app.js`,
3. default `http://127.0.0.1:8080`.

Only an absolute `http:` or `https:` URL without embedded credentials is accepted (query and
hash are stripped); anything else (`javascript:`, `data:`, `file:`, invalid URLs) falls back to
the default and shows a toast. The header shows the active API base. The backend must send CORS
headers (`Access-Control-Allow-Origin`) because the page is static.

### SPA safety

- Every API-derived value is rendered with `textContent` (no `innerHTML`); the client never builds
  HTML from API data.
- `build.py` adds a `<meta http-equiv="Content-Security-Policy">` to the bundled page:
  `default-src 'none'`, inline script/style and WASM evaluation (single-file bundle),
  `connect-src http: https:`, `base-uri 'none'`, `form-action 'none'`. It refuses any inlined
  asset containing `</script` or `</style`.
- `mock_api.py` mirrors the real API guards: `Content-Type: application/json` on POST (`415`),
  1 MiB body cap (`413`), strict integer parsing, field caps/email/group/component/status
  validation, no mass assignment, `nosniff` + `no-store`, `405` for PUT/PATCH/DELETE.

## API contract

All endpoints are JSON under the API base. Success responses for collections are bare arrays
(`list endpoints`); the client also accepts `{ "items": [...] }`, `{ "data": [...] }` or
`{ "<resource>": [...] }` envelopes. Errors use a non-2xx status and `{ "error": "message" }`.
Timestamps are Unix epoch milliseconds (`i64`).

| Method | Path | Request body | Success | Notes |
| --- | --- | --- | --- | --- |
| GET | `/donors` | — | `200 [Donor]` | Soft-deleted donors excluded. |
| POST | `/donors` | `{name, email, blood_group, phone?}` | `201 Donor` | `409` duplicate email, `422` validation. |
| GET | `/patients` | — | `200 [Patient]` | Soft-deleted patients excluded. |
| POST | `/patients` | `{name, blood_group, hospital?}` | `201 Patient` | |
| GET | `/units` | — | `200 [BloodUnit]` | Optional `?status=available\|reserved\|transfused\|expired`. |
| POST | `/units` | `{code, donor_id, blood_group, component, volume_ml, collected_at, expires_at}` | `201 BloodUnit` | `409` duplicate code, `422` unknown donor. New units start `available`. |
| GET | `/stock` | — | `200 [{blood_group, units, volume_ml}]` | One row per group for all 8 groups, counting `available` units. A group→count map is also accepted. |
| GET | `/expiring?days=7` | — | `200 [BloodUnit]` | Available units with `expires_at` within `days`, ascending. |
| GET | `/transfusions` | — | `200 [Transfusion]` | Newest first; `unit_id` and `patient_id` present. |
| POST | `/transfusions` | `{unit_id, patient_id, transfused_at?, notes?}` | `201 Transfusion` | Marks the unit `transfused`. `409` unit not available, `422` incompatible, `404` unit/patient missing. |

Blood group values: `A+ A- B+ B- AB+ AB- O+ O-`. Component values: `whole`, `plasma`,
`platelets`. Compatibility follows the standard matrix: O- is the universal donor, AB+ the
universal recipient; a donor's A/B antigens and Rh factor must be a subset of the recipient's.
`mock_api.py` implements this matrix and is the reference for both API agents.

Entities mirror the shared data model:

- `Donor {id, name, email, blood_group, phone|null, last_donation_at|null, created_at, updated_at, version, deleted_at}`
- `BloodUnit {id, code, donor_id, blood_group, component, volume_ml, collected_at, expires_at, status, created_at, updated_at, version}`
- `Patient {id, name, blood_group, hospital|null, created_at, updated_at, deleted_at}`
- `Transfusion {id, unit_id, patient_id, transfused_at, notes|null}`

## Vercel

The frontend is a static file; no server runtime is needed. Deploy the generated directory:

```sh
cd examples/bloodbank-web
export BLOOD_CC=... BLOOD_WASM_LD=...
python3 build.py
vercel deploy dist --prod
```

Open the deployment with the API base in the query string:
`https://<deployment>.vercel.app/?api=https://<api-host>` (or add `config.js` with
`window.BLOODBANK_API = "https://<api-host>"` and rebuild). The deployed API must allow the
Vercel origin through CORS. If you prefer a Vercel project instead of a CLI directory deploy,
set the root directory to `examples/bloodbank-web` and the output directory to `dist`, with
build command `python3 build.py` when the WASI compiler is available in the build image.

## Verify

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check
blood lint examples/bloodbank-web
blood test examples/bloodbank-web
node --check assets/app.js
node --test tests/app.test.mjs
python3 -m py_compile mock_api.py build.py
```

`src/bloodbank/web_tests.blood` renders the shell natively with `bloodx.render`/`bloodx.fire` and
checks all five tabs. `mock_api.py` can be exercised directly with `curl`; the bundled page was
also driven in headless Chrome to create a donor, add a unit, record a transfusion and read it
back from History.
