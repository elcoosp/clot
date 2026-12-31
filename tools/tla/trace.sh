#!/usr/bin/env bash
# trace.sh — turn a TLC counterexample into a replayable artifact (trace table + test draft).
#
#   tools/tla/trace.sh MODEL CFG [--map FILE] [--out DIR] [--name NAME] [--save]
#
# Runs the pinned sTLA+ TLC with `-dumpTrace json` inside a scratch copy of MODEL/CFG
# (TLC never writes into the repository), then calls tools/tla/trace2blood.py to write:
#
#   <NAME>.trace.md      step table (#, action, parameters, changed variables before ->
#                        after) and the violated invariant/property line.
#   <NAME>_test.blood    (with --map) draft regression-test skeleton: one comment per
#                        step, mapped actions get their Blood call template with
#                        {param} placeholders substituted, unmapped actions get a TODO.
#
# Map file format: one mapping per line, `Action<TAB>blood call template with {param}`;
# `#` starts a comment. Placeholders name the TLA+ action's parameters (e.g. `{w}`).
#
# Output directory: --out DIR, else --save writes the specs/traces/ of the repo the
# script lives in, else a fresh temp directory (its path is printed).
# NAME defaults to the config file's basename without `.cfg`.
# Exit 0 when a counterexample was dumped and converted; 1 when TLC found no
# counterexample (nothing to replay) or the trace could not be read.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TLC="${TLC_SH:-$SCRIPT_DIR/tlc.sh}"
PY="$(command -v python3 || true)"
[[ -n "$PY" ]] || { echo "trace.sh: python3 not found" >&2; exit 1; }

if [[ $# -lt 2 || "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

MODEL="$1"; CFG="$2"; shift 2
MAP=""; OUT=""; NAME=""; SAVE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --map) MAP="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    --save) SAVE=1; shift ;;
    -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "trace.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done

resolve() { # prefer cwd-relative, else repo-relative
  if [[ -f "$1" ]]; then printf '%s\n' "$1"; else printf '%s\n' "$ROOT/$1"; fi
}
MODEL_PATH="$(resolve "$MODEL")"
CFG_PATH="$(resolve "$CFG")"
[[ -f "$MODEL_PATH" ]] || { echo "trace.sh: model not found: $MODEL" >&2; exit 2; }
[[ -f "$CFG_PATH" ]] || { echo "trace.sh: config not found: $CFG" >&2; exit 2; }
if [[ -n "$MAP" ]]; then
  MAP_PATH="$(resolve "$MAP")"
  [[ -f "$MAP_PATH" ]] || { echo "trace.sh: map not found: $MAP" >&2; exit 2; }
fi
[[ -n "$NAME" ]] || NAME="$(basename "$CFG_PATH" .cfg)"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/tla-trace.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/run"
cp "$MODEL_PATH" "$WORK/run/$(basename "$MODEL_PATH")"
cp "$CFG_PATH" "$WORK/run/$(basename "$CFG_PATH")"
LOG="$WORK/tlc.log"
TRACE="$WORK/run/trace.json"

set +e
(cd "$WORK/run" && "$TLC" "$(basename "$MODEL_PATH")" "$(basename "$CFG_PATH")" -- \
  -dumpTrace json "$TRACE" -metadir "$WORK/run/meta" -workers "${TLA_WORKERS:-4}" > "$LOG" 2>&1)
code=$?
set -e

if [[ ! -s "$TRACE" ]]; then
  echo "trace.sh: TLC wrote no counterexample for $NAME (exit $code) — nothing to replay" >&2
  tail -20 "$LOG" >&2 || true
  exit 1
fi

if [[ -z "$OUT" ]]; then
  if [[ "$SAVE" -eq 1 ]]; then OUT="$ROOT/specs/traces"; else OUT="$(mktemp -d "${TMPDIR:-/tmp}/tla-traces.XXXXXX")"; fi
fi
mkdir -p "$OUT"
OUT_ABS="$(cd "$OUT" && pwd)"

ARGS=(--trace "$TRACE" --log "$LOG" --name "$NAME" --out "$OUT_ABS" --model "$MODEL" --cfg "$CFG")
[[ -n "$MAP" ]] && ARGS+=(--map "$MAP_PATH")
"$PY" "$SCRIPT_DIR/trace2blood.py" "${ARGS[@]}"
