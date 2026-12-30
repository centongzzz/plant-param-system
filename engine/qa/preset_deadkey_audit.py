#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**死键诊断**：schema 登记了、但**几何代码从不消费**的参数。

⚠ 方法说明（2026-11-05 修正）：
    旧版用 AST 抽"键字面量"（`*_PARAM_META` / `.get("x")`）⇒ **大量误判**：
    参数其实按 dataclass **字段名动态装载**，几何代码里是**属性访问**
    （`op.stamen_count`），字面量扫描看不见 ⇒ 旧版报 413 死键，**虚高 49 条**。
    现改用项目既有做法（`engine/qa/leaf_check.py` G2「无死参数」）：
        **参数名是否在对应器官的几何模块里被属性访问**
        （`.<name>`），`params.py`（只含定义）不计入。

三档真相：
    登记（schema）→ 消费（引擎读）→ 有效（真的改变几何，另有 param3d_check）
"""
import io
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)


def _blobs(dirs):
    out = []
    for d in dirs:
        for dp, dn, fns in os.walk(os.path.join(ROOT, d)):
            dn[:] = [x for x in dn if not x.startswith("__")]
            if "qa" in dp.split(os.sep):
                continue
            for fn in fns:
                if not fn.endswith(".py") or fn == "params.py":
                    continue
                try:
                    out.append(io.open(os.path.join(dp, fn),
                                       encoding="utf-8", errors="ignore").read())
                except Exception:
                    pass
    return "\n".join(out)


def _map_modules():
    flower = _blobs(["engine/flower"])
    return {"stem": _blobs(["engine/stem"]), "leaf": _blobs(["engine/leaf"]),
            "flower": flower, "organ": flower, "inflorescence": flower,
            "plant": _blobs(["engine/plant", "engine/morph"])}


def engine_consumed():
    """返回 (全量消费文本, 各器官消费文本, 消费键集合)。"""
    B = _map_modules()
    loader = io.open(os.path.join(ROOT, "tools", "web_preview_server.py"),
                     encoding="utf-8", errors="ignore").read()
    allblob = "\n".join(B.values()) + loader
    return allblob, B, loader


def consumed_keys():
    """schema 登记的键里，哪些被几何代码属性访问过。"""
    allblob, _B, _L = engine_consumed()
    reg = schema_keys()
    alive, dead = [], []
    for k in reg:
        (alive if re.search(r"\.\s*%s\b" % re.escape(k), allblob) else dead).append(k)
    return reg, alive, dead


_LEDGER = os.path.join(ROOT, "engine", "qa", "param3d_declared_dead.json")


def _load_ledger():
    try:
        return json.load(open(_LEDGER, encoding="utf-8"))
    except Exception:
        return {"exceptions": {}, "exempt_blocks": {}, "exempt_keys": {},
                "pending_clusters": {}}


def classify(reg, dead, ledger=None):
    """未消费键三分类：已登记 exceptions / 豁免 exempt / 待补缺口 pending；
    落到 unregistered 的是既未裁决也未归类的漏网键（DoD 目标 = 0）。"""
    ledger = ledger or _load_ledger()
    ex_suffix = {k.split(".", 1)[1]: k for k in (ledger.get("exceptions") or {})}
    exempt_b = ledger.get("exempt_blocks") or {}
    exempt_k = ledger.get("exempt_keys") or {}
    pending = ledger.get("pending_clusters") or {}
    out = {"exceptions": [], "exempt": [], "pending": [], "unregistered": []}
    for k in dead:
        block = reg[k][1]
        dotted = "%s.%s" % (block, k)
        if k in ex_suffix:
            out["exceptions"].append(k)
        elif block in exempt_b or dotted in exempt_k:
            out["exempt"].append(k)
        elif block in pending:
            out["pending"].append(k)
        else:
            out["unregistered"].append(k)
    return out


def schema_keys():
    keys = {}
    sdir = os.path.join(ROOT, "schemas")
    for f in sorted(os.listdir(sdir)):
        if not f.endswith(".schema.json"):
            continue
        try:
            d = json.load(open(os.path.join(sdir, f), encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        for b, bs in (d.get("properties") or {}).items():
            if isinstance(bs, dict) and isinstance(bs.get("properties"), dict):
                for k, v in bs["properties"].items():
                    keys.setdefault(k, (f, b))
    return keys


def main(argv=None):
    argv = argv or []
    reg, alive, dead = consumed_keys()
    ledger = _load_ledger()
    cls = classify(reg, dead, ledger)
    print("=" * 72)
    print("死键诊断（几何消费判定）")
    print("schema 登记 %d | 被几何消费 %d | 未被消费 %d"
          % (len(reg), len(alive), len(dead)))
    print("  已登记 exceptions %d | 豁免 exempt %d | 待补缺口 pending %d | "
          "**未登记漏网 unregistered %d**"
          % (len(cls["exceptions"]), len(cls["exempt"]),
             len(cls["pending"]), len(cls["unregistered"])))

    by_block = {}
    for k in cls["pending"]:
        by_block.setdefault(reg[k][1], []).append(k)
    for b in sorted(by_block):
        g = (ledger.get("pending_clusters") or {}).get(b, {})
        print("\n【待补 %s】%d 个（%s）" % (b, len(by_block[b]), g.get("issue", "—")))
        print("   " + "、".join(sorted(by_block[b])))

    if cls["unregistered"]:
        print("\n" + "=" * 72)
        print("✗ 未登记漏网键（必须进 exceptions / exempt / pending 之一）：")
        for k in sorted(cls["unregistered"]):
            print("   - %s.%s" % (reg[k][1], k))
    else:
        print("\n✓ 无未登记漏网键（三分类闭合）")

    # 完备性标准里未实现的
    std_p = os.path.join(ROOT, "schemas", "_preset_required.json")
    if os.path.exists(std_p):
        std = json.load(open(std_p, encoding="utf-8"))
        allblob, B, loader = engine_consumed()
        req_dead = []
        for sec, items in (std.get("sections") or {}).items():
            for it in items:
                if not it.get("required"):
                    continue
                pp = it["param"]
                if not (re.search(r"\.\s*%s\b" % re.escape(pp), B.get(sec, ""))
                        or re.search(r"\.\s*%s\b" % re.escape(pp), loader)):
                    req_dead.append("%s.%s" % (sec, pp))
        print("\n完备性标准(required) 未被几何消费的：%d 条 %s"
              % (len(req_dead), req_dead))

    out = os.path.join(ROOT, "docs", "125-deadkey-audit.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("# 125 · 死键诊断（schema 登记但几何代码不消费）\n\n")
        f.write("> 自动生成：`/opt/homebrew/bin/python3 engine/qa/preset_deadkey_audit.py`\n")
        f.write("> 判定：参数名是否在对应器官几何模块被属性访问；台账三分类见 "
                "`engine/qa/param3d_declared_dead.json`。\n\n")
        f.write("schema 登记 %d | 被消费 %d | 未消费 %d\n\n"
                % (len(reg), len(alive), len(dead)))
        f.write("- 已登记 exceptions：%d\n- 豁免 exempt：%d\n"
                "- 待补缺口 pending：%d\n- **未登记漏网：%d**\n\n"
                % (len(cls["exceptions"]), len(cls["exempt"]),
                   len(cls["pending"]), len(cls["unregistered"])))
        for b in sorted(by_block):
            f.write("## 待补 %s（%d）\n\n`" % (b, len(by_block[b]))
                    + "`、`".join(sorted(by_block[b])) + "`\n\n")
    print("\n报告 → docs/125-deadkey-audit.md")
    return 0 if not cls["unregistered"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
