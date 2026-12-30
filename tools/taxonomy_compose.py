#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""taxonomy_compose · 分类性状 → preset 差量（docs/176 T8）。

问题（docs/176 §7 取证）：`taxonomy_resolve.py` 只**物化并打印** param_map，
没人把它变成 preset 值 ⇒ 「按分类学自动产出有区分度的树」这条路是断的。

本工具补这一段：
    分类链（界→门→纲→目→科→属→种）的 traits + param_map
      ⇒ 按 override 语义（fixed > default；深处覆盖浅处；range 只在没给标量时取中点）
      ⇒ 扁平参数差量 {引擎参数路径: 值}
      ⇒ 可写进 preset（`--out`）或反向核对已有 preset（`--verify`）

用法：
    python3 tools/taxonomy_compose.py --species "Prunus persica"          # 只打印差量
    python3 tools/taxonomy_compose.py --species "Prunus persica" --verify prunus_persica
    python3 tools/taxonomy_compose.py --species "Ginkgo biloba" --base ginkgo_biloba_quad --out ginkgo_taxo
    python3 tools/taxonomy_compose.py --list

退出码：0 成功 / 1 反向核对有差异 / 2 用法或数据错误。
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

# 引擎参数路径前缀 → preset 分区（preset 内是**扁平键名**，无 geometry/assembly 子对象）
SEC_PREFIX = {
    "stem.geometry.": "stem", "stem.assembly.": "stem", "stem.surface.": "stem",
    "stem.color.": "stem", "stem.coef.": "stem", "stem.": "stem",
    "leaf.": "leaf", "flower.": "flower", "inflorescence.": "inflorescence",
    "organ.": "organ", "capitulum.": "capitulum", "plant.": "",
}
OVERRIDE_RANK = {"fixed": 3, "default": 2, "range": 1}


def _nodes() -> dict:
    tree = json.load(io.open(TAX / "_tree.json", encoding="utf-8"))
    out = {}
    for rank in RANKS:
        f = TAX / (rank + ".json")
        if not f.exists():
            continue
        d = json.load(io.open(f, encoding="utf-8"))
        for taxon, node in d.items():
            if not isinstance(node, dict):
                continue
            meta = tree.get(taxon) or {}
            out[taxon] = {"taxon": taxon, "rank": meta.get("rank", rank),
                          "cn": meta.get("cn", ""), "parent": meta.get("parent"),
                          "traits": node.get("traits") or {},
                          "param_map": node.get("param_map") or {},
                          "constraints": node.get("constraints") or [],
                          "engine_gaps": node.get("engine_gaps") or []}
    return out


def chain(taxon: str, nodes: dict) -> list:
    """从根到该 taxon 的节点链（含缺失级时跳过，不伪造节点）。"""
    seen = []
    cur = taxon
    guard = 0
    while cur and guard < 32:
        n = nodes.get(cur)
        if not n:
            raise SystemExit("✗ 分类树里没有节点: %s" % cur)
        seen.append(n)
        cur = n.get("parent")
        guard += 1
    return list(reversed(seen))


def _value_of(entry: dict, node: dict):
    """param_map 单条目 → (值, 说明)。value 直给；from 从 traits 取。"""
    if "value" in entry:
        return entry["value"], "value"
    key = entry.get("from")
    if key is None:
        return None, "empty"
    if key not in node["traits"]:
        return None, "trait 缺失(%s)" % key
    v = node["traits"][key]
    if entry.get("override") == "range" and isinstance(v, (list, tuple)) and len(v) == 2:
        lo, hi = float(v[0]), float(v[1])
        return round((lo + hi) / 2.0, 4), "range 中点 [%s, %s]" % (lo, hi)
    return v, "trait(%s)" % key


def compose(taxon: str) -> dict:
    nodes = _nodes()
    ch = chain(taxon, nodes)
    chosen = {}
    for node in ch:
        for path, entry in node["param_map"].items():
            val, how = _value_of(entry, node)
            if val is None:
                continue
            rank_ov = OVERRIDE_RANK.get(str(entry.get("override", "default")), 2)
            cand = {"value": val, "override": entry.get("override", "default"),
                    "defined_at": node["taxon"], "rank": RANK_ORDER.get(node["rank"], 0),
                    "how": how, "note": entry.get("note", "")}
            old = chosen.get(path)
            if old is None:
                chosen[path] = cand
                continue
            new_key = (rank_ov, cand["rank"])
            old_key = (OVERRIDE_RANK.get(str(old["override"]), 2), old["rank"])
            if new_key >= old_key:
                chosen[path] = cand
    return {"taxon": taxon, "chain": [n["taxon"] for n in ch], "params": chosen}


def to_preset_patch(params: dict) -> tuple:
    """{引擎路径: 值} → ({路径: {sec,key,value}}, 未注册清单)。"""
    patch, unknown = {}, []
    for path, info in params.items():
        sec, key = None, path
        hit = False
        for pre, s in SEC_PREFIX.items():
            if path.startswith(pre):
                sec, key, hit = s, path[len(pre):], True
                break
        if not hit and "." in path:          # 无分区前缀的多级路径 = 未注册
            unknown.append(path)
            continue
        patch[path] = {"sec": sec, "key": key, "value": info["value"]}
    return patch, unknown


def apply_patch(preset: str, patch: dict) -> dict:
    p = ROOT / "presets" / (preset + ".json")
    d = json.load(io.open(p, encoding="utf-8"))
    for path, it in patch.items():
        if it["sec"]:
            d.setdefault(it["sec"], {})[it["key"]] = it["value"]
        else:
            d[it["key"]] = it["value"]
    return d


def _defaults() -> dict:
    return json.load(io.open(ROOT / "schemas" / "_param_defaults.json", encoding="utf-8"))


def verify(preset: str, params: dict) -> list:
    """反向核对：compose 出的值与 preset 实际值逐个比；preset 未写的键回落到数据层默认值。"""
    p = ROOT / "presets" / (preset + ".json")
    d = json.load(io.open(p, encoding="utf-8"))
    dm = _defaults()
    patch, unknown = to_preset_patch(params)
    rows = []
    for path, it in sorted(patch.items()):
        v = it["value"]
        if it["sec"]:
            cur = (d.get(it["sec"]) or {}).get(it["key"])
        else:
            cur = d.get(it["key"])
        src = "preset"
        if cur is None:
            cur, src = dm.get(path), "默认"
        if cur is None:                       # 引擎参数，preset 不表达（如 plant.ovary_position）
            rows.append({"path": path, "composed": v, "preset": None, "same": True,
                         "defined_at": params[path]["defined_at"], "src": "不在 preset 表达"})
            continue
        same = (str(cur) == str(v)) or (
            isinstance(cur, (int, float)) and isinstance(v, (int, float))
            and abs(float(cur) - float(v)) < 1e-9)
        rows.append({"path": path, "composed": v, "preset": cur, "same": bool(same),
                     "defined_at": params[path]["defined_at"], "src": src})
    return rows, unknown


def skeleton_bad(rows: list) -> list:
    """骨架层（stem.*）差异才算失败；叶色/花部等人工特化差异只报告。"""
    return [r for r in rows if not r["same"] and r["path"].startswith("stem.")]


def main(argv=None):
    ap = argparse.ArgumentParser(description="分类性状 → preset 差量（docs/176 T8）")
    ap.add_argument("--species", default="")
    ap.add_argument("--base", default="", help="以哪个 preset 为骨架（配合 --out）")
    ap.add_argument("--out", default="", help="写出 presets/<out>.json")
    ap.add_argument("--verify", default="", help="反向核对已有 preset")
    ap.add_argument("--json", default="")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)

    nodes = _nodes()
    if a.list:
        for t in sorted(nodes, key=lambda x: (RANK_ORDER.get(nodes[x]["rank"], 9), x)):
            print("%-10s %-22s %s" % (nodes[t]["rank"], t, nodes[t]["cn"]))
        return 0
    if not a.species:
        ap.print_help()
        return 2

    res = compose(a.species)
    print("物种 %s ｜ 链：%s" % (a.species, " → ".join(res["chain"])))
    print("-" * 78)
    patch, unknown = to_preset_patch(res["params"])

    if a.verify:
        rows, unknown = verify(a.verify, res["params"])
        bad = skeleton_bad(rows)
        drift = [r for r in rows if not r["same"] and r not in bad]
        for r in rows:
            print("%s %-34s compose=%-12s preset=%-12s [%s] (%s)"
                  % ("✓" if r["same"] else "✗", r["path"], r["composed"], r["preset"],
                     r.get("src", ""), r["defined_at"]))
        print("-" * 78)
        print("骨架层（stem.*）一致 %d 项，差异 %d 项；其余人工特化差异 %d 项；未注册 %d 项%s"
              % (len([r for r in rows if r["path"].startswith("stem.")])
                 - len(bad), len(bad), len(drift), len(unknown),
                 ("：" + "、".join(unknown)) if unknown else ""))
        print("（判定：骨架层差异 = 数据与 preset 不同步 ✗；叶色/花部等差异 = preset 人工特化，可选回写分类库）")
        return 0 if not bad else 1

    for path, it in sorted(patch.items()):
        info = res["params"][path]
        print("%-38s = %-14s  ← %-10s %s（%s）"
              % (path, it["value"], info["override"], info["defined_at"], info["how"]))
    if unknown:
        print("-" * 78)
        print("未注册（引擎/数据层没有对应键，显式登记不静默）：" + "、".join(unknown))

    if a.out:
        if not a.base:
            print("✗ --out 需要 --base（骨架由配方/preset 提供，composer 只加差量）")
            return 2
        data = apply_patch(a.base, patch)
        data.setdefault("stem", {})
        data["species_hint"] = a.species
        (ROOT / "presets" / (a.out + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("=" * 78)
        print("已写 presets/%s.json（骨架=%s + %d 项差量）" % (a.out, a.base, len(patch)))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(
            json.dumps({"composed": {k: it["value"] for k, it in patch.items()},
                        "meta": res["params"], "chain": res["chain"],
                        "unregistered": unknown}, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
