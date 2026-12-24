#!/bin/sh
# Lance le bench (release par défaut, ou --dev). Écrit bench/results.json.
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
if [ "${1:-}" = "--dev" ]; then
    shift
    exec blood test bench --dev --show-output "$@"
fi
if [ "${1:-}" = "--release" ]; then
    shift
fi
exec blood test bench --release --show-output "$@"
