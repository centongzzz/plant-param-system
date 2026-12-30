#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""区分度门禁（docs/176 T5）：不同物种不得共享同一骨架指纹。

判据数据层：`schemas/_distinctiveness_rules.json`（维度 / 阈值 / 成对通过规则 / 分组）。
指纹实现单一事实源：`tools/crown_probe.py::probe`（T0 探针），本脚本只做比较与裁决。

用法：
    python3 engine/qa/distinctiveness_check.py --group woody_distinctive
    python3 engine/qa/distinctiveness_check.py --preset A --preset B [--preset C]
    python3 engine/qa/distinctiveness_check.py --group woody_distinctive --json out.json

退出码 0 = 全部成对通过；1 = 存在"区分度不足"的物种对。
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RULES = ROOT / "schemas" / "_distinctiveness_rules.json"


def load_rules() -> dict:
    return json.load(io.open(RULES, encoding="utf-8"))


def _separated(dim: dict, a, b) -> bool:
    """单维度是否"分得开"。mode 决定比较方式，阈值全部来自判据文件。"""
    mode = dim["mode"]
    if mode == "categorical":
        return str(a) != str(b)
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return str(a) != str(b)
    d = abs(fa - fb)
    if mode == "abs_diff":
        return d >= float(dim["min_diff"])
    if mode == "rel_diff":
        base = max(abs(fa), abs(fb), 1e-9)
        return d / base >= float(dim["min_diff"])
    raise ValueError("未知 mode: %s" % mode)


def compare(rows: list, rules: dict) -> dict:
    from itertools import combinations
    dims = rules["dimensions"]
    core = set((rules.get("tiers") or {}).get("core") or [])
    pr = rules.get("pass_rule") or {}
    need_all = int(pr.get("min_dims_per_pair", 3))
    need_core = int(pr.get("min_core_per_pair", 2))
    pairs = []
    for x, y in combinations(rows, 2):
        sep = [d["id"] for d in dims if _separated(d, x.get(d["field"]), y.get(d["field"]))]
        sep_core = [i for i in sep if i in core]
        ok = len(sep) >= need_all and len(sep_core) >= need_core
        pairs.append({"a": x["preset"], "b": y["preset"], "separated": sep,
                      "separated_core": sep_core, "ok": bool(ok)})
    return {"pairs": pairs, "ok": all(p["ok"] for p in pairs)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="区分度门禁（骨架指纹成对比较）")
    ap.add_argument("--preset", action="append", default=[])
    ap.add_argument("--group", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    rules = load_rules()
    names = list(a.preset)
    if not names:
        gname = a.group or "woody_distinctive"
        grp = (rules.get("groups") or {}).get(gname)
        if not grp:
            print("✗ 判据文件无分组 %s" % gname)
            return 2
        names = list(grp["presets"])
        print("分组 %s：%s" % (gname, "、".join(names)))
    if len(names) < 2:
        print("✗ 至少要两个 preset 才有区分度可言")
        return 2

    from tools.crown_probe import probe
    rows = [probe(n) for n in names]

    print("=" * 78)
    print("区分度矩阵（判据：schemas/_distinctiveness_rules.json v%s）" % rules["version"])
    print("=" * 78)
    hdr = "%-24s" % "维度"
    for r in rows:
        hdr += " %-22s" % r["preset"][:20]
    print(hdr)
    for d in rules["dimensions"]:
        line = "%-24s" % d["id"]
        for r in rows:
            v = r.get(d["field"])
            line += " %-22s" % (("%.3f" % v) if isinstance(v, (int, float)) else str(v))
        print(line)
    print("-" * 78)
    res = compare(rows, rules)
    for p in res["pairs"]:
        flag = "✓" if p["ok"] else "✗"
        print("%s %-22s vs %-22s  分开 %d 维（核心 %d）：%s"
              % (flag, p["a"], p["b"], len(p["separated"]), len(p["separated_core"]),
                 "、".join(p["separated"]) or "无"))
    print("-" * 78)
    print("结论：%s" % ("全部成对通过 ✓" if res["ok"] else "存在区分度不足的物种对 ✗"))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        io.open(a.json, "w", encoding="utf-8").write(
            json.dumps({"rows": rows, **res}, ensure_ascii=False, indent=2) + "\n")
        print("已写 %s" % a.json)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
