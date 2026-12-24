#!/bin/sh
# Runs the convergence fuzz (24 LCG seeds, Blood generator in the test).
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
exec blood test pkg/clot -k convergence "$@"
