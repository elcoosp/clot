#!/bin/sh
# Runs the convergence fuzz (24 LCG seeds, Blood generator in the test).
# With `orm`, runs the ORM-level differential fuzz instead:
#   ./fuzz/run.sh orm --steps 200 --seed 1,2,3,4,5
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
if [ "${1:-}" = "orm" ]; then
    shift
    exec python3 fuzz/orm_differential.py "$@"
fi
exec blood test pkg/clot -k convergence "$@"
