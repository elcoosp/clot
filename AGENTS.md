# AGENTS.md — clot

## Carte rapide

- [`docs/architecture.md`](docs/architecture.md) — couches, invariants, carte des modules, ADR, points d'extension.
- [`docs/contributing.md`](docs/contributing.md) — boucle de dev, 10 gates, ownership, PR contract, ajout de derive, pièges toolchain.
- [`docs/spec.md`](docs/spec.md) · [`docs/contracts.md`](docs/contracts.md) · [`docs/roadmap.md`](docs/roadmap.md) · [`docs/status.md`](docs/status.md).
- [`docs/usage.md`](docs/usage.md) · [`docs/cookbook.md`](docs/cookbook.md) · [`skills/clot/SKILL.md`](skills/clot/SKILL.md).

Les 5 commandes utiles :

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                                                      # type + ownership, tout le workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test                   # 0 finding
blood test pkg/clot -k "<motif>"                                 # tests ciblés
blood test pkg/clot pkg/clot.cli pkg/clot.test examples/blog bench   # suite complète
sh tools/check_refusals.sh                                       # refus de derive (compile-fail)
```

## Commandes

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check                                                     # type + ownership, tout le workspace
blood lint pkg/clot pkg/clot.cli pkg/clot.test                  # lint, zéro warning
blood test pkg/clot -k "<motif>"                                # tests ciblés
blood test pkg/clot pkg/clot.cli pkg/clot.test                  # suite complète
blood run clot.cli.main -- <args>                               # CLI (quand il existe)
```

Toolchain : Blood **0.0.21** (pinné dans `workspace.blood`). `blood` s'installe via
`curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh`.
Ne pas changer la version du toolchain sans PR « contract ».

## Ordre de lecture (avant de coder)

1. `docs/spec.md` — la loi : API, sémantique, invariants, gates.
2. `docs/contracts.md` — signatures gelées.
3. `docs/roadmap.md` — ton WP, ses fichiers, ses dépendances, sa gate.
4. `docs/migrations.md` — politique de migration.
5. `skills/clot/SKILL.md` — recettes.

## Règles non négociables

- **N'édite que les fichiers de ton work package** (carte d'ownership dans `docs/roadmap.md` §1).
  Un changement de contrat = PR « contract », pas un edit sauvage.
- **N'utilise que l'API publique** de `spatter` et `sql` : jamais `sql.internal.*`, jamais `spatter.internal.*`
  hors de ce qui est `pub`. `rg '\.internal\.' pkg/clot` doit rester propre.
- **Aucun `DROP`, `RENAME`, `TRUNCATE`, `DELETE` généré** par `generate`/`plan` hors marqueur explicite.
- **Pas de SQL écrit à la main** quand spatter le produit : `spatter.select/insert/update/delete`.
- Blood : `//` et `///` seulement, pas de `;`, `fn f(x: T) -> U needs { S } fails { E }`, pas d'imports
  (chemins complets `spatter.select`, `sql.Db`, `clot.Error`).
- Erreurs de base : `fails { sql.Error }` tel quel, jamais enveloppées.
- `.clone()` explicite, pas de fuite de vue (`view str` → `.to_owned()`), params `move` si on les consomme.
- Tests dans `*_tests.blood` ; `provide { std.sys.Clock.Fixed, sql.sqlite.Memory }` pour les tests DB.
- Zéro `todo` non suivi : un manque = `fail clot.Error.Usage` ou une issue dans le rapport final.

## Conventions de code

- `namespace clot` / `namespace clot.migrate` / `namespace clot.cli`.
- `pub` sur tout ce qui est exporté, `priv` sur les helpers.
- Les bornes de tableaux : `u64`, index `0u64..n`, littéraux suffixés (`0i64`, `1u64`) comme dans `pkg/sql`.
- Un fichier = un namespace = un sujet ; ≤ 400 lignes hors tests par PR.

## Définition de Done (chaque WP)

- `blood check` vert, `blood lint` zéro warning, `blood test` vert sur tes fichiers.
- Tests ajoutés (unitaires + intégration SQLite mémoire quand il y a du SQL).
- Goldens / tests de refus à jour le cas échéant.
- Rapport final : WP, fichiers touchés, commandes exécutées + résultat, écarts/limites, commit SHA.
