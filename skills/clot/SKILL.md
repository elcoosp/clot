# clot — recettes agent

> Squelette M0. À compléter en WP-4.4 (8 recettes ≤ 120 lignes).
> Spécification : `docs/spec.md` · Contrats : `docs/contracts.md` · Migrations : `docs/migrations.md`.

1. Définir une entité (`@derive(spatter.sqlite.Table, clot.Entity)`) — spec §3
2. Migrer (`clot plan` / `clot generate NAME` / `clot migrate --db app.db`)
3. CRUD (`T.create`, `T.find`, `T.patch`, `T.update`, `T.delete`, `T.page`)
4. Relations (`@derive(clot.Relations)` + `UserRels.load(users)`)
5. Transaction (`sql.tx_write(|mut tx| …)` + `T.*_in(tx, …)`)
6. Tests (`provide { std.sys.Clock.Fixed, sql.sqlite.Memory }`, `sql.QueryBudget`)
7. Erreurs (`sql.Error`, `clot.Error.Conflict`)
8. Changement destructif (migration manuelle + `-- clot: destructive` + `--allow-destructive`)
