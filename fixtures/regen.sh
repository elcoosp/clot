#!/bin/sh
# Regenerates the G3 migration golden files (expected.txt / expected.json) from the scenario inputs.
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
CLOT_FIXTURE_REGEN=1 blood test pkg/clot.cli -k fixtures
