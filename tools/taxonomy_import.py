#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 WFO Plant List 的 DwC backbone（classification.txt）导入本地 SQLite。

用法:
    python3 tools/taxonomy_import.py data/taxonomy/_DwC_backbone_R.zip \
        --db data/taxonomy/wfo.sqlite
    python3 tools/taxonomy_import.py <zip> --db <out.sqlite> [--accepted-only]

DwC classification.txt 为 TAB 分隔、UTF-8(带 BOM)。脚本自动在 zip 内定位
classification 文件，建 taxon 表 + 索引。异名默认保留（status 字段区分），
加 --accepted-only 只导入 ACCEPTED。
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sqlite3
import sys
import zipfile

COLS = [
    ("taxonID", "taxon_id"),
    ("scientificName", "name"),
    ("taxonRank", "rank"),
    ("parentNameUsageID", "parent_id"),
    ("taxonomicStatus", "status"),
    ("acceptedNameUsageID", "accepted_id"),
    ("majorGroup", "major_group"),
    ("family", "family"),
    ("genus", "genus"),
    ("specificEpithet", "specific_epithet"),
    ("infraspecificEpithet", "infraspecific_epithet"),
    ("scientificNameAuthorship", "authorship"),
]


def find_classification(zpath):
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        cand = [n for n in names if os.path.basename(n).lower()
                in ("classification.txt", "classification.csv")]
        if not cand:
            cand = [n for n in names if n.lower().endswith((".txt", ".csv"))]
        if not cand:
            raise SystemExit("zip 内未找到 classification 文本文件：%s" % names)
        return cand[0]


def open_classification(zpath):
    """以文本流逐行打开 classification（容忍个别坏字节，避免整文件入内存）。"""
    inner = find_classification(zpath)
    z = zipfile.ZipFile(zpath)
    binary = z.open(inner)
    text = io.TextIOWrapper(binary, encoding="utf-8-sig",
                            errors="replace", newline="")
    return inner, text


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip_path")
    ap.add_argument("--db", required=True)
    ap.add_argument("--accepted-only", action="store_true")
    args = ap.parse_args(argv)

    inner, text = open_classification(args.zip_path)
    print("读取 zip 内文件：", inner)
    reader = csv.DictReader(text, delimiter="\t")

    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    if os.path.exists(args.db):
        os.remove(args.db)
    con = sqlite3.connect(args.db)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE taxon (
            taxon_id TEXT PRIMARY KEY,
            name TEXT,
            rank TEXT,
            parent_id TEXT,
            status TEXT,
            accepted_id TEXT,
            major_group TEXT,
            family TEXT,
            genus TEXT,
            specific_epithet TEXT,
            infraspecific_epithet TEXT,
            authorship TEXT
        )""")

    n_in = n_keep = 0
    placeholders = ",".join("?" * len(COLS))
    dbcols = [db for _, db in COLS]
    batch = []
    for row in reader:
        n_in += 1
        status = (row.get("taxonomicStatus") or "").strip().lower()
        if args.accepted_only and status != "accepted":
            continue
        vals = []
        for src, _ in COLS:
            v = (row.get(src) or "").strip()
            if src in ("taxonRank", "taxonomicStatus"):
                v = v.lower()
            vals.append(v or None)
        batch.append(vals)
        n_keep += 1
        if len(batch) >= 5000:
            cur.executemany(
                "INSERT OR REPLACE INTO taxon (%s) VALUES (%s)"
                % (",".join(dbcols), placeholders), batch)
            batch = []
    if batch:
        cur.executemany(
            "INSERT OR REPLACE INTO taxon (%s) VALUES (%s)"
            % (",".join(dbcols), placeholders), batch)

    for ix in ("rank", "parent_id", "status", "name", "accepted_id",
               "major_group", "family", "genus"):
        cur.execute("CREATE INDEX ix_taxon_%s ON taxon(%s)" % (ix, ix))
    con.commit()

    print("读入记录:", n_in, " 导入:", n_keep)
    print("各级 ACCEPTED 节点数：")
    for r, c in cur.execute("""
        SELECT rank, COUNT(*) FROM taxon
        WHERE status='accepted' GROUP BY rank
        ORDER BY COUNT(*) DESC"""):
        print("  %-18s %d" % (r, c))
    con.close()
    print("SQLite 已写入：", args.db)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
