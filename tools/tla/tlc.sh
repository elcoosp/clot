#!/usr/bin/env bash
# tlc.sh — pinned runner for the sTLA+ TLC model checker (no JVM), multi-platform.
#
# The binary downloads once into STLA_HOME and is verified against the pinned sha256
# for the host platform (macOS arm64, Linux x86_64, Linux arm64). Vendored into a
# repository so a fresh clone (and a Linux CI job) runs the TLA gate with no setup.
#
# Tool: sTLA+ v1.14.0 (TLC 2026.12.16) from https://github.com/vjeux/stlaplus.
# Set STLA_BIN to use an already-installed stla binary instead of downloading;
# STLA_HOME relocates the cache (default ~/.capy/work/stla-1.14.0).
#
#   tools/tla/tlc.sh Spec.tla [Spec.cfg] [-- TLC args...]
#
#   Spec.cfg defaults to the .tla path with its extension replaced by .cfg.
#   Extra arguments after `--` are passed verbatim to `tlc`.
set -euo pipefail

STLA_VERSION="1.14.0"
STLA_BASE="https://github.com/vjeux/stlaplus/releases/download/v${STLA_VERSION}"
STLA_HOME="${STLA_HOME:-$HOME/.capy/work/stla-${STLA_VERSION}}"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    STLA_ASSET="stla-macos-arm64.tar.gz"
    STLA_SHA256="ba4c3862271a8852d55e7e765e84c4862202e58ead810ade4a55775c90b0b54a" ;;
  Linux-x86_64)
    STLA_ASSET="stla-linux-x86_64.tar.gz"
    STLA_SHA256="098b12961fc0aea8640978bff036dc89ae9000bd1437ceeb2e000be1bb6f59a4" ;;
  Linux-aarch64|Linux-arm64)
    STLA_ASSET="stla-linux-arm64.tar.gz"
    STLA_SHA256="44b82a0ba903504d03eef1b70d9a6f1c3ccf89270c80807ddd8bcae49f4d2658" ;;
  *)
    STLA_ASSET=""; STLA_SHA256="" ;;
esac

STLA_URL="${STLA_BASE}/${STLA_ASSET}"
STLA_BIN="${STLA_BIN:-${STLA_HOME}/stla/stla}"
STLA_ARCHIVE="${STLA_HOME}/${STLA_ASSET}"

die() { printf 'tlc.sh: %s\n' "$*" >&2; exit 1; }

ensure() {
  if [[ -x "${STLA_BIN}" ]]; then
    return 0
  fi
  [[ -n "${STLA_ASSET}" ]] || die "no pinned release for $(uname -s) $(uname -m); set STLA_BIN to a local stla binary"
  command -v curl >/dev/null || die "curl not found"
  command -v sha256sum >/dev/null || command -v shasum >/dev/null || die "sha256 tool not found"
  mkdir -p "${STLA_HOME}"
  if [[ ! -f "${STLA_ARCHIVE}" ]]; then
    printf 'tlc.sh: downloading sTLA+ v%s (%s) into %s\n' "${STLA_VERSION}" "${STLA_ASSET}" "${STLA_HOME}" >&2
    curl -fsSL --retry 3 -o "${STLA_ARCHIVE}.part" "${STLA_URL}" \
      || die "download failed: ${STLA_URL}"
    mv "${STLA_ARCHIVE}.part" "${STLA_ARCHIVE}"
  fi
  local got
  if command -v sha256sum >/dev/null; then
    got="$(sha256sum "${STLA_ARCHIVE}" | awk '{print $1}')"
  else
    got="$(shasum -a 256 "${STLA_ARCHIVE}" | awk '{print $1}')"
  fi
  [[ "${got}" == "${STLA_SHA256}" ]] \
    || die "sha256 mismatch: got ${got}, expected ${STLA_SHA256}"
  tar -xzf "${STLA_ARCHIVE}" -C "${STLA_HOME}"
  [[ -x "${STLA_BIN}" ]] || die "archive did not contain stla/stla"
  xattr -d com.apple.quarantine "${STLA_BIN}" 2>/dev/null || true
}

ensure

case "${1:-}" in
  ""|-h|--help)
    awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
    exit 0
    ;;
  --ensure)
    printf 'sTLA+ v%s ready at %s\n' "${STLA_VERSION}" "${STLA_BIN}"
    exit 0
    ;;
  --version)
    exec "${STLA_BIN}" --version
    ;;
esac

SPEC="$1"; shift
[[ -f "${SPEC}" ]] || die "spec not found: ${SPEC}"
if [[ $# -gt 0 && "${1}" != "--" ]]; then
  CFG="$1"; shift
else
  CFG="${SPEC%.tla}.cfg"
fi
[[ -f "${CFG}" ]] || die "config not found: ${CFG} (pass it explicitly or create ${CFG})"
if [[ $# -gt 0 && "${1}" == "--" ]]; then
  shift
  exec "${STLA_BIN}" tlc -config "${CFG}" "$@" "${SPEC}"
fi

exec "${STLA_BIN}" tlc -config "${CFG}" "${SPEC}"
