#!/usr/bin/env bash
# Install the pinned Blood toolchain (workspace.blood: 0.0.23) in the Vercel
# Node build image (Amazon Linux 2023, x86_64). Idempotent.
set -euo pipefail

BLOOD_VERSION="${BLOOD_VERSION:-0.0.23}"
if [ -x "${HOME}/.blood/bin/blood" ]; then
  "${HOME}/.blood/bin/blood" --version || true
fi
curl -fsSL "https://raw.githubusercontent.com/anomalyco/blood/v${BLOOD_VERSION}/tools/install/install.sh" -o /tmp/install-blood.sh
sh /tmp/install-blood.sh --version "${BLOOD_VERSION}"
export PATH="${HOME}/.blood/bin:${PATH}"
blood --version
