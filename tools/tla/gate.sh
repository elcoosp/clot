#!/usr/bin/env bash
# gate.sh — drive the TLA+ runs of specs/tla.runs through the pinned sTLA+ TLC.
#
# Manifest: specs/tla.runs (override with TLA_RUNS), one run per whitespace-separated line:
#
#     name  model  config  expect
#
# `#` starts a comment; blank lines are ignored. `expect` is `ok` (invariants hold, TLC
# exits 0) or `violation` (TLC finds the counterexample, exits non-zero). Every run must
# generate states ("zero work is a failure"), and the manifest must contain at least one
# `ok` run and at least one `violation` run: a model with no mutant proves nothing and
# the gate fails.
#
# Usage: tools/tla/gate.sh [--json gates/TLA1.json] [--manifest specs/tla.runs] [--only NAME]
# Exit: 0 when every run has its expected verdict; 1 otherwise; 2 on a setup error.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TLC="${TLC_SH:-$ROOT/tools/tla/tlc.sh}"
MANIFEST="${TLA_RUNS:-$ROOT/specs/tla.runs}"
JSON=""
ONLY=""
WORKERS="${TLA_WORKERS:-4}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --json) JSON="$2"; shift 2 ;;
    --manifest) MANIFEST="$2"; shift 2 ;;
    --only) ONLY="$2"; shift 2 ;;
    -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "gate.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done

[[ -x "$TLC" ]] || { echo "gate.sh: runner not executable: $TLC" >&2; exit 2; }
[[ -f "$MANIFEST" ]] || { echo "gate.sh: manifest not found: $MANIFEST" >&2; exit 2; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/tla-gate.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

fail() { echo "tla gate: FAIL — $*" >&2; exit 1; }

states_of() { # <log> -> "generated distinct" (empty when TLC printed none)
  grep -E 'states generated, [0-9,]+ distinct states found' "$1" | tail -1 \
    | sed -E 's/^([0-9,]+) states generated, ([0-9,]+) distinct states found.*/\1 \2/' \
    | tr -d ','
}

violated() { # <log> -> true when TLC reported an invariant or property violation
  grep -qE 'Error: .*(violated|found)|Invariant .* is violated|Temporal propert(y|ies) .*(was|were) violated' "$1"
}

ok_count=0
violation_count=0
runs=()
failures=0

while read -r name model cfg expect _rest; do
  [[ -z "${name:-}" || "${name:0:1}" == "#" ]] && continue
  [[ -n "$ONLY" && "$name" != "$ONLY" ]] && continue
  case "$expect" in
    ok|violation) ;;
    *) fail "run $name: expect must be ok or violation, got '${expect:-}'" ;;
  esac
  [[ -f "$ROOT/$model" ]] || fail "run $name: model not found: $model"
  [[ -f "$ROOT/$cfg" ]] || fail "run $name: config not found: $cfg"

  local_dir="$WORK/$name"
  mkdir -p "$local_dir"
  cp "$ROOT/$model" "$local_dir/$(basename "$model")"
  cp "$ROOT/$cfg" "$local_dir/$(basename "$cfg")"
  log="$WORK/$name.log"
  set +e
  (cd "$local_dir" && "$TLC" "$(basename "$model")" "$(basename "$cfg")" -- -metadir "$local_dir/meta" -workers "$WORKERS" > "$log" 2>&1)
  code=$?
  set -e

  counts="$(states_of "$log" || true)"
  gen="$(echo "$counts" | awk '{print $1}')"
  dis="$(echo "$counts" | awk '{print $2}')"
  if [[ -z "$gen" || "$gen" -eq 0 ]]; then
    tail -20 "$log" >&2 || true
    fail "run $name generated zero states (zero work is a failure)"
  fi

  status="failed"
  if [[ "$expect" == "ok" ]]; then
    if [[ "$code" -eq 0 ]] && ! violated "$log"; then status="passed"; ok_count=$((ok_count + 1))
    else failures=$((failures + 1)); fi
  else
    if [[ "$code" -ne 0 ]] || violated "$log"; then status="passed"; violation_count=$((violation_count + 1))
    else failures=$((failures + 1)); fi
  fi
  if [[ "$status" == "failed" ]]; then
    echo "tla gate: run $name FAILED (expect $expect, exit $code)" >&2
    tail -25 "$log" >&2 || true
  else
    printf 'tla gate: %-18s %-9s %s states generated, %s distinct\n' "$name" "$expect" "$gen" "$dis"
  fi
  runs+=("$name|$model|$cfg|$expect|$gen|$dis|$status")
done < "$MANIFEST"

[[ ${#runs[@]} -gt 0 ]] || fail "no runs matched the manifest (nothing tested is a failure)"
[[ "$ok_count" -gt 0 ]] || fail "no passing 'ok' run in the manifest"
[[ "$violation_count" -gt 0 ]] || fail "no 'violation' run in the manifest (add a mutant config: a model with no sensitive mutant proves nothing)"
[[ "$failures" -eq 0 ]] || fail "$failures run(s) did not have their expected verdict"

# Manifest drift: a config next to the manifest that belongs to a model the manifest
# runs (<model-stem>*.cfg) must itself be listed, so a dropped mutant cannot sit in
# specs/ looking like evidence.
manifest_dir="$(cd "$(dirname "$MANIFEST")" && pwd)"
mapfile -t model_stems < <(
  awk 'NF >= 4 && $1 !~ /^#/ { print $2 }' "$MANIFEST" \
    | while read -r m; do basename "$m" .tla; done | sort -u
)
shopt -s nullglob
for cfg_file in "$manifest_dir"/*.cfg; do
  base="$(basename "$cfg_file")"
  belongs=0
  for stem in "${model_stems[@]}"; do
    if [[ "$base" == "$stem.cfg" || "$base" == "$stem"-*.cfg ]]; then belongs=1; break; fi
  done
  [[ "$belongs" -eq 1 ]] || continue
  rel="${cfg_file#"$ROOT"/}"
  if ! grep -qF -- "$rel" "$MANIFEST" && ! grep -qF -- "$base" "$MANIFEST"; then
    fail "config $rel is not listed in $MANIFEST (manifest drift: an unrun config proves nothing)"
  fi
done
shopt -u nullglob

if [[ -n "$JSON" ]]; then
  out="$JSON"; [[ "$JSON" = /* ]] || out="$ROOT/$JSON"
  mkdir -p "$(dirname "$out")"
  manifest_shown="${MANIFEST#"$ROOT"/}"
  {
    printf '{\n'
    printf '  "gate": "TLA",\n'
    printf '  "date": "%s",\n' "$(date +%Y-%m-%d)"
    printf '  "tool": "%s",\n' "$("$TLC" --version 2>/dev/null | head -1 | tr -d '\n' | sed 's/"/\\"/g' || echo unknown)"
    printf '  "manifest": "%s",\n' "$manifest_shown"
    printf '  "runs": [\n'
    n=0
    for r in "${runs[@]}"; do
      IFS='|' read -r name model cfg expect gen dis status <<< "$r"
      n=$((n + 1))
      sep=","; [[ $n -eq ${#runs[@]} ]] && sep=""
      printf '    { "name": "%s", "model": "%s", "config": "%s", "expect": "%s", "states_generated": %s, "distinct_states": %s, "status": "%s" }%s\n' \
        "$name" "$model" "$cfg" "$expect" "$gen" "$dis" "$status" "$sep"
    done
    printf '  ],\n'
    printf '  "ok_runs": %s,\n' "$ok_count"
    printf '  "violation_runs": %s,\n' "$violation_count"
    printf '  "status": "green"\n'
    printf '}\n'
  } > "$out"
  echo "tla gate: wrote $out"
fi

echo "tla gate: PASS ($ok_count ok, $violation_count violation runs)"
