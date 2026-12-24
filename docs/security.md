# Sécurité — modèle de menace et garanties (WP-9.4)

Périmètre : `pkg/clot` (runtime ORM, `clot.migrate`), `pkg/clot.cli` (bibliothèque CLI),
scaffold `clot.migrate.scaffold_sqlite`. Les tests adverses sont dans
`pkg/clot/security_tests.blood` et `pkg/clot.cli/security_tests.blood`.

## Modèle de menace

Entrées considérées comme non fiables :

- **Valeurs de champs** : tout `str` / `Vec<u8>` fourni par l'appelant à `create`, `patch`, `filter`, etc.
- **Identifiants issus d'une base existante** : noms de tables, colonnes, index, FK lus par
  `introspect` (SQLite / PostgreSQL) ou reconstruits dans un `Catalog` — un attaquant qui contrôle
  un fichier SQLite ou un schéma peut y mettre des guillemets, des points-virgules ou des sauts de ligne.
- **Entrées CLI** (`argv`) : noms de migration, `--rename`, chemins `--db` / `--dir` / `--out` / `--gen`.
- **Fichiers `.sql` du dossier de migrations** : contenu arbitraire placé sur le disque (revue /
  chaîne d'approvisionnement).

Hors modèle de menace (assumés comme du code du développeur, exécutés tels quels) :

- le DDL `clot.Table.create_sql` (les `CREATE TABLE` du modèle Blood) ;
- le contenu SQL des fichiers de migration (un fichier `.sql` est un script exécuté par SQLite) ;
- les noms de table/colonne déclarés dans `@spatter.sqlite.Table(name: …)` et les champs Blood.

## Garanties

### Injection SQL par les valeurs

- Toutes les valeurs passent par des **paramètres liés** (`?`) via `sql` / `spatter` ; aucun `sql.frag`
  n'est construit à partir d'une valeur.
- Test : `create`/`patch`/`filter` avec `x'; DROP TABLE wp94_items; --`,
  `Robert'); DROP TABLE wp94_items; --`, guillemets et antislashs → valeur relue intacte, table
  toujours présente, une seule ligne. (`pkg/clot/security_tests.blood`)

### Injection SQL par les identifiants

- Tout SQL généré par `clot.migrate.diff` quote les identifiants avec des guillemets doubles
  **doublés** (`"` → `""`) : `ALTER TABLE … ADD COLUMN`, `ALTER TABLE … RENAME COLUMN`, `CREATE INDEX`.
- Test : table `users"; DROP TABLE x; --`, colonnes `weird"quote`, `a b`, `weird'quote`, `...`,
  index `idx"x` → le SQL généré est exactement quoté ; exécuté sur SQLite, il n'altère pas une table
  voisine. (`security_tests.blood`)
- `sql.ident` (dépendance `sql`) restreint les identifiants de PRAGMA/rejeu à
  `[A-Za-z_][A-Za-z0-9_]*` : un nom de table non identifiant fait échouer proprement
  l'introspection/le rejeu (`plan` / `generate` → exit 1, message, aucun fichier écrit).
- `--rename` n'accepte que `[a-z_][a-z0-9_]*` pour table / from / to, un seul `.` et un seul `:`.
  `users.a"b:c`, `users.a:b;DROP`, `users.old_name:name;DROP TABLE …` → exit 2, rien n'est écrit.
  (`pkg/clot.cli/security_tests.blood`)

### Scaffold `introspect`

- Les noms de table et de colonne sont filtrés : `attr_escape` (antislash, guillemet, saut de ligne)
  pour les attributs, `sanitize_ident` / `pascal_name` (`[a-z0-9_]`, préfixe `_` si chiffre) pour les
  identifiants Blood.
- **Correctif WP-9.4** : le commentaire `// default …` est passé par `attr_escape`, donc un
  `DEFAULT` multi-ligne (`(1 /*\npub struct Pwn {}\n*/ + 2)`) ne peut plus injecter de lignes de
  code Blood dans le source généré. Test direct (catalogue construit à la main) et test via une base
  SQLite réelle introspectée.
- Limite connue : deux colonnes hostiles peuvent être filtrées vers le même nom Blood (`a b`,
  `a-b` → `a_b`) ; le scaffold reste « à relire avant usage » et n'est pas garanti compilable.

### Fichiers de migration

- `verify` / `clot.migrate.verify_files` refusent `DROP`, `TRUNCATE`, `RENAME`, `ALTER … DROP` et
  `DELETE … FROM` sans marqueur `-- clot: destructive` en **première ligne non vide** (détection
  lexicale conservatrice, commentaires et littéraux ignorés).
- `migrate` applique la même vérification puis exige en plus `--allow-destructive` dès qu'un fichier
  porte le marqueur. Un `DROP` non marqué est refusé **même avec** `--allow-destructive`.
  Tests : `migrate` refuse → refuse sans flag → passe avec flag et applique le `DROP`.
- Noms de fichiers : `NNNN_[a-z0-9_]+.sql` uniquement (`0001_init.sql`) ; un nom invalide ou
  mal formé est refusé proprement (exit 1 côté CLI, `clot.Error.Usage` côté API). `generate` refuse
  `../x`, `../../etc/passwd`, espaces, `;`, tirets (exit 2, aucune écriture).

### Secrets et journaux

- `clot.LogQueries` n'émet que `kind`, `table` (si détectable dans le SQL) et `param_count` ; il
  n'émet **jamais** le texte SQL complet ni la valeur des paramètres.
- Test : insertion d'un secret `SECRET-WP94-9f3a7c` via `create`, `find` et `sql.exec` paramétré
  sous `clot.LogQueries` → aucune entrée `clot.query` ne contient le secret.
- Limite : le nom de table extrait du SQL est journalisé ; ne mettez pas de secret dans un identifiant.

### CLI : codes et chemins

- Codes stables : 0 succès, 1 bloqué / drift / erreur d'E-S / problème de migration, 2 usage.
- Base illisible ou non-SQLite (`--db`) et dossier de migrations mal formé → message sur stderr,
  exit 1, aucun trap. `--dir ../../etc` est un chemin local comme un autre (pas de sandbox ; dossier
  absent = liste vide côté `plan`/`verify`).
- Les chemins `--db`, `--dir`, `--out`, `--gen` sont écrits/lus avec les droits de l'utilisateur qui
  lance le CLI : ne pas exécuter `clot` avec des arguments non fiables sur des chemins sensibles.

## Limites assumées

- **`--allow-destructive` est un choix conscient** : avec un fichier marqué et le flag, tout le SQL
  du fichier est exécuté (y compris d'autres instructions destructives non détectées).
- Les fichiers `.sql` et les DDL `create_sql` sont exécutés tels quels : c'est le modèle de revue
  de code habituel qui s'applique.
- La détection « destructif » est lexicale : faux positifs acceptés ; chaînes dollar-quotées
  PostgreSQL (`$$…$$`) non reconnues ; un mot-clé formé via `COMMENT ON` n'est pas analysé. Elle
  n'est pas un analyseur SQL complet.
- Pas de chiffrement au repos, d'authentification ni de contrôle d'accès : SQLite local, mot de passe
  / réseau laissés à l'application hôte.
- Les identifiants non ASCII ou non `[A-Za-z_][A-Za-z0-9_]*` ne sont pas supportés par
  l'introspection PRAGMA (refus propre) ; le diff, lui, les quote correctement s'ils arrivent via un
  `Catalog`.
