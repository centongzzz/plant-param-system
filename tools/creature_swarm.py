#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**造物蜂群 v2**：按分区填满参数表（90–110 键/只），而不是复制那 20 个键。

用户 2026-11-29：「你在 copy 复制参数……并没有真的使用 300 多个参数表」。
v1 每只只写 ~20 键（花形态 + 尺度），器官/叶脉/茎棱/蜜腺全空 ⇒ 出来的都是同一棵。
v2 每个原型按 6 个分区填：stem 12–18 / leaf 18–24 / flower 20–26 / organ 20–30 /
inflorescence 4–6 / 颜色 8–12，再由契约自动纠正类型与越界（numeric_string / clamp / enum）。

用法：
    python3 tools/creature_swarm.py --out presets/_forge/swarm-002.json --per 6
    python3 tools/creature_forge.py presets/_forge/swarm-002.json --force
"""
import argparse, json, os, random, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CONTRACT = json.load(open(os.path.join(ROOT, "schemas", "_creature_param_contract.json")))["params"]

SEM = json.load(open(os.path.join(ROOT, "schemas", "_param_semantics.json")))
BUNDLES = SEM["bundles"]

# 每个原型允许的语义包（不是随便配：头状花序套「钟形花」没有意义）
ARCH_BUNDLES = {
    "bell": ["钟形花", "垂枝", "褶皱瓣", "密花", "直立"],
    "star": ["平展星花", "直立", "齿缘叶", "密花", "褶皱瓣"],
    "disc": ["平展星花", "密花", "粗壮", "直立"],
    "tree": ["直立", "垂枝", "粗壮", "密花"],
    "vine": ["垂枝", "密花", "褶皱瓣", "齿缘叶"],
}

ARCH = {
    "bell": {"recipe": "liliaceae_bulb", "life": "herb", "cn": "钟", "height": (320, 900),
             "petals": (5, 6), "whorls": (1, 2), "opening": (10, 26), "cup": (25, 55), "tip_in": (30, 60),
             "aniso": (2.0, 3.6), "lwr": (4.0, 9.0), "outline": ["lanceolate", "linear"],
             "infl": ["raceme", "spike"], "count": (6, 18), "budget": {"max_branches": 600, "leaf_max_stations": 14}},
    "star": {"recipe": "liliaceae_bulb", "life": "herb", "cn": "星", "height": (180, 520),
             "petals": (5, 8), "whorls": (1, 1), "opening": (78, 95), "cup": (0, 12), "tip_in": (-28, -8),
             "aniso": (1.05, 1.5), "lwr": (1.8, 4.0), "outline": ["ovate", "obovate"],
             "infl": ["umbel", "raceme"], "count": (1, 6), "budget": {"max_branches": 300, "leaf_max_stations": 12}},
    "disc": {"recipe": "asteraceae_herbacenter", "life": "herb", "cn": "盘", "height": (500, 1500),
             "petals": (13, 30), "whorls": (1, 1), "opening": (55, 92), "cup": (0, 14), "tip_in": (-15, 10),
             "aniso": (1.1, 1.6), "lwr": (2.6, 5.0), "outline": ["ovate", "lanceolate"],
             "infl": ["capitulum"], "count": (1, 1), "budget": {"max_branches": 200, "leaf_max_stations": 12}},
    "tree": {"recipe": "rosaceae_tree", "life": "woody", "cn": "木", "height": (2600, 6000),
             "petals": (5, 5), "whorls": (1, 1), "opening": (35, 75), "cup": (0, 20), "tip_in": (-10, 15),
             "aniso": (1.2, 1.9), "lwr": (1.8, 3.2), "outline": ["ovate", "elliptic"],
             "infl": ["corymb", "umbel"], "count": (3, 5),
             "budget": {"max_branches": 160, "leaf_max_stations": 8, "branch_keep_ratio": 0.5, "flower_density": 0.2}},
    "vine": {"recipe": "convolvulaceae", "life": "vine", "cn": "藤", "height": (1400, 3000),
             "petals": (5, 5), "whorls": (1, 1), "opening": (55, 88), "cup": (35, 70), "tip_in": (-15, 5),
             "aniso": (2.0, 3.2), "lwr": (1.2, 2.2), "outline": ["cordate", "ovate"],
             "infl": ["cyme", "raceme"], "count": (3, 6),
             "budget": {"max_branches": 120, "leaf_max_stations": 8, "branch_keep_ratio": 0.7, "flower_density": 0.3}},
}

# 姿态 = 语义阶梯，不是「在 0–1 里随机」：
#   0.01–0.04 直 / 0.05–0.08 微弯 / 0.15–0.20 明显弧 / 0.30+ 倒伏
# 现存 291 份 preset 的 stem.curvature 中位 0.040 ⇒ 直是常态，弯是选项。
GESTURE = [("upright", 0.012, 5), ("straight", 0.020, -8), ("slight_arch", 0.060, 25),
           ("twisted", 0.018, 120), ("arching", 0.180, 30), ("weeping", 0.350, 70)]
PALETTE = [("冷紫", "cool", "anthocyanin", (268, 300)), ("暖橙", "warm", "carotenoid", (20, 45)),
           ("乳白", "ivory", "flavonoid", (40, 70)), ("深绛", "crimson", "anthocyanin", (340, 358)),
           ("青碧", "jade", "flavonoid", (150, 175)), ("金铜", "bronze", "carotenoid", (45, 60))]
RHYTHM = [("tight", 0.75, 1.35), ("loose", 1.35, 0.7), ("even", 1.0, 1.0),
          ("heady", 1.6, 0.9), ("sparse", 0.6, 1.6), ("dense", 1.2, 0.6)]

# 每分区目标键数（下限写死，生成后自检）
FLOORS = {"stem": 10, "leaf": 16, "flower": 18, "organ": 18, "inflorescence": 3}


def _enum(key, prefer=None):
    """契约里的 enum 取值；prefer 命中就用 prefer，否则随机。"""
    spec = CONTRACT.get(key) or {}
    vals = [v for v in (spec.get("enum") or []) if v is not None]
    if prefer:
        ok = [p for p in prefer if p in vals]
        if ok:
            return ok
    return vals


def _pick(rng, lo_hi, extreme=True):
    lo, hi = lo_hi
    if hi <= lo:
        return lo
    if extreme and rng.random() < 0.55:
        return rng.uniform(lo + (hi - lo) * 0.08, lo + (hi - lo) * 0.30)
    return rng.uniform(lo + (hi - lo) * 0.70, lo + (hi - lo) * 0.92)


def _schema_enums():
    """schema 的枚举（与 forge 的校验口径一致：类型/枚举以 schema 为准）。"""
    from engine.qa.preset_schema_check import load_blocks, flat_owner
    out = {}
    for short, specs in flat_owner(load_blocks()).items():
        for _b, spec in specs:
            if isinstance(spec, dict) and spec.get("enum"):
                out[short] = [x for x in spec["enum"] if x is not None]
    return out


SCHEMA_ENUM = None


def _norm(sig):
    """按契约纠正：越界夹取、numeric_string 转字符串、enum 校验。"""
    global SCHEMA_ENUM
    if SCHEMA_ENUM is None:
        SCHEMA_ENUM = _schema_enums()
    out = {}
    for k, v in sig.items():
        spec = CONTRACT.get(k) or {}
        short = k.split(".", 1)[-1]
        allowed = SCHEMA_ENUM.get(short) or [x for x in (spec.get("enum") or []) if x is not None]
        if allowed and spec.get("type") != "boolean":
            if v not in allowed:
                v = allowed[0]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            lo, hi = spec.get("min"), spec.get("max")
            if lo is not None:
                v = max(float(lo), float(v))
            if hi is not None:
                v = min(float(hi), float(v))
            if spec.get("type") == "integer":
                v = int(round(v))
            elif spec.get("numeric_string"):
                v = str(round(float(v), 4))
        out[k] = v
    return out


def build_one(arch, g, p, r, idx, seed):
    a = ARCH[arch]
    rng = random.Random("%s|%s|%s|%s|%d" % (arch, g[0], p[0], r[0], seed))
    height = int(_pick(rng, a["height"]))
    fc = max(1, int(round(_pick(rng, a["count"]) * r[1])))
    if arch == "tree":
        fc = min(fc, 5)
    if arch == "vine":
        fc = min(fc, 6)
    petal = int(round(_pick(rng, a["petals"])))
    whorls = int(round(_pick(rng, a["whorls"])))
    flen = round(rng.uniform(14, 44), 1) if arch != "tree" else round(rng.uniform(10, 22), 1)
    hue = rng.uniform(*p[3])

    sig = {}
    # ── 茎 ────────────────────────────────────────────────────────────
    sig.update({
        "stem.ref_length_mm": height, "stem.axis_length": 1.0,
        "stem.diameter_base": round(_pick(rng, (0.008, 0.05)), 4),
        "stem.diameter_tip": 0.0,   # 下面按基径派生，禁止倒锥（C06）
        "stem.stem_diameter_profile": round(rng.uniform(-0.8, 0.3), 2),
        "stem.curvature": round(g[1] * rng.uniform(0.8, 1.3), 3),
        "stem.curvature_direction_deg": int(((g[2] + rng.choice([-25, 0, 25]) + 180) % 360) - 180),
        "stem.cross_section": rng.choice(_enum("stem.cross_section", ["terete", "quadrangular", "trigonous", "grooved"])),
        "stem.rib_count": rng.choice([0, 3, 4, 5, 6, 8]),
        "stem.rib_depth_ratio": round(rng.uniform(0.02, 0.22), 3),
        "stem.node_ring_count": rng.choice([0, 1, 2, 3]),
        "stem.internode_length": round(_pick(rng, (0.04, 0.16)) * r[2], 3),
        "stem.branching_pattern": "none" if a["life"] == "herb" else rng.choice(["monopodial", "sympodial"]),
        "stem.branch_order": 0 if a["life"] == "herb" else rng.choice([2, 3]),
        "stem.leaf_max_stations": a["budget"].get("leaf_max_stations", 12),
        "stem.max_branches": a["budget"].get("max_branches", 400),
    })
    sig["stem.diameter_tip"] = round(float(sig["stem.diameter_base"]) * rng.uniform(0.22, 0.58), 4)
    # ── 叶 ────────────────────────────────────────────────────────────
    lwr = round(_pick(rng, a["lwr"]), 2)
    # 叶序 × 每节叶数必须成对：alternate/二列是每节 1 片，对生是 2 片，轮生才 3–4 片。
    # 旧实现随机配（alternate+3）⇒ 三片挤在同一节同一侧，看起来「叶全朝一个方向」。
    _arr = rng.choice(["alternate", "alternate", "distichous", "opposite",
                       "decussate", "whorled", "basal"])
    _cnt = {"alternate": 1, "distichous": 1, "opposite": 2, "decussate": 2,
            "whorled": int(rng.choice([3, 4])), "basal": int(rng.choice([3, 4, 5]))}.get(_arr, 1)
    sig.update({
        "leaf.ref_length_mm": int(round(height * rng.uniform(0.10, 0.30))),
        "leaf.length_width_ratio": lwr,
        "leaf.widest_point": round(rng.uniform(0.2, 0.8), 2),
        "leaf.outline_shape": rng.choice(_enum("leaf.outline_shape", a["outline"])),
        "leaf.apex": rng.choice(_enum("leaf.apex", ["acute", "obtuse", "acuminate", "rounded"])),
        "leaf.base": rng.choice(_enum("leaf.base", ["cuneate", "rounded", "attenuate", "cordate"])),
        "leaf.margin_type": rng.choice(_enum("leaf.margin_type", ["entire", "serrulate", "serrate", "dentate", "undulate", "crenate"])),
        "leaf.margin_depth": round(rng.uniform(0.005, 0.08), 3),
        "leaf.margin_frequency": int(rng.uniform(8, 40)),
        "leaf.margin_irregularity": round(rng.uniform(0.0, 0.5), 2),
        "leaf.margin_curl_angle_deg": int(rng.uniform(-25, 25)),
        "leaf.secondary_vein_count": int(rng.uniform(3, 14)),
        "leaf.secondary_vein_angle_deg": int(rng.uniform(25, 70)),
        "leaf.reticulation_density": round(rng.uniform(0.1, 0.8), 2),
        "leaf.vein_width": round(rng.uniform(0.001, 0.01), 4),
        "leaf.vein_opacity": round(rng.uniform(0.2, 0.8), 2),
        "leaf.vein_bump_strength": round(rng.uniform(0.0, 0.6), 2),
        "leaf.leaf_thickness": round(rng.uniform(0.002, 0.012), 4),
        "leaf.petiole_length": round(rng.uniform(0.0, 0.25), 2),
        "leaf.leaf_angle_deg": int(rng.uniform(18, 78)),
        "leaf.curvature_deg": int(rng.uniform(-22, 22)),
        "leaf.asymmetry_amount": round(rng.uniform(0.0, 0.35), 2),
        "leaf.count": _cnt,
        "leaf.leaf_arrangement": _arr,
        "leaf.radial_start_deg": round(rng.uniform(0, 30), 1),
        "leaf.radial_jitter_deg": round(rng.uniform(2, 8), 1),
        "leaf.lamina_type": "simple",
    })
    # ── 花瓣 ──────────────────────────────────────────────────────────
    sig.update({
        "flower.petal_count": petal, "flower.whorls": whorls,
        "flower.opening_angle_deg": int(round(_pick(rng, a["opening"]))),
        "flower.length_mm": flen,
        "flower.insertion_radius": round(rng.uniform(-0.02, 0.08), 3),
        "flower.overlap_amount": round(rng.uniform(0.0, 0.30), 3),
        "flower.aestivation": rng.choice(_enum("flower.aestivation", ["valvate", "imbricate", "contorted"])),
        "flower.arrangement": rng.choice(_enum("flower.arrangement", ["whorl", "spiral"])),
        "flower.growth_anisotropy": round(_pick(rng, a["aniso"]), 2),
        "flower.auxin_peak_pos": round(rng.uniform(0.35, 0.75), 2),
        "flower.auxin_spread": round(rng.uniform(0.2, 0.55), 2),
        "flower.margin_activity": round(rng.uniform(0.05, 0.6), 2),
        "flower.apex_arrest_shape": rng.choice(_enum("flower.apex_arrest_shape", ["obtuse", "acute", "rounded", "emarginate"])),
        "flower.apex_arrest_length": round(rng.uniform(0.1, 0.4), 2),
        "flower.base_arrest_shape": rng.choice(_enum("flower.base_arrest_shape", ["rounded", "cuneate", "attenuate"])),
        "flower.lateral_growth_bias": round(rng.uniform(-0.5, 0.5), 2),
        "flower.longitudinal_growth_bias": round(rng.uniform(-0.3, 0.4), 2),
        "flower.curl_turns": round(rng.uniform(-0.6, 0.8), 2),
        "flower.curl_radius_ratio": round(rng.uniform(0.1, 0.6), 2),
        "flower.midrib_groove_ratio": round(rng.uniform(0.1, 0.8), 2),
        "flower.midrib_groove_width": round(rng.uniform(0.03, 0.12), 3),
        "flower.twist_gradient": round(rng.uniform(-0.3, 0.3), 2),
        "flower.thickness_center_mm": round(rng.uniform(0.2, 0.6), 2),
        "flower.petal_cup_deg": int(round(_pick(rng, a["cup"]))),
        "flower.tip_incurvature_deg": int(round(_pick(rng, a["tip_in"]))),
        "flower.self_rotation_deg": int(rng.uniform(0, 45)),
    })
    if whorls > 1:
        sig.update({"flower.whorl_scale_step": round(rng.uniform(0.5, 0.85), 2),
                    "flower.whorl_tilt_step_deg": int(rng.uniform(4, 18)),
                    "flower.whorl_angle_step_deg": int(rng.uniform(15, 60)),
                    "flower.whorl_z_step": round(rng.uniform(0.05, 0.16), 2)})
    # ── 器官 ──────────────────────────────────────────────────────────
    stam = 20 if arch == "tree" else int(rng.choice([3, 5, 6, 8, 10]))
    fil = max(16.5, flen * rng.uniform(1.05, 1.35))      # C05：花丝不短于花冠
    sig.update({
        "organ.show_calyx": True, "organ.n_sepal": int(rng.choice([3, 4, 5, 5, 6])),
        "organ.calyx_scale": round(rng.uniform(0.35, 0.8), 2),
        "organ.calyx_opening_deg": int(rng.uniform(40, 85)),
        "organ.calyx_width_ratio": round(rng.uniform(0.3, 0.8), 2),
        "organ.calyx_base_shape": rng.choice(_enum("organ.calyx_base_shape", ["cuneate", "rounded", "truncate"])),
        "organ.calyx_apex_shape": rng.choice(_enum("organ.calyx_apex_shape", ["acute", "obtuse", "acuminate"])),
        "organ.calyx_vein_count": int(rng.uniform(3, 9)),
        "organ.show_stamens": True, "organ.stamen_count": stam,
        "organ.stamen_whorls": int(rng.choice([1, 1, 2])),
        "organ.filament_length_mm": round(fil, 1),
        "organ.filament_curve": round(rng.uniform(-0.3, 0.5), 2),
        "organ.anther_length_mm": round(rng.uniform(1.0, 4.0), 1),
        "organ.anther_width_mm": round(rng.uniform(0.4, 1.4), 2),
        "organ.anther_attach": rng.choice(_enum("organ.anther_attach", ["basifixed", "dorsifixed", "versatile"])),
        "organ.show_pistil": True,
        "organ.ovary_length_mm": round(rng.uniform(1.5, 6.0), 1),
        "organ.ovary_width_mm": round(rng.uniform(1.0, 4.0), 1),
        "organ.ovary_position": rng.choice(_enum("organ.ovary_position", ["superior", "half", "inferior"])),
        "organ.style_length_mm": round(rng.uniform(2.0, 18.0), 1),
        "organ.style_curve": round(rng.uniform(-0.3, 0.3), 2),
        "organ.stigma_type": rng.choice(_enum("organ.stigma_type", ["capitate", "lobed", "plumose", "discoid"])),
        "organ.stigma_size_mm": round(rng.uniform(0.4, 2.0), 2),
        "organ.show_receptacle": True,
        "organ.receptacle_shape": rng.choice(_enum("organ.receptacle_shape", ["domed", "flat", "cup", "conical"])),
        "organ.receptacle_radius_mm": round(rng.uniform(1.0, 5.0), 1),
        "organ.receptacle_height_mm": round(rng.uniform(0.5, 4.0), 1),
        "organ.show_nectary": bool(rng.random() < 0.6),
        "organ.nectary_radius_mm": round(rng.uniform(0.4, 2.5), 2),
        "organ.nectary_height_mm": round(rng.uniform(0.1, 1.0), 2),
        "organ.show_pedicel": True,
        "organ.pedicel_length_mm": round(rng.uniform(2.0, 18.0), 1),
        "organ.pedicel_bend_deg": int(rng.uniform(0, 120)),
        "organ.pedicel_radius_mm": round(rng.uniform(0.3, 1.2), 2),
        "organ.show_ovules": bool(rng.random() < 0.5),
        "organ.placentation": rng.choice(_enum("organ.placentation", ["axile", "parietal", "basal", "marginal"])),
        "organ.ovule_count": int(rng.uniform(2, 30)),
        "organ.ovule_size_mm": round(rng.uniform(0.1, 0.6), 2),
        "organ.carpel_count": int(rng.uniform(1, 5)),
    })
    # ── 花序 ──────────────────────────────────────────────────────────
    sig.update({
        "inflorescence.inflorescence_type": rng.choice(_enum("inflorescence.inflorescence_type", a["infl"])),
        "inflorescence.flower_count": fc,
        "inflorescence.spread_deg": int(rng.uniform(60, 180)),
        "inflorescence.branch_angle_deg": int(rng.uniform(10, 80)),
    })
    if fc > 1:
        # 轴长按「一朵花占 0.9×花长」估：光给 5.5mm/朵，6 朵花会挤成一团
        sig["inflorescence.axis_length_mm"] = int(min(280, max(25, fc * flen * 0.9 + 10)))
    # ── 颜色 ──────────────────────────────────────────────────────────
    sig.update({
        "flower.base_color_hsl": "%d,%d,%d" % (int(hue), int(rng.uniform(0.35, 0.8) * 100), int(rng.uniform(0.3, 0.62) * 100)),
        "flower.pigment_class": p[2],
        "flower.pigment_pattern": rng.choice(_enum("flower.pigment_pattern", ["uniform", "throat_distinct", "tip_heavy", "base_heavy", "margin_heavy"])),
        "flower.throat_radius": round(rng.uniform(0.1, 0.5), 2),
        "flower.throat_sharpness": rng.choice(_enum("flower.throat_sharpness", ["sharp", "soft", "graded"])),
        "flower.throat_irregularity": rng.choice(_enum("flower.throat_irregularity", ["none", "subtle", "lobed", "erose"])),
        "flower.midrib_pigment": rng.choice(_enum("flower.midrib_pigment", ["none", "anthocyanin_vein", "carotenoid_guide", "depigmented"])),
        "flower.midrib_pigment_strength": round(rng.uniform(0.2, 0.9), 2),
        "flower.sheen_distribution": rng.choice(_enum("flower.sheen_distribution", ["none", "uniform", "base", "margin"])),
        "flower.cuticle_waxiness": round(rng.uniform(0.1, 0.8), 2),
        "flower.pigment_concentration": round(rng.uniform(0.3, 0.9), 2),
    })
    # ── 语义包：一个效果 = 一组键同向（docs/237 §2）────────────────
    _bname = rng.choice(ARCH_BUNDLES[arch])
    _lvl = rng.choice([0, 1, 2])
    _b = BUNDLES[_bname]
    for _k, _v in zip(_b["keys"], _b["ladder"][_lvl]):
        if _k in CONTRACT:
            sig[_k] = _v
    # 语义包可能把花数拉高（「密花」），乔木/藤本按预算回夹，否则闭式必红
    if arch in ("tree", "vine"):
        sig["inflorescence.flower_count"] = min(int(sig.get("inflorescence.flower_count", 1)),
                                                5 if arch == "tree" else 6)
        _fc2 = int(sig["inflorescence.flower_count"])
        if _fc2 > 1:
            sig["inflorescence.axis_length_mm"] = int(min(280, max(25, _fc2 * flen * 0.9 + 10)))
        if arch == "tree":
            sig["stem.max_branches"] = min(int(sig.get("stem.max_branches", 160)), 120)
    sig = _norm(sig)
    over = dict(a.get("budget") or {})
    # 顶生头状花序（capitulum）不要单独的花茎段：装配层会给它留一段 8% 的「花茎」，
    # 花盘落在段首 ⇒ 茎顶比花盘高 ~39mm（实测 1419 vs 1380），看起来花长在半截。
    # 关掉花茎段后茎顶=花盘（实测差 0）。
    if arch == "disc":
        over["stem.flower_stem.enabled"] = False
    # 统一走**片状低模 blade 12**（花瓣与叶同一档），茎开自动优化（docs/193 §1.1 杠杆 1–3）：
    #   twig_sides=-1 按投影宽反算边数 / axial_spacing_mm=-1 按曲率反算环位 / ribbon_diameter_mm=-1 细枝转条带
    over.update({
        "flower_scale": 1.0,
        "flower_workflow": "blade",
        "leaf_mode": "blade",
        "stem.twig_sides": 10,                 # 主干 5 边在大特写下有明显明暗带 ⇒ 固定 10 边
        "stem.axial_spacing_mm": -1,
        "stem.ribbon_diameter_mm": -1,
        "whorl_auto": False,
    })
    if whorls > 1:
        over["whorl_auto"] = False
    return {
        "slug": "wp_%s_%s_%s_%02d" % (arch, g[0], p[1], idx),
        "name_cn": "%s%s%02d" % (p[0], a["cn"], idx),
        "recipe": a["recipe"], "life_form": a["life"], "seed": 20260000 + idx * 7 + len(g[0]) * 13,
        "concept": "%s / %s / %s / 语义包:%s·%s" % (g[0], p[0], r[0], _bname, ["轻", "中", "重"][_lvl]),
        "bundle": _bname, "bundle_level": _lvl,
        "signature_intent": "%s · %s · %s" % (g[0], p[0], r[0]),
        "signature": sig, "overrides": over,
        "notes": "v2：按分区填满（%d 键）" % len(sig),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archetypes", default="bell,star,disc,tree,vine")
    ap.add_argument("--per", type=int, default=6)
    ap.add_argument("--out", default="presets/_forge/swarm-002.json")
    ap.add_argument("--seed", type=int, default=20261129)
    a = ap.parse_args()
    out = []
    for an in [x.strip() for x in a.archetypes.split(",") if x.strip()]:
        if an not in ARCH:
            raise SystemExit("未知原型 %s" % an)
        for i in range(a.per):
            out.append(build_one(an, GESTURE[i % 6], PALETTE[(i // 2) % 6], RHYTHM[(i // 3) % 6], i + 1, a.seed))
    _batch = os.path.splitext(os.path.basename(a.out))[0]
    json.dump({"batch": _batch, "note": "v2 分区填满", "creatures": out},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    # 自检：每只的分区键数
    import collections
    low = [(c["slug"], {s: sum(1 for k in c["signature"] if k.startswith(s + ".")) for s in FLOORS}) for c in out]
    bad = [(s, d) for s, d in low if any(d[k] < FLOORS[k] for k in FLOORS)]
    print("✓ %d 只 → %s；分区下限不达标 %d 只" % (len(out), a.out, len(bad)))
    if bad:
        for s, d in bad[:3]:
            print("  ", s, d)


if __name__ == "__main__":
    main()
