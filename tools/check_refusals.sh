#!/bin/sh
# Harnais compile-fail des refus de derive clot.
#
# Pour chaque `refusals/<cas>` : le package est compilé seul dans un workspace
# temporaire (copie de `pkg/clot` + `refusals/*`), sans toucher au workspace du repo.
# - cas de refus : `blood check` doit échouer, la sortie doit contenir
#   `rejected derive_attr` puis la ligne `/// expect: <motif>` du `main.blood` ;
# - cas témoin (`/// expect-ok`) : `blood check` doit réussir.
#
# Usage : sh tools/check_refusals.sh [chemin/vers/blood]
set -u
unset CDPATH BLOOD_DB
BLOOD_DAEMON=0
export BLOOD_DAEMON
blood=${1:-blood}
script_dir=$(dirname -- "$0") || exit 1
here=$(cd -- "$script_dir" && pwd -P) || exit 1
repo=$(cd -- "$here/.." && pwd -P) || exit 1

tmp=$(mktemp -d) || exit 1
[ -n "$tmp" ] || exit 1
cleanup() {
    [ -n "${tmp:-}" ] || return 0
    rm -rf -- "$tmp"
}
trap 'cleanup' EXIT
trap 'cleanup; trap - EXIT; exit 130' INT
trap 'cleanup; trap - EXIT; exit 143' TERM

ws="$tmp/ws"
mkdir -p -- "$ws/pkg" "$ws/refusals" || exit 1
cp -R -- "$repo/pkg/clot" "$ws/pkg/clot" || exit 1
cp -R -- "$repo/refusals/." "$ws/refusals/" || exit 1
cat > "$ws/workspace.blood" <<'EOF'
Workspace {
    toolchain: "0.0.21"
    members: ["pkg/clot", "refusals/*"]
    grants: [
        Grant { via: ["sql.sqlite", "bsqlite"], caps: [.Clock, .Fs, .Stdio] }
        Grant { via: ["sql.pg", "pg"], caps: [.Clock, .Fs, .Net, .Random] }
        Grant { via: ["sql.pg", "pg", "tls"], caps: [.Fs] }
        Grant { via: ["sql.pg", "pg", "tls.io"], caps: [.Fs, .Net] }
    ]
}
EOF

if ! (cd -- "$ws" && "$blood" --color never pkg lock >/dev/null); then
    printf 'KO setup: blood pkg lock a échoué dans le workspace temporaire\n' >&2
    exit 1
fi

fail=0
checked=0
for dir in "$repo/refusals"/*; do
    [ -d "$dir" ] || continue
    name=$(basename -- "$dir") || exit 1
    main="$dir/main.blood"
    if [ ! -f "$main" ]; then
        printf 'KO %s: main.blood manquant\n' "$name"
        fail=1
        continue
    fi
    checked=$((checked + 1))
    out=$(cd -- "$ws" && "$blood" --color never check "refusals/$name" 2>&1)
    rc=$?
    if grep -q '^/// expect-ok' "$main"; then
        if [ "$rc" -eq 0 ]; then
            printf 'OK %s (témoin positif)\n' "$name"
        else
            printf 'KO %s: le témoin positif aurait dû compiler (rc=%s)\n' "$name" "$rc"
            printf '%s\n' "$out" | head -n 5
            fail=1
        fi
        continue
    fi
    expect=$(sed -n 's/^\/\/\/ expect: //p' "$main" | head -n 1)
    if [ -z "$expect" ]; then
        printf 'KO %s: aucune ligne `/// expect:` dans main.blood\n' "$name"
        fail=1
        continue
    fi
    if [ "$rc" -eq 0 ]; then
        printf 'KO %s: compile alors qu'"'"'un refus était attendu\n' "$name"
        fail=1
        continue
    fi
    if ! printf '%s\n' "$out" | grep -Fq 'rejected derive_attr'; then
        printf 'KO %s: pas de diagnostic derive_attr (rc=%s)\n' "$name" "$rc"
        printf '%s\n' "$out" | head -n 5
        fail=1
        continue
    fi
    if ! printf '%s\n' "$out" | grep -Fq -- "$expect"; then
        printf 'KO %s: motif attendu absent: %s\n' "$name" "$expect"
        printf '%s\n' "$out" | head -n 5
        fail=1
        continue
    fi
    printf 'OK %s\n' "$name"
done

if [ "$checked" -eq 0 ]; then
    printf 'KO: aucune case dans refusals/\n' >&2
    fail=1
fi
exit "$fail"
