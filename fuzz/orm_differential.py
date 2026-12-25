#!/usr/bin/env python3
"""ORM-level differential fuzz: clot entity/relations operations vs a sqlite3 reference model.

Generates a deterministic (seed) sequence of entity operations (create, patch, patch_at,
save with version CAS, upsert, keyset page, destroy, relations load with has_many limit
and has_one), runs it through a Blood probe (`pkg/clot/orm_fuzz_probe_tests.blood`) that
executes each operation with clot, then compares the outcome and the full database state
(users, posts, profiles) after every step against a plain sqlite3 reference model.

Usage: python3 fuzz/orm_differential.py [--steps N] [--seed S]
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
NAMES = ["ada", "bob", "cy", "dan", "eve", "fay"]
TITLES = ["a", "b", "c", "d", "x", "y"]
BIOS = ["short", "bio-a", "bio-b"]


def init_schema(conn):
    conn.execute(
        "CREATE TABLE fz_users ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "email TEXT NOT NULL UNIQUE, "
        "name TEXT NOT NULL, "
        "score INTEGER NOT NULL DEFAULT 0, "
        "version INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "CREATE TABLE fz_posts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "author_id INTEGER NOT NULL, "
        "title TEXT NOT NULL, "
        "views INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "CREATE TABLE fz_profiles ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "user_id INTEGER NOT NULL, "
        "bio TEXT NOT NULL)"
    )


def rows(conn, sql):
    return [[str(v) for v in r] for r in conn.execute(sql)]


def snapshot(conn):
    return {
        "users": rows(conn, "SELECT id, email, name, score, version FROM fz_users ORDER BY id"),
        "posts": rows(conn, "SELECT id, author_id, title, views FROM fz_posts ORDER BY id"),
        "profiles": rows(conn, "SELECT id, user_id, bio FROM fz_profiles ORDER BY id"),
    }


def fmt_row(row):
    return "|".join(str(v) for v in row)


def out(status="ok", row="", affected="", ids="", nxt="", items="", expected="", actual=""):
    return {
        "status": status,
        "row": row,
        "affected": affected,
        "ids": ids,
        "next": nxt,
        "items": items,
        "expected": expected,
        "actual": actual,
    }


def patch_value(field, raw):
    return int(raw) if field in ("score", "views") else raw


def run_op(conn, line):
    p = line.split("|")
    op = p[0]
    if op == "C":
        target = p[1]
        if target == "u":
            try:
                cur = conn.execute(
                    "INSERT INTO fz_users (email, name, score) VALUES (?, ?, ?)",
                    (p[2], p[3], int(p[4])),
                )
            except sqlite3.IntegrityError:
                return out("unique")
            row = conn.execute(
                "SELECT id, email, name, score, version FROM fz_users WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return out(row=fmt_row(row))
        if target == "p":
            cur = conn.execute(
                "INSERT INTO fz_posts (author_id, title, views) VALUES (?, ?, ?)",
                (int(p[2]), p[3], int(p[4])),
            )
            row = conn.execute(
                "SELECT id, author_id, title, views FROM fz_posts WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return out(row=fmt_row(row))
        cur = conn.execute(
            "INSERT INTO fz_profiles (user_id, bio) VALUES (?, ?)", (int(p[2]), p[3])
        )
        row = conn.execute(
            "SELECT id, user_id, bio FROM fz_profiles WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return out(row=fmt_row(row))

    if op == "P":
        target = p[1]
        table = "fz_users" if target == "u" else "fz_posts"
        uid = int(p[2])
        field = p[3]
        val = patch_value(field, p[4])
        try:
            cur = conn.execute(
                f"UPDATE {table} SET {field} = ? WHERE id = ?", (val, uid)
            )
        except sqlite3.IntegrityError:
            return out("unique")
        if cur.rowcount == 0:
            return out("notfound")
        if target == "u":
            row = conn.execute(
                "SELECT id, email, name, score, version FROM fz_users WHERE id = ?", (uid,)
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id, author_id, title, views FROM fz_posts WHERE id = ?", (uid,)
            ).fetchone()
        return out(row=fmt_row(row))

    if op == "A":
        uid = int(p[2])
        expected = int(p[3])
        field = p[4]
        val = patch_value(field, p[5])
        found = conn.execute(
            "SELECT version FROM fz_users WHERE id = ?", (uid,)
        ).fetchone()
        if found is None:
            return out("notfound")
        if found[0] != expected:
            return out("conflict", expected=str(expected), actual=str(found[0]))
        try:
            conn.execute(
                f"UPDATE fz_users SET {field} = ?, version = version + 1 WHERE id = ?",
                (val, uid),
            )
        except sqlite3.IntegrityError:
            return out("unique")
        row = conn.execute(
            "SELECT id, email, name, score, version FROM fz_users WHERE id = ?", (uid,)
        ).fetchone()
        return out(row=fmt_row(row))

    if op == "S":
        uid = int(p[2])
        email = p[3]
        name = p[4]
        score = int(p[5])
        expected = int(p[6])
        found = conn.execute(
            "SELECT version FROM fz_users WHERE id = ?", (uid,)
        ).fetchone()
        if found is None:
            return out("notfound")
        if found[0] != expected:
            return out("conflict", expected=str(expected), actual=str(found[0]))
        try:
            conn.execute(
                "UPDATE fz_users SET id = ?, email = ?, name = ?, score = ?, "
                "version = version + 1 WHERE id = ? AND version = ?",
                (uid, email, name, score, uid, expected),
            )
        except sqlite3.IntegrityError:
            return out("unique")
        row = conn.execute(
            "SELECT id, email, name, score, version FROM fz_users WHERE id = ?", (uid,)
        ).fetchone()
        return out(row=fmt_row(row))

    if op == "U":
        email = p[2]
        name = p[3]
        score = int(p[4])
        conn.execute(
            "INSERT INTO fz_users (email, name, score) VALUES (?, ?, ?) "
            "ON CONFLICT(email) DO UPDATE SET name = excluded.name, score = excluded.score",
            (email, name, score),
        )
        row = conn.execute(
            "SELECT id, email, name, score, version FROM fz_users WHERE email = ?",
            (email,),
        ).fetchone()
        return out(row=fmt_row(row))

    if op == "G":
        after = None if p[2] == "-" else int(p[2])
        limit = int(p[3])
        ids = [
            r[0]
            for r in conn.execute("SELECT id FROM fz_users ORDER BY id")
            if after is None or r[0] > after
        ]
        if limit == 0:
            return out(ids="", nxt="")
        more = len(ids) > limit
        items = ids[:limit]
        nxt = str(items[-1]) if more else ""
        return out(ids=",".join(str(i) for i in items), nxt=nxt)

    if op == "D":
        table = "fz_users" if p[1] == "u" else "fz_posts"
        cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (int(p[2]),))
        return out(affected=str(cur.rowcount))

    if op == "L":
        ids = sorted({int(x) for x in p[2].split(",")})
        marks = ",".join("?" for _ in ids)
        parents = [
            r[0]
            for r in conn.execute(
                f"SELECT id FROM fz_users WHERE id IN ({marks}) ORDER BY id", ids
            )
        ]
        parts = []
        for pid in parents:
            post_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM fz_posts WHERE author_id = ? "
                    "ORDER BY views ASC, id ASC LIMIT 2",
                    (pid,),
                )
            ]
            prof = conn.execute(
                "SELECT id FROM fz_profiles WHERE user_id = ? ORDER BY id ASC LIMIT 1",
                (pid,),
            ).fetchone()
            parts.append(
                "%d:%s:%s"
                % (pid, ",".join(str(x) for x in post_ids), "" if prof is None else str(prof[0]))
            )
        return out(items=";".join(parts))

    raise AssertionError("unknown op " + line)


def weighted_pick(rng, choices):
    total = sum(w for _, w in choices)
    r = rng.random() * total
    acc = 0.0
    for name, w in choices:
        acc += w
        if r < acc:
            return name
    return choices[-1][0]


def pick_id(rng, ids, max_id, missing_chance):
    if not ids or rng.random() < missing_chance:
        return max_id + rng.randint(1, 3)
    return rng.choice(ids)


def generate(rng, n_steps):
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    steps = []
    for i in range(n_steps):
        users = conn.execute(
            "SELECT id, email, name, score, version FROM fz_users ORDER BY id"
        ).fetchall()
        posts = conn.execute("SELECT id, author_id, title, views FROM fz_posts ORDER BY id").fetchall()
        profiles = conn.execute("SELECT id, user_id, bio FROM fz_profiles ORDER BY id").fetchall()
        user_ids = [r[0] for r in users]
        post_ids = [r[0] for r in posts]
        emails = [r[1] for r in users]
        max_uid = max(user_ids) if user_ids else 0
        max_pid = max(post_ids) if post_ids else 0

        choices = [("upsert_user", 10), ("page_user", 10)]
        choices.append(("create_user", 20 if len(users) < 10 else 4))
        if user_ids:
            choices.append(("patch_user", 14))
            choices.append(("patch_at_user", 12))
            choices.append(("save_user", 12))
            choices.append(("destroy_user", 22 if len(users) > 8 else 7))
            choices.append(("load_user", 12))
        choices.append(("create_post", 12 if len(posts) < 14 else 3))
        if post_ids:
            choices.append(("patch_post", 7))
            choices.append(("destroy_post", 5))
        choices.append(("create_profile", 8 if len(profiles) < 10 else 2))
        kind = weighted_pick(rng, choices)

        if kind == "create_user":
            if emails and rng.random() < 0.12:
                email = rng.choice(emails)
            else:
                email = f"u{i}@x.io"
            line = f"C|u|{email}|{rng.choice(NAMES)}|{rng.randint(0, 9)}"
        elif kind == "patch_user":
            uid = pick_id(rng, user_ids, max_uid, 0.15)
            field = rng.choices(["email", "name", "score"], weights=[3, 4, 4])[0]
            if field == "email":
                val = rng.choice(emails) if emails and rng.random() < 0.18 else f"p{i}@x.io"
            elif field == "name":
                val = rng.choice(NAMES)
            else:
                val = str(rng.randint(0, 9))
            line = f"P|u|{uid}|{field}|{val}"
        elif kind == "patch_at_user":
            uid = pick_id(rng, user_ids, max_uid, 0.12)
            cur = next((r for r in users if r[0] == uid), None)
            exp = 0 if cur is None else cur[4]
            if rng.random() < 0.25:
                exp += rng.choice([-1, 1, 2])
            field = rng.choices(["email", "name", "score"], weights=[2, 4, 4])[0]
            if field == "email":
                val = rng.choice(emails) if emails and rng.random() < 0.12 else f"a{i}@x.io"
            elif field == "name":
                val = rng.choice(NAMES)
            else:
                val = str(rng.randint(0, 9))
            line = f"A|u|{uid}|{exp}|{field}|{val}"
        elif kind == "save_user":
            uid = pick_id(rng, user_ids, max_uid, 0.12)
            cur = next((r for r in users if r[0] == uid), None)
            if cur is not None:
                if rng.random() < 0.8:
                    email = cur[1]
                elif emails and rng.random() < 0.5:
                    email = rng.choice(emails)
                else:
                    email = f"s{i}@x.io"
                ver = cur[4]
                if rng.random() < 0.25:
                    ver += rng.choice([-1, 1, 2])
            else:
                email = f"s{i}@x.io"
                ver = 0
            line = f"S|u|{uid}|{email}|{rng.choice(NAMES)}|{rng.randint(0, 9)}|{ver}"
        elif kind == "upsert_user":
            email = rng.choice(emails) if emails and rng.random() < 0.55 else f"d{i}@x.io"
            line = f"U|u|{email}|{rng.choice(NAMES)}|{rng.randint(0, 9)}"
        elif kind == "page_user":
            if user_ids and rng.random() < 0.7:
                after = rng.choice(user_ids)
                if rng.random() < 0.15:
                    after = max_uid + 2
                after_s = str(after)
            else:
                after_s = "-"
            line = f"G|u|{after_s}|{rng.randint(0, 4)}"
        elif kind == "destroy_user":
            uid = pick_id(rng, user_ids, max_uid, 0.1)
            line = f"D|u|{uid}"
        elif kind == "create_post":
            author = rng.choice(user_ids) if user_ids and rng.random() < 0.85 else max_uid + rng.randint(1, 2)
            line = f"C|p|{author}|{rng.choice(TITLES)}|{rng.randint(0, 4)}"
        elif kind == "patch_post":
            pid = pick_id(rng, post_ids, max_pid, 0.15)
            field = rng.choice(["title", "views"])
            val = rng.choice(TITLES) if field == "title" else str(rng.randint(0, 4))
            line = f"P|p|{pid}|{field}|{val}"
        elif kind == "destroy_post":
            pid = pick_id(rng, post_ids, max_pid, 0.1)
            line = f"D|p|{pid}"
        elif kind == "create_profile":
            uid = rng.choice(user_ids) if user_ids and rng.random() < 0.85 else max_uid + rng.randint(1, 2)
            line = f"C|r|{uid}|{rng.choice(BIOS)}"
        else:
            k = rng.randint(1, min(4, len(user_ids)))
            ids = sorted(rng.sample(user_ids, k))
            if rng.random() < 0.2:
                ids.append(max_uid + rng.randint(1, 3))
            if rng.random() < 0.2:
                ids = list(reversed(ids))
            line = "L|u|" + ",".join(str(x) for x in ids)

        expected = run_op(conn, line)
        expected["state"] = snapshot(conn)
        expected["step"] = str(i)
        steps.append((line, expected))
    conn.close()
    return steps


def run_probe(lines, timeout=1800):
    with tempfile.TemporaryDirectory(prefix="clot-ormfuzz-") as td:
        in_path = os.path.join(td, "ops.txt")
        out_path = os.path.join(td, "out.jsonl")
        Path(in_path).write_text("\n".join(lines) + "\n")
        env = os.environ.copy()
        blood_bin = os.path.expanduser("~/.blood/bin")
        env["PATH"] = blood_bin + os.pathsep + env.get("PATH", "")
        env["CLOT_ORM_PROBE_IN"] = in_path
        env["CLOT_ORM_PROBE_OUT"] = out_path
        env.setdefault("BLOOD_TEST_TIMEOUT_MS", "300000")
        proc = subprocess.run(
            ["blood", "test", "pkg/clot", "-k", "orm differential probe"],
            cwd=str(REPO),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout[-4000:] + "\n" + proc.stderr[-4000:] + "\n")
            raise RuntimeError("Blood probe failed (blood test)")
        if not os.path.exists(out_path):
            sys.stderr.write(proc.stdout[-4000:] + "\n" + proc.stderr[-4000:] + "\n")
            raise RuntimeError("the Blood probe wrote no output")
        results = []
        for line in Path(out_path).read_text().splitlines():
            if line.strip():
                results.append(json.loads(line))
        return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=200)
    ap.add_argument("--seed", default="1", help="seed or comma-separated seeds (e.g. 1,2,3,4,5)")
    args = ap.parse_args()
    seeds = [int(x) for x in args.seed.split(",") if x.strip()]

    t0 = time.time()
    groups = []
    all_lines = []
    for si, seed in enumerate(seeds):
        rng = random.Random(seed)
        steps = generate(rng, args.steps)
        if si > 0:
            all_lines.append("#RESET")
        for line, _ in steps:
            all_lines.append(line)
        groups.append((seed, steps))

    results = run_probe(all_lines)

    failures = []
    counts = {}
    pos = 0
    for seed, steps in groups:
        for i, (line, expected) in enumerate(steps):
            got = results[pos] if pos < len(results) else None
            pos += 1
            if got is None:
                failures.append((seed, i, line, "missing probe result"))
                continue
            counts[got.get("status", "?")] = counts.get(got.get("status", "?"), 0) + 1
            if got != expected:
                diffs = [(k, expected[k], got.get(k)) for k in expected if got.get(k) != expected[k]]
                failures.append((seed, i, line, diffs))
    if pos != len(results):
        failures.append(("-", -1, "count", f"probe returned {len(results)} lines for {pos} steps"))

    elapsed = time.time() - t0
    for seed, idx, line, diffs in failures[:10]:
        print(f"FAIL seed {seed} step {idx}: {line}")
        if isinstance(diffs, str):
            print("  " + diffs)
            continue
        for key, expv, gotv in diffs:
            print(f"  {key}: expected {expv!r}")
            print(f"          actual {gotv!r}")

    print(f"seeds: {len(seeds)} steps/seed: {args.steps} (seed {args.seed}) in {elapsed:.2f}s")
    summary = " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    print(f"statuses: {summary}")
    print(f"failures: {len(failures)}")
    if failures:
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
