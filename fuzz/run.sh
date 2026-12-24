#!/bin/sh
# Lance le fuzz de convergence (24 seeds LCG, générateur Blood dans le test).
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
exec blood test pkg/clot -k convergence "$@"
