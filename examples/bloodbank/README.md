# Blood Bank — one clot data layer, two Blood web frameworks, one frontend

A small blood-bank management demo built on clot. It shows entities, relations, soft deletes,
optimistic versioning (`version` CAS), aggregate queries, and a transactional business rule
(transfusing a unit checks availability, expiry and blood-group compatibility), then exposes the
same data over two different Blood web frameworks and renders both through a single BloodX page.

```mermaid
flowchart LR
  WEB[examples/bloodbank-web<br/>BloodX SPA → dist/index.html] -->|?api=https://…| BLOODY[examples/bloodbank-bloody<br/>bloodyapi v0.5.0 · Blood 0.0.23]
  WEB -->|?api=https://…| HYPER[examples/bloodbank-hyper<br/>hyper-blood v0.4.0 · Blood 0.0.22]
  BLOODY --> SHARED[examples/bloodbank-shared<br/>package bloodbank: schema + operations]
  HYPER --> SHARED
  SHARED --> CLOT[pkg/clot + spatter + sql]
  CLOT --> DB[(SQLite)]
```

## Packages

| Folder | Blood | What it is |
| --- | --- | --- |
| [`examples/bloodbank-shared`](../bloodbank-shared) | 0.0.23 | Data layer: `Donor`, `BloodUnit`, `Patient`, `Transfusion` (clot entities), relations, compatibility matrix, `stock_by_group`, `expiring_within`, `reserve_unit`, `transfuse` (transaction + CAS), histories, `tables()` + generated `migrations/0001_init.sql`; 10 tests. |
| [`examples/bloodbank-bloody`](../bloodbank-bloody) | 0.0.23 | Complete JSON API on [bloodyapi](https://github.com/onurceri/bloodyapi) v0.5.0, backed by the shared package, serving the built frontend from `WEB_DIR`; 7 tests. |
| [`examples/bloodbank-hyper`](../bloodbank-hyper) | 0.0.22 | Complete JSON API on [hyper-blood](https://github.com/tunnckoCoreHQ/hyper-blood) v0.4.0; 5 tests. |
| [`examples/bloodbank-web`](../bloodbank-web) | 0.0.23 | Shared [BloodX](https://github.com/darylcecile/bloodx) single-page UI bundled into one `dist/index.html`, API base configurable via `?api=`; 3 tests. |
| [`examples/bloodbank-deploy`](../bloodbank-deploy) | — | Vercel deployment prototype: static frontend, Container Dockerfile (Linux x86_64 binary), Node wrapper fallback. |

## API contract

All endpoints are JSON under the API base; lists are bare arrays, timestamps are Unix epoch
milliseconds, errors are non-2xx with a JSON body.

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| GET | `/health` | — | `200` |
| GET | `/donors` | — | `200 [Donor]` |
| POST | `/donors` | `{name, email, blood_group, phone?}` | `201 Donor` (`409` duplicate email, `422` validation) |
| GET | `/patients` | — | `200 [Patient]` |
| POST | `/patients` | `{name, blood_group, hospital?}` | `201 Patient` |
| GET | `/units` | optional `?status=`, `?blood_group=` | `200 [BloodUnit]` |
| POST | `/units` | `{code, donor_id, blood_group, component, volume_ml, collected_at, expires_at}` | `201 BloodUnit` |
| GET | `/stock` | — | `200 [{blood_group, units, volume_ml}]` (all 8 groups) |
| GET | `/expiring?days=7` | — | `200 [BloodUnit]` |
| GET | `/transfusions` | — | `200 [Transfusion]` |
| POST | `/transfusions` | `{unit_id, patient_id, transfused_at?, notes?}` | `201 Transfusion` (`409` unit not available, `422` incompatible, `404` missing) |

Blood groups: `A+ A- B+ B- AB+ AB- O+ O-`; components: `whole`, `plasma`, `platelets`;
compatibility follows the standard red-cell matrix (O− universal donor, AB+ universal recipient).

## Run the demo locally

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch

# 1. Build the shared frontend (needs a WASI clang and wasm-ld, see examples/bloodbank-web/README.md)
cd examples/bloodbank-web && python3 build.py && cd ../..

# 2. Start one backend — bloodyapi on Blood 0.0.23
cd examples/bloodbank-bloody
PORT=8083 DATABASE=/tmp/bloodbank.db blood run bloodbank_bloody.main

# 3. Open the frontend pointed at it
python3 -m http.server 18000 --bind 127.0.0.1 --directory examples/bloodbank-web/dist
# http://127.0.0.1:18000/index.html?api=http://127.0.0.1:8083
```

The hyper-blood backend lives in a self-contained **Blood 0.0.22** workspace
(`examples/bloodbank-hyper/workspace.blood`) because hyper-blood v0.4.0 does not compile on
0.0.23 yet (upstream issue #139, `http.HtmlBuf` moved to `pkg/html`). It needs vendored copies
of `clot` and `bloodbank` under `examples/bloodbank-hyper/vendor/` — see its README. The same
frontend works against it with `?api=http://127.0.0.1:18090`.

## Vercel

- **Frontend**: `dist/` is static — `vercel deploy dist --prod` (or root directory
  `examples/bloodbank-web`, output `dist`).
- **Backend**: see [`examples/bloodbank-deploy`](../bloodbank-deploy). The recommended path is
  the Vercel Container Runtime (beta) with the provided `Dockerfile` (Ubuntu + Clang 18 + Blood
  0.0.23 → Linux x86_64 binary, SQLite in `/tmp`, seeded at cold start); a Node wrapper that
  spawns a bundled binary is also included and tested locally, but is not verified on a real
  Vercel deployment. SQLite in `/tmp` is per-instance and ephemeral: this is demo state.
