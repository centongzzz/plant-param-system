#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_param_hierarchy · 自动抽取参数层级候选，减少人工标注。

输入：一个 preset（或扫描全部 preset）
输出：
  1) 已在 _param_hierarchy.json 的参数 → 已归类
  2) 未归类参数 → 按「模块前缀 + 语义」自动给 level 候选，标 [待确认]

自动归类规则（键前缀 → level 候选）：
  stem.geometry.* / stem.*_mm  → L0/L1（宏观几何/尺寸）
  stem.assembly.*              → L2–L5（骨架/着生/网格，需按语义细分）
  stem.coef.*                  → 规则系数（不进层级图，是数据层规则参数）
  leaf.geometry.*              → L4（着生）
  stem.surface.* / *.color.* / *.material.* → L5（外观，不影响结构）

人工只需确认「L2/L3/L4/L5」的细分（assembly 里的键），其余自动。

用法：
  python3 tools/gen_param_hierarchy.py pyrus_sapling_quad
  python3 tools/gen_param_hierarchy.py --all
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIER = ROOT / "schemas" / "_param_hierarchy.json"


def load_hier():
    return json.load(io.open(HIER, encoding="utf-8"))


def auto_level(key: str) -> tuple:
    """按键前缀给 level 候选 + 置信度。

    两轴：
      · 结构轴 L0–L5（树的形态链）：L0 物种 → L1 宏观几何 → L2 骨架 → L3 枝径 → L4 着生 → L5 网格
      · 器官轴 O1–O3（花/果/器官）：O1 器官几何 → O2 器官装配 → O3 外观
    """
    sec = key.split(".", 1)[0]
    # ── 结构轴：先按语义白名单（具体规则优先），再落到通用后缀兜底 ──
    # 注意：通用后缀规则必须放在最后，否则 "_mm"/"_ratio" 会把所有结构参数误判成 L1。
    last = key.split(".")[-1]
    if sec == "stem":
        if last in ("ref_length_mm", "diameter_base", "diameter_tip"):
            return ("L0", "growth 尺寸")
        if last in ("branch_diameter_ratio", "branch_diameter_order_taper", "min_branch_diameter_mm"):
            return ("L3", "枝径传递")
        if last in ("spur_level", "spur_nodes", "spur_spacing_mm", "whip_ratio",
                    "whip_leaf_spacing_mm", "leaf_spacing_mm", "leaf_max_stations",
                    "leaf_end_frac", "flower_density"):
            return ("L4", "着生")
        if last in ("axial_spacing_mm", "ribbon_axial_spacing_mm", "ribbon_diameter_mm",
                    "twig_sides", "spur_stem_mesh", "stem_surface", "base_hue",
                    "base_lightness", "base_saturation", "surface"):
            return ("L5", "网格/外观")
        if last in ("branching_pattern", "branch_order", "count", "branch_length_ratio",
                    "tilt_deg", "length_taper", "tilt_taper", "start_ratio", "scale",
                    "curvature", "leader_droop_deg", "leader_ratio", "up_bias",
                    "up_bias_jitter", "branch_angle_deg", "max_branches",
                    "stable_skeleton", "no_side_branches", "sub_branch_length_ratio",
                    "branch_spacing_mm", "spur_diameter_ratio", "spur_internode_mm",
                    "spur_angle_deg"):
            return ("L2", "骨架拓扑")
        if "flower_stem." in key:
            return ("L4", "花枝着生")
        if last in ("crown_height_ratio", "crown_form", "stem_diameter_profile", "internode_count",
                    "internode_length", "axis_length", "habit", "woodiness",
                    "has_nodes", "cross_section"):
            return ("L1", "宏观几何")
    if sec == "leaf":
        if last in ("quad_cross", "quad_planes", "quad_tex", "lod", "mesh_mode"):
            return ("L5", "网格")
        if last in ("leaf_arrangement", "count", "phyllotaxy_angle_deg", "petiole_length",
                    "petiole_diameter", "scale", "tilt_deg", "radial_jitter_deg",
                    "tilt_jitter_deg", "azimuth_jitter_deg", "phase_deg"):
            return ("L4", "叶着生")
        return ("O1", "叶几何")

    # ── 器官轴（flower / organ / inflorescence）──
    if sec in ("flower", "organ", "inflorescence"):
        last = key.split(".")[-1]
        if last in ("base_color_hsl", "pigment_class", "pigment_pattern", "pigment_concentration",
                    "gradient_strength", "sheen", "roughness", "surface", "texture"):
            return ("O3", "器官外观")
        if last in ("count", "whorls", "arrangement", "aestivation", "show_calyx", "show_pedicel",
                    "show_stamens", "show_pistil", "show_receptacle", "attachment_type",
                    "flower_count", "spread_deg", "axis_length", "branch_angle_deg"):
            return ("O2", "器官装配")
        return ("O1", "器官几何")
    # 尺寸/几何 → L0（若生长）或 L1（若目标），默认 L1
    if ".assembly." in key or key.split(".")[-1] in (
            "branch_order", "count", "tilt_deg", "length_taper", "tilt_taper", "scale",
            "start_ratio", "branch_length_ratio", "branching_pattern"):
        return ("L2", "骨架拓扑")
    if key.split(".")[-1] in ("branch_diameter_ratio", "branch_diameter_order_taper", "min_branch_diameter_mm"):
        return ("L3", "枝径传递")
    if key.split(".")[-1] in ("spur_level", "spur_nodes", "spur_spacing_mm", "whip_ratio",
                              "whip_leaf_spacing_mm", "leaf_spacing_mm", "leaf_max_stations",
                              "leaf_end_frac", "flower_density", "leaf_arrangement", "count",
                              "phyllotaxy_angle_deg", "leaf.ref_length_mm", "length_width_ratio"):
        return ("L4", "着生")
    if ".coef." in key:
        return ("COEF", "规则系数（不进层级）")
    if ".surface." in key or ".color." in key or ".material." in key:
        return ("L5", "外观")
    if key.split(".")[-1] in ("axial_spacing_mm", "ribbon_axial_spacing_mm",
                              "ribbon_diameter_mm", "twig_sides"):
        return ("L5", "网格")
    # 通用兜底（放最后）：带 _mm/_ratio/_profile 的宏观尺寸
    if key.endswith("_mm") or key.endswith("_ratio") or key.endswith("_profile"):
        return ("L1", "宏观几何(兜底)")
    return ("?", "无法自动归类，需人工")


def flat_keys(preset: dict) -> set:
    keys = set()
    for sec in ("stem", "leaf", "flower", "organ", "inflorescence"):
        for k in (preset.get(sec) or {}):
            keys.add("%s.%s" % (sec, k))
    return keys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("preset", nargs="?")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--apply", action="store_true", help="把自动归类结果写回层级图")
    a = ap.parse_args(argv)

    hier = load_hier()
    known = set(hier["params"].keys())

    presets = []
    if a.all:
        presets = [Path(f).stem for f in glob.glob(str(ROOT / "presets" / "*.json"))
                   if not Path(f).stem.startswith("_")]
    elif a.preset:
        presets = [a.preset]
    else:
        ap.print_help()
        return 1

    seen = {}
    for name in presets:
        p = ROOT / "presets" / (name + ".json")
        if not p.exists():
            continue
        d = json.load(io.open(p, encoding="utf-8"))
        for k in flat_keys(d):
            if k in known:
                continue
            if k not in seen:
                lv, why = auto_level(k)
                seen[k] = {"level": lv, "why": why, "presets": []}
            seen[k]["presets"].append(name)

    if a.apply:
        hier = load_hier()
        added = 0
        for k, v in sorted(seen.items()):
            if v["level"] in ("COEF", "?"):
                continue
            if k in hier["params"]:
                continue
            hier["params"][k] = {"level": v["level"], "source": "preset", "can_override": True}
            added += 1
        if added:
            hier["_generated"] = "tools/gen_param_hierarchy.py --apply（自动归类，人工仅确认 L2/L3/L4 细分）"
            io.open(HIER, "w", encoding="utf-8").write(
                json.dumps(hier, ensure_ascii=False, indent=1) + "\n")
        print("已写回 %d 个参数到 %s" % (added, HIER))
        return 0

    print("══ 参数层级自动归类 ══")
    print("已归类 %d 参数；发现 %d 个未归类键\n" % (len(known), len(seen)))
    by_lv = {}
    for k, v in seen.items():
        by_lv.setdefault(v["level"], []).append((k, v))
    for lv in ("L0", "L1", "L2", "L3", "L4", "L5", "O1", "O2", "O3", "COEF", "?"):
        if lv not in by_lv:
            continue
        print("[%s] %d 个" % (lv, len(by_lv[lv])))
        for k, v in sorted(by_lv[lv]):
            print("  %-42s %s   (见于 %s)" % (k, v["why"], ",".join(v["presets"][:3])))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
