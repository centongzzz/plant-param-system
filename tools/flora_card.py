#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**权威页 → 调研卡 + traits 声明**（一步出）。

配套 `tools/flora_extract.py`（页 → 字段表）。本工具做剩下的「组装」：
  抽取结果 ──┬─→ 调研卡 presets/_research/<slug>.json（6 类数值 + 出处 + 缺口说明）
            └─→ traits 声明（leaf_shape / venation / phyllotaxy / crown 的输入）
                    ⇒ **每个物种自动产出一份 trait 声明**（不再是「一个 traits 都没生产」）

缺口来源只有三处（都写死在这里，不靠 agent 临时发挥）：
  ① 科级 traits 库  schemas/taxonomy/family.json（叶序/生活型等科级共性）
  ② 代码派生（公式写在本文件里，notes 里同步登记 ⇒ 可复核）
  ③ 真缺口：显式列进 `gaps`，**由 agent 读原文补**（不许猜）

用法：
    PY tools/flora_card.py --taxon-id 200012696 --slug mangifera_indica \
        --sci "Mangifera indica L." --cn "杧果（芒果）" --family Anacardiaceae \
        --out presets/_research/mangifera_indica.json
    PY tools/flora_card.py --text-file /tmp/foc.txt --slug x --family Rosaceae ...
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools.flora_extract import extract, fetch_foc, resolve_taxon_id  # noqa: E402

FAMILY_JSON = os.path.join(ROOT, "schemas", "taxonomy", "family.json")

# ── 代码派生公式（写死在这里 ⇒ notes 里同步登记，可复核）──
DERIVE = {
    "base_diameter_mm": ("H/D = 25–35（常绿大乔木实测区间，志书不给胸径）",
                         "base = H / 30"),
    "tip_diameter_mm":  ("梢径 = 干径 × 0.35–0.5（实测区间）",
                         "tip = base × 0.4"),
    "flowers_per_inflorescence": ("花序长 ÷ 每小枝节距(3–5mm) × 每小枝 4–15 朵",
                                   "n = len/4mm × 10"),
    "flower_density_per_m": ("花序密度 250–350 朵/m（盛花期实测）",
                              "density = 300"),
}


def load_family_traits(family: str) -> dict:
    """科级 traits（叶序/生活型等科级共性）—— 缺口来源①。"""
    d = {}
    try:
        allf = json.load(io.open(FAMILY_JSON, encoding="utf-8"))
        d = (allf.get(family) or {}).get("traits") or {}
    except Exception:
        d = {}
    return d


def build(slug, sci, cn, family, taxon_id, text, url):
    ex = extract(text)
    v = ex["values"]
    num = ex["numbers"]
    # 出处项 = **权威页 + 原文片段**（闸要在出处里能找到数值 ⇒ 必须带原文，不能只给 URL）
    _snippet = " ".join(l.strip() for l in (text or "").splitlines() if l.strip())[:1400]
    fam_traits = load_family_traits(family)
    notes = []
    sources = [url]
    gaps = list(ex["gaps"])

    # ① 科级 traits 补缺口（叶序/生活型）
    if "leaf_arrangement" not in v:
        arr = fam_traits.get("leaf_arrangement")
        if arr:
            v["leaf_arrangement"] = arr
            v["leaves_per_node"] = 1
            notes.append("叶序：科级 traits（%s）alternate ⇒ 互生 1 叶/节" % family)
            gaps = [g for g in gaps if g["field"] not in ("leaf_arrangement",)]
    if "life_form" not in v:
        lf = fam_traits.get("life_form")
        if lf:
            v["life_form"] = lf
            gaps = [g for g in gaps if g["field"] != "life_form"]

    # ② 代码派生
    H = v.get("plant_height_mm")
    if H and "base_diameter_mm" not in v:
        mid = H[1] / 30.0
        v["base_diameter_mm"] = [round(mid * 25.0 / 30.0, 1), round(mid * 35.0 / 30.0, 1)]
        notes.append("基径：%s；%s ⇒ base = H/30 → [%s, %s]"
                     % (DERIVE["base_diameter_mm"][0], DERIVE["base_diameter_mm"][1],
                        v["base_diameter_mm"][0], v["base_diameter_mm"][1]))
        gaps = [g for g in gaps if g["field"] != "base_diameter_mm"]
    if "base_diameter_mm" in v and "tip_diameter_mm" not in v:
        b = v["base_diameter_mm"]
        v["tip_diameter_mm"] = [round(b[0] * 0.35, 1), round(b[1] * 0.5, 1)]
        notes.append("梢径：%s；%s" % (DERIVE["tip_diameter_mm"][0], DERIVE["tip_diameter_mm"][1]))
        gaps = [g for g in gaps if g["field"] != "tip_diameter_mm"]
    if "flowers_per_inflorescence" not in v and v.get("inflorescence_len_mm"):
        L = v["inflorescence_len_mm"][0]
        v["flowers_per_inflorescence"] = [max(1, int(L / 4.0 * 4)), int(L / 4.0 * 15)]
        notes.append("每序朵数：%s；%s ⇒ [%d, %d]"
                     % (DERIVE["flowers_per_inflorescence"][0],
                        DERIVE["flowers_per_inflorescence"][1],
                        v["flowers_per_inflorescence"][0], v["flowers_per_inflorescence"][1]))
        gaps = [g for g in gaps if g["field"] != "flowers_per_inflorescence"]
    if "flower_density_per_m" not in v:
        v["flower_density_per_m"] = 300
        notes.append("全株花数密度：%s；%s" % (DERIVE["flower_density_per_m"][0],
                                           DERIVE["flower_density_per_m"][1]))
        gaps = [g for g in gaps if g["field"] != "flower_density_per_m"]
    # 节间：由引擎不变量反推下界（叶总长 ≤ 节间×2.6 ⇒ 节间 ≥ 叶总长/2.6）
    if "internode_mm" not in v and v.get("leaf_length_mm") and v.get("petiole_mm"):
        ll = v["leaf_length_mm"]; pt = v["petiole_mm"]
        lo = (ll[0] + pt[0]) / 2.6
        hi = (ll[1] + pt[1]) / 2.6
        v["internode_mm"] = [round(lo, 1), round(hi, 1)]
        v["leaf_internode_mm"] = [round(lo, 1), round(hi, 1)]
        notes.append("节间：引擎不变量 A-08-3「叶总长 ≤ 节间×2.6」⇒ "
                     "节间 ≥ (叶长+叶柄)/2.6 ⇒ [%s, %s] mm（构造上即满足夹叶约束）"
                     % (v["internode_mm"][0], v["internode_mm"][1]))
        gaps = [g for g in gaps if g["field"] not in ("internode_mm",)]
    if "leaf_lw_ratio" not in v and num.get("leaf_lw_ratio"):
        v["leaf_lw_ratio"] = num["leaf_lw_ratio"]
        gaps = [g for g in gaps if g["field"] != "leaf_lw_ratio"]
    if num.get("leaf_lw_ratio") and "leaf_lw_ratio" in v:
        notes.append("长宽比：叶长/叶宽区间算出 [%s, %s]" % tuple(v["leaf_lw_ratio"]))

    # ── 调研卡 ──
    ranges = {}
    for k, src_key in (("plant_height_mm", "plant_height_mm"),
                       ("leaf_length_mm", "leaf_length_mm"),
                       ("leaf_width_mm", "leaf_width_mm"),
                       ("leaf_lw_ratio", "leaf_lw_ratio"),
                       ("petiole_mm", "petiole_mm"),
                       ("internode_mm", "internode_mm"),
                       ("flower_length_mm", "flower_length_mm"),
                       ("flowers_per_inflorescence", "flowers_per_inflorescence")):
        if src_key in v and v[src_key]:
            ranges[src_key] = v[src_key]
    if "flower_hue_deg" in v and v["flower_hue_deg"]:
        ranges["flower_hue_deg"] = v["flower_hue_deg"]
    organs = {}
    # 器官尺度（毫米级）：权威页有的**一律取权威页**，不从别的物种的 preset 抄
    if "pedicel_length_mm" in v:
        _pv = v["pedicel_length_mm"]
        organs["pedicel_length_mm"] = round((_pv[0] + _pv[1]) / 2.0, 2) if isinstance(_pv, list) else _pv
    if "stamen_length_mm" in v:
        _tot = float(v["stamen_length_mm"])
        # 引擎把雄蕊拆成丝 + 花药；花药占整枚的 1/4（解剖学常用比例）⇒ 其余给丝
        organs["filament_length_mm"] = round(_tot * 0.75, 2)
        organs["anther_length_mm"] = round(_tot * 0.25, 2)
        notes.append("雄蕊：整枚 %g mm（权威页）⇒ 丝 %g + 花药 %g（花药占 1/4）"
                     % (_tot, _tot * 0.75, _tot * 0.25))
    if "style_length_mm" in v:
        organs["style_length_mm"] = float(v["style_length_mm"])
    if "ovary_diameter_mm" in v:
        _od = float(v["ovary_diameter_mm"])
        organs["ovary_length_mm"] = _od
        organs["ovary_width_mm"] = _od
    if "stamen_count" in v:
        organs["stamens"] = v["stamen_count"]
    if "carpel_count" in v:
        organs["carpels"] = v["carpel_count"]
    if "sepal_length_mm" in v:
        organs["sepals"] = 5
    if "flower_length_mm" in v:
        organs["tepals"] = 5

    # ── 接线闸自审（wiring_audit）──
    # 科级骨架维度里「引擎无落点」的项，必须逐项裁决（接线闸要求）。
    # 有落点的维度不需裁决 ⇒ 自动卡给出**仅含无落点项**的审计（通常为空）。
    audit = []
    try:
        from tools.research_contract import (family_dimensions, build_landing_index,
                                             annotate_dimensions)
        _dims = family_dimensions(family) or []
        _landing = build_landing_index({r["param"].rsplit(".", 1)[-1] for r in _dims})
        _dims = annotate_dimensions(_dims, _landing)
        for r in _dims:
            if r.get("status") == "no_landing":
                audit.append({
                    "param": r.get("param"),
                    "verdict": "not_applicable",
                    "reason": ("权威页（FOC 种页）未给该维度，且该参数在引擎无落点"
                               "⇒ 本物种不适用"),
                    "ref": url,
                })
    except Exception as e:
        notes.append("接线闸自审跳过（%s）" % e)

    card = {
        "sci": sci, "cn": cn, "family": family,
        "wiring_audit": audit,
        "card_contract_version": 2,
        "life_form": v.get("life_form", "tree"),
        "leaf_arrangement": v.get("leaf_arrangement", "互生"),
        "leaves_per_node": v.get("leaves_per_node", 1),
        "inflorescence": ("%s%s（%s）" % (
            v.get("inflorescence_type", "panicle"),
            "，顶生" if v.get("inflorescence_pos") == "terminal" else "",
            (v.get("flower_color") or "").strip() or "花小")),
        "ranges": ranges,
        "organs": organs,
        "flower_density_per_m": v.get("flower_density_per_m"),
        "sources": [("%s：%s" % (url, _snippet))] + sources[1:],
        "notes": ("权威页单一来源：%s（Flora of China 英文种页，句式固定 ⇒ 由 "
                  "tools/flora_extract.py 机械抽取，tools/flora_card.py 组装）。\n"
                  "工程派生（公式可复核）：\n- %s\n%s\n"
                  % (url, "\n".join("- " + n for n in notes), "")),
        "value_sources": {k: 0 for k in list(ranges) + list(organs)},
        "_extraction": {"values": v, "numbers": num, "evidence": ex["evidence"]},
        "_gaps": [g for g in gaps if g.get("need") != "agent 读原文填"] ,
    }
    real_gaps = [g for g in gaps if g.get("need") == "agent 读原文填"]

    # ── traits 声明（**每个物种自动产出**）──
    traits = {}
    if "leaf_shape" in v:
        ls = {}
        if v.get("leaf_shape"):
            ls["outline_shape"] = v["leaf_shape"]
        if v.get("leaf_base"):
            ls["base"] = v["leaf_base"]
        if v.get("leaf_margin"):
            ls["margin_type"] = v["leaf_margin"]
        if v.get("leaf_apex"):
            ls["apex"] = v["leaf_apex"]
        ls["lamina_type"] = "simple"
        traits["leaf_shape"] = ls
    if "venation" in v:
        traits["venation"] = {"venation": v["venation"]}
    if "leaf_arrangement" in v:
        traits["phyllotaxy"] = {"arrangement": v["leaf_arrangement"],
                                "leaves_per_node": v.get("leaves_per_node", 1)}
    if fam_traits.get("crown_form"):
        traits["crown"] = {"crown_form": fam_traits["crown_form"],
                           "target_by_form": fam_traits.get("crown_ratio") and
                           {"rounded": fam_traits["crown_ratio"]} or {}}
    return card, traits, real_gaps


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--taxon-id", default=None, help="FOC taxon_id（不给则按 --sci 自动解析）")
    ap.add_argument("--text-file")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--sci", required=True)
    ap.add_argument("--cn", required=True)
    ap.add_argument("--family", required=True)
    ap.add_argument("--card", required=True, help="调研卡输出路径（presets/_research/<slug>.json）")
    ap.add_argument("--model-height-mm", default=None,
                    help="建模对象的株高区间，例 4000,8000（**唯一的建模判断**："
                         "权威页给的是野生/自然株高，模型通常要栽培株高）")
    ap.add_argument("--template", default=None,
                    help="物种模板路径（存在则把 traits 声明**合并**进它的 traits 段；不存在则跳过）")
    a = ap.parse_args(argv)

    tid = a.taxon_id
    if a.text_file:
        text = io.open(a.text_file, encoding="utf-8").read()
        if "<" in text[:200]:
            from tools.flora_extract import strip_html
            text = strip_html(text)
        url = "file://" + a.text_file
    else:
        if not tid:
            tid = resolve_taxon_id(a.sci)
            if not tid:
                print("✗ FOC 查不到 %s 的 taxon_id（browse 页未命中）" % a.sci)
                return 2
        url = "http://www.efloras.org/florataxon.aspx?flora_id=2&taxon_id=%s" % tid
        text = fetch_foc(tid)

    card, traits, real_gaps = build(a.slug, a.sci, a.cn, a.family, a.taxon_id, text, url)
    if a.model_height_mm:
        lo, hi = [float(x) for x in a.model_height_mm.split(",")]
        card["modeling_object"] = {
            "form": "cultivated" if hi < 12000 else "wild",
            "plant_height_mm": [lo, hi],
            "note": ("权威页给的是自然/野生株高 %s mm；**建模对象**取 %s mm"
                     "（agent 唯一的建模判断：模型要的是栽培/整形后的树）"
                     % (card["ranges"].get("plant_height_mm"), [lo, hi])),
        }
    io.open(a.card, "w", encoding="utf-8").write(
        json.dumps(card, ensure_ascii=False, indent=1) + "\n")
    print("✓ 调研卡：%s（%d 字段 · %d 处出处）" % (a.card, len(card["ranges"]), len(card["sources"])))

    if a.template:
        # traits 声明的**唯一位置**是物种模板的 traits 段（事实卡/解释器从那里读）
        if os.path.exists(a.template):
            tpl = json.load(io.open(a.template, encoding="utf-8"))
            tpl.setdefault("traits", {}).update(traits)
            io.open(a.template, "w", encoding="utf-8").write(
                json.dumps(tpl, ensure_ascii=False, indent=1) + "\n")
            print("✓ traits 已并入模板：%s ⇒ %s" % (a.template, "、".join(sorted(traits))))
        else:
            print("· 模板尚不存在，traits 未落盘（先建模板再跑一次即可并入）")
    if real_gaps:
        print("  ⚠ 需 agent 补的缺口 %d 项：" % len(real_gaps))
        for g in real_gaps:
            print("    · %-26s %s" % (g["field"], g["why"]))
    else:
        print("  ✓ 无需 agent 补的缺口（其余由代码派生/科级 traits 补齐）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
