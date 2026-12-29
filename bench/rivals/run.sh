#!/bin/sh
# Reproducible rival micro-bench (internal): clot (via bench) and Ferrocrit (pinned SHA).
# Results: docs/internal/rivals.md
# Usage: sh bench/rivals/run.sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
export PATH="$HOME/.blood/bin:$PATH"

FERR_CRIT_SHA=cf51624deb782a80df9792151263c4489e06c1c8
SPATTER_SHA=7e1a68dfb01dbce2779e3299ffa947d6d9a753db

cp bench/rivals/rivals_probe_tests.blood bench/src/rivals_probe_tests.blood
cleanup() {
    rm -f bench/src/rivals_probe_tests.blood
    rm -rf "${TMPDIR:-/tmp}/clot-rivals"
}
trap cleanup EXIT INT TERM

echo "== clot (Blood $(blood --version | awk '{print $2}'), release) =="
blood test bench --release -k "rivals probe" --show-output 2>&1 \
    | grep -E '^(clot_|spatter_)' || true

echo "== ferrocrit @ $FERR_CRIT_SHA =="
mkdir -p "${TMPDIR:-/tmp}/clot-rivals"
git clone -q https://github.com/ssraavi/Ferrocrit "${TMPDIR:-/tmp}/clot-rivals/ferrocrit"
git -C "${TMPDIR:-/tmp}/clot-rivals/ferrocrit" checkout -q "$FERR_CRIT_SHA" 2>/dev/null || true
cd "${TMPDIR:-/tmp}/clot-rivals/ferrocrit"
BLOOD_TOOLCHAIN=local blood pkg update >/dev/null
BLOOD_TOOLCHAIN=local blood run --release bench.micro.main 2>&1 \
    | grep -E '^orm/(queryset_build|compile/sqlite|sqlite_fetch_100_rows|get_by_pk)' || true

echo "== spatter @ $SPATTER_SHA (query build/compile only) =="
# spatter is already a clot dependency (pinned in pkg/clot/package.blood);
# spatter_query_build_compile above is measured against that pin.
