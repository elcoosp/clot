#!/usr/bin/env python3
"""Fuzz différentiel clot (catalog_from_ddl + diff) contre sqlite3 (module stdlib).

Génère des schémas SQLite aléatoires (types variés, STRICT, WITHOUT ROWID, CHECK,
NOT NULL/UNIQUE combinés, DEFAULT numériques/textes/boolean/NULL, PK simples ou composites,
AUTOINCREMENT, FK) et des évolutions (ajout de colonne, ajout de table, suppression de colonne,
changement de type, ajout d'UNIQUE), fait calculer par une sonde Blood
(`pkg/clot/migrate/differential_probe_tests.blood`) le catalogue direct et le plan `diff`,
puis compare à la vérité de sqlite3. Les DDL générés suivent les formes que
`spatter.sqlite.create_table_sql` sait émettre (pas de GENERATED, pas de REFERENCES sans
colonne cible, pas de FOREIGN KEY de table).

Usage : python3 fuzz/differential.py [--cases N] [--seed S]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TYPES = ["INTEGER", "TEXT", "REAL", "BLOB", "NUMERIC"]
# STRICT n'accepte que INT/INTEGER/REAL/TEXT/BLOB/ANY (spatter n'expose pas ANY).
STRICT_TYPES = ["INTEGER", "TEXT", "REAL", "BLOB"]
DEFAULTS = {
    "INTEGER": ["0", "1", "-5", "NULL", "TRUE", "FALSE"],
    "TEXT": ["'x'", "'a b'", "''", "'it''s'", "NULL", "'NULL'"],
    "REAL": ["0", "1.5", "-2.25", "NULL"],
    "BLOB": ["x'00'", "x'abcd'", "NULL"],
    "NUMERIC": ["0", "1.5", "-5", "NULL"],
}
CHECK_EXPR = {
    "INTEGER": '"{col}" >= 0',
    "TEXT": '"{col}" <> \'\'',
    "REAL": '"{col}" >= 0',
    "BLOB": '"{col}" IS NOT NULL',
    "NUMERIC": '"{col}" >= 0',
}
ACTIONS = ["NO ACTION", "CASCADE", "SET NULL", "RESTRICT"]


class Col:
    def __init__(self, name, typ, pk=False, autoinc=False, not_null=False,
                 default=None, unique=False, fk=None, check=None):
        self.name = name
        self.type = typ
        self.pk = pk
        self.autoinc = autoinc
        self.not_null = not_null
        self.default = default
        self.unique = unique
        self.fk = fk  # dict or None
        self.check = check  # expression SQL or None


class Tbl:
    def __init__(self, name, cols, composite_pk=False, uniques=None, strict=False,
                 without_rowid=False, checks=None):
        self.name = name
        self.cols = cols
        self.composite_pk = composite_pk
        self.uniques = uniques or []  # (nom ou None, tuple de colonnes)
        self.strict = strict
        self.without_rowid = without_rowid
        self.checks = checks or []  # (nom ou None, expression SQL)


class Schema:
    def __init__(self, tables):
        self.tables = tables

    def clone(self):
        out = []
        for t in self.tables:
            cols = []
            for c in t.cols:
                cols.append(Col(c.name, c.type, c.pk, c.autoinc, c.not_null, c.default,
                                c.unique, dict(c.fk) if c.fk else None, c.check))
            out.append(Tbl(t.name, cols, t.composite_pk, list(t.uniques), t.strict,
                           t.without_rowid, list(t.checks)))
        return Schema(out)

    def find(self, name):
        for t in self.tables:
            if t.name == name:
                return t
        return None

    def pk_col(self, name):
        t = self.find(name)
        for c in t.cols:
            if c.pk:
                return c
        return None


def quote_ident(s):
    return '"' + s.replace('"', '""') + '"'


def ddl_table(t):
    # Ordre et formes alignés sur spatter.sqlite.create_table_sql.
    parts = []
    for c in t.cols:
        seg = f"{quote_ident(c.name)} {c.type}"
        if c.pk and not t.composite_pk:
            seg += " PRIMARY KEY"
            if c.autoinc:
                seg += " AUTOINCREMENT"
        if c.not_null and not (c.pk and not t.composite_pk):
            seg += " NOT NULL"
        if c.unique:
            seg += " UNIQUE"
        if c.default is not None:
            seg += f" DEFAULT {c.default}"
        if c.fk:
            seg += f" REFERENCES {quote_ident(c.fk['to_table'])} ({quote_ident(c.fk['to_col'])})"
            if c.fk["on_delete"] != "NO ACTION":
                seg += f" ON DELETE {c.fk['on_delete']}"
            if c.fk["on_update"] != "NO ACTION":
                seg += f" ON UPDATE {c.fk['on_update']}"
        if c.check is not None:
            seg += f" CHECK ({c.check})"
        parts.append(seg)
    if t.composite_pk:
        pks = [c.name for c in t.cols if c.pk]
        parts.append("PRIMARY KEY (" + ", ".join(quote_ident(n) for n in pks) + ")")
    for name, cols in t.uniques:
        prefix = f"CONSTRAINT {quote_ident(name)} " if name else ""
        parts.append(prefix + "UNIQUE (" + ", ".join(quote_ident(n) for n in cols) + ")")
    for name, expr in t.checks:
        prefix = f"CONSTRAINT {quote_ident(name)} " if name else ""
        parts.append(prefix + f"CHECK ({expr})")
    out = f"CREATE TABLE IF NOT EXISTS {quote_ident(t.name)} ({', '.join(parts)})"
    if t.without_rowid and t.strict:
        out += " WITHOUT ROWID, STRICT"
    elif t.without_rowid:
        out += " WITHOUT ROWID"
    elif t.strict:
        out += " STRICT"
    return out


def ddl_schema(schema):
    return [(t.name, ddl_table(t)) for t in schema.tables]


def pick_fk(rng, schema, parent_names, self_nullable):
    if not parent_names:
        return None
    parent = rng.choice(parent_names)
    pcol = schema.pk_col(parent)
    return {
        "to_table": parent,
        "to_col": pcol.name,
        "on_delete": rng.choice(ACTIONS),
        "on_update": rng.choice(ACTIONS),
        "_ref_type": pcol.type,
    }


def make_table(rng, name, schema, parent_names, n_extra=None):
    mode = rng.choice(["int", "int", "int", "auto", "text", "composite"])
    strict = rng.random() < 0.25
    without_rowid = rng.random() < 0.20
    if mode == "auto" and without_rowid:
        without_rowid = False
    cols = []
    composite = False
    if mode == "int":
        cols.append(Col("id", "INTEGER", pk=True))
    elif mode == "auto":
        cols.append(Col("id", "INTEGER", pk=True, autoinc=True))
    elif mode == "text":
        cols.append(Col("k", "TEXT", pk=True))
    else:
        composite = True
        cols.append(Col("a", "INTEGER", pk=True, not_null=True))
        cols.append(Col("b", "TEXT", pk=True, not_null=True))
    if n_extra is None:
        n_extra = rng.randint(0, 3)
    for i in range(n_extra):
        cname = f"c{i}"
        typ = rng.choice(STRICT_TYPES if strict else TYPES)
        c = Col(cname, typ)
        kind = rng.randint(0, 10)
        if kind == 1:
            c.not_null = True
        elif kind == 2:
            c.default = rng.choice(DEFAULTS[typ])
        elif kind == 3:
            c.not_null = True
            c.default = rng.choice(DEFAULTS[typ])
        elif kind == 4:
            c.unique = True
        elif kind == 5:
            c.not_null = True
            c.unique = True
        elif kind in (6, 7):
            fk = pick_fk(rng, schema, parent_names, typ)
            if fk is not None:
                fk_type = fk.pop("_ref_type")
                c.type = fk_type
                c.fk = fk
                if kind == 7:
                    c.not_null = True
        elif kind == 8:
            c.check = CHECK_EXPR[typ].format(col=cname)
        elif kind == 9:
            c.not_null = True
            c.unique = True
            c.default = rng.choice(DEFAULTS[typ])
        elif kind == 10:
            c.unique = True
            c.default = rng.choice(DEFAULTS[typ])
        cols.append(c)
    uniques = []
    non_pk = [c for c in cols if not c.pk]
    if len(non_pk) >= 2 and rng.random() < 0.15:
        names = [c.name for c in non_pk]
        k = 2 if rng.random() < 0.5 else 1
        sel = tuple(sorted(rng.sample(names, k)))
        # pas de doublon avec un UNIQUE mono-colonne déjà présent
        if not (len(sel) == 1 and any(c.unique and c.name == sel[0] for c in cols)):
            uname = f"uq_{name}" if rng.random() < 0.3 else None
            uniques.append((uname, sel))
    checks = []
    if len(non_pk) >= 2 and rng.random() < 0.20:
        pair = rng.sample([c.name for c in non_pk], 2)
        cname = f"ck_{name}" if rng.random() < 0.3 else None
        checks.append((cname, f'"{pair[0]}" <> "{pair[1]}"'))
    return Tbl(name, cols, composite, uniques, strict, without_rowid, checks)


def gen_schema(rng):
    n_tables = rng.randint(1, 4)
    tables = []
    schema = Schema(tables)
    for ti in range(n_tables):
        parents = [t.name for t in tables]
        tables.append(make_table(rng, f"t{ti}", schema, parents))
    return schema


def new_col_name(tbl, prefix="n"):
    existing = {c.name for c in tbl.cols}
    i = 0
    while f"{prefix}{i}" in existing:
        i += 1
    return f"{prefix}{i}"


def ev_add_column(rng, schema):
    t = rng.choice(schema.tables)
    typ = rng.choice(STRICT_TYPES if t.strict else TYPES)
    c = Col(new_col_name(t), typ)
    kind = rng.randint(0, 2)
    if kind == 1:
        c.default = rng.choice(DEFAULTS[typ])
    elif kind == 2:
        c.not_null = True
        c.default = rng.choice(DEFAULTS[typ])
    t.cols.append(c)
    return True


def ev_add_table(rng, schema):
    names = {t.name for t in schema.tables}
    i = 0
    while f"t{i}" in names:
        i += 1
    parents = [t.name for t in schema.tables]
    t = make_table(rng, f"t{i}", schema, parents, n_extra=rng.randint(1, 2))
    schema.tables.append(t)
    return True


def ev_drop_column(rng, schema):
    cands = [(t, c) for t in schema.tables for c in t.cols if not c.pk]
    if not cands:
        return False
    t, c = rng.choice(cands)
    t.cols = [x for x in t.cols if x.name != c.name]
    t.uniques = [u for u in t.uniques if c.name not in u[1]]
    ref = f'"{c.name}"'
    t.checks = [ck for ck in t.checks if ref not in ck[1]]
    return True


def ev_change_type(rng, schema):
    cands = [(t, c) for t in schema.tables for c in t.cols if not c.pk]
    if not cands:
        return False
    t, c = rng.choice(cands)
    pool = STRICT_TYPES if t.strict else TYPES
    others = [x for x in pool if x != c.type]
    if not others:
        return False
    c.type = rng.choice(others)
    return True


def ev_add_unique(rng, schema):
    cands = []
    for t in schema.tables:
        for c in t.cols:
            if c.pk or c.unique:
                continue
            if any(len(u[1]) == 1 and u[1][0] == c.name for u in t.uniques):
                continue
            cands.append((t, c))
    if not cands:
        return False
    t, c = rng.choice(cands)
    c.unique = True
    return True


EVOLUTIONS = [ev_add_column, ev_add_table, ev_drop_column, ev_change_type, ev_add_unique]


# --- introspection sqlite3 + rendu canonique identique à clot.migrate.canonical ---

def norm_default(v):
    if v is None:
        return None
    t = v.strip()
    if t == "" or t.upper() == "NULL":
        return None
    return t


def esc(s):
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "|":
            out.append("\\p")
        else:
            out.append(ch)
    return "".join(out)


def introspect(conn):
    tables = []
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    for (name,) in rows:
        info = [list(r) for r in conn.execute(f'PRAGMA table_info("{name}")')]
        info.sort(key=lambda r: r[0])
        fk_rows = [list(r) for r in conn.execute(f'PRAGMA foreign_key_list("{name}")')]
        idx_rows = [list(r) for r in conn.execute(f'PRAGMA index_list("{name}")')]
        unique_single = []
        indexes = []
        for ir in idx_rows:
            idx_name, is_unique, origin = ir[1], ir[2], ir[3]
            iinfos = [list(r) for r in conn.execute(f'PRAGMA index_info("{idx_name}")')]
            iinfos.sort(key=lambda r: r[0])
            cols = [(r[2] if r[2] is not None else "") for r in iinfos]
            uniq = is_unique != 0
            if uniq and len(cols) == 1 and origin != "pk":
                unique_single.append(cols[0])
            indexes.append({"name": idx_name, "unique": uniq, "columns": cols})
        indexes.sort(key=lambda x: x["name"])
        cols_out = []
        for cid, cname, ctype, notnull, dflt, pk in info:
            cols_out.append({
                "name": cname,
                "sql_type": ctype.strip().upper(),
                "not_null": notnull != 0,
                "default_expr": norm_default(dflt),
                "pk": pk != 0,
                "unique": cname in unique_single,
            })
        fks = []
        for r in fk_rows:
            # id, seq, table, from, to, on_update, on_delete, match
            fks.append({
                "from": r[3],
                "to_table": r[2],
                "to_col": r[4],
                "on_delete": r[6],
                "on_update": r[5],
            })
        tables.append({"name": name, "columns": cols_out, "fks": fks, "indexes": indexes})

    def pk_of(table_name):
        for t in tables:
            if t["name"] == table_name:
                for c in t["columns"]:
                    if c["pk"]:
                        return c["name"]
        return ""

    for t in tables:
        for f in t["fks"]:
            if f["to_col"] is None:
                f["to_col"] = pk_of(f["to_table"])
        t["fks"].sort(key=lambda f: (f["from"], f["to_table"], f["to_col"], f["on_delete"], f["on_update"]))
    return tables


def canonical(tables):
    out = ["catalog v1"]
    for t in tables:
        out.append("table " + esc(t["name"]))
        for c in t["columns"]:
            d = "-" if c["default_expr"] is None else "=" + esc(c["default_expr"])
            out.append(
                f"col {esc(c['name'])}|{esc(c['sql_type'])}|nn={1 if c['not_null'] else 0}"
                f"|pk={1 if c['pk'] else 0}|uq={1 if c['unique'] else 0}|def={d}"
            )
        for f in t["fks"]:
            out.append(
                f"fk {esc(f['from'])}|{esc(f['to_table'])}|{esc(f['to_col'])}"
                f"|del={esc(f['on_delete'])}|upd={esc(f['on_update'])}"
            )
        for x in sorted(t["indexes"], key=lambda x: x["name"]):
            out.append(
                f"idx {esc(x['name'])}|uq={1 if x['unique'] else 0}"
                f"|cols={','.join(esc(c) for c in x['columns'])}"
            )
    return "\n".join(out) + "\n"


def problem_is_real(p, target_tables, live_tables):
    """Vrai si le problème signalé par diff correspond à une différence réelle sqlite3."""
    mt = next((t for t in target_tables if t["name"] == p["table"]), None)
    lt = next((t for t in live_tables if t["name"] == p["table"]), None)
    if mt is None:
        return False
    kind = p["kind"]
    if kind == "NeedsRewrite" and p["column"] == "":
        return lt is None
    mc = next((c for c in mt["columns"] if c["name"] == p["column"]), None)
    lc = next((c for c in lt["columns"] if c["name"] == p["column"]), None) if lt else None
    if kind == "MissingInDb":
        return lc is not None and mc is None
    if kind == "NeedsRewrite":
        return mc is not None and lc is None and (
            mc["pk"] or mc["unique"] or (mc["not_null"] and mc["default_expr"] is None))
    if kind == "ForeignKeyChanged":
        mf = [f for f in mt["fks"] if f["from"] == p["column"]]
        lf = [f for f in (lt["fks"] if lt else []) if f["from"] == p["column"]]
        return mf != lf
    if mc is None or lc is None:
        return False
    if kind == "TypeChanged":
        return mc["sql_type"].upper() != lc["sql_type"].upper()
    if kind == "NullabilityChanged":
        return mc["not_null"] != lc["not_null"]
    if kind == "DefaultChanged":
        return norm_default(mc["default_expr"]) != norm_default(lc["default_expr"])
    if kind == "UniqueChanged":
        return mc["unique"] != lc["unique"]
    if kind == "PrimaryKeyChanged":
        return mc["pk"] != lc["pk"]
    return False


def open_and_build(ddls):
    conn = sqlite3.connect(":memory:")
    for _, ddl in ddls:
        conn.execute(ddl)
    return conn


def build_canonical_tables(ddls):
    conn = open_and_build(ddls)
    try:
        tables = introspect(conn)
        return canonical(tables), tables
    finally:
        conn.close()


def build_canonical(ddls):
    return build_canonical_tables(ddls)[0]


def apply_steps_and_canonical(live_ddls, steps):
    conn = open_and_build(live_ddls)
    try:
        for s in steps:
            conn.execute(s["sql"])
        return canonical(introspect(conn))
    finally:
        conn.close()


def run_probe(cases):
    """Écrit le lot pour la sonde Blood et renvoie {id: résultat}."""
    with tempfile.TemporaryDirectory(prefix="clot-fuzzdiff-") as td:
        in_path = os.path.join(td, "cases.txt")
        out_path = os.path.join(td, "out.jsonl")
        lines = []
        for cid, target, live in cases:
            lines.append(f"#CASE {cid}")
            for name, ddl in target:
                lines.append(f"#M {name}|{ddl}")
            for name, ddl in live:
                lines.append(f"#C {name}|{ddl}")
        Path(in_path).write_text("\n".join(lines) + "\n")
        env = os.environ.copy()
        blood_bin = os.path.expanduser("~/.blood/bin")
        env["PATH"] = blood_bin + os.pathsep + env.get("PATH", "")
        env["CLOT_PROBE_IN"] = in_path
        env["CLOT_PROBE_OUT"] = out_path
        proc = subprocess.run(
            ["blood", "test", "pkg/clot", "-k", "differential probe"],
            cwd=str(REPO), env=env, capture_output=True, text=True, timeout=1800,
        )
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout[-4000:] + "\n" + proc.stderr[-4000:] + "\n")
            raise RuntimeError("échec de la sonde Blood (blood test)")
        if not os.path.exists(out_path):
            sys.stderr.write(proc.stdout[-4000:] + "\n" + proc.stderr[-4000:] + "\n")
            raise RuntimeError("la sonde Blood n'a pas écrit de sortie")
        results = {}
        for line in Path(out_path).read_text().splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            results[obj["id"]] = obj
        return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    t0 = time.time()
    cases = []
    for cid in range(args.cases):
        base = gen_schema(rng)
        target = base.clone()
        n_ev = rng.randint(1, 3)
        applied = 0
        attempts = 0
        while applied < n_ev and attempts < 20:
            attempts += 1
            fn = rng.choice(EVOLUTIONS)
            if fn(rng, target):
                applied += 1
        live_ddls = ddl_schema(base)
        target_ddls = ddl_schema(target)
        cases.append((str(cid), target_ddls, live_ddls))

    results = run_probe(cases)

    failures = []
    n_model_bad = 0
    n_live_bad = 0
    n_apply = 0
    n_blocked = 0
    n_steps = 0

    for cid, target_ddls, live_ddls in cases:
        res = results.get(cid)
        if res is None:
            failures.append((cid, "sonde: aucun résultat"))
            continue
        try:
            py_target, target_tables = build_canonical_tables(target_ddls)
        except sqlite3.Error as e:
            failures.append((cid, f"sqlite3 cible: {e}"))
            continue
        try:
            py_live, live_tables = build_canonical_tables(live_ddls)
        except sqlite3.Error as e:
            failures.append((cid, f"sqlite3 vivant: {e}"))
            continue

        # (a) équivalence du catalogue direct avec l'introspection sqlite3
        if res["model"] != py_target:
            n_model_bad += 1
            if len(failures) < 10:
                failures.append((cid, "catalog_from_ddl(cible) != sqlite3\n  clot:   "
                                  + res["model"][:400] + "\n  sqlite: " + py_target[:400]))
            continue
        if res["live"] != py_live:
            n_live_bad += 1
            if len(failures) < 10:
                failures.append((cid, "introspect_sqlite(vivant) != sqlite3\n  clot:   "
                                  + res["live"][:400] + "\n  sqlite: " + py_live[:400]))
            continue

        steps = res["steps"]
        problems = res["problems"]
        n_steps += len(steps)
        if problems:
            n_blocked += 1
            if any(s["destructive"] for s in steps):
                failures.append((cid, "plan bloquant avec un step destructif"))
                continue
            if py_live == py_target:
                failures.append((cid, "blocage à tort: catalogues sqlite3 identiques"))
                continue
            unreal = [p for p in problems if not problem_is_real(p, target_tables, live_tables)]
            if unreal and len(failures) < 10:
                failures.append((cid, "problem(s) sans différence réelle: "
                                  + str([(p["table"], p["column"], p["kind"]) for p in unreal])))
            continue

        n_apply += 1
        if any(s["destructive"] for s in steps):
            failures.append((cid, "0 problem mais step destructif"))
            continue
        try:
            got = apply_steps_and_canonical(live_ddls, steps)
        except sqlite3.Error as e:
            failures.append((cid, f"application des steps: {e}"))
            continue
        if got != py_target:
            if len(failures) < 10:
                failures.append((cid, "0 problem mais apply(steps) != cible\n  steps: "
                                  + str([s["sql"] for s in steps])[:400]
                                  + "\n  got:    " + got[:400]
                                  + "\n  attendu:" + py_target[:400]))

    elapsed = time.time() - t0
    for cid, msg in failures[:10]:
        print(f"ECHEC cas {cid}: {msg}")
    print(f"cas: {args.cases} (seed {args.seed}) en {elapsed:.2f}s")
    print(f"catalog_from_ddl(cible) != sqlite3: {n_model_bad}")
    print(f"introspect_sqlite(vivant) != sqlite3: {n_live_bad}")
    print(f"plans sans problem: {n_apply} (appliqués), bloquants: {n_blocked}, steps: {n_steps}")
    print(f"échecs: {len(failures)}")
    if failures:
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
