# -*- coding: utf-8 -*-
"""CI 门禁：schema 定义的「贴图参数」必须全部被引擎读取。

依据：docs/80-pipeline-development-plan.md DP-01 C-01-1
      docs/71-field-layer-map.md（107 个贴图参数）

规则：
  L0–L7 图层涉及的参数 = 必须在 engine/ 代码里被引用
  其余参数（3D几何/装配/元数据）= 允许未引用（由 DP-07/DP-09 负责）

用法: python3 engine/qa/param_coverage_check.py [--verbose]
退出码 0=通过 1=有未接入参数
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ENGINE = ROOT / "engine"
SCHEMAS = ROOT / "schemas"

# L0–L7 图层参数（来自 docs/71-field-layer-map.md §2–§9）
TEXTURE_LAYER_PARAMS = {
  # L0 轮廓 Mask
  "outline_shape","length_width_ratio","widest_point","apex","base","symmetry",
  "symmetry_axis_x","base_asymmetry_deg","asymmetry_amount","outline_spline",
  "width_envelope","outline_noise","margin_type","margin_depth","margin_frequency",
  "margin_irregularity","edge_wave_2d","lobe_count","lobe_depth","lobe_pattern",
  "lamina_type","leaflet_count",
  # L1 基底色
  "base_color","color_apex","color_base","gradient_axis","gradient_strength",
  "pigment_class","translucent_tint","abaxial_color","immature_color","ripe_color",
  "autumn_color","anther_color","filament_color","ovary_color","style_color",
  "stigma_color","involucre_color","peduncle_color","hilum_color","appendage_color",
  # L2 色彩变化
  "color_variation_noise","base_blotch","edge_band","color_shift","color_mix","tint",
  # L3 脉纹
  "venation","midrib_count","secondary_vein_angle_deg","secondary_vein_density",
  "secondary_vein_count","vein_color_mode","vein_color","vein_width","vein_opacity",
  "vein_bump_strength","vein_branching","vein_branch_count","reticulation_density",
  "areoles_present","is_pinnate_venation",
  # L4 斑纹
  "pattern_type","pattern_position","spot_count","spot_size","spot_shape","spot_color",
  "pattern_color","stripe_direction","stripe_width","stripe_spacing","pattern_feather",
  "pattern_seed","variegation","pollen_color","pattern_lightness_shift",
  # L5 微观法线
  "epidermal_cell","micro_noise_frequency","micro_noise_amplitude","striation_direction",
  "trichome_density","trichome_length","trichome_type","normal_strength",
  "gland_count","wart_count","has_root_hairs","root_hair_density","root_hair_length",
  "micro_octaves","micro_lacunarity","micro_gain","bump_scale",
  # L6 粗糙度
  "roughness","surface_noise_on_roughness","surface_quality","leaf_texture",
  "leaf_surface","surface_texture","periderm_type","stem_surface","bark_texture",
  # L7 材质响应
  "gloss_strength","gloss_size","clearcoat","sss_strength","sss_tint","velvet_sheen",
  "color_attenuation","anisotropy","translucency","sheen_distribution",
  "edge_attenuation_width","sss_edge_gain","sss_edge_exponent",
  # L1/L2 新参数（docs/71 §12 增补）
  "mottle_scale_mix","hue_shift_range_deg","pigment_gradient_mode",
  "pigment_gradient_falloff","pigment_darken_amount","pigment_saturate_amount",
  "saturation_noise_gain","lightness_noise_gain",
  # L3 新参数
  "vein_count_multiplier","vein_fade_mode","vein_fade_exponent","vein_edge_fade",
  "vein_angle_jitter","vein_intensity_jitter","vein_curvature",
}

# 非贴图参数（3D几何 / 装配 / 元数据），本检查不要求
NON_TEXTURE_PREFIXES = (
  "cup_","longitudinal_","transverse_","wrinkle_","twist","thickness",
  "whorl_","fusion_","throat_","rays_","bract_position","radial_","tilt_",
  "count","scale","phase","distribution","parent","insertion_",
)


def collect_used() -> set[str]:
    """收集 engine/ 代码里引用过的参数名。"""
    used: set[str] = set()
    patterns = [
        r'\.get\(\s*"([a-z0-9_]+)"\s*\)',
        r'\.get\(\s*"([a-z0-9_]+)"\s*,',
        r'_v\(\s*\w+\s*,\s*"([a-z_]+)"',
        r'_fv\(\s*\w+\s*,\s*"[a-z_]+"\s*,\s*"([a-z_]+)"',
        r'(?<!_)(?<!i)fv\(\s*\w+\s*,\s*"[a-z_]+"\s*,\s*"([a-z_]+)"',
        r'\biv\(\s*\w+\s*,\s*"[a-z_]+"\s*,\s*"([a-z_]+)"',
        r'_i\(\s*\w+\s*,\s*"([a-z_]+)"',
        r'_canon\(\s*"[a-z_]+"\s*,\s*"([a-z0-9_]+)"',
        r'\["([a-z0-9_]+)"\]',
    ]
    for p in ENGINE.rglob("*.py"):
        if "__pycache__" in str(p) or p.name.startswith("._"):
            continue
        try:
            src = io.open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for pat in patterns:
            for m in re.finditer(pat, src):
                used.add(m.group(1))
    return used


def main() -> int:
    verbose = "--verbose" in sys.argv
    used = collect_used()

    missing = sorted(p for p in TEXTURE_LAYER_PARAMS if p not in used)

    print("=" * 70)
    print("参数覆盖检查（DP-01 C-01-1）")
    print("=" * 70)
    print("L0–L7 贴图参数总数: %d" % len(TEXTURE_LAYER_PARAMS))
    print("已被引擎读取:      %d" % (len(TEXTURE_LAYER_PARAMS) - len(missing)))
    print("未接入:            %d" % len(missing))
    print()

    if missing:
        print("未接入的贴图参数（必须实现）:")
        for m in missing:
            print("   ", m)
        print()
        print("结果: 失败 ❌ 覆盖率 %.0f%%（目标 100%%）" %
              (100 * (len(TEXTURE_LAYER_PARAMS) - len(missing)) / len(TEXTURE_LAYER_PARAMS)))
        return 1

    print("结果: 通过 ✅ 全部 %d 个贴图参数已接入" % len(TEXTURE_LAYER_PARAMS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
