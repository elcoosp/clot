# Blood Bank on Vercel — deployment decision (WP-18.5)

Goal: deploy the Blood Bank demo — two Blood API backends (hyper-blood, bloodyapi)
and one static BloodX frontend — to Vercel, without pretending Vercel runs Blood.

This folder is a prototype, not a live deployment. Nothing here was pushed to Vercel.
Everything that could be validated locally was (see [Validation](#validation)).

## Decision

| Piece | Works on Vercel? | How |
|---|---|---|
| BloodX frontend | **Yes, today** | Static build in `examples/bloodbank-web/dist` served from Vercel static hosting (`outputDirectory` in `vercel.json`). |
| Blood API (native Linux x86_64 binary) | **Yes, today, via Container Runtime** (beta, all plans) | `Dockerfile` builds the Blood binary inside Ubuntu 24.04 + Clang 18 and runs it on `$PORT`. This is the recommended path. |
| Blood API via a Node.js Function that spawns the binary | **Locally validated; unverified on Vercel** | `api/bloodbank.mjs` + `vercel.json` (`includeFiles`, rewrites). The blocker is build tooling: Vercel's Amazon Linux 2023 build image ships Clang 15, Blood requires Clang 16+. |
| Vercel's official language runtimes (Node, Bun, Python, Rust, Go, Ruby) | No | None compiles Blood. The Rust runtime needs a `vercel_runtime` 2.x Rust handler; Blood cannot produce that without an FFI shim. |
| Community/custom runtime for Blood | No | `vercel-community/*` runtimes are deprecated/unsupported (deno: "not supported by Vercel"), and none exists for Blood. |
| Edge runtime | No | No filesystem, no child processes (`spawn`), so a native binary cannot run there. |
| Static export only (no API) | Partially | Frontend works, but the demo needs the API. Could be useful as a "showcase" fallback with pre-recorded JSON. |
| Existing Blood-on-Vercel examples | None found | No public example of Blood running on Vercel (searched, December 2026). |

**Bottom line:** ship the demo on Vercel as *static BloodX frontend + Container Runtime
Dockerfile for the Blood API*. Keep the Node Function wrapper in the repo as an
alternative for teams that cannot use the Container Runtime (it is tested against
a fake backend and against a real hyper-blood binary locally, but not deployed to Vercel).

## Why the Container Runtime wins

Vercel's Container Runtime builds an OCI image from a `Dockerfile` in the project,
routes traffic to port 80 (or `PORT`), and scales like any Function. That removes
every awkward part of the Node-function path:

- Blood gets a build environment that satisfies its requirements (glibc 2.27+, Clang 16+)
  instead of the fixed Amazon Linux 2023 build image.
- The binary does not have to survive a Node function bundle (`includeFiles`,
  executable bit, 250 MB uncompressed cap, `/tmp` copy).
- No process spawning inside a serverless handler; the server is the container's entrypoint.
- `hyper.run(hyper.Serve { port, public: true })` / `hyper.cli.run` with `PORT` works as-is.

The image is tiny: Ubuntu 24.04 runtime + the Blood binary (~5–9 MB).

### Container prerequisites for the API

- The Blood API entrypoint must listen on `0.0.0.0:$PORT` (hyper-blood: read `PORT` env;
  `hyper.cli.run` reads `PORT` for `serve`; `public: true` binds all interfaces).
- The backend's routes are served at the root (e.g. hyper-blood `/health`), so either the
  backend exposes `/api/...` paths or the frontend/rewrite maps `/api/*` to `/*`.
- SQLite path should come from `BLOODBANK_DB` (default `/tmp/bloodbank.db`) and be seeded
  on startup; `/tmp` is the only writable path, per instance, and wiped on cold start.

## Layout

```
examples/bloodbank-deploy/
  README.md                     this file
  Dockerfile                    Container Runtime image (build Blood API for Linux x86_64)
  vercel.json                   Node-function variant (copy to repo root at deploy time)
  vercel.container.json         Container Runtime variant (services + static frontend, copy to repo root)
  vercel-deploy.workflow.yml    optional manual GitHub workflow (not active)
  api/bloodbank.mjs             Node Function: starts the Blood binary and proxies HTTP
  scripts/install-blood.sh      installs pinned Blood toolchain 0.0.23
  scripts/vercel-build.sh       Vercel build command (optional Blood build + BloodX build)
  test/wrapper.test.mjs         node --test suite for the wrapper (fake backend)
  test/fake-backend.mjs         stand-in Blood server used by the tests
```

Deployment is manual: Vercel only reads `vercel.json` and `api/` from the repository root.
Copy the files there before linking the project (the parent decides whether to commit them):

```sh
# Node-function variant
cp examples/bloodbank-deploy/vercel.json vercel.json
mkdir -p api && cp examples/bloodbank-deploy/api/bloodbank.mjs api/bloodbank.mjs

# Container variant
cp examples/bloodbank-deploy/vercel.container.json vercel.json
```

## Node-function variant in detail

`api/bloodbank.mjs` is a Web-Standard `fetch` handler (Vercel's single-function form for
non-framework projects). On the first request it:

1. resolves the binary from `BLOODBANK_BIN` or `examples/bloodbank-deploy/bin/bloodbank-api`
   (then `examples/bloodbank-hyper/bin/bloodbank-api`, `examples/bloodbank-bloody/bin/bloodbank-api`);
2. copies it to `/tmp` and `chmod 755` if the bundle lost the executable bit;
3. spawns it with `PORT`, `BLOODBANK_PORT` and `BLOODBANK_DB` in the environment;
4. polls `127.0.0.1:<port>` until it listens (default 15 s), then forwards each request;
5. restarts the child once on `ECONNREFUSED`/`ECONNRESET`.

`vercel.json` maps `/api/:rest*` to `/api/bloodbank?__path=/api/:rest*` (rewrites) and
bundles the binary with `includeFiles`. The wrapper rebuilds the upstream path from
`__path` (or uses the raw pathname when called directly).

Environment variables understood by the wrapper:

| Variable | Default | Meaning |
|---|---|---|
| `BLOODBANK_BIN` | candidate paths | full path of the compiled binary |
| `BLOODBANK_ARGS` | empty | arguments passed to the binary (e.g. `serve`) |
| `BLOODBANK_PORT` | `8787` | loopback port the binary listens on |
| `BLOODBANK_DB` | `/tmp/bloodbank.db` | SQLite path handed to the binary |
| `BLOODBANK_BOOT_TIMEOUT_MS` | `15000` | startup wait |
| `BLOODBANK_REQUEST_TIMEOUT_MS` | `25000` | proxy timeout (below `maxDuration: 30`) |

### Known caveats of this variant

- **Build time**: the Vercel build image is Amazon Linux 2023 and its `dnf` `clang` is 15,
  below Blood's minimum of 16. `scripts/vercel-build.sh` tries `install-blood.sh` then
  `blood build`; if Clang is too old, build the binary in a container and commit/deploy it as
  an artifact, or use the Container Runtime variant. **Unverified on real Vercel.**
- **Bundle**: the function is capped at 250 MB uncompressed; the binary alone is ~5–9 MB.
  `includeFiles` must match the binary path or the wrapper answers 503 with the paths it
  checked.
- **Cold start**: the first request in a fresh instance includes download/warmup, spawn and
  port probe. Do not assume sub-second cold starts (Vercel also archives functions after
  2 weeks idle in production, 3 days in preview).
- **Data**: `/tmp` SQLite is per-instance and ephemeral — every cold start re-seeds an empty
  database, and concurrent instances do not share data. Acceptable for a demo, not for
  persistence. Use Vercel Marketplace storage or a hosted Postgres for real data.
- **CPU**: Blood's default x86_64 target needs x86-64-v3 (AVX2). Build with
  `BLOOD_CPU=generic` for safety on cloud CPUs.
- **Two backends**: a single function runs one binary. To expose both hyper-blood and
  bloodyapi, either pick one per deployment (`BLOODBANK_BIN`) or add a second function file.

## Container variant in detail

`Dockerfile` (build context = repo root):

1. `ubuntu:24.04` + `clang` (18) + `curl`, `git`;
2. installs Blood 0.0.23 with the official installer;
3. `blood pkg fetch` then `BLOOD_CPU=generic blood build "${API_ENTRY}" --release -o /out/bloodbank-api`;
4. runtime stage: `ubuntu:24.04`, the binary at `/usr/local/bin/bloodbank-api`, `PORT=8080`,
   `BLOODBANK_DB=/tmp/bloodbank.db`.

Build args: `API_ENTRY` (default `bloodbank_hyper.main`), `BLOOD_CPU` (default `generic`),
`BLOOD_VERSION` (default `0.0.23`).

Vercel settings: Framework preset **Container** (`vercel project update --framework container`),
or use `vercel.container.json` with a `services` entry and rewrites
`/api/(.*)` -> service `bloodbank-api` (this combined static + service layout is
**unverified**; the simplest verified-by-docs setup is a root `Dockerfile` that also serves
the static frontend, or a container project whose URL the frontend calls cross-origin).

Limits that apply: Container Runtime is Beta on all plans; functions scale to zero after
5 minutes idle in production (30 s in preview) and receive `SIGTERM` with a 30 s grace
period; Vercel routes to port 80 unless the project sets `PORT`; images must stay within
Vercel Container Registry limits. `/tmp` is again per-instance and ephemeral.

## Validation

Run locally (no Vercel account needed):

```sh
node --test examples/bloodbank-deploy/test/      # 6 tests, all pass
```

Covered by the tests: booting a **non-executable** bundled binary (copy + chmod to `/tmp`),
GET with query forwarding, POST body/status forwarding, backend 404 pass-through,
restart after the backend is `SIGKILL`ed, 503 + diagnostic when the binary is missing, and
`vercel.json` JSON validity/wiring.

Real-binary check (local macOS, hyper-blood v0.4.0 spike binary from the sibling WP,
not Linux): the wrapper spawned `/tmp/bloodbank-hyper-bin serve` on port 18573 and proxied
`GET /health` -> `200 {"status":"ok","service":"bloodbank-hyper"}`. This shows the
spawn/proxy logic works against an actual Blood server; it does not prove the Vercel
build/run environment.

Container chain check: the committed `Dockerfile` was built for `linux/amd64` against a
scratch minimal Blood package (a health server reading `PORT`, used only to validate the
toolchain chain; the scratch files are not committed):

```sh
docker build --platform linux/amd64 \
  -f examples/bloodbank-deploy/Dockerfile \
  --build-arg API_ENTRY=smoke.main -t bloodbank-smoke <scratch-context>
# Ubuntu 24.04 + clang 18 installed, Blood 0.0.23 installed,
# "ok: built smoke.main -> /out/bloodbank-api" (448856 bytes, release, BLOOD_CPU=generic)
docker run --rm --platform linux/amd64 --entrypoint bash bloodbank-smoke -c \
  '/usr/local/bin/bloodbank-api & sleep 1; ...GET /api/health over /dev/tcp...'
# smoke listening on 8080 -> HTTP/1.1 200 OK {"ok":true}
```

This proves the image build, Clang 18 linking, Linux x86_64 output and runtime stage
work. It does not prove a Blood Bank ORM backend (clot + SQLite) inside the image, nor a
real Vercel deploy.

| Check | Result |
|---|---|
| `node --test examples/bloodbank-deploy/test/` | 6/6 pass |
| `vercel.json` and `vercel.container.json` vs `https://openapi.vercel.sh/vercel.json` (ajv) | both VALID |
| Wrapper + real hyper-blood binary (macOS arm64) | `/health` 200 via proxy |
| Docker build of `Dockerfile` for `linux/amd64` (Ubuntu 24.04, Clang 18, Blood 0.0.23) | builds; binary answers HTTP 200 in the runtime stage |
| `vercel deploy` | **not run** (no account, per the brief) |
| `blood check` on the workspace | ok, no Blood packages added by this WP |

## What a maintainer still needs to do

1. Land the Blood Bank API packages (from the hyper-blood and bloodyapi WPs) in
   `examples/bloodbank-hyper` / `examples/bloodbank-bloody` and the frontend in
   `examples/bloodbank-web`.
2. Make the Blood API read `PORT` (listen on `0.0.0.0`) and `BLOODBANK_DB`, and seed data on
   startup when the database is empty.
3. Pick the Container Runtime variant: `cp examples/bloodbank-deploy/vercel.container.json vercel.json`
   (and point the service `entrypoint` at the chosen backend), set project Framework to
   Container, `vercel deploy --prod`.
4. If using the Node-function variant instead: `cp examples/bloodbank-deploy/vercel.json vercel.json`,
   `mkdir -p api && cp examples/bloodbank-deploy/api/bloodbank.mjs api/`, set
   `BLOODBANK_ENTRY` in the Vercel project, confirm the build image can compile Blood
   (Clang 16+), and deploy.
5. Optional: enable `vercel-deploy.workflow.yml` by copying it to `.github/workflows/` and
   adding `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` secrets.
