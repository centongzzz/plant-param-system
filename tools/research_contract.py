#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**R0 契约抽取**：一条命令吐出「本种要填哪些 key / 每个 key 的类型与合法值 / 判据带 / 引擎语义」。

用途：让调研/数据 agent **不必在仓库里翻 20 次**，直接拿契约表填数。

用法:
    python3 tools/research_contract.py --family convolvulaceae
    python3 tools/research_contract.py --preset calystegia_hederacea
    python3 tools/research_contract.py --species "Calystegia hederacea"   # 按学名找范围表条目
    [--json out.json] [--blocks stem,leaf,flower] [--with-landing]

输出：紧凑表格（stdout）+ 可选 JSON。纯读 schemas/，不写任何文件，耗时 <1s（--with-landing 约 +1s）。

`--with-dimensions`（2026-11-10 加）：按 **分类库该科的 skeleton 维度** 反查一遍
「性状 → 参数 → 是否在 preset 契约 → 有没有引擎落点」，把「schema 有、引擎不读」的项
在 **Phase A** 就点出来（此前只有 Phase B 建完模才可能暴露，且 B/C/D 无 LLM 无人裁决）。
围栏：`--require-wired` ⇒ 任一维度无落点时 exit 1（给 CI 用；交互调研不加）。

`--with-landing`（2026-11-08 加）：给每个 param 补两列此前只能靠翻源码得到的答案 ——
  · `@ ` 引擎落点（`file:line`，口径同 `tools/gen_param_manual.py::_engine_hits` / `docs/130`）
  · `⚠ ` 适用条件（引擎 `applicable_*` 单一事实源：如「需 show_pedicel=True 且 pedicel_length_mm>0.05」）
⇒ 回答「这参数写了生效吗 / 什么时候生效」不再需要 `grep engine/ …`（实测替掉单物种 ≈20 次源码翻查）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCH = os.path.join(ROOT, "schemas")


def _load(name):
    p = os.path.join(SCH, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


# 区块 → 承载它的 schema 文件（一个区块可能由多个器官 schema 拼成）
BLOCK_SCHEMAS = {
    "stem": ["stem.schema.json"],
    "leaf": ["leaf.schema.json"],
    "flower": ["flower.schema.json", "petal.schema.json", "sepal.schema.json",
               "tepal.schema.json", "corolla_tube.schema.json", "receptacle.schema.json"],
    "organ": ["organ_profile.schema.json", "stamen.schema.json", "anther.schema.json",
              "filament.schema.json", "carpel.schema.json", "ovary.schema.json",
              "style.schema.json", "stigma.schema.json", "pedicel.schema.json"],
    "inflorescence": ["inflorescence.schema.json", "floret.schema.json", "bract.schema.json"],
}

# 引擎语义（少量、已验证的“坑”）：键 → 说明（出处 docs/…）
ENGINE_SEMANTICS = {
    "internode_length": "**比例**：节间长 = ref_length_mm × internode_length（不是 mm）；count×len ≈ axis_length，容差 [0.85,1.3]",
    "length_width_ratio": "**长/宽**（不是宽/长）；叶宽 W = ref_length_mm ÷ lwr；W>L 必错",
    "ref_length_mm": "全器官换算基准（所有归一化长度 ×它 得 mm）",
    "count": "分枝语义：**每节侧枝数**（不是总枝数）；侧枝数 = count × 节点数",
    "tilt_deg": "侧枝倾角：0=与主轴同向，90=水平横出",
    "scale": "侧枝长度系数（0–1），调冠/高比先动它",
    "flower_density": "全株花数目标 = flower_density × stem.ref_length_mm ÷ 1000（不是每序朵数）",
    "leaf.count": "每节叶数（互生 1 / 对生 2）；**不要用它补偿站点不足**",
    "internode_count": "节数；节点数 ≈ count×axis_length，站位数由引擎按枝长自适应",
}


def enum_values(key: str):
    """权威枚举注册表 schemas/enums/<key>.json（优先于 schema 内嵌 enum）。"""
    d = _load(os.path.join("enums", key + ".json"))
    if isinstance(d, dict) and isinstance(d.get("values"), list):
        vals = [v.get("value") for v in d["values"] if isinstance(v, dict)]
        return [v for v in vals if v is not None]
    return None


_SKIP_DIRS = {"__pycache__", "qa", "blender_backend"}


def _load_preset(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def build_landing_index(params):
    """一次扫描 engine/ + tools/，建 param → [file:line]（口径同 gen_param_manual._engine_hits）。

    · 引擎侧：**属性访问** `.<key>`（`fp.whorl_auto`）或 `getattr(obj, "<key>")`
    · 工具侧：真实取值点 `qs.get("<key>")` / `qs["<key>"]`
    （注释、元表定义、字符串列表都不算"读了"，故不能用 `\\b<key>\\b` 全文匹配）
    """
    want = {k for k in params if k}
    # 名字太通用（count/scale/type）会被 `list.count(` 这类方法调用命中 ⇒
    # ① 属性后紧跟 "(" 的一律算方法调用、不算"读了该参数"；② 常见内建方法名直接跳过。
    _METHODS = {"append", "extend", "get", "items", "keys", "values", "format", "join",
                "split", "strip", "startswith", "endswith", "update", "copy", "pop",
                "sort", "index", "insert", "remove", "add", "dump", "loads", "dumps"}
    pats = {}
    for k in want:
        rk = re.escape(k)
        pats[k] = (re.compile(r"\.\s*%s\b(?!\s*\()" % rk),
                   re.compile(r"getattr\([^,)]+,\s*[\"']%s[\"']" % rk),
                   re.compile(r"qs(?:\.get\(\s*|\[\s*)[\"']%s[\"']" % rk))
    idx = {}
    for sub in ("engine", "tools"):
        root = os.path.join(ROOT, sub)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            for fn in sorted(filenames):
                if not fn.endswith(".py") or fn == "gen_param_manual.py":
                    continue
                pp = os.path.join(dirpath, fn)
                try:
                    with open(pp, encoding="utf-8") as fh:
                        lines = fh.read().splitlines()
                except Exception:
                    continue
                rel = os.path.relpath(pp, ROOT)
                for i, line in enumerate(lines, 1):
                    if "." not in line and "qs" not in line and "getattr" not in line:
                        continue
                    for k in want:
                        hits = idx.get(k)
                        if hits and len(hits) >= 2:
                            continue
                        pa, pg, pt = pats[k]
                        ok = (pt.search(line) if sub == "tools"
                              else (pa.search(line) or pg.search(line)))
                        if ok and k not in _METHODS:
                            idx.setdefault(k, []).append("%s:%d" % (rel, i))
    return idx


def load_applicability():
    """引擎 `applicable_*` 声明（单一事实源）：param → (ok, why)。取不到就空表，不报错。"""
    try:
        sys.path.insert(0, ROOT)
        import tools.gen_param_manual as gm
        return gm._applicable() or {}
    except Exception:
        return {}


def find_prop(block: str, key: str):
    """在区块 schema 里找键定义（注意层级：properties.<subblock>.properties.<key>）。"""
    for fn in BLOCK_SCHEMAS.get(block, []):
        d = _load(fn)
        if not d:
            continue
        props = d.get("properties") or {}
        for sub, body in props.items():
            if not isinstance(body, dict):
                continue
            inner = body.get("properties") or {}
            if key in inner:
                spec = inner[key] or {}
                en = spec.get("enum")
                if isinstance(en, str):          # 有些 schema 把 enum 写成 JSON 字符串
                    try:
                        en = json.loads(en)
                    except Exception:
                        en = [en]
                _reg = enum_values(key)          # schemas/enums 注册表
                if _reg:
                    # 注册表与 schema 内嵌 enum **取并集**（不同器官可能有同名但不同义的枚举；
                    # 只在两处都不接受时才算非法，避免误杀）
                    en = list(dict.fromkeys(list(en or []) + list(_reg)))
                return {"schema": fn, "sub": sub, "type": spec.get("type"),
                        "enum": en, "minimum": spec.get("minimum"),
                        "maximum": spec.get("maximum"), "default": spec.get("default"),
                        "description": (spec.get("description") or "")[:120]}
    return None


# 引擎参数路径前缀 → preset 分区（preset 内是扁平键名）
SEC_PREFIX = {
    "stem.geometry.": "stem", "stem.assembly.": "stem", "stem.surface.": "stem",
    "stem.color.": "stem", "stem.trophic.": "stem", "stem.tropism.": "stem",
    "stem.coef.": "stem", "stem.": "stem",
    "leaf.": "leaf", "flower.": "flower", "inflorescence.": "inflorescence",
    "organ.": "organ", "capitulum.": "capitulum", "plant.": "",
}


def _tax():
    """一次读齐分类库（手工 7 级节点 + 树）。"""
    tree = _load(os.path.join("taxonomy", "_tree.json")) or {}
    nodes = {}
    for rank in ("kingdom", "phylum", "class", "order", "family", "genus", "species"):
        d = _load(os.path.join("taxonomy", rank + ".json")) or {}
        for name, node in d.items():
            if not isinstance(node, dict):
                continue
            nodes[name] = {"rank": tree.get(name, {}).get("rank", rank),
                           "parent": tree.get(name, {}).get("parent"),
                           "traits": node.get("traits") or {},
                           "param_map": node.get("param_map") or {},
                           "value_source": node.get("value_source") or ""}
    return nodes


def _sci_key(s):
    """学名 → 属+种 小写键（容忍 subsp./var./中文括号）。"""
    toks = re.findall(r"[A-Za-z]{3,}", str(s or ""))
    return " ".join(toks[:2]).lower() if len(toks) >= 2 else ""


def species_of(sci):
    nodes = _tax()
    want = _sci_key(sci)
    for name in nodes:
        if nodes[name]["rank"] == "species" and _sci_key(name) == want:
            return name
    return None


def family_of_species(sci):
    nodes = _tax()
    cur = species_of(sci)
    while cur:
        if nodes[cur]["rank"] == "family":
            return cur
        cur = nodes[cur]["parent"]
    return None


def family_dimensions(family):
    """该科的 skeleton 维度 → [{dim, value, param, preset_key, in_contract, landing}]。"""
    nodes = _tax()
    node = nodes.get(family) or {}
    req = _load("_preset_required.json") or {}
    sections = req.get("sections") or {}
    presets = set()
    for blk, items in sections.items():
        for it in items:
            presets.add((blk, it.get("param")))
    rows = []
    for path, entry in (node.get("param_map") or {}).items():
        dim = entry.get("from") or entry.get("value")
        val = node["traits"].get(entry.get("from")) if entry.get("from") else entry.get("value")
        sec, key = None, path
        for pre, s_ in SEC_PREFIX.items():
            if path.startswith(pre):
                sec, key = s_, path[len(pre):]
                break
        rows.append({
            "family": family,
            "dim": dim,
            "value": val,
            "param": path,
            "preset_key": ((sec + "." + key) if sec else key),
            "in_contract": bool((sec, key) in presets),
            "override": entry.get("override", "default"),
            "note": entry.get("note", ""),
            "value_source": node.get("value_source", ""),
        })
    return rows


def annotate_dimensions(rows, landing):
    """给维度行补引擎落点状态。landing 索引的键是**叶子键名**。"""
    out = []
    for r in rows:
        leaf = r["param"].rsplit(".", 1)[-1]
        hits = landing.get(leaf, [])
        r = dict(r, landing=hits)
        if hits:
            r["status"] = "wired"
        elif r["in_contract"]:
            r["status"] = "no_landing"        # 契约要求写、引擎不读 ⇒ 必须裁决
        else:
            r["status"] = "not_in_contract"   # 不在完备性清单，写了也算可选
        out.append(r)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-dimensions", action="store_true",
                    help="列出该科（分类库）skeleton 维度 → 参数 → 契约/落点状态")
    ap.add_argument("--wiring-template", action="store_true",
                    help="把「契约内无落点」项打成可粘进调研卡 wiring_audit 的 JSON 底稿")
    ap.add_argument("--require-wired", action="store_true",
                    help="任一维度无落点 ⇒ 退出码 1（CI 用）")
    ap.add_argument("--family")
    ap.add_argument("--preset")
    ap.add_argument("--species")
    ap.add_argument("--blocks", default="")
    ap.add_argument("--json")
    ap.add_argument("--with-landing", action="store_true",
                    help="补引擎落点 file:line + 适用条件（省掉翻源码）")
    args = ap.parse_args(argv)

    req = _load("_preset_required.json") or {}
    sections = req.get("sections") or {}
    ranges = _load("_species_shape_ranges.json") or {}
    tol = ranges.get("tolerances") or {}
    bands = ranges.get("habit_bands") or {}

    entry = None
    entry_name = None
    sp = ranges.get("species") or {}
    if args.preset:
        p = os.path.join(ROOT, "presets", args.preset + ".json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                pr = json.load(fh)
            sci = pr.get("species_hint") or ""
            for k, e in sp.items():
                if sci and sci.lower() in str(e.get("scientific_name", "")).lower():
                    entry, entry_name = e, k
                    break
    if args.species:
        for k, e in sp.items():
            if args.species.lower() in str(e.get("scientific_name", "")).lower():
                entry, entry_name = e, k
                break
    if args.family:
        entry = {"family": args.family}

    want = [b.strip() for b in args.blocks.split(",") if b.strip()] or list(sections.keys())
    out = {"blocks": {}, "tolerances": tol, "habit_bands": bands,
           "species_entry": entry_name, "species_ranges": (entry or {}).get("ranges") or {},
           "engine_semantics": ENGINE_SEMANTICS}

    for b in want:
        items = sections.get(b) or []
        rows = []
        for it in items:
            key = it.get("param")
            spec = find_prop(b, key) or {}
            rows.append({
                "param": key,
                "required": bool(it.get("required", True)),
                "type": spec.get("type"),
                "enum": spec.get("enum"),
                "min": spec.get("minimum"), "max": spec.get("maximum"),
                "unit": it.get("unit"),
                "expected": it.get("expected"),
                "why": (it.get("why") or "")[:200],
                "source": it.get("source"),
                "schema": "%s/%s" % (spec.get("schema"), spec.get("sub")) if spec.get("schema") else None,
            })
        out["blocks"][b] = rows

    landing, appl = {}, {}
    if args.with_landing:
        all_keys = [r["param"] for rows in out["blocks"].values() for r in rows]
        landing = build_landing_index(all_keys)
        appl = load_applicability()
        for b, rows in out["blocks"].items():
            for r in rows:
                r["landing"] = landing.get(r["param"], [])
                ok_why = appl.get(r["param"])
                r["applicable"] = None if ok_why is None else {"ok": bool(ok_why[0]),
                                                               "why": ok_why[1]}
        out["applicability"] = {k: {"ok": bool(v[0]), "why": v[1]} for k, v in appl.items()
                                if k in set(all_keys)}

    # ---- 人读表 ----
    print("══ 契约：%s ══" % (entry_name or args.family or "(未指定物种)"))
    if entry_name:
        r = out["species_ranges"]
        print("范围表条目 %s：%s" % (entry_name, ", ".join(sorted(r.keys()))))
        print("容差：%s" % json.dumps(tol, ensure_ascii=False))
    for b, rows in out["blocks"].items():
        reqn = sum(1 for r in rows if r["required"])
        print("\n── %s（必备 %d / 共 %d）──" % (b, reqn, len(rows)))
        for r in rows:
            ty = r["type"]
            t = "/".join(ty) if isinstance(ty, list) else (ty or "?")
            if r["enum"]:
                t += " enum" + json.dumps(r["enum"], ensure_ascii=False)
            extra = []
            if r["min"] is not None:
                extra.append("min=%s" % r["min"])
            if r["max"] is not None:
                extra.append("max=%s" % r["max"])
            print("  %-28s %-6s %s%s" % (r["param"], t, " ".join(extra),
                                          ("  # " + r["expected"]) if r["expected"] else ""))
            if args.with_landing:
                hit = r.get("landing") or []
                print("      @ %s" % (" ".join(hit) if hit else "(无落点：写了引擎不读，见 docs/130 状态列)"))
                ap_ = r.get("applicable")
                if ap_ and not ap_.get("ok"):
                    print("      ⚠ %s" % ap_.get("why", ""))
    dims = []
    if args.with_dimensions:
        fam = args.family
        if not fam:
            sci = ""
            if args.preset:
                pp = os.path.join(ROOT, "presets", args.preset + ".json")
                if os.path.exists(pp):
                    sci = (_load_preset(pp) or {}).get("species_hint") or ""
            elif args.species:
                sci = args.species
            fam = family_of_species(sci)
        if not fam or fam not in _tax():
            print("\n── 分类库维度 ──")
            print("  ⚠ 分类库（schemas/taxonomy）没有该科：%r ⇒ 维度清单不可用（先补 family.json）"
                  % (fam,))
        else:
            if not landing:
                keys = {r["param"].rsplit(".", 1)[-1] for r in family_dimensions(fam)}
                landing = build_landing_index(keys)
            dims = annotate_dimensions(family_dimensions(fam), landing)
            if args.blocks:
                secs = {b.strip() for b in args.blocks.split(",") if b.strip()}
                dims = [r for r in dims if r["preset_key"].split(".")[0] in secs
                        or (not r["preset_key"].count(".") and "stem" in secs)]
            print("\n── 分类库维度（%s · skeleton）──" % fam)
            print("  %-28s %-22s %-26s %-9s %s"
                  % ("维度", "取值", "参数", "preset 键", "落点"))
            for r in dims:
                hit = ("@ " + " ".join(r["landing"][:1])) if r["landing"] else "✗ 无落点"
                print("  %-28s %-22s %-26s %-9s %s"
                      % (r["dim"], r["value"], r["param"],
                         "在契约" if r["in_contract"] else "不在契约", hit))
            bad = [r for r in dims if r["status"] == "no_landing"]
            info = [r for r in dims if r["status"] == "not_in_contract" and not r["landing"]]
            if bad:
                print("  ⚠ %d 项「契约要求写、引擎不读」⇒ 必须在调研卡 wiring_audit 里裁决"
                      "（engine_gap 带 E 编号 / not_applicable 带出处 / data_wrong）：%s"
                      % (len(bad), "、".join(r["dim"] for r in bad)))
            else:
                print("  ✓ 契约内维度全部有引擎落点")
            if args.wiring_template:
                tpl = [{"param": r["param"],
                        "verdict": "<engine_gap|not_applicable|data_wrong>",
                        "reason": "",
                        "ref": "<E编号 / 志书卷:页 / URL>"} for r in bad]
                print("\n── wiring_audit 底稿（%d 项）──" % len(tpl))
                print(json.dumps(tpl, ensure_ascii=False, indent=2))
            if info:
                print("  ℹ %d 项维度只是描述性性状（不在 preset 契约、引擎也无落点，不影响几何）：%s"
                      % (len(info), "、".join(str(r["dim"]) for r in info)))
        out["family"] = fam
        out["dimensions"] = dims

    print("\n── 引擎语义（易错点）──")
    for k, v in ENGINE_SEMANTICS.items():
        print("  %-22s %s" % (k, v))

    if args.require_wired and any(r["status"] == "no_landing" for r in dims):
        print("\n✗ --require-wired：%d 个维度无引擎落点" %
              len([r for r in dims if r["status"] == "no_landing"]) )
        if args.json:
            pass
        return 1

    if args.json:
        p = args.json if os.path.isabs(args.json) else os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        print("\nJSON → %s" % p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
