#!/bin/sh
# check_docs.sh — verifies docs ↔ code convergence for clot.
#
# 1. No stale API pattern in the user documentation.
# 2. Every cited file path (docs/, pkg/, examples/, skills/, tools/, bench/,
#    fuzz/, refusals/, fixtures/, .github/) exists in the repository.
#
# Usage: sh tools/check_docs.sh   (from any directory)
# Exit 0 if conformant, 1 otherwise.

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

DOCS="README.md docs/spec.md docs/usage.md docs/cookbook.md skills/clot/SKILL.md"
status=0
checked_docs=0
checked_paths=0

for f in $DOCS; do
    if [ ! -f "$f" ]; then
        printf '[FAIL] missing doc: %s\n' "$f" >&2
        exit 1
    fi
    checked_docs=$((checked_docs + 1))
done
if [ "$checked_docs" -eq 0 ]; then
    printf '[FAIL] no documentation files found\n' >&2
    exit 1
fi

report() {
    printf '%s\n' "$*" >&2
}

check_pattern() {
    label=$1
    regex=$2
    hits=$(grep -nE -- "$regex" $DOCS 2>/dev/null || true)
    if [ -n "$hits" ]; then
        report ""
        report "[FAIL] stale pattern: $label"
        report "$hits"
        status=1
    fi
}

# --- 1. Stale API patterns ------------------------------------------------

check_pattern 'find_by_ (unique-field accessor removed)' 'find_by_'
check_pattern 'clot.migrate.apply (replaced by sql.migrate)' 'clot\.migrate\.apply'
check_pattern 'TableDef.as_table (removed, WP-7.3)' 'TableDef\.as_table'
check_pattern 'Error.NotFound (clot variant removed; sql.Error.NotFound remains valid)' \
    '(^|[^.[:alnum:]_])Error\.NotFound'
check_pattern '@clot.Entity(soft_delete: true) (replaced by @derive(clot.SoftDelete))' \
    '@clot\.Entity\([^)]*soft_delete'
check_pattern 'T.update(row ...) (replaced by T.save(row))' 'T\.update\(row'
check_pattern 'T.delete(id ...) (replaced by T.destroy(id))' 'T\.delete\(id'
check_pattern 'T.New as payload (replaced by T.ClotNew)' 'T\.New\b'
check_pattern 'T.Patch as payload (replaced by T.ClotPatch)' 'T\.Patch\b'

# --- 2. Cited file paths -------------------------------------------

# Generated artifacts, ignored by git.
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
        # Normalize trailing punctuation.
        p=$(printf '%s' "$raw" | sed -E 's/[].,;:)]+$//')
        checked_paths=$((checked_paths + 1))
        # Ignore patterns (globs, placeholders, ellipses).
        case "$p" in
            *'*'*|*'<'*|*'>'*|*'...'*|*'NNNN'*|*'$'*) continue ;;
        esac
        if allow_path "$p"; then
            continue
        fi
        if [ ! -e "$p" ]; then
            report "[FAIL] cited path not found in $f: $p"
            status=1
        fi
    done
done

if [ "$checked_paths" -eq 0 ]; then
    report "[FAIL] no cited paths checked"
    exit 1
fi

if [ "$status" -ne 0 ]; then
    report ""
    report "check_docs: failed (see above)."
    exit 1
fi

report "ok: docs conformant (stale patterns: 0, cited paths: all present)"
exit 0
