#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于 WFO SQLite 库的分类查询：任意物种 → 沿 parent 向上的完整继承链。

用法:
    python3 tools/taxonomy_sqlite.py chain "Malus halliana" [--db data/taxonomy/wfo.sqlite]
    python3 tools/taxonomy_sqlite.py search "Malus"
    python3 tools/taxonomy_sqlite.py stats
    python3 tools/taxonomy_sqlite.py chain wfo-0000000001 --json /tmp/c.json

异名会先经 accepted_id 归一到接受名；链沿 parent_id 向上直到根。
仅依赖标准库 sqlite3，不依赖引擎。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(REPO, "data", "taxonomy", "wfo.sqlite")

FIELDS = ("taxon_id", "name", "rank", "parent_id", "status", "accepted_id",
          "major_group", "family", "genus", "specific_epithet",
          "infraspecific_epithet", "authorship")


def connect(db):
    if not os.path.exists(db):
        raise SystemExit("SQLite 库不存在：%s（先跑 taxonomy_import.py 导入）" % db)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return con


def resolve_name(con, query):
    """按 taxon_id 或学名定位，返回 accepted 的 Row。"""
    q = query.strip()
    cur = con.cursor()
    if q.startswith("wfo-"):
        row = cur.execute("SELECT * FROM taxon WHERE taxon_id=?", (q,)).fetchone()
    else:
        row = cur.execute(
            "SELECT * FROM taxon WHERE name=? ORDER BY "
            "CASE status WHEN 'accepted' THEN 0 ELSE 1 END LIMIT 1", (q,)).fetchone()
        if row is None:  # 容错：大小写不敏感
            row = cur.execute(
                "SELECT * FROM taxon WHERE lower(name)=lower(?) "
                "ORDER BY CASE status WHEN 'accepted' THEN 0 ELSE 1 END LIMIT 1",
                (q,)).fetchone()
    if row is None:
        return None
    if row["status"] != "accepted" and row["accepted_id"]:
        row = cur.execute("SELECT * FROM taxon WHERE taxon_id=?",
                          (row["accepted_id"],)).fetchone()
    return row


def build_chain(con, row):
    cur = con.cursor()
    chain = []
    seen = set()
    cur_row = row
    while cur_row:
        tid = cur_row["taxon_id"]
        if tid in seen:
            raise ValueError("存在环: %s" % tid)
        seen.add(tid)
        chain.append({k: cur_row[k] for k in FIELDS})
        pid = cur_row["parent_id"]
        if not pid:
            break
        cur_row = cur.execute("SELECT * FROM taxon WHERE taxon_id=?",
                              (pid,)).fetchone()
    return list(reversed(chain))


def cmd_chain(con, args):
    row = resolve_name(con, args.query)
    if row is None:
        raise SystemExit("未找到：%s" % args.query)
    chain = build_chain(con, row)
    result = {
        "query": args.query,
        "taxon": row["name"],
        "taxon_id": row["taxon_id"],
        "depth": len(chain),
        "chain": chain,
        "seven_ranks": [c["rank"] for c in chain],
    }
    blob = json.dumps(result, ensure_ascii=False, indent=2)
    print(blob)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(blob + "\n")


def cmd_search(con, args):
    cur = con.cursor()
    rows = cur.execute(
        "SELECT taxon_id,name,rank,status FROM taxon WHERE lower(name) "
        "LIKE lower(?) LIMIT 50", ("%" + args.query + "%",)).fetchall()
    for r in rows:
        print("%s  %-12s %-10s %s" %
              (r["taxon_id"], r["rank"], r["status"], r["name"]))
    print("(%d 条，上限50)" % len(rows))


def cmd_stats(con):
    cur = con.cursor()
    print("=== 全部记录（含异名）===")
    for r in cur.execute("SELECT status,COUNT(*) c FROM taxon GROUP BY status"):
        print("  %-10s %d" % (r["status"], r["c"]))
    print("=== ACCEPTED 各级节点数 ===")
    for r in cur.execute(
            "SELECT rank,COUNT(*) c FROM taxon WHERE status='accepted' "
            "GROUP BY rank ORDER BY c DESC"):
        print("  %-18s %d" % (r["rank"], r["c"]))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_chain = sub.add_parser("chain")
    p_chain.add_argument("query")
    p_chain.add_argument("--json")
    p_chain.set_defaults(fn=cmd_chain)

    p_search = sub.add_parser("search")
    p_search.add_argument("query")
    p_search.set_defaults(fn=cmd_search)

    p_stats = sub.add_parser("stats")
    p_stats.set_defaults(fn=lambda c, a: cmd_stats(c))

    args = ap.parse_args(argv)
    con = connect(args.db)
    args.fn(con, args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
