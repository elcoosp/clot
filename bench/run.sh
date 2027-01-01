#!/bin/sh
# Runs the bench in release (default) or dev mode.
# Options: --release (default), --dev, --quick (20 iterations, ~1 s).
# Variables: CLOT_BENCH_ITERS=N (default 200), CLOT_BENCH_CPU (default auto).
# Writes bench/results.json and prints the table (stdout).
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"

DEV=0
QUICK=0
for arg in "$@"; do
    case "$arg" in
        --dev) DEV=1 ;;
        --release) DEV=0 ;;
        --quick) QUICK=1 ;;
        *) echo "usage: $0 [--release|--dev] [--quick]" >&2; exit 2 ;;
    esac
done

if [ "$QUICK" = 1 ] && [ -z "${CLOT_BENCH_ITERS:-}" ]; then
    CLOT_BENCH_ITERS=20
fi
export CLOT_BENCH_ITERS="${CLOT_BENCH_ITERS:-200}"
if [ "$DEV" = 1 ]; then
    export CLOT_BENCH_MODE=dev
else
    export CLOT_BENCH_MODE=release
fi
export CLOT_BENCH_OS="$(uname -s) $(uname -r)"
export CLOT_BENCH_ARCH="$(uname -m)"
if [ -z "${CLOT_BENCH_CPU:-}" ]; then
    if command -v sysctl >/dev/null 2>&1; then
        CLOT_BENCH_CPU="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo unknown)"
    elif [ -r /proc/cpuinfo ]; then
        CLOT_BENCH_CPU="$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
    else
        CLOT_BENCH_CPU="unknown"
    fi
fi
export CLOT_BENCH_CPU
if [ -z "${CLOT_BENCH_BLOOD_VERSION:-}" ]; then
    CLOT_BENCH_BLOOD_VERSION="$(sed -n 's/^[[:space:]]*toolchain:[[:space:]]*"\([^"]*\)".*/\1/p' workspace.blood | head -n 1)"
    if [ -z "$CLOT_BENCH_BLOOD_VERSION" ]; then CLOT_BENCH_BLOOD_VERSION="unknown"; fi
fi
export CLOT_BENCH_BLOOD_VERSION
if [ -z "${BLOOD_TEST_TIMEOUT_MS:-}" ]; then
    BLOOD_TEST_TIMEOUT_MS=600000
fi
export BLOOD_TEST_TIMEOUT_MS

if [ "$DEV" = 1 ]; then
    exec blood test bench --dev --show-output
fi
exec blood test bench --release --show-output
