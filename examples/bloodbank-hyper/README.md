# Blood Bank on hyper-blood (spike)

A minimal API skeleton for the Blood Bank demo on
[hyper-blood](https://github.com/tunnckoCoreHQ/hyper-blood) `v0.4.0`.
It defines a health check and an echo route so the toolchain, build and serve path are
proven before the shared data model is mapped onto it.

## Status: blocked on Blood 0.0.23

hyper-blood `v0.4.0` (commit `42c855e62950ea9d9e7e3f002bc53f50b1dc740f`) targets Blood **0.0.22**.
The clot workspace is pinned to Blood **0.0.23**, where `http.HtmlBuf`/`http.SafeHtml` were
removed (the 0.0.23 stdlib moved HTML to the separate `html` package with `html.Html`).
hyper-blood's own CI tracks this as issue
[#139 "Blood 0.0.23 does not work here yet"](https://github.com/tunnckoCoreHQ/hyper-blood/issues/139).

`blood check` on the workspace with the `hyper` git dependency fails with 9 `unbound_name`
rejections, all in two files of the fetched package:

```
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/oauth/provider/accounts.blood):79:23
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/oauth/provider/accounts.blood):85:13
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):24:13
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):54:25
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):61:25
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):67:30
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):96:26
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):109:24
[load] rejected unbound_name: http.HtmlBuf (.blood/pkgs/<hash>/openapi/page.blood):137:27
```

There is no release or branch of hyper-blood newer than `v0.4.0` that supports 0.0.23 yet.
Because of that the package is **not** a member of the clot workspace for now (see
`workspace.blood`, explicit member list): `blood check` stays green on Blood 0.0.23.

## Verified on this machine (macOS arm64, Apple clang 21) with Blood 0.0.22

hyper-blood works on macOS when the toolchain matches its pin. `blood toolchain install 0.0.22`
was run, then the framework's own workspace and this skeleton were checked, built and served:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood toolchain install 0.0.22

# framework workspace: dependencies + typecheck
cd /tmp/hyper-blood                 # git clone --branch v0.4.0 https://github.com/tunnckoCoreHQ/hyper-blood
blood pkg lock                      # pkg: 17 verified dependencies
blood check                         # ok: check   (exit 0)

# framework example build + serve
cd examples/shelf
blood build shelf.main --dev -o /tmp/shelf-bin   # ok: built shelf.main -> /tmp/shelf-bin
/tmp/shelf-bin serve --port 18081
curl http://127.0.0.1:18081/books                # 200 []
curl -X POST http://127.0.0.1:18081/books \
     -H 'Content-Type: application/json' -d '{"title":"Dune"}'   # 201 {"id":1,"title":"Dune","read":false}
curl http://127.0.0.1:18081/openapi.json         # 200, OpenAPI 3.1
```

The skeleton in `src/main.blood` was checked in the same hyper-blood workspace
(`examples/bloodbank-spike`, same source, `.Path { path: "../../pkg/hyper" }`):

```sh
blood check                         # ok: check   (exit 0)
blood build bloodbank_hyper.main --dev -o /tmp/bloodbank-hyper-bin
/tmp/bloodbank-hyper-bin serve --port 18082
curl http://127.0.0.1:18082/health               # 200 {"status":"ok","service":"bloodbank-hyper"}
curl 'http://127.0.0.1:18082/echo?message=O-'    # 200 {"message":"O-"}
curl http://127.0.0.1:18082/echo                 # 400 application/problem+json, issues[0].path = query.message
/tmp/bloodbank-hyper-bin routes                  # GET /health, GET /echo
```

Note: Blood 0.0.23 refuses to run a checkout pinned to 0.0.22 unless `BLOOD_TOOLCHAIN=0.0.22`
is set (`blood: ./workspace.blood pins Blood 0.0.22, which is older than the minimum allowed
checkout pin 0.0.23`). On the `v0.4.0` tree the lock/check/build commands above worked without it
because the workspace pin was resolved first; use the env var if a subcommand refuses.

## Re-enabling on Blood 0.0.23

When hyper-blood ships a tag that supports 0.0.23:

1. Change `tag` in `package.blood` to that tag (or `branch: "master"` while tracking it).
2. Add the package dir back to `members` in the root `workspace.blood` (`examples/*` restores it).
3. Add hyper's grants to the root `workspace.blood` (grants in a workspace member's
   `package.blood` are refused: `grants are approved only in the root workspace.blood or
   package.blood`). Install guide lines:

   ```rust
   Grant { via: ["hyper", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
   Grant { via: ["hyper", "http", "schedule"], caps: [.Clock] }
   Grant { via: ["hyper", "tls"], caps: [.Fs] }
   Grant { via: ["hyper", "http", "tls.io"], caps: [.Fs, .Net] }
   ```

   Toolchain 0.0.23 currently refuses a second grant naming `tls`/`tls.io` in one workspace
   (`'grants' names 'tls' twice`) because the `sql.pg` grants already use those names. The
   `hyper` and `hyper http schedule` grants alone were accepted and were enough for the spike;
   HTTPS/Redis/TLS paths will need a resolution from the parent (e.g. a workspace-level grant
   merge or building the hyper example outside the clot workspace).
4. `blood pkg lock` and `blood check`.

Current `package.blood` (already committed, inactive):

```rust
Dep {
    name: "hyper"
    source: .Git { url: "https://github.com/tunnckoCoreHQ/hyper-blood.git", tag: "v0.4.0", path: "pkg/hyper" }
    caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler, .Stdio]
}
```

Dependencies are not vendored; `blood pkg lock` fetches hyper and its stdlib peers
(`http`, `cache`, `jsonrpc`, `regex`, `msgpack`, `tls`, `html`, `schedule`).

## What the framework offers for the Blood Bank routes

- **Routing and DTOs.** `@derive(hyper.Schema)` on a struct gives JSON encode/decode,
  validation and OpenAPI schema. `@hyper.Schema(rename_all: "camelCase")`, `min_len`, `max`,
  `format: "email"` etc. are available and checked before the layer runs. Responses are JSON by
  default; failures return `application/problem+json`.
- **Error status codes.** `@derive(hyper.Failure)` on an enum maps variants to
  `@hyper.Failure(status: 404)` etc. Invalid input is `400 validation_failed` with an
  `issues` list (`path`, `code`, `message`); malformed JSON is `400 invalid_json`. The
  generated OpenAPI and typed clients carry those statuses.
- **SQLite state.** `hyper.store.Store` is a key/value store (in-memory,
  `hyper_sqlite.Store("app.db")` for SQLite, `hyper_redis.Store(url)` for Redis) for plugins
  and simple JSON rows with `incr`/`change`; it has no queries/sorting. For the Blood Bank
  relational model, use `bsqlite` (or clot) directly inside the layer, as the store docs say:
  *"For a search or a sort, use a database such as Blood's `bsqlite` in your layer."*
  `hyper_sqlite` lives in its own package (`pkg/hyper_sqlite`) and needs the `hyper_sqlite` dep
  plus the `Grant { via: ["hyper_sqlite", "bsqlite"], caps: [.Clock, .Fs, .Stdio] }` line.
- **CORS.** `hyper.cors.Plugin(hyper.cors.Config { origins: ["https://frontend.example"] })`
  in `provide`, with `methods`, `headers`, `expose`, `max_age`, `credentials`; `*` is refused.
  Every answer carries `Vary: Origin`. Set the origin of the shared BloodX frontend here.
- **Static files.** `hyper.static_files.Plugin(hyper.static_files.Config { root: "public",
  prefix: "/assets", index: "index.html", fallback: "index.html" })` serves a folder when no
  route matches, so the BloodX build can be served from `public/` with an SPA fallback.
- **Health.** `hyper.health.Plugin(hyper.health.Config {})` answers `/healthz` and `/readyz`;
  a `hyper.health.Checks` layer can ping the database.
- **Tooling from one definition.** `serve`, `openapi` (`/openapi.json`, `/docs`),
  `mcp`, `routes`, `security`, and typed clients (`client typescript`) are generated.
  Tests run in memory: `hyper.testing.get(...).send().expect_status(...)`.
- **Deployment.** `hyper.serve`/`hyper.run`/`hyper run ... -- serve` produce a single static
  binary; `hyper.supervise`/`--children N` respawns after traps. No Vercel/serverless adapter is
  provided by hyper-blood; the Vercel story for the demo has to be a container/VM binary or a
  separate API example.

## Planned routes (shared data model)

Model contract: `Donor`, `BloodUnit`, `Patient`, `Transfusion` (soft delete on Donor/Patient,
optimistic `version`, standard compatibility matrix, O- universal donor, AB+ universal
recipient). Map each entity to a `hyper.Schema` DTO and a layer over the data store.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness (already implemented) |
| GET | `/donors` | List donors (filters: `blood_group`, `include_deleted`) |
| POST | `/donors` | Create donor (201; 409 `email_taken` via `hyper.Failure(status: 409)`) |
| GET | `/donors/{id}` | One donor (404 `donor_missing`) |
| PATCH | `/donors/{id}` | Update donor, `version` precondition (409 `version_conflict`) |
| DELETE | `/donors/{id}` | Soft delete donor (204) |
| GET | `/units` | List units (filters: `blood_group`, `status`, `component`) |
| POST | `/units` | Register a collected unit (201; `expires_at` derived from component) |
| GET | `/units/{id}` | One unit |
| POST | `/units/{id}/reserve` | `available -> reserved` |
| POST | `/units/{id}/transfuse` | `reserved/available -> transfused` |
| GET | `/patients` | List patients |
| POST | `/patients` | Create patient (201) |
| GET | `/patients/{id}` | One patient |
| PATCH | `/patients/{id}` | Update patient |
| DELETE | `/patients/{id}` | Soft delete patient |
| POST | `/transfusions` | Record a transfusion (`unit_id`, `patient_id`, `notes`); enforces the compatibility matrix and unit status (409/422) |
| GET | `/transfusions` | List transfusions (filter by patient/unit) |
| GET | `/compatibility` | Static compatibility matrix (`donor`/`recipient` groups) or `/compatibility/{unit}/{patient}` |

Layer shape: a `layer BloodBankLive: BloodBank needs { Db }` backed by `bsqlite`
(or clot entities) with the DTO mapping in the layer, and `hyper.Failure` variants for the
status codes (404/409/422).

## Files

- `package.blood` — pinned `hyper` dependency (inactive until 0.0.23 support lands).
- `src/main.blood` — health, echo, in-memory layer, `hyper.testing` tests.
