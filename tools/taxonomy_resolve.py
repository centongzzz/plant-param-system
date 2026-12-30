#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""taxonomy_resolve · 给定物种，输出它应继承的内容 + 对应引擎参数。

链来源（双轨）：
  · 优先用全量 WFO SQLite（data/taxonomy/wfo.sqlite）解析任意物种的真实链，
    含 sub 等中间级，并归并到主七级（界门纲目科属种）；
  · 手工节点库 schemas/taxonomy（17 节点）提供 traits / param_map / constraints，
    按 taxon 名匹配；SQLite 中没有手工数据的节点显式标 research_gap，不静默。
  · SQLite 不可用时回退到纯手工 17 节点（旧行为）。

用法:
    python3 tools/taxonomy_resolve.py <species-or-preset>
    python3 tools/taxonomy_resolve.py malus_halliana --json /tmp/tax.json
    python3 tools/taxonomy_resolve.py "Prunus persica"   # 全量库任意物种
    python3 tools/taxonomy_resolve.py --list

输出（stdout JSON）：
  · chain            主七级（缺失级显式 null）
  · full_chain       WFO 原始完整链（含中间级）
  · inherited_traits 每一级继承的植物学特征
  · params           每参数带 value/defined_at/override/status/note
  · research_gaps    无手工特征数据、需调研的节点
  · registered/unregistered 计数与清单、constraint_violations、engine_gaps

未注册参数显式标 unregistered 并保留，不静默 clamp。
"""
from __future__ import annotations

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAX_DIR = os.path.join(REPO, "schemas", "taxonomy")
RANK_FILES = [
    ("kingdom", "kingdom.json"),
    ("phylum", "phylum.json"),
    ("class", "class.json"),
    ("order", "order.json"),
    ("family", "family.json"),
    ("genus", "genus.json"),
    ("species", "species.json"),
]
MAIN_RANKS = ["kingdom", "phylum", "class", "order", "family", "genus", "species"]

# WFO 学名 → 手工节点名（命名差异归一）
NAME_ALIAS = {
    "Angiosperms": "Angiospermae",
}

# preset slug / 别名 → 分类树 taxon
SLUG_ALIAS = {
    "malus_halliana": "Malus halliana",
    "malus_halliana_low": "Malus halliana",
    "haitang_spectabilis": "Malus halliana",
    "acer_pictum": "Acer pictum",
    "acer_pictum_quad_low": "Acer pictum",
    "ginkgo_biloba": "Ginkgo biloba",
    "ginkgo_young_low": "Ginkgo biloba",
    "ginkgo_ancient_low": "Ginkgo biloba",
}


def _load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def manual_key(name):
    """WFO 节点名 → 手工节点库 key。"""
    return NAME_ALIAS.get(name, name)


def load_taxonomy():
    tree = _load_json(os.path.join(TAX_DIR, "_tree.json"))
    nodes = {}
    for _rank, fn in RANK_FILES:
        for taxon, node in _load_json(os.path.join(TAX_DIR, fn)).items():
            nodes[taxon] = node
    return tree, nodes


# ── 全量 SQLite 链 ───────────────────────────────────────────────
def load_sqlite_chain(query, db=None):
    """返回 (raw_chain, accepted_taxon)；库不存在或未命中返回 None。"""
    try:
        sys.path.insert(0, REPO)
        import tools.taxonomy_sqlite as TS
    except Exception as exc:
        sys.stderr.write("[warn] 无法导入 taxonomy_sqlite(%s)\n" % exc)
        return None
    db_path = db or TS.DEFAULT_DB
    if not os.path.exists(db_path):
        return None
    con = TS.connect(db_path)
    row = TS.resolve_name(con, query)
    if row is None:
        con.close()
        return None
    raw = TS.build_chain(con, row)
    taxon = row["name"]
    con.close()
    return raw, taxon


def merge_ranks(raw_chain):
    """归并到主七级；中间级单独收集。返回 (main{rank:node}, intermediate[node])。"""
    main = {r: None for r in MAIN_RANKS}
    intermediate = []
    for c in raw_chain:
        if c["rank"] in main:
            main[c["rank"]] = c
        else:
            intermediate.append(c)
    return main, intermediate


def build_chain(tree, taxon):
    """手工模式：返回根→种的 taxon 序列。"""
    out = []
    cur = taxon
    seen = set()
    while cur:
        if cur in seen:
            raise ValueError("分类树存在环: %s" % cur)
        seen.add(cur)
        if cur not in tree:
            raise KeyError("分类树未登记 taxon: %s" % cur)
        out.append(cur)
        cur = tree[cur]["parent"]
    return list(reversed(out))


def materialize(node):
    """把节点 param_map 物化为 {path: entry}，from 引用本节点 traits。"""
    out = {}
    traits = node.get("traits", {})
    for path, spec in node.get("param_map", {}).items():
        if "from" in spec:
            value = traits.get(spec["from"])
        else:
            value = spec.get("value")
        out[path] = {
            "value": value,
            "override": spec.get("override", "default"),
            "note": spec.get("note", ""),
        }
    return out


def build_registered_set():
    """从工具层 META + 顶层契约提取已注册参数路径集合。"""
    reg = set()
    try:
        sys.path.insert(0, REPO)
        import tools.web_preview_server as W  # noqa: E402
    except Exception as exc:
        sys.stderr.write("[warn] 无法导入 web_preview_server(%s)，注册集合仅用顶层契约\n" % exc)
        W = None

    if W is not None:
        for meta in (W.STEM_PARAM_META, W.STEM_ENUM_META,
                     W.LEAF_PARAM_META, W.LEAF_ENUM_META):
            prefix = "stem" if meta in (W.STEM_PARAM_META, W.STEM_ENUM_META) else "leaf"
            for row in meta:
                reg.add("%s.%s" % (prefix, row[1]))
        for prefix, pmeta, emeta in (
            ("flower", W.FLOWER_PARAM_META, W.FLOWER_ENUM_META),
            ("organ", W.ORGAN_PARAM_META, W.ORGAN_ENUM_META),
            ("inflorescence", W.INFL_PARAM_META, W.INFL_ENUM_META),
        ):
            for row in list(pmeta) + list(emeta):
                reg.add("%s.%s" % (prefix, row[0]))
        for row in W.COLOR_META:
            reg.add("flower.%s" % row[0])
        for row in list(W.PLANT_PARAM_META) + list(W.PLANT_ENUM_META):
            reg.add(row[0])

    top = _load_json(os.path.join(REPO, "schemas", "_preset_top_level.json"))
    reg.update(top.get("keys", {}).keys())
    reg.update(["seed", "family", "cn", "sci"])
    return reg


def check_constraints(taxon_keys, nodes, merged):
    violations = []
    for key in taxon_keys:
        node = nodes.get(key)
        if not node:
            continue
        for c in node.get("constraints", []):
            path = c["path"]
            actual = merged.get(path, {}).get("value")
            ok = True
            if c["op"] == "eq":
                ok = actual == c["value"]
            elif c["op"] == "in":
                ok = actual in c["value"]
            if not ok:
                violations.append({
                    "at": key, "path": path,
                    "op": c["op"], "expected": c["value"], "actual": actual,
                })
    return violations


def _node_brief(rank, name, tree, nodes):
    """组装链节点摘要（含手工 cn）。"""
    key = manual_key(name)
    mnode = nodes.get(key)
    cn = None
    if key in tree:
        cn = tree[key].get("cn")
    return {"taxon": name, "rank": rank, "cn": cn,
            "has_manual_data": mnode is not None}


def resolve(query):
    tree, nodes = load_taxonomy()
    registered = build_registered_set()
    raw_query = query
    query = SLUG_ALIAS.get(query, query)

    sqlite_out = load_sqlite_chain(query)
    use_sqlite = sqlite_out is not None

    merged = {}
    inherited_traits = []
    engine_gaps = []
    research_gaps = []
    manual_keys_used = []

    if use_sqlite:
        raw_chain, taxon = sqlite_out
        main, intermediate = merge_ranks(raw_chain)

        # 沿完整原始链（含中间级）匹配手工数据
        for c in raw_chain:
            name, rank = c["name"], c["rank"]
            key = manual_key(name)
            mnode = nodes.get(key)
            if mnode is None:
                research_gaps.append({"taxon": name, "rank": rank})
                continue
            manual_keys_used.append(key)
            inherited_traits.append({
                "taxon": name, "rank": rank,
                "cn": tree.get(key, {}).get("cn"),
                "traits": mnode.get("traits", {}),
            })
            engine_gaps.extend(mnode.get("engine_gaps", []))
            if mnode.get("traits") and not mnode.get("param_map"):
                research_gaps.append({"taxon": name, "rank": rank,
                                      "reason": "有 traits 无 param_map"})
            for path, entry in materialize(mnode).items():
                merged[path] = dict(entry, defined_at=name)

        chain_out = []
        for r in MAIN_RANKS:
            node = main[r]
            if node is None:
                chain_out.append({"taxon": None, "rank": r, "cn": None,
                                  "has_manual_data": False})
            else:
                chain_out.append(_node_brief(r, node["name"], tree, nodes))
        full_chain = [_node_brief(c["rank"], c["name"], tree, nodes)
                      for c in raw_chain]
        intermediate_out = [{"taxon": c["name"], "rank": c["rank"]}
                            for c in intermediate]
        system_label = "WFO 2026-06 backbone（手工 traits 系统：%s）" % tree.get("_system", "APG IV")
    else:
        # 回退：纯手工 17 节点
        taxon = query
        if taxon not in tree:
            raise KeyError("未知物种/taxon：%s（SQLite 未命中且手工库未登记；用 --list 查看）"
                           % raw_query)
        chain = build_chain(tree, taxon)
        for t in chain:
            key = t
            manual_keys_used.append(key)
            node = nodes[t]
            inherited_traits.append({
                "taxon": t, "rank": tree[t]["rank"], "cn": tree[t].get("cn"),
                "traits": node.get("traits", {}),
            })
            engine_gaps.extend(node.get("engine_gaps", []))
            if node.get("traits") and not node.get("param_map"):
                research_gaps.append({"taxon": t, "rank": tree[t]["rank"],
                                      "reason": "有 traits 无 param_map"})
            for path, entry in materialize(node).items():
                merged[path] = dict(entry, defined_at=t)
        chain_out = [{"taxon": t, "rank": tree[t]["rank"],
                      "cn": tree[t].get("cn"), "has_manual_data": True}
                     for t in chain]
        full_chain = chain_out
        intermediate_out = []
        system_label = tree.get("_system", "APG IV")

    params = {}
    unreg, reg_list = [], []
    for path, entry in merged.items():
        status = "registered" if path in registered else "unregistered"
        params[path] = {
            "value": entry["value"],
            "defined_at": entry["defined_at"],
            "override": entry["override"],
            "status": status,
            "note": entry["note"],
        }
        (reg_list if status == "registered" else unreg).append(path)

    violations = check_constraints(manual_keys_used, nodes, merged)

    return {
        "query": raw_query,
        "taxon": taxon,
        "chain_source": "WFO SQLite" if use_sqlite else "manual 17-node fallback",
        "classification_system": system_label,
        "chain": chain_out,
        "full_chain": full_chain,
        "intermediate_ranks": intermediate_out,
        "inherited_traits": inherited_traits,
        "params": params,
        "counts": {
            "total_params": len(params),
            "registered": len(reg_list),
            "unregistered": len(unreg),
            "research_gap_nodes": len([g for g in research_gaps if "reason" not in g]),
            "unmapped_trait_nodes": len([g for g in research_gaps if "reason" in g]),
        },
        "registered_paths": sorted(reg_list),
        "unregistered_paths": sorted(unreg),
        "research_gaps": research_gaps,
        "constraint_violations": violations,
        "engine_gaps": sorted(set(engine_gaps)),
    }


def list_species(tree):
    return sorted(t for t, m in tree.items()
                  if isinstance(m, dict) and m.get("rank") == "species")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--list":
        tree, _ = load_taxonomy()
        print("\n".join(list_species(tree)))
        return 0

    out_json = None
    if "--json" in argv:
        out_json = argv[argv.index("--json") + 1]
    args = [a for a in argv if a != "--json" and not (
        out_json and a == out_json)]
    result = resolve(args[0])
    blob = json.dumps(result, ensure_ascii=False, indent=2)
    print(blob)
    if out_json:
        with open(out_json, "w", encoding="utf-8") as fh:
            fh.write(blob + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
