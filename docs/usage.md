# Guide d'usage clot — de zéro à la migration

Parcours pas-à-pas pour créer une application Blood avec clot, générer sa première migration et la
vérifier en CI. Le CLI est une **bibliothèque** : `clot.cli.run(tables, argv) -> u8`, appelée depuis
le `main` de votre application. Commandes et options vérifiées dans `pkg/clot.cli/README.md` et
`pkg/clot.cli/args.blood` ; sorties et codes vérifiés dans `pkg/clot.cli/cli_tests.blood` et sur
`examples/blog`.

## 0. Prérequis

Toolchain Blood **0.0.21** (pinnée dans `workspace.blood`) :

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

## 1. Créer l'application

Un dossier `app/` dans le workspace (ou ajoutez-le aux `members` de `workspace.blood`) :

`app/package.blood`

```blood
/// Application : entités + point d'entrée CLI clot.
Package {
    name: "app"
    src: "src"
    entry: "app.main"
    caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty]
    test_caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty]
    deps: [
        Dep { name: "clot", caps: [.Clock] }
        Dep { name: "clot.cli", caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty] }
        Dep { name: "spatter", source: .Git { url: "https://github.com/rvcas/spatter", rev: "b8f8e0887ccedbe675e6743bdd0e703091c1d7c8" }, caps: [.Clock] }
        Dep { name: "sql", source: .Blood, caps: [.Clock] }
        Dep { name: "sql.sqlite", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Env, .Stdio, .Tty] }
    ]
}
```

`app/src/app.blood`

```blood
namespace app

@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
@clot.Entity(timestamps: true, version: true, conflict: "email")
pub struct User {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub email: str,
    pub name: str,
    @spatter.sqlite.Table(default_sql: "0")
    pub created_at: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub updated_at: i64,
    @spatter.sqlite.Table(default_sql: "0")
    pub version: i64,
}

pub fn tables() -> Vec<clot.Table> {
    let list: Vec<clot.Table> = [
        clot.Table { name: "users", create_sql: clot.TableDef.create_sql<User>().clone() },
    ]
    list
}

pub fn main() -> u8 needs { std.sys.Host } {
    clot.cli.run(tables().view_of(), std.os.args())
}
```

Toutes les commandes ci-dessous s'exécutent **depuis le dossier de l'application** (les chemins
`migrations/`, `app.db`, `migrations.gen.blood` sont relatifs au dossier courant).
`blood run app.main -- <args>` transmet `<args>` à `clot.cli.run`.

## 2. Planifier : `plan`

```sh
blood run app.main -- plan
```

Sortie (exit **0**) :

```text
steps: 1, problems: 0
  step [safe] users: CREATE TABLE IF NOT EXISTS "users" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "email" TEXT NOT NULL UNIQUE, "name" TEXT NOT NULL, "created_at" INTEGER NOT NULL DEFAULT 0, "updated_at" INTEGER NOT NULL DEFAULT 0, "version" INTEGER NOT NULL DEFAULT 0) STRICT
```

- `plan [--json] [--dir DIR] [--rename SPEC]...` compare le modèle (`tables()`) au rejeu des
  `migrations/NNNN_*.sql` ; il n'écrit rien. Défaut `--dir migrations`.
- `--json` produit `{"ok":true,"exit":0,"steps":[...],"problems":[]}` ; chaque step porte `sql`,
  `destructive`, `table`.
- Un `Problem` bloquant (colonne absente du modèle, changement de type, etc.) sort en **1** ; un
  `plan` sans changement affiche `aucun changement` (exit 0) ; un step destructif s'affiche
  `step [destructive] users: …`.
- Une option inconnue (par exemple `plan --db x`) sort en **2** :
  `clot: usage: plan [--json] [--dir DIR] [--rename SPEC]...` puis `essayez: clot --help` (stderr).

## 3. Générer : `generate`

```sh
blood run app.main -- generate init
```

Sortie (exit **0**) :

```text
écrit migrations/0001_init.sql
écrit migrations.gen.blood
```

- `generate NAME [--allow-destructive] [--dir DIR] [--gen PATH] [--rename SPEC]...` ; `NAME` doit
  être `[a-z0-9_]+`. Version = `max + 1` (1 si le dossier est vide), fichier
  `<dir>/NNNN_NAME.sql` jamais écrasé (en-tête `-- clot: generated`).
- Le module Blood `app.migrations_gen` est régénéré dans `--gen` (défaut `migrations.gen.blood`)
  sous forme de littéral `Vec<sql.Migration>` (aucun accès `.Fs` au runtime).
- Rien n'est écrit si le plan contient un `Problem` (exit 1,
  `clot generate: problèmes bloquants, aucun fichier écrit`) ou s'il n'y a aucun step
  (`aucun changement`, exit 1).
- Un step destructif n'est écrit qu'avec `--allow-destructive` (sinon exit 1,
  `clot generate: un step est destructif ; relancer avec --allow-destructive`, aucun fichier).

## 4. Vérifier les fichiers : `verify`

```sh
blood run app.main -- verify
```

Sortie (exit **0**) :

```text
ok: migrations valides
```

`verify [--dir DIR] [--json]` contrôle l'ordre, les noms, les checksums et les marqueurs destructifs
des fichiers (`clot.migrate.verify_files`). Une violation sort en **1** avec la liste des problems
(`problem <table>.<colonne> <Kind>: <message>`).

## 5. Appliquer : `migrate`

```sh
blood run app.main -- migrate --db app.db
```

Sortie (exit **0**) :

```text
migrations appliquées: 1
```

- `migrate [--db PATH] [--dir DIR] [--dry-run] [--allow-destructive]` applique les migrations via
  `sql.migrate` (ledger `schema_migrations`, forward-only). Défauts : `--db app.db`, `--dir migrations`.
- Relancer la commande est idempotent : `migrations appliquées: 0` (exit 0).
- `--dry-run` n'applique rien et imprime les migrations en JSON :
  `[{"version":1,"name":"init","up":"-- clot: generated\n…"}]`.
- Si un fichier porte le marqueur destructif et que `--allow-destructive` est absent : exit **1**,
  stderr `clot migrate: migration destructive présente ; relancer avec --allow-destructive`.
- Échec SQL (base illisible, contrainte) : exit **1**, stderr `clot migrate: échec SQL sur <path>`.

## 6. Contrôler en CI : `check`

```sh
blood run app.main -- check --db app.db
```

Sortie (exit **0**) :

```text
ok: base, migrations et modèle sont synchronisés
```

`check [--db PATH] [--dir DIR] [--json]` compare trois états : modèle (`tables()`), rejeu des
migrations, base vivante. En cas de drift, de migration en attente ou de migration à générer, il
affiche :

```text
drift: oui, migrations en attente: non, migrations à générer: non
steps: 1, problems: 0
  step [safe] users: CREATE TABLE …
```

et sort en **1**. `--json` donne `{"ok":false,"exit":1,"steps":[...],"problems":[...]}`.

Commandes utiles autour :

- `blood run app.main -- snapshot --dir .` écrit `schema.lock.json` (hash SHA-256 global + par table,
  trié par nom), à comparer en PR ; sortie `écrit schema.lock.json` (exit 0).
- `blood run app.main -- doctor` affiche version, toolchain, dialecte, chemins et nombre de tables :

  ```text
  clot 0.1.0
  toolchain: 0.0.21
  dialect: sqlite
  dir: migrations (présent)
  db: app.db (absent)
  tables: 1
  ```

- `blood run app.main -- --help` (ou `-h`) affiche l'aide complète et sort en **0**.

## 7. Codes de sortie

| Code | Signification |
| --- | --- |
| **0** | ok (plan sans problème, migration écrite/appliquée, verify/check verts, `--help`) |
| **1** | bloqué : `Problem` de migration, drift, fichier invalide, step destructif non autorisé, échec SQL, base illisible |
| **2** | usage : commande ou option inconnue, valeur manquante, argument en trop, `--rename` invalide, `introspect` sans `--db` |

Les messages d'erreur d'usage et d'échec vont sur **stderr** ; les rapports (`plan`, JSON, `check`,
`verify`, `migrate`, `introspect`) sur **stdout**.

## 8. Renommer une colonne : `--rename` et `--allow-destructive`

`SPEC = <table>.<from>:<to>` (identifiants `[a-z_][a-z0-9_]*`), répétable, accepté par `plan` et
`generate` seulement. Exemple : la base (ou le rejeu) a `users.old_name`, le modèle a `name`.

```sh
# 1) déclarer le renommage pour le plan : le Problem MissingInDb disparaît
blood run app.main -- plan --rename users.old_name:name
```

Le plan montre le step destructif, par exemple :

```text
steps: 1, problems: 0
  step [destructive] users: ALTER TABLE "users" RENAME COLUMN "old_name" TO "name"
```

(JSON : `"destructive":true`, `"problems":[]` ; exit 0).

```sh
# 2) sans --allow-destructive : refus, aucun fichier écrit (exit 1)
blood run app.main -- generate rename_name --rename users.old_name:name

# 3) avec --allow-destructive : le fichier est écrit avec le marqueur destructif (exit 0)
blood run app.main -- generate rename_name --allow-destructive --rename users.old_name:name
```

`migrations/0002_rename_name.sql` commence par :

```sql
-- clot: destructive (généré par clot)
-- clot: generated

ALTER TABLE "users" RENAME COLUMN "old_name" TO "name";
```

Puis `verify` accepte le marqueur, et l'application exige le flag :

```sh
blood run app.main -- verify
blood run app.main -- migrate --db app.db --dry-run                    # exit 1 sans le flag
blood run app.main -- migrate --db app.db --allow-destructive          # exit 0
```

Une spécification invalide (`users.old_name`, `Users.old_name:name`, deux `.` ou `:`) sort en **2**.

### Changement destructif manuel

Aucun `DROP`, `RENAME`, `TRUNCATE` n'est généré sans renommage explicite. Pour une opération
destructive décidée à la main, écrire `migrations/NNNN_name.sql` avec le marqueur en première ligne
non vide :

```sql
-- clot: destructive (remplace la table legacy)
DROP TABLE legacy;
```

Puis :

```sh
blood run app.main -- verify                                  # accepte le marqueur (exit 0)
blood run app.main -- migrate --db app.db --allow-destructive  # applique (exit 0)
```

La collecte du nom du fichier par `generate` pose le marqueur `-- clot: destructive (généré par clot)`
quand un step destructif est autorisé.

## 9. Inspecter une base existante : `introspect`

`clot introspect --db PATH [--out FILE]` lit une base **SQLite** existante et écrit un scaffold Blood
d'entités (`@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)`), une par table, tables triées par
nom et colonnes en ordre ordinal. Il s'appelle depuis le CLI de l'application ; `--db` est
obligatoire, `--out` facultatif (sinon stdout).

```sh
# vers stdout, redirigé dans un fichier
blood run app.main -- introspect --db legacy.db > models.blood

# ou directement via --out (stdout reste vide)
blood run app.main -- introspect --db legacy.db --out models.blood
```

Extrait de sortie attendue :

```blood
// Généré par clot introspect — à relire avant usage.
// Limites : index et contraintes CHECK non rendus ; on_update de FK ignoré ;
// types SQL mappés (INTEGER -> i64, TEXT -> str, REAL -> f64, BLOB -> Vec<u8>, NUMERIC -> str).

@derive(spatter.sqlite.Table, clot.Entity, Eq, Show)
@spatter.sqlite.Table(name: "users", strict: true)
pub struct Users {
    @spatter.sqlite.Table(pk: true, auto_increment: true)
    pub id: i64,
    @spatter.sqlite.Table(unique: true)
    pub email: str,
    pub name: Option<str>,
    @spatter.sqlite.Table(default_sql: "0")
    pub age: i64,
    // default CURRENT_TIMESTAMP
    pub created_at: str,
}
```

À relire avant usage :

- le scaffold est un **point de départ** : structs nommés en PascalCase (`users` → `Users`,
  `post_tags` → `PostTags`), colonnes non nulles en `Option<T>` sauf PK, types SQL mappés comme
  indiqué en en-tête ;
- index et contraintes `CHECK` ne sont pas rendus, `on_update` de FK est ignoré, seuls les défauts
  littéraux simples (`'pending'`, `0`) deviennent `default_sql` ; les autres restent en commentaire
  `// default <expr>` ;
- aucun `timestamps`, `version`, `soft_delete`, `conflict`, `renamed_from` n'est déduit : ajoutez-les
  à la main, puis exposez les tables dans `tables()` et `main()` comme à l'étape 1.

Codes : **0** si le scaffold est écrit, **1** si la base est illisible ou l'écriture impossible
(stderr `clot introspect: lecture de la base impossible : <path>` ou
`clot introspect: écriture impossible : <path>`), **2** si `--db` manque ou si une option interdite
à `introspect` est passée (`usage: introspect --db PATH [--out FILE]`).

## 10. Récapitulatif d'un pipeline CI

```sh
export PATH="$HOME/.blood/bin:$PATH"

# 1. vérifier le schéma commité
blood run app.main -- verify

# 2. appliquer
blood run app.main -- migrate --db app.db

# 3. vérifier qu'aucune migration ne manque (drift / pending / stale)
blood run app.main -- check --db app.db
```

Un exemple complet de workflow (`generate` dans un dossier temporaire + `diff`, puis `verify`,
`migrate`, `check`) est dans `examples/ci/` et `.github/workflows/clot.yml`. Voir aussi
[`docs/cookbook.md`](cookbook.md) pour les 12 recettes API et [`docs/migrations.md`](migrations.md)
pour la politique de migration.

## 11. Parcours production (fichier SQLite)

Hors harnais mémoire (`sql.sqlite.Memory`), le CLI ouvre un vrai fichier SQLite via
`sql.sqlite.Open(path)` : pool libéré à la sortie du `provide`, `journal_mode = wal`,
`synchronous = NORMAL`, `foreign_keys = ON`. Le parcours est couvert par
`pkg/clot.cli/e2e_tests.blood` dans un dossier temporaire (`std.r#test.TempDir.with_prefix`).

Commandes testées (exemple `ci`, dossier temporaire `$DIR` ; sorties capturées réellement) :

```sh
export PATH="$HOME/.blood/bin:$PATH"
DIR=$(mktemp -d)
blood run ci.main -- generate init --dir "$DIR/migrations" --gen "$DIR/migrations.gen.blood"
blood run ci.main -- verify --dir "$DIR/migrations"
blood run ci.main -- migrate --db "$DIR/app.db" --dir "$DIR/migrations"
blood run ci.main -- check --db "$DIR/app.db" --dir "$DIR/migrations"
```

Sorties (exit **0**) :

```text
écrit $DIR/migrations/0001_init.sql
écrit $DIR/migrations.gen.blood
ok: migrations valides
migrations appliquées: 1
ok: base, migrations et modèle sont synchronisés
```

- `migrate` relancé est idempotent : `migrations appliquées: 0` (exit **0**), `check` reste à **0**.
- Les données écrites via une entité (`Author.create`, `Post.create`) dans `provide { sql.sqlite.Open(DB, .{}) } { … }`
  sont relues après fermeture/réouverture du pool (`Author.find_or_fail`, `query().all()`), et
  `sql.sqlite.Sqlite.pragma_str("journal_mode")?` vaut `"wal"`.
- Drift : une colonne ajoutée hors migration (ici via `sqlite3`, équivalent à
  `sql.exec("ALTER TABLE … ADD COLUMN …", [])`) fait sortir `check` en **1** :

```sh
sqlite3 "$DIR/app.db" "ALTER TABLE builds ADD COLUMN legacy TEXT;"
blood run ci.main -- check --db "$DIR/app.db" --dir "$DIR/migrations"
```

```text
drift: oui, migrations en attente: oui, migrations à générer: non
steps: 0, problems: 1
  problem builds.legacy MissingInDb: colonne absente du modèle (jamais de DROP)
```

Le dossier temporaire du test est supprimé par
`defer std.r#test.TempDir.close_quiet(move tmp)` ; le test exemple crée ses tables `authors`/`posts`
(une FK) avec `tables()` et passe par `generate`, `verify`, `migrate`, `check`.
