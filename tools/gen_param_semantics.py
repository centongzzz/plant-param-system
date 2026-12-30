#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把契约里的 340 个参数按**语义**归类，并给出「调什么语义 → 动哪些键 → 阶梯值」。

产出：
  schemas/_param_semantics.json   机读（生成器/校验器用）
  docs/237-param-semantics.md     人读（表 + 组合包 + 反模式）

归类规则是**确定性正则**（不手抄键名）：改契约 ⇒ 重跑本脚本，分类自动跟上。
用法：python3 tools/gen_param_semantics.py [--check]
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT = os.path.join(ROOT, "schemas", "_creature_param_contract.json")
OUT_JSON = os.path.join(ROOT, "schemas", "_param_semantics.json")
OUT_MD = os.path.join(ROOT, "docs", "237-param-semantics.md")

# ── 语义类：先判「角色」，再判「部位」 ──────────────────────────────
# 顺序敏感：先匹配到的赢
CLASS_RULES = [
    ("形态",   r"(margin_activity|bud_green_mix|stipule_direction|auxin_|growth_anisotropy|lateral_growth|longitudinal_growth|overlap_amount|petal_cup_deg|tip_inward|roll_gain|arrest_indent|zygomorphy|relax_iters|lamina_type|widest_point|sepal_wrap|bud_crinkle|bud_slenderness|bud_stage|flower_maturity|floret_style|ray_floret|ray_whorl|whorl_z_step|venation)"),
    ("姿态",   r"(_curve$|opening_angle_deg|curl_|filament_curve|style_curve|calyx_opening)"),
    ("表面/材质",   r"(roughness|clearcoat|gloss|normal_strength|sss|translucency|anisotropy|collar_proud|gland_dot|spine_|woodiness)"),
    ("数量",   r"(internode_count|leaflet_size|bud_count|spine_count)"),
    ("密度",   r"(phase$|radial_start|radial_step|leaf_end_frac|leaf_min_order|leaf_trunk_keep)"),
    ("数量",   r"(^|\.)(petal_count|stamen_count|stamen_whorls|n_sepal|carpel_count|ovule_count|whorls|count|flower_count|rib_count|secondary_vein_count|leaflet_count|lobe_count|node_ring_count|ring_count|spur_nodes|per_node|bract_per_node)$"),
    ("姿态",   r"(habit|crown_form|curvature|tilt|bend|droop|up_bias|tip_incurvature|twist|self_rotation|leader_droop)"),
    ("形态",   r"(_shape$|^shape$|outline_shape|apex$|base$|margin_type|aestivation|arrangement|symmetry|attach|stigma_type|placentation|ovary_position|cross_section|leaf_arrangement|receptacle_shape|lobe|arrest_shape|whorl_z_mode|self_rotation_mode|pigment_pattern|sheen_distribution|inflorescence_type|axis_body|axis_shape|axis_pattern|node_trace|branching_pattern)"),
    ("密度",   r"(density|frequency|spacing|stations|jitter|taper|spread|proportion|rain|keep_ratio|max_branches|leaf_max_stations|start_ratio|length_peak_u|scaffold_band|clearance)"),
    ("表面/材质",   r"(vein|margin_depth|margin_irregularity|margin_curl|pubescence|trichome|bark|surface|noise|groove|wing|rib_|lobe_depth|asymmetry|thickness_tip|wave)"),
    ("颜色",   r"(hue|saturation|lightness|color|pigment|throat_|sheen|waxiness|midrib_pigment|ad_ab|gradient|blotch)"),
    ("尺寸",   r"(_mm$|_ratio$|ref_length|diameter|length|width|height|radius|thickness|area|scale|angle)"),
    ("性能",   r"(lod|decimate|topology|nu$|nv$|lowpoly|twig_sides|axial_spacing|ribbon)"),
    ("结构",   r"(show_|flower_mode|leaf_mode|leaves_mode|workflow|_mode$|branch_order|spur_|crown_|pedicel_|quad_|tex$|cross$|planes|topology)"),
]
CLASS_ORDER = ["数量", "姿态", "形态", "密度", "表面/材质", "颜色", "尺寸", "性能", "结构"]

# ── 语义组合包：一个「想要的效果」= 多个键同向变化 ────────────────
# ladder 三段：轻 / 中 / 重（数值是绝对量，不是百分比）
BUNDLES = {
    "直立": {
        "intent": "整株不弯、枝条向上",
        "keys": ["stem.curvature", "stem.tilt_taper", "stem.up_bias", "stem.curvature_direction_deg"],
        "ladder": [[0.01, 0.0, 0.0, 0], [0.04, 0.1, 0.2, 0], [0.08, 0.25, 0.4, 0]],
        "note": "现存 291 份 preset 的 curvature 中位 0.040 ⇒ 0.04 以内是「直」",
    },
    "垂枝": {
        "intent": "枝梢下坠、整株拱形",
        "keys": ["stem.curvature", "stem.curvature_direction_deg", "stem.tilt_taper", "stem.tip_incurvature_deg", "crown_form"],
        "ladder": [[0.12, 90, 0.30, 10, "weeping"], [0.22, 90, 0.50, 25, "weeping"], [0.40, 70, 0.70, 45, "weeping"]],
        "note": "crown_form 只对木本生效；草本靠 curvature + tilt_taper",
    },
    "钟形花": {
        "intent": "花被包成钟/筒，口小",
        "keys": ["flower.opening_angle_deg", "flower.petal_cup_deg", "flower.tip_incurvature_deg", "flower.petal_tip_inward_ratio"],
        "ladder": [[25, 20, 20, 0.10], [15, 35, 40, 0.22], [8, 55, 60, 0.35]],
        "note": "开角 <30 才成钟；再配 cup>30 才有壁厚感",
    },
    "平展星花": {
        "intent": "花瓣摊平、像星/盘",
        "keys": ["flower.opening_angle_deg", "flower.petal_cup_deg", "flower.tip_incurvature_deg", "flower.overlap_amount"],
        "ladder": [[70, 5, -5, 0.05], [82, 0, -15, 0.15], [92, 0, -25, 0.28]],
        "note": "开角 >80 且 cup≈0；overlap 只在非镊合状（C22）",
    },
    "褶皱瓣": {
        "intent": "瓣缘起伏、像绸子",
        "keys": ["flower.margin_activity", "flower.throat_wobble", "flower.margin_curl_angle_deg", "leaf.margin_irregularity"],
        "ladder": [[0.15, 0.5, 5, 0.1], [0.35, 1.2, 12, 0.3], [0.60, 2.0, 25, 0.5]],
        "note": "margin_activity 是瓣缘生长量；叶缘是另一套（margin_irregularity）",
    },
    "齿缘叶": {
        "intent": "叶缘锯齿明显",
        "keys": ["leaf.margin_type", "leaf.margin_depth", "leaf.margin_frequency", "leaf.margin_irregularity"],
        "ladder": [["serrulate", 0.02, 18, 0.05], ["serrate", 0.045, 26, 0.15], ["dentate", 0.08, 34, 0.30]],
        "note": "margin_depth 是「占半宽比例」；>0.12 会破叶形",
    },
    "绒面": {
        "intent": "表面有毛/哑光",
        "keys": ["stem.pubescence_density", "stem.pubescence_length", "stem.surface_quality", "flower.cuticle_waxiness"],
        "ladder": [[0.15, 0.10, "matte", 0.2], [0.45, 0.25, "velvety", 0.35], [0.80, 0.45, "hairy", 0.55]],
        "note": "蜡质（cuticle_waxiness）与绒面互斥：高蜡质会压掉绒毛感",
    },
    "密花": {
        "intent": "花序花多、排列紧",
        "keys": ["inflorescence.flower_count", "inflorescence.axis_length_mm", "inflorescence.spread_deg", "flower_density"],
        "ladder": [[6, 90, 90, 0.5], [12, 140, 120, 1.0], [22, 200, 150, 2.0]],
        "note": "轴长必须随花数涨（≈ 花数×花长×0.9），否则花堆成团",
    },
    "粗壮": {
        "intent": "茎粗、体量压得住",
        "keys": ["stem.diameter_base", "stem.stem_diameter_profile", "leaf.leaf_thickness", "stem.rib_depth_ratio"],
        "ladder": [[0.02, -0.3, 0.003, 0.05], [0.04, -0.6, 0.006, 0.12], [0.07, -0.8, 0.012, 0.22]],
        "note": "diameter_base 是 ×ref_length；梢径必须 ≤ 基径（C06）",
    },
}


def classify(path, spec):
    for name, pat in CLASS_RULES:
        if re.search(pat, path):
            return name
    return "其他"


def build():
    contract = json.load(open(CONTRACT, encoding="utf-8"))
    params = contract["params"]
    classes = {n: [] for n in CLASS_ORDER + ["其他"]}
    rows = {}
    for path, spec in sorted(params.items()):
        cls = classify(path, spec)
        classes[cls].append(path)
        rows[path] = {
            "class": cls,
            "section": spec.get("section"),
            "type": spec.get("type"),
            "enum": spec.get("enum"),
            "min": spec.get("min"), "max": spec.get("max"),
            "default": spec.get("default"),
            "numeric_string": bool(spec.get("numeric_string")),
            "wired": spec.get("wired"),
        }
    return {
        "version": "1.0",
        "source": "schemas/_creature_param_contract.json",
        "doc": "docs/237-param-semantics.md",
        "classes": {k: {"n": len(v), "params": v} for k, v in classes.items() if v},
        "bundles": BUNDLES,
        "params": rows,
    }


def render_md(data):
    L = ["# 237 · 参数语义索引：调什么 → 动哪些键 → 取到哪", "",
         "> 生成：`python3 tools/gen_param_semantics.py`（分类是确定性正则，改契约后重跑，别手改）",
         "> 上游：`docs/130`（人读手册）、`schemas/_creature_param_contract.json`（机读契约）", "",
         "## 0. 一句话", "",
         "参数不是一根根滑杆，是**九类语义**。先想「要它更垂/更密/更绒」，再按本文找对应的键组；",
         "单独拉一根键经常没用（钟形 = 开角小 + 兜 + 内卷，只拉开角只是一个歪杯）。", "",
         "## 1. 九类语义（按契约自动分类）", ""]
    L += ["| 类 | 数量 | 管什么 | 代表键 |", "|---|---|---|---|"]
    reps = {
        "数量": "几个：花瓣/雄蕊/萼片/心皮/胚珠/节数/叶数",
        "姿态": "怎么弯、朝哪、垂不垂",
        "形态": "是什么形：叶形/尖基/缘型/卷叠/对称/花序型/横截面",
        "密度": "多密：节间、叶站、花密度、分枝保留率",
        "表面/材质": "表面与材质：脉、毛、棱、沟、噪声、粗糙度、蜡质、透明",
        "颜色": "色相/明度/饱和/分布/喉部/光泽/蜡质",
        "尺寸": "多大：长度、直径、半径、角度、比值",
        "性能": "代价：LOD、减面、拓扑档、采样间距",
        "结构": "开关与拓扑：show_*、分枝级数、短枝、花梗、卡片",
    }
    for k in CLASS_ORDER:
        c = data["classes"].get(k)
        if not c:
            continue
        L.append("| %s | %d | %s | %s |" % (k, c["n"], reps[k], ", ".join("`%s`" % p for p in c["params"][:4])))
    L += ["", "> 完整清单见同目录 JSON（`schemas/_param_semantics.json` 的 `classes`）。", "",
          "## 2. 语义组合包（一个效果 = 一组键同向变）", "",
          "阶梯是三段：**轻 / 中 / 重**，数值是绝对量。不确定就取「轻」，一次只动一个包。", ""]
    for name, b in data["bundles"].items():
        L.append("### %s" % name)
        L.append("")
        L.append("- 意图：%s" % b["intent"])
        L.append("- 键：%s" % "、".join("`%s`" % k for k in b["keys"]))
        L.append("- 阶梯：轻 `%s` ／ 中 `%s` ／ 重 `%s`" % tuple(json.dumps(x, ensure_ascii=False) for x in b["ladder"]))
        L.append("- 注意：%s" % b["note"])
        L.append("")
    L += ["## 3. 反模式", "",
          "| 想做的 | 别动 | 该动 |", "|---|---|---|",
          "| 花更「钟」 | 只拉开角 | 开角 + 兜 + 内卷 + 上部收拢（4 个键同向） |",
          "| 整株更「直」 | 调 crown_form（只对木本） | `stem.curvature` 取 0.01–0.04 |",
          "| 花更多 | 只调 `flower_count` | 同时给 `axis_length_mm`（≈花数×花长×0.9） |",
          "| 叶更「厚」 | 只调 `leaf_thickness` | 厚度 + 蜡质 + 脉凸起（否则只是变平） |",
          "| 色更「艳」 | 只调饱和度 | `pigment_class` 合法色相带 + 浓度 + 喉部对比 |",
          "| 更「野」 | 整组参数乱调 | 只动「姿态」包，其余保持中性（偏离预算 ≤2 轴） |", "",
          "## 4. 用法", "",
          "```bash",
          "python3 tools/gen_param_semantics.py            # 重建 JSON + 本文",
          "python3 tools/gen_param_semantics.py --check     # 契约变了但没重跑 ⇒ exit 1",
          "```", ""]
    return "\n".join(L)


def main():
    data = build()
    js = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    md = render_md(data)
    if "--check" in sys.argv:
        ok = os.path.exists(OUT_JSON) and open(OUT_JSON, encoding="utf-8").read() == js
        print("--check:", "ok" if ok else "drift（重跑 gen_param_semantics.py）")
        return 0 if ok else 1
    open(OUT_JSON, "w", encoding="utf-8").write(js)
    open(OUT_MD, "w", encoding="utf-8").write(md)
    tot = sum(c["n"] for c in data["classes"].values())
    print("✓ %d 参数 → %d 类；%d 个组合包；→ %s / %s" % (
        tot, len(data["classes"]), len(data["bundles"]), os.path.relpath(OUT_JSON, ROOT), os.path.relpath(OUT_MD, ROOT)))
    for k, c in data["classes"].items():
        print("   %-6s %3d" % (k, c["n"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
