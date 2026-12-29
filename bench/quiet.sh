#!/bin/sh
# Release bench for a quiet host (load average < 8, 5 samples per scenario).
# Usage: sh bench/quiet.sh
set -eu
cd "$(dirname "$0")/.."
load=$(uptime | sed -E 's/.*load averages?: //' | awk '{print $1}')
awk -v l="$load" 'BEGIN { exit !(l < 8) }' || {
    echo "host is not quiet: load average $load (want < 8)" >&2
    exit 3
}
export CLOT_BENCH_ITERS="${CLOT_BENCH_ITERS:-5}"
echo "quiet host: load average $load, iterations=$CLOT_BENCH_ITERS" >&2
exec ./bench/run.sh --release
