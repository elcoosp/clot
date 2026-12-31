#!/usr/bin/env python3
"""trace2blood.py — turn a TLC `-dumpTrace json` counterexample into a reviewed artifact.

Reads the JSON counterexample written by TLC (sTLA+ v1.14.0) and the TLC log, and writes:
  <name>.trace.md   deterministic step table (#, action, parameters, changed variables
                    before -> after) plus the violated invariant/property line.
  <name>_test.blood (only with --map) a draft Blood regression-test skeleton: one
                    comment per step and, for mapped actions, the Blood call template
                    with {param} placeholders substituted from the action's context.

stdlib only. Invoked by tools/tla/trace.sh.
"""
import argparse
import json
import os
import re
import sys

ERROR_RE = re.compile(r'^Error: (?:Invariant (\S+) is violated\.|Temporal property (\S+) was violated\.|(.+))$')


def canon(value):
    """Deterministic compact rendering of a TLA+ state value."""
    return json.dumps(value, sort_keys=True, separators=(", ", ": "), ensure_ascii=False)


def parse_violation(log_text):
    """Return (kind, subject, line) for the first invariant/property error line."""
    for raw in log_text.splitlines():
        line = raw.strip()
        if not line.startswith("Error:"):
            continue
        m = re.match(r'^Error: Invariant (\S+) is violated\.$', line)
        if m:
            return ("invariant", m.group(1), line)
        m = re.match(r'^Error: Temporal property (\S+) was violated\.$', line)
        if m:
            return ("property", m.group(1), line)
    for raw in log_text.splitlines():
        line = raw.strip()
        if line.startswith("Error:") and "counter-example" not in line and "behavior" not in line:
            return ("error", "", line)
    return (None, None, None)


def steps_of(trace):
    """Extract (prev_state, info, next_state) triples from the counterexample JSON."""
    ce = trace.get("counterexample", trace)
    out = []
    for entry in ce.get("action", []):
        # [ [stateNum, state], {name, location, context, parameters}, [stateNum, state] ]
        try:
            prev = entry[0][1]
            info = entry[1]
            nxt = entry[2][1]
        except (IndexError, KeyError, TypeError):
            continue
        out.append((prev, info, nxt))
    return out


def action_args(info):
    """(display args list, {param: value}) from the action info block."""
    ctx = info.get("context") or {}
    params = info.get("parameters")
    if params:
        names = [p for p in params if p in ctx]
    else:
        names = sorted(ctx)
    missing = [p for p in (params or []) if p not in ctx]
    pairs = [(n, ctx[n]) for n in names] + [(p, "?") for p in missing]
    return pairs


def arg_text(value):
    return value if isinstance(value, str) else canon(value)


def changed_vars(prev, nxt):
    keys = sorted(set(prev) | set(nxt))
    rows = []
    for k in keys:
        before = prev.get(k, "<absent>")
        after = nxt.get(k, "<absent>")
        if canon(before) != canon(after):
            rows.append((k, canon(before), canon(after)))
    return rows


def md_escape(text):
    return text.replace("|", "\\|").replace("\n", " ")


def read_map(path):
    """Parse a trace.map file: `Action <TAB> blood call template with {param} placeholders`."""
    mapping = {}
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "\t" in line:
                action, template = line.split("\t", 1)
            else:
                parts = line.split(None, 1)
                if len(parts) < 2:
                    print(f"trace2blood.py: {path}:{lineno}: expected `Action<TAB>template`", file=sys.stderr)
                    sys.exit(2)
                action, template = parts
            mapping[action.strip()] = template.strip()
    return mapping


def render_template(template, pairs):
    out = template
    for name, value in pairs:
        out = out.replace("{" + name + "}", arg_text(value))
    return out


def write_trace_md(path, name, model, cfg, violation, steps):
    kind, subject, line = violation
    lines = []
    lines.append(f"# TLC counterexample: {name}")
    lines.append("")
    lines.append(f"- Model: `{model}`")
    lines.append(f"- Config: `{cfg}`")
    if subject:
        label = "Violated invariant" if kind == "invariant" else "Violated property"
        lines.append(f"- {label}: `{subject}` — `{line}`")
    elif line:
        lines.append(f"- Error: `{line}`")
    else:
        lines.append("- Violated: (no error line found in the TLC log)")
    lines.append(f"- Steps: {len(steps)}")
    lines.append("- Generated from a TLC counterexample by `tools/tla/trace.sh` (sTLA+ v1.14.0 / TLC 2026.12.16).")
    lines.append("")
    lines.append("| # | Action | Parameters | Changed variables (before -> after) |")
    lines.append("|---|---|---|---|")
    for i, (prev, info, nxt) in enumerate(steps, 1):
        action = info.get("name", "?")
        pairs = action_args(info)
        params = ", ".join(f"{n} = {arg_text(v)}" for n, v in pairs) or "—"
        changes = changed_vars(prev, nxt)
        if not changes:
            change_text = "(no change — stuttering)"
        else:
            change_text = "; ".join(f"`{k}`: `{b}` -> `{a}`" for k, b, a in changes)
        lines.append(
            f"| {i} | `{md_escape(action)}` | {md_escape(params)} | {md_escape(change_text)} |"
        )
    lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def write_test_blood(path, name, model, cfg, violation, steps, mapping):
    kind, subject, line = violation
    violated = f"{kind} {subject}" if subject else (line or "error")
    lines = []
    lines.append("// DRAFT — generated from a TLC counterexample by tools/tla/trace2blood.py.")
    lines.append("// Not compiled: a regression-test skeleton mapping each modelled action to its")
    lines.append("// Blood call (see the map file); fill in fixtures and assertions before using it.")
    lines.append(f"// Model: {model}  Config: {cfg}  Violated: {violated}")
    lines.append(f'test "tla trace {name}" {{')
    for i, (prev, info, nxt) in enumerate(steps, 1):
        action = info.get("name", "?")
        pairs = action_args(info)
        sig = ", ".join(f"{n}={arg_text(v)}" for n, v in pairs)
        lines.append(f"    // step {i}: {action}({sig})")
        if action in mapping:
            lines.append(f"    {render_template(mapping[action], pairs)}")
        else:
            lines.append(f"    // TODO: map {action}({sig}) in the trace map file")
    lines.append("}")
    lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--trace", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="")
    ap.add_argument("--cfg", default="")
    ap.add_argument("--map", dest="map_file", default="")
    args = ap.parse_args()

    with open(args.trace, "r", encoding="utf-8") as fh:
        trace = json.load(fh)
    try:
        with open(args.log, "r", encoding="utf-8", errors="replace") as fh:
            log_text = fh.read()
    except OSError:
        log_text = ""

    violation = parse_violation(log_text)
    steps = steps_of(trace)
    if not steps:
        print("trace2blood.py: no steps found in the counterexample JSON", file=sys.stderr)
        sys.exit(1)

    os.makedirs(args.out, exist_ok=True)
    md_path = os.path.join(args.out, f"{args.name}.trace.md")
    write_trace_md(md_path, args.name, args.model, args.cfg, violation, steps)
    print(md_path)

    if args.map_file:
        mapping = read_map(args.map_file)
        blood_path = os.path.join(args.out, f"{args.name}_test.blood")
        write_test_blood(blood_path, args.name, args.model, args.cfg, violation, steps, mapping)
        print(blood_path)


if __name__ == "__main__":
    main()
