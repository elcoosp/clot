#!/bin/sh
# check_docs.sh — vérifie la convergence docs ↔ code de clot.
#
# 1. Aucun motif d'API périmée dans la documentation utilisateur.
# 2. Chaque chemin de fichier cité (docs/, pkg/, examples/, skills/, tools/, bench/,
#    fuzz/, refusals/, fixtures/, .github/) existe dans le dépôt.
#
# Usage : sh tools/check_docs.sh   (depuis n'importe quel dossier)
# Exit 0 si conforme, 1 sinon.

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

DOCS="README.md docs/spec.md docs/usage.md docs/cookbook.md skills/clot/SKILL.md"
status=0

report() {
    printf '%s\n' "$*" >&2
}

check_pattern() {
    label=$1
    regex=$2
    hits=$(grep -nE -- "$regex" $DOCS 2>/dev/null || true)
    if [ -n "$hits" ]; then
        report ""
        report "[FAIL] motif périmé : $label"
        report "$hits"
        status=1
    fi
}

# --- 1. Motifs d'API périmée ------------------------------------------------

check_pattern 'find_by_ (accesseur par champ unique supprimé)' 'find_by_'
check_pattern 'clot.migrate.apply (remplacé par sql.migrate)' 'clot\.migrate\.apply'
check_pattern 'TableDef.as_table (retiré, WP-7.3)' 'TableDef\.as_table'
check_pattern 'Error.NotFound (variante clot retirée ; sql.Error.NotFound reste valide)' \
    '(^|[^.[:alnum:]_])Error\.NotFound'
check_pattern '@clot.Entity(soft_delete: true) (remplacé par @derive(clot.SoftDelete))' \
    '@clot\.Entity\([^)]*soft_delete'
check_pattern 'T.update(row ...) (remplacé par T.save(row))' 'T\.update\(row'
check_pattern 'T.delete(id ...) (remplacé par T.destroy(id))' 'T\.delete\(id'
check_pattern 'T.New comme payload (remplacé par T.ClotNew)' 'T\.New\b'
check_pattern 'T.Patch comme payload (remplacé par T.ClotPatch)' 'T\.Patch\b'

# --- 2. Chemins de fichiers cités -------------------------------------------

# Artefacts générés, ignorés par git.
allow_path() {
    case "$1" in
        bench/results.json) return 0 ;;
        *) return 1 ;;
    esac
}

report ""
for f in $DOCS; do
    paths=$(sed -E 's#https?://[^ )`]+##g' "$f" \
        | grep -oE '(docs|pkg|examples|skills|tools|bench|fuzz|refusals|fixtures|\.github)/[A-Za-z0-9_./-]+' \
        | sort -u || true)
    for raw in $paths; do
        # Normalise la ponctuation finale.
        p=$(printf '%s' "$raw" | sed -E 's/[].,;:)]+$//')
        # Ignore les motifs (globs, placeholders, ellipses).
        case "$p" in
            *'*'*|*'<'*|*'>'*|*'...'*|*'NNNN'*|*'$'*) continue ;;
        esac
        if allow_path "$p"; then
            continue
        fi
        if [ ! -e "$p" ]; then
            report "[FAIL] chemin cité introuvable dans $f : $p"
            status=1
        fi
    done
done

if [ "$status" -ne 0 ]; then
    report ""
    report "check_docs: échec (voir ci-dessus)."
    exit 1
fi

report "ok: docs conformes (motifs périmés: 0, chemins cités: tous présents)"
exit 0
