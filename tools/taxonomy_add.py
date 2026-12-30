#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""taxonomy_add · 新分类节点入库（docs/182 R7）。

把一个新 taxon 沿分类链加入 `schemas/taxonomy/`：
  - `_tree.json`：追加 {rank, parent, cn}
  - `<rank>.json`：追加 traits / param_map / constraints（骨架或 --traits-json）

校验：parent 必须已在树中、rank 必须比 parent 低一级、taxon 不得重复。
不写 preset，不碰引擎。纯数据层。

用法：
  python3 tools/taxonomy_add.py --taxon "Ficus carica" --rank species --parent "Ficus" --cn "无花果"
  python3 tools/taxonomy_add.py --taxon "Moraceae" --rank family --parent "Rosales" --cn "桑科" --traits-json /tmp/moraceae.json
  python3 tools/taxonomy_add.py ... --dry-run
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAX = ROOT / "schemas" / "taxonomy"
RANKS = ["kingdom", "phylum", "class", "order", "family", "genus", "species"]
RANK_ORDER = {r: i for i, r in enumerate(RANKS)}


def load_json(p, default):
    if not Path(p).exists():
        return default
    return json.load(io.open(p, encoding="utf-8"))


def save_json(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    io.open(p, "w", encoding="utf-8").write(
        json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--taxon", required=True, help="学名/分类名，如 Ficus carica")
    ap.add_argument("--rank", required=True, choices=RANKS)
    ap.add_argument("--parent", default=None)
    ap.add_argument("--cn", required=True)
    ap.add_argument("--traits-json", default=None, help="可选：traits/param_map/constraints 载荷")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    tree = load_json(TAX / "_tree.json", {})
    if a.taxon in tree:
        print("✗ 节点已存在: %s" % a.taxon, file=sys.stderr)
        return 2

    if a.rank == "kingdom":
        if a.parent:
            print("✗ kingdom 不应有 parent", file=sys.stderr)
            return 2
    else:
        if not a.parent or a.parent not in tree:
            print("✗ parent 不存在: %r（先加上级节点）" % a.parent, file=sys.stderr)
            return 2
        pr = tree[a.parent]["rank"]
        if RANK_ORDER[pr] >= RANK_ORDER[a.rank]:
            print("✗ parent rank=%s 不低于本节点 rank=%s" % (pr, a.rank), file=sys.stderr)
            return 2

    # 同名中文冲突提示（不阻断）
    for k, v in tree.items():
        if k.startswith("_") or k == a.taxon:
            continue
        if v.get("cn") == a.cn:
            print("⚠ 中文名已存在于 %s，请确认不是重复分类" % k)

    n_before = len([k for k in tree if not k.startswith("_")])
    node = {"rank": a.rank, "parent": a.parent, "cn": a.cn}
    tree[a.taxon] = node
    tree_new = dict(tree)

    rank_d = load_json(TAX / (a.rank + ".json"), {})
    payload = {"traits": {}, "param_map": {}, "constraints": []}
    if a.traits_json:
        loaded = load_json(a.traits_json, {})
        if a.taxon in loaded:
            loaded = loaded[a.taxon]
        for k in ("traits", "param_map", "constraints", "engine_gaps"):
            if k in loaded:
                payload[k] = loaded[k]
    rank_new = dict(rank_d)
    rank_new[a.taxon] = payload

    print("=== 待写入 ===")
    print("  _tree.json  +%s  {rank:%s, parent:%s, cn:%s}" % (a.taxon, a.rank, a.parent, a.cn))
    print("  %s.json  +%s  (traits=%d, param_map=%d)"
          % (a.rank, a.taxon, len(payload["traits"]), len(payload["param_map"])))
    print("  节点总数: %d → %d" % (n_before, len([k for k in tree_new if not k.startswith("_")])))

    if a.dry_run:
        print("(dry-run，未写入)")
        return 0

    save_json(TAX / "_tree.json", tree_new)
    save_json(TAX / (a.rank + ".json"), rank_new)
    print("✓ 已写入 schemas/taxonomy/")
    print("  下一步：research_lint + taxonomy_compose --verify")
    return 0


if __name__ == "__main__":
    sys.exit(main())
