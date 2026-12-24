# clot.cli — bibliothèque CLI du projet `clot`

`clot.cli` n'est pas un binaire autonome : l'application fournit ses tables et appelle le namespace
`clot.cli` depuis son propre `main`.

```blood
pub fn run(tables: [clot.Table], argv: Vec<str>) -> u8
    needs { std.sys.Clock, std.sys.Fs, std.sys.Stdio }
```

Codes de sortie : **0** ok, **1** bloqué / drift / problème, **2** usage (commande ou option invalide).

## Commandes

| Commande | Effet |
|---|---|
| `plan [--json] [--dir DIR] [--rename SPEC]...` | diff modèle × rejeu des `NNNN_NAME.sql` ; exit 1 seulement si problèmes |
| `generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` | écrit `NNNN_NAME.sql` et régénère le module Blood ; rien si problèmes, step destructif non autorisé ou aucun step |
| `migrate [--db PATH] [--dir DIR] [--dry-run] [--allow-destructive]` | applique via `sql.migrate` ; `--dry-run` imprime les migrations en JSON |
| `check [--db PATH] [--dir DIR] [--json]` | compare modèle, rejeu des migrations et base vivante ; exit 1 si drift, migration en attente ou à générer |
| `verify [--dir DIR] [--json]` | `clot.migrate.verify_files` ; exit 1 si violation |
| `snapshot [--dir DIR]` | écrit `schema.lock.json` (hash global + hash par table, triés par nom) |
| `introspect --db PATH [--out FILE]` | scaffolds Blood depuis une base SQLite existante (stdout par défaut) |
| `doctor` | affiche version, toolchain, dialecte et chemins |

`--help` / `-h` affiche l'aide (exit 0). Défauts : `--dir migrations`, `--db app.db`, `--gen migrations.gen.blood`.

Options reconnues : `--json`, `--dir DIR`, `--db PATH`, `--gen PATH`, `--out FILE`,
`--dry-run`, `--allow-destructive`, `--rename SPEC` (répétable, `plan` et `generate` uniquement). Toute option inconnue, valeur manquante,
usage hors commande ou argument en trop sort en **2** avec un message sur stderr.

## Renommages (`--rename`)

`--rename <table>.<from>:<to>` déclare un renommage de colonne, par exemple
`--rename users.old_name:name`. `<table>`, `<from>` et `<to>` sont des identifiants `[a-z_][a-z0-9_]*` ;
la spécification exige exactement un `.` et un `:` (`users.old_name:name`). L'option est répétable :

```sh
clot plan --rename users.old_name:name --rename posts.body:content
clot generate rename_columns --allow-destructive --rename users.old_name:name
```

La spécification est convertie en `clot.migrate.Rename` puis passée à `clot.migrate.diff`. Quand la colonne
`<from>` existe dans le rejeu et `<to>` dans le modèle, le diff émet un step destructif
`ALTER TABLE <table> RENAME COLUMN <from> TO <to>` et aucun `Problem MissingInDb`. Une spécification
invalide sort en **2**. `generate` refuse un rename sans `--allow-destructive` (exit **1**, aucun fichier).
`plan` affiche le step avec le marqueur `step [destructive]` (JSON : `"destructive":true`).

## Génération (`generate`)

- Version = `next_version(files)` (1 si aucun fichier, sinon max + 1), nom zéro-paddé sur 4 chiffres.
- Fichier écrit : `<dir>/NNNN_NAME.sql`, jamais écrasé. En-tête `-- clot: generated` ; si un step est
  destructif (autorisé par `--allow-destructive`), `-- clot: destructive (généré par clot)` est la première
  ligne non vide pour rester reconnu par `clot.migrate.has_marker`.
- Le module Blood est régénéré depuis `files` avec `clot.migrate.render_gen("app.migrations_gen", files)`
  dans `--gen` (défaut `migrations.gen.blood`, dans le dossier courant). Le nom de module
  `app.migrations_gen` est fixe.

## Introspection (`introspect`)

`clot introspect --db PATH [--out FILE]` ouvre la base SQLite (via `sql.sqlite.Open`), construit le
catalogue vivant (`clot.migrate.live_catalog`) puis rend un source Blood avec
`clot.migrate.scaffold_sqlite` : une entité `@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)` par
table (tables triées par nom, colonnes en ordre ordinal). `--db` est obligatoire ; sans `--out`, le source
est écrit sur stdout. Erreur d'ouverture/lecture de la base → exit **1** ; usage invalide → exit **2**.
Le scaffold est un point de départ à relire : index et contraintes `CHECK` ne sont pas rendus, les types
sont mappés (`INTEGER` → `i64`, `TEXT` → `str`, `REAL` → `f64`, `BLOB` → `Vec<u8>`, `NUMERIC` → `str`),
seuls les défauts littéraux simples deviennent `default_sql` (les autres sont signalés en commentaire).

## Tests

- `args_tests.blood` : parsing pur (`parse_args`), tous les cas d'usage invalide (exit 2).
- `format_tests.blood` : échappement JSON, rendu texte, `migration_sql`, `snapshot_json`, `json_migrations`.
- `cli_tests.blood` : `run` de bout en bout sous `Clock.Fixed`, `MemFs`, `Stdio.Capture` et `sql.sqlite`
  (plan, generate, verify, migrate, migrate+check, introspect, snapshot, doctor, exit 2).
