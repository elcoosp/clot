#!/bin/sh
# Compile-fail harness for clot derive refusals.
#
# For each `refusals/<case>`: the package is compiled alone in a temporary
# workspace (copy of `pkg/clot` + `refusals/*`), without touching the repo workspace.
# - refusal case: `blood check` must fail, the output must contain
#   `rejected derive_attr` then the line `/// expect: <pattern>` of `main.blood`;
# - control case (`/// expect-ok`): `blood check` must succeed.
#
# Usage: sh tools/check_refusals.sh [path/to/blood]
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
    toolchain: "0.0.28"
    members: ["pkg/clot", "refusals/*"]
    grants: [
        Grant { via: ["sql.sqlite", "bsqlite"], source: .Blood, caps: [.Clock, .Fs, .Process, .Random, .Stdio, .Tty] }
        Grant { via: ["sql.pg", "pg"], source: .Blood, caps: [.Clock, .Fs, .Net, .Random] }
        Grant { via: ["sql.pg", "pg", "tls.io"], source: .Blood, caps: [.Fs, .Net] }
        Grant { via: ["tls.awslc", "tls"], source: .Blood, caps: [.Fs] }
    ]
}
EOF

if ! (cd -- "$ws" && "$blood" --color never pkg lock >/dev/null); then
    printf 'KO setup: blood pkg lock failed in the temporary workspace\n' >&2
    exit 1
fi

fail=0
checked=0
for dir in "$repo/refusals"/*; do
    [ -d "$dir" ] || continue
    name=$(basename -- "$dir") || exit 1
    main="$dir/main.blood"
    if [ ! -f "$main" ]; then
        printf 'KO %s: missing main.blood\n' "$name"
        fail=1
        continue
    fi
    checked=$((checked + 1))
    out=$(cd -- "$ws" && "$blood" --color never check "refusals/$name" 2>&1)
    rc=$?
    if grep -q '^/// expect-ok' "$main"; then
        if [ "$rc" -eq 0 ]; then
            printf 'OK %s (positive control)\n' "$name"
        else
            printf 'KO %s: the positive control should have compiled (rc=%s)\n' "$name" "$rc"
            printf '%s\n' "$out" | head -n 5
            fail=1
        fi
        continue
    fi
    expect=$(sed -n 's/^\/\/\/ expect: //p' "$main" | head -n 1)
    if [ -z "$expect" ]; then
        printf 'KO %s: no `/// expect:` line in main.blood\n' "$name"
        fail=1
        continue
    fi
    if [ "$rc" -eq 0 ]; then
        printf 'KO %s: compiles although a refusal was expected\n' "$name"
        fail=1
        continue
    fi
    if ! printf '%s\n' "$out" | grep -Fq 'rejected derive_attr'; then
        printf 'KO %s: no derive_attr diagnostic (rc=%s)\n' "$name" "$rc"
        printf '%s\n' "$out" | head -n 5
        fail=1
        continue
    fi
    if ! printf '%s\n' "$out" | grep -Fq -- "$expect"; then
        printf 'KO %s: expected pattern absent: %s\n' "$name" "$expect"
        printf '%s\n' "$out" | head -n 5
        fail=1
        continue
    fi
    printf 'OK %s\n' "$name"
done

if [ "$checked" -eq 0 ]; then
    printf 'KO: no case in refusals/\n' >&2
    fail=1
fi
exit "$fail"
