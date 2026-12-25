#!/usr/bin/env bash
# Vercel build command (Node.js function path). Runs in the Vercel build image
# (Amazon Linux 2023, x86_64).
#
#   BLOODBANK_ENTRY=bloodbank_hyper.main  -> also compile the Blood API binary
#   (leave unset to build the frontend only)
#
# Note: the Amazon Linux 2023 build image ships Clang 15, while Blood needs
# Clang 16+. If the binary build fails on clang, use the Container Runtime
# path (Dockerfile) instead; see README.md.
set -euo pipefail

if [ -n "${BLOODBANK_ENTRY:-}" ]; then
  bash examples/bloodbank-deploy/scripts/install-blood.sh
  export PATH="${HOME}/.blood/bin:${PATH}"
  if [ -f package.lock ]; then blood pkg fetch; fi
  mkdir -p examples/bloodbank-deploy/bin
  BLOOD_CPU="${BLOOD_CPU:-generic}" \
    blood build "${BLOODBANK_ENTRY}" --release -o examples/bloodbank-deploy/bin/bloodbank-api
  ls -l examples/bloodbank-deploy/bin/bloodbank-api
fi

if [ -f examples/bloodbank-web/package.json ] && grep -q '"build"' examples/bloodbank-web/package.json; then
  (cd examples/bloodbank-web && npm install && npm run build)
fi
