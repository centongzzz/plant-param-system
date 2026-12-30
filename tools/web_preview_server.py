# -*- coding: utf-8 -*-
"""Web 程序化花瓣预览服务（stdlib only）。

用法:
    python3 tools/web_preview_server.py --port 8770
    浏览器打开 http://127.0.0.1:8770

接口:
    GET /                 前端页面
    GET /api/schema       源参数元信息（名称/范围/默认值）
    GET /api/petal?<k=v>  按参数生成网格 → JSON
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import re
import struct
import sys
import threading
import time
from collections import OrderedDict

import io

import numpy as np
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))

from engine.morph.sources import (Sources, MIDRIB_PIGMENTS, _d,   # noqa: E402
                                  THROAT_SHARPNESS, THROAT_IRREGULARITY)
from engine.morph.build import build_petal_mesh   # noqa: E402
from engine.morph_render import PRESETS           # noqa: E402
from engine.stem.flowerstem import (FLOWER_BEARING_MODES,   # noqa: E402
                                    select_bearing_stations, build_flower_stem)
from engine.flower.assemble import (FlowerParams, ASSEMBLY_KINDS,   # noqa: E402
                                    AESTIVATIONS, SYMMETRIES)
from engine.flower.build_flower import build_flower_mesh   # noqa: E402
from engine.flower.full import (FlowerOrganParams, build_full_flower,   # noqa: E402
                                build_calyx_mesh)
from engine.flower.inflorescence import (InflorescenceParams,   # noqa: E402
                                         INFLORESCENCE_TYPES, build_inflorescence,
                                         _INFL_MATRIX, normalize_infl_type)
from engine.flower.capitulum import (CAPITULUM_SHAPES,         # noqa: E402
                                      DISC_FLORET_STYLES)
from engine.flower.bud import (BudParams, BUD_SHAPES, BUD_STAGES,   # noqa: E402
                               derive_bud, bud_stage_name)
from engine.stem.stem import (StemParams, CROSS_SECTIONS, HABITS,   # noqa: E402
                              BRANCHING_PATTERNS, BUD_SHAPES,
                              BUD_ARRANGEMENTS, SPINE_POSITIONS,
                              NODE_TRACES, CROWN_FORMS, build_branch_system)
from engine.flower.organs import (RECEPTACLE_SHAPES, ANTHER_ATTACH,   # noqa: E402
                                  STIGMA_TYPES, OVARY_POS, PLACENTATION)
from engine.flower.organs import OrganMesh   # noqa: E402
from engine.morph.sources import BASE_SHAPES, APEX_SHAPES   # noqa: E402

WEB = ROOT / "web"

# 轻量骨架在请求线程里临时 monkeypatch engine.stem.stem；与真实网格路径共用这把锁，
# 避免两个请求同时在进程内改/读模块级函数名。只包骨架段（毫秒~秒级），不包整株装配。
_ENGINE_PATCH_LOCK = threading.RLock()

# ---- 可调参数的元信息（范围取自 sources.validate）----
PARAM_META = [
    ("auxin_peak_pos",        0.05, 0.95, 0.002, "生长素峰值位置"),
    ("auxin_spread",          0.05, 0.80, 0.002, "生长素扩散宽度"),
    ("length_mm",             5.00, 200.00, 1.00, "瓣长 (mm)"),
    ("growth_anisotropy",     1.00, 6.00, 0.05,  "长宽比（各向异性）"),
    ("margin_activity",       0.00, 0.80, 0.002, "边缘分生组织活性"),
    ("polarity_ad_ab",        0.00, 1.00, 0.002, "上下表皮分化强度"),
    ("lateral_growth_bias",  -1.00, 1.00, 0.002, "左右生长差"),
    ("longitudinal_growth_bias", -1.0, 1.0, 0.002, "纵向生长差·弓形（旧通道）"),
    # 瓣尖卷曲（卷尺式）—— 纵向生长差的新实现，docs/10 §3.1.8
    ("curl_radius_ratio",      0.00, 0.90, 0.005, "瓣尖卷曲·半径 (×瓣长，上限0.9)"),
    ("curl_turns",            -2.50, 2.50, 0.05,  "瓣尖卷曲·程度 (圈数；正=向内卷 负=外翻)"),
    ("curl_start_ratio",       0.00, 0.90, 0.01,  "瓣尖卷曲·起卷位置 (基部平直段占比，0=自动)"),
    ("curl_gap_ratio",         0.00, 1.00, 0.02,  "瓣尖卷曲·圈间隙 (×瓣厚，≥0 不穿插)"),
    ("apex_arrest_length",    0.02, 0.90, 0.002, "先端抑制前沿长度"),
    ("arrest_indent",         0.00, 0.80, 0.002, "先端中央凹陷"),
    ("thickness_center_mm",   0.05, 2.00, 0.01,  "中心厚度 (mm)"),
    ("thickness_tip_ratio",   0.10, 1.00, 0.01,  "先端/基部厚度比"),
    ("midrib_groove_ratio",   0.00, 1.50, 0.02,  "中线纵沟深度比"),
    ("midrib_groove_width",   0.01, 0.50, 0.005, "中线纵沟半宽"),
    ("twist_gradient",       -1.00, 1.00, 0.02,  "螺旋扭转"),
    ("pigment_concentration", 0.00, 1.00, 0.01,  "色素浓度"),
    ("ad_ab_color_ratio",     0.00, 1.00, 0.01,  "正反面色差"),
    ("cuticle_waxiness",      0.00, 1.00, 0.01,  "蜡质层（粗糙度）"),
    ("midrib_pigment_strength", 0.0, 1.00, 0.01, "中脉色素强度"),
    ("throat_radius",         0.05, 0.70, 0.005, "喉部白区范围"),
    ("throat_wobble",         0.00, 2.50, 0.05,  "前沿不规则幅度"),
]

# 枚举中文标签表（value 保持英文供后端使用，显示用中文）
LABELS = {
    # ---- 先端形态 apex ----
    "obtuse": "钝圆", "rounded": "圆形", "acute": "急尖", "acuminate": "渐尖",
    "truncate": "平截", "emarginate": "微凹", "retuse": "凹头", "obcordate": "倒心形",
    "tridentate": "三齿", "bifid": "二裂",
    # ---- 基部形态 base ----
    "cuneate": "楔形", "attenuate": "渐狭", "clawed": "具瓣爪", "cordate": "心形",
    "oblique": "偏斜",
    # ---- 色素分布 ----
    "uniform": "均匀", "tip_heavy": "上重", "base_heavy": "基重",
    "margin_heavy": "边缘重", "throat_distinct": "喉部异色",
    # ---- 绒光分布 ----
    "none": "无", "base": "基部", "margin": "边缘", "center": "中央",
    # ---- 色素类别 ----
    "anthocyanin": "花青素", "carotenoid": "类胡萝卜素", "flavonoid": "黄酮",
    "betalain": "甜菜色素", "chlorophyll": "叶绿素",
    # ---- 中脉色素 ----
    "anthocyanin_vein": "脉部花青素", "carotenoid_guide": "类胡萝卜素蜜导",
    "chlorophyll_retained": "叶绿体保留", "depigmented": "脉部去色素",
    # ---- 过渡带锐度 ----
    "sharp": "锐利", "soft": "柔和", "graded": "渐变", "diffused": "弥散",
    # ---- 前沿不规则 ----
    "subtle": "轻微", "lobed": "裂片状", "erose": "齿状", "vein_banded": "脉间带状",
    # ---- 花朵构型 ----
    "whorl": "轮状", "spiral": "螺旋", "alternate": "互生",
    "auto": "自动（按枚数×轮数派生）",
    "flat": "平花托（各轮同高）", "dome": "隆起花托（内轮渐高）",
    "cup": "杯状花托（外低内高）", "staggered": "交错（奇偶轮错落）",
    "valvate": "镊合状", "imbricate": "覆瓦状", "contorted": "旋转状",
    "quincuncial": "五数覆瓦状", "cochlear": "螺卷状",
    "actinomorphic": "辐射对称", "zygomorphic": "两侧对称",
    "manual": "手动", "auto": "自动",
    # ---- 花托 / 雄蕊 / 雌蕊 ----
    "domed": "隆起", "flat": "平坦", "cup": "杯状", "conical": "圆锥",
    "basifixed": "底着", "dorsifixed": "背着", "versatile": "丁字着",
    "capitate": "头状", "lobed": "分裂", "plumose": "羽状", "discoid": "盘状",
    "superior": "上位", "half": "半下位", "inferior": "下位",
    # ---- 胎座式 ----
    "axile": "中轴胎座", "parietal": "侧膜胎座", "free_central": "特立中央胎座",
    "marginal": "边缘胎座", "basal": "基生胎座", "apical": "顶生胎座",
    # ---- 茎（严格取自 schemas/enums/*）----
    "terete": "圆柱形", "trigonous": "三棱形", "quadrangular": "四棱形",
    "angular": "多棱形", "grooved": "有槽",
    "erect": "直立", "ascending": "斜升", "prostrate": "平卧",
    "creeping": "匍匐", "climbing": "攀援", "twining": "缠绕",
    "monopodial": "单轴分枝", "sympodial": "合轴分枝", "dichotomous": "二叉分枝",
    "whorled": "轮生分枝", "fastigiate": "塔形",
    "none": "不分枝",
    "collar": "节环", "ridge": "纵脊", "scar": "叶痕", "annular": "环痕",
    "ellipsoid": "椭球形", "acute_ovoid": "尖卵形", "fusiform": "纺锤形",
    "ovoid": "卵形", "globose": "球形",
    "node": "节部", "internode": "节间", "scattered": "散布",
    "decussate": "交互对生", "basal": "基生", "distichous": "二列",
    "rosulate": "莲座状",
    "herbaceous": "草质", "semi_woody": "半木质", "woody": "木质",

    "uniform": "均一", "middle_long": "中部最长", "basal_long": "基部最长",
    "apical_long": "顶部最长",
    "none": "不分枝", "monopodial": "单轴分枝", "sympodial": "合轴分枝",
    "dichotomous": "假二叉分枝",
    "spiral": "螺旋互生", "alternate": "互生", "opposite": "对生", "whorled": "轮生",
    # ---- 萼片形状 ----
    "cuneate": "楔形",
    "rounded": "圆形",
    "cordate": "心形",
    "truncate": "截形",
    "oblique": "偏斜",
    "attenuate": "渐狭",
    "clawed": "瓣爪",
    "auriculate": "耳形",
    "hastate": "戟形",
    "sagittate": "箭形",
    "acuminate": "渐尖",
    "peltate": "盾形",
    "cucullate": "兜状",
    "obtuse": "钝",
    "acute": "急尖",
    "caudate": "尾尖",
    "cuspidate": "骤尖",
    "mucronate": "具短尖",
    "emarginate": "微缺",
    "retuse": "凹缺",
    "obcordate": "倒心形",
    "tridentate": "三齿",
    "bifid": "二裂",
    "fimbriate": "流苏",
    "erose": "啮蚀",
    # ---- 花苞 ----
    "ovoid": "卵形", "globose": "球形", "conical": "圆锥", "spindle": "纺锤",
    # ---- 花序 ----
    "raceme": "总状", "spike": "穗状", "umbel": "伞形",
    "capitulum": "头状", "cyme": "聚伞", "corymb": "伞房",
}

ENUM_META = [
    ("apex_arrest_shape", "先端形态",
     ["obtuse", "rounded", "acute", "acuminate", "truncate",
      "emarginate", "retuse", "obcordate", "tridentate", "bifid"]),
    ("base_arrest_shape", "基部形态",
     ["rounded", "cuneate", "attenuate", "clawed", "cordate", "truncate", "oblique"]),
    ("pigment_pattern", "色素分布",
     ["uniform", "tip_heavy", "base_heavy", "margin_heavy", "throat_distinct"]),
    ("sheen_distribution", "绒光分布",
     ["none", "uniform", "base", "margin", "center"]),
    ("pigment_class", "色素类别",
     ["anthocyanin", "carotenoid", "flavonoid", "betalain", "chlorophyll"]),
    ("midrib_pigment", "中脉色素", list(MIDRIB_PIGMENTS)),
    ("throat_sharpness", "喉部过渡带", list(THROAT_SHARPNESS)),
    ("throat_irregularity", "喉部不规则", list(THROAT_IRREGULARITY)),
]

COLOR_META = [
    ("base_color_hsl", (342.0, 0.58, 0.80), "主色 HSL"),
]

NU, NV = 64, 48
FLOWER_NU, FLOWER_NV = 40, 30          # 花朵模式下单瓣降分辨率（整朵面数 × 瓣数）

FLOWER_PARAM_META = [
    ("petal_count",        3, 100, 1,    "花瓣数"),
    ("whorls",             1, 20, 1,     "轮数"),
    ("opening_angle_deg",  0, 100, 1,    "张开角 (°)"),
    ("insertion_radius",   -0.05, 0.35, 0.005, "着生半径 / 瓣长"),
    ("overlap_amount",     0.0, 0.45, 0.005,   "卷叠错位量 / 瓣长"),
    ("whorl_z_step",       0.0, 0.20, 0.005, "圈间着生高度 (/瓣长)"),
    ("whorl_scale_step", 0.4, 1.1, 0.01, "轮间缩放步长"),   # 2026-11-07 补：分组表早就有，元表漏登 ⇒ 无控件
    ("whorl_tilt_step_deg", 0, 40, 1, "圈间仰角差 (°)"),
    ("whorl_angle_step_deg", -1, 180, 1, "轮间角偏移 (°，-1=自动半扇区)"),
    ("spiral_angle_deg",   90, 180, 0.5, "螺旋角 (°)"),
    ("tilt_jitter_deg",    0.0, 12.0, 0.2, "单瓣抖动 (°，0=严格轴对称)"),
    ("zygomorphy",         0.0, 1.0, 0.02, "两侧对称强度"),
    ("roll_gain",          0.0, 8.0, 0.2,  "边缘卷曲量（× 厚度）"),
    ("relax_iters",        0, 16, 1,     "穿插修正迭代次数"),
    ("self_rotation_deg",  0, 90, 1,     "自转角 (°，0=平放)"),
    # ── 花冠形态三自由度（DP-15 郁金香）────────────────────────────
    # ① 沿长内卷：erecto-connivent（花被片直立靠合）
    ("tip_incurvature_deg", -90, 90, 1,  "花被片先端内卷 (°，正=向花轴内卷)"),
    # ② 横向内凹：concave / cucullate（花被片横截面是弧形槽，不是平板）
    ("petal_cup_deg",      0, 180, 1,   "花被片横向内凹 (°，越大越像杯壁)"),
    # ③ 径向收拢：花瓣**上部**相对花轴的偏移方向（**只改径向，不动垂直位置**）
    ("petal_tip_inward_ratio", -0.6, 0.6, 0.01,
     "花瓣上部向花轴收拢 (占瓣长比例；正=聚拢成杯/花苞，负=外张)"),
    ("petal_tip_inward_exp", 0.5, 4.0, 0.1,
     "收拢沿瓣长的分布指数 (越大越集中在先端)"),
]

SELF_ROT_MODES = ("manual", "auto")

# **轮间自适应开关**（docs/10 §3.1.9）：开启后逐轮错位/缩放/张开角/高度由植物学规则派生
FLOWER_BOOL_META = [
    ("whorl_auto", "轮间自适应（按「枚数 × 轮数」自动派生逐轮参数）"),
]

# 花朵 tab 的**分组顺序**（UI 不再一锅乱炖；未登记的键自动落到最后一组）
FLOWER_GROUPS = [
    ("① 花被构型（枚数 / 轮数）", ["petal_count", "whorls", "opening_angle_deg",
                                "insertion_radius", "spiral_angle_deg"],
     ["arrangement", "symmetry"], ["whorl_auto"]),
    ("② 轮间关系（自适应派生 → 手动覆盖）",
     ["whorl_angle_step_deg", "whorl_scale_step", "whorl_tilt_step_deg",
      "whorl_z_step", "overlap_amount"], ["aestivation", "whorl_z_mode"], []),
    ("③ 花冠形态（杯状 / 花苞）",
     ["tip_incurvature_deg", "petal_cup_deg", "petal_tip_inward_ratio",
      "petal_tip_inward_exp"], [], []),
    # ④ 组的 4 个键是 **Sources 级**（PARAM_META），由 generate_flower 的 _apply 落到花瓣源参数
    ("④ 花被卷曲（卷尺式）",
     ["curl_radius_ratio", "curl_turns", "curl_start_ratio", "curl_gap_ratio"], [], []),
    ("⑤ 卷叠 / 自转 / 解算",
     ["roll_gain", "self_rotation_deg", "relax_iters", "tilt_jitter_deg", "zygomorphy"],
     ["self_rotation_mode"], []),
]

# 器官参数按**功能分组**（二级面板用）
ORGAN_GROUPS = [
    ("花萼 calyx", ["n_sepal", "calyx_scale", "calyx_opening_deg",
                    "calyx_width_ratio", "calyx_base_width", "calyx_vein_count"],
     ["calyx_base_shape", "calyx_apex_shape"]),
    ("花托", ["receptacle_radius_mm", "receptacle_height_mm"],
     ["receptacle_shape"]),
    ("雄蕊 androecium", ["stamen_count", "stamen_whorls", "filament_length_mm",
                         "filament_curve", "anther_length_mm", "anther_width_mm",
                         "stamen_insertion_ratio"],
     ["anther_attach", "stamen_arrangement"]),
    ("雌蕊 gynoecium", ["carpel_count", "ovary_length_mm", "ovary_width_mm",
                        "style_length_mm", "style_curve", "stigma_size_mm"],
     ["stigma_type", "ovary_position"]),
    ("蜜腺 / 胚珠", ["nectary_radius_mm", "nectary_height_mm",
                     "ovule_count", "ovule_size_mm"], ["placentation"]),
]

# 茎参数：(模块, 字段, min, max, step, 中文标签)
# 模块 ∈ {geometry, assembly, surface, color, material}
STEM_PARAM_META = [
    ("geometry", "ref_length_mm",        10.0, 20000.0, 10.0, "标尺 ref_length (mm)"),
    ("geometry", "axis_length",          0.0, 5.0, 0.01,   "轴长 (×ref_length)"),  # 2026-11-07：下限对齐 schema 0（根状茎 0.02）
    ("geometry", "diameter_base",        0.002, 0.30, 0.002,"基部直径 (×ref_length)"),
    ("geometry", "diameter_tip",         0.0, 0.25, 0.002,  "先端直径 (×ref_length)"),
    ("geometry", "curvature",            0.0, 1.0, 0.01,    "弯曲程度 (挠度/轴长)"),
    ("geometry", "curvature_direction_deg", -180.0, 180.0, 1.0, "弯曲方向 (°)"),
    # 非直线性（2026-12-01）：circumnutation 形态残留 + spiral grain 扭转
    ("geometry", "meander_amp_ratio",    0.0, 0.06, 0.002,  "中轴蛇形振幅 (×轴长)"),
    ("geometry", "meander_waves",        0.0, 4.0, 0.1,      "蛇形波数 (1.5=一个半波)"),
    ("geometry", "meander_phase_deg",  -180.0, 180.0, 1.0,   "蛇形相位 (°)"),
    ("geometry", "twist_deg_per_m",    -180.0, 180.0, 1.0,   "截面扭转 (°/m)"),
    ("geometry", "nutation_jitter_ratio", 0.0, 0.01, 0.0005,"逐节微摆 (×轴长)"),
    ("geometry", "rib_count",            0, 30, 1,          "棱数/槽数"),
    ("geometry", "rib_depth_ratio",      0.0, 0.5, 0.01,    "棱深 (相对局部半径)"),
    ("geometry", "wing_width",           0.0, 1.0, 0.02,    "翅宽"),
    ("geometry", "internode_count",      0, 40, 1,          "节间数"),
    ("geometry", "internode_length",     0.0, 1.0, 0.01,    "节间长 (×ref_length)"),
    ("geometry", "stem_diameter_profile",-1.0, 1.0, 0.05,   "直径剖面 (−1基部粗/+1顶端粗)"),
    ("geometry", "node_ring_count",      0, 10, 1,          "节环数"),
    ("geometry", "branch_angle_deg",     0.0, 180.0, 1.0,   "分枝角 (°)"),
    ("geometry", "branch_order",         0, 4, 1,           "分枝级数"),
    ("geometry", "bud_count",            0, 50, 1,          "芽数/节"),
    ("geometry", "bud_scale_count",      0, 50, 1,          "芽鳞数"),
    ("geometry", "bud_length",           0.0, 0.2, 0.002,   "芽长 (×ref_length)"),
    ("geometry", "bud_width",            0.0, 0.2, 0.002,   "芽宽 (×ref_length)"),
    ("geometry", "ring_count",           0, 200, 1,         "年轮数 (端面)"),
    ("geometry", "ring_width_ratio",     0.0, 1.0, 0.02,    "年轮宽比"),
    # ---- assembly（docs/30 §4.3）----
    ("assembly", "count",                1, 8, 1,           "每节分枝数"),
    ("assembly", "radial_start_deg",     0.0, 360.0, 1.0,   "起始方位角 (°)"),
    ("assembly", "radial_jitter_deg",    0.0, 30.0, 0.5,    "方位抖动 (°)"),
    ("assembly", "tilt_deg",             0.0, 90.0, 1.0,    "分枝仰角 (°)"),
    ("assembly", "tilt_jitter_deg",      0.0, 20.0, 0.5,    "仰角抖动 (°)"),
    ("assembly", "scale",                0.2, 1.2, 0.02,    "分枝缩放"),
    ("assembly", "scale_jitter",         0.0, 0.3, 0.01,    "缩放抖动"),
    ("assembly", "phase",                0.0, 360.0, 1.0,   "相位 (°)"),
    ("assembly", "start_ratio",          0.0, 0.95, 0.01,   "分枝起始高度（0=基部即出枝；0.35=下部 35% 裸干）"),
    ("assembly", "length_taper",         0.0, 1.0, 0.05,    "侧枝长递减（0=等长；0.45=顶端枝长≈55% ⇒ 圆锥冠）"),
    ("assembly", "tilt_taper",           0.0, 1.0, 0.05,    "仰角渐变（>0：下部平展、上部上翘 ⇒ 伞形冠）"),
    ("assembly", "length_peak_u",        0.0, 1.0, 0.05,    "最长枝所在高度（钟形梯度；0=底部最长 0.44=中部偏下最长）"),
    ("geometry", "crown_height_ratio",   0.0, 2.5, 0.01,   "目标冠/高（0=不约束；引擎反解侧枝长度比）"),
    ("assembly", "branch_length_ratio",  0.0, 1.5, 0.01,    "侧枝基础长度比（0=用数据层 coef 0.38）"),
    ("assembly", "max_branches",         1, 60000, 10,      "分枝总数上限（纯性能天花板；古树叶富态 8000–12000）"),
    ("assembly", "leaf_max_stations",    0, 200, 2,         "单枝叶站上限（0=默认 24；大树 40–80）"),
    ("assembly", "branch_keep_ratio",    0.05, 1.0, 0.05,    "分枝保留率（1=全留；<1 按 hash 均匀稀疏一级枝，留枝加长补冠幅）"),
    ("assembly", "branch_diameter_order_taper", 0.05, 1.0, 0.05, "分枝直径逐级衰减（1=不变；古树 0.45）"),
    ("assembly", "spur_level",           0, 5, 1,            "短枝级（0=关闭；短枝=节间压缩的有节枝）"),
    ("assembly", "spur_nodes",           2, 12, 1,           "每根短枝节数"),
    ("assembly", "spur_internode_mm",    0.2, 30.0, 0.2,     "短枝节间距 mm"),
    ("assembly", "spur_diameter_ratio",  0.02, 1.0, 0.01,    "短枝基径/母枝半径"),
    ("assembly", "spur_angle_deg",       0, 120, 1,          "短枝与母枝夹角"),
    ("assembly", "spur_spacing_mm",      2, 500, 2,          "长枝上短枝间隔 mm"),
    ("assembly", "spur_noise_mm",        0.0, 2.0, 0.05,     "短枝骨架横向噪声上限 mm（≤0.4）"),
    ("assembly", "branch_spacing_mm",    0.0, 5000.0, 10.0,  "深级分枝间距 mm（0=旧行为仅中点一根）"),
    ("assembly", "collar_child_scale",   0.0, 10.0, 0.1,     "枝领按子枝粗细缩放（0=旧行为）"),
    ("assembly", "collar_proud",         0.0, 1.0, 0.01,     "枝领相对隆起"),
    ("assembly", "spur_stem_mesh",       0.0, 1.0, 1.0,      "短枝是否建网格（0=只出骨架线）"),
    ("assembly", "up_bias",             -1.0, 1.0, 0.05,     "树枝上偏置（-1=coef；0=贴母轴；1=强向上）"),
    ("assembly", "up_bias_jitter",       0.0, 1.0, 0.05,     "每枝上偏置抖动 ±σ"),
    ("assembly", "twig_sides",          -1.0, 36.0, 1.0,      "截面边数（-1=自动：按枝的投影宽度反算；0=旧行为；>0 全株统一该边数）"),
    ("assembly", "min_branch_diameter_mm", 0.0, 200.0, 1.0,   "子枝最小直径mm（0=不夹；避免细枝不可见）"),
    ("assembly", "min_branch_diameter_ratio", 0.0, 0.02, 0.001, "子枝最小直径/株高（比例口径，docs/30 §2.2b；0=关）"),
    ("assembly", "tapered_tip", 0.0, 1.0, 1.0, "末端收尖（默认 1=渐缩封尖；0=平截面旧行为，docs/30 §2.2b）"),
    ("assembly", "scaffold_band",        0.0, 1.5, 0.01,   "主枝带宽（一级枝只在该 u 窗口出生；0=旧行为）"),
    ("assembly", "apex_damp_scale",     -1.0, 3.0, 0.05,   "顶端优势衰减倍率（-1=coef；0=关闭宽顶）"),
    ("assembly", "leaf_min_order",       0.0, 6.0, 1.0,    "叶站最低枝序（0=旧行为；3=内膛裸枝、叶只挂末梢）"),
    ("assembly", "apex_clearance_scale", -1.0, 3.0, 0.05,  "顶部净空倍率（-1=coef；0=去顶整形，主枝可越顶）"),
    ("assembly", "limb_len_ratio",       0.0, 1.2, 0.02,   "主枝绝对长/株高（0=旧行为；短干长枝用）"),
    ("assembly", "ribbon_diameter_mm", -1.0, 200.0, 1.0,   "条带化阈值直径mm（-1=自动：投影宽≤2.0px 的枝走条带；0=关闭；>0 细于该值的枝用长条面代替圆管）"),
    ("assembly", "ribbon_axial_spacing_mm", 0.0, 200.0, 1.0, "条带专用轴向间距mm（0=沿用 axial_spacing；>0 仅条带加密，不影响树干）"),
    ("assembly", "axial_spacing_mm",    -1.0, 1000.0, 10.0,   "轴向采样间距mm（-1=自动：按曲率反算环位，弯处密直处疏；0=旧行为；>0 按枝长算环数，短枝少环）"),
    ("assembly", "trunk_axial_spacing_mm",-1.0, 1000.0, 5.0,  "主干专用轴向间距mm（-1=自动：按主干曲率反算；0=沿用 axial；>0 只疏主干，不影响枝）"),
    ("assembly", "sub_branch_length_ratio", 0.0, 1.0, 0.01,  "细枝/父枝长度比（0=用coef旧行为）"),
    ("assembly", "leader_ratio",           0.0, 2.0, 0.05,   "顶端延长枝/父枝长度比（0=关闭旧行为）"),
    ("assembly", "leader_droop_deg",       0.0, 120.0, 5.0,  "延长枝重力下垂总弯角（度，拱形）"),
    ("assembly", "whip_ratio",             0.0, 2.0, 0.05,   "每个短枝点细长下垂枝/父枝长度比（0=关闭）"),
    ("assembly", "whip_leaf_spacing_mm",   0.0, 300.0, 2.0,   "细长枝上叶/花密排间距mm（0=普通侧枝间距；仅作用于whip）"),
    ("assembly", "leaf_density_per_length", 0.0, 1000.0, 1.0, "叶站密度（站/米，0=按叶间距/节间派生）"),
    ("assembly", "leaf_trunk_keep",         0.0, 1.0,  1.0,  "主干保留叶（0=主干裸、叶只挂侧枝）"),
    ("assembly", "leaf_spacing_mm",        0.0, 500.0, 5.0,   "长枝上相邻叶轴向间距mm（0=旧行为，银杏长枝15–40）"),
    ("assembly", "leaf_end_frac",          0.0, 1.0, 0.02,    "叶站铺到该u（0=coef旧行为；接近1=铺到顶芽）"),
    ("assembly", "bud_length_mm",          0.0, 500.0, 5.0,   "顶芽长度mm（0=按末端半径自动）"),
    # ---- surface ----
    ("surface", "pubescence_density",    0.0, 1.0, 0.02,    "被毛密度"),
    ("surface", "pubescence_length",     0.0, 1.0, 0.01,    "毛长"),
    ("surface", "gland_dot_count",       0, 200, 1,         "腺点数"),
    ("surface", "spine_count",           0, 500, 1,         "刺数"),
    ("surface", "spine_length",          0.0, 1.0, 0.01,    "刺长"),
    ("surface", "micro_noise_frequency", 1.0, 500.0, 1.0,    "微噪声频率"),
    ("surface", "micro_noise_amplitude", 0.0, 1.0, 0.02,    "微噪声幅度"),
    # ---- color ----
    ("color", "base_hue",                0.0, 360.0, 1.0,   "基部色相 (°)"),
    ("color", "base_saturation",         0.0, 1.0, 0.02,    "基部饱和度"),
    ("color", "base_lightness",          0.0, 1.0, 0.02,    "基部明度"),
    ("color", "apex_hue",                0.0, 360.0, 1.0,   "先端色相 (°)"),
    ("color", "apex_saturation",         0.0, 1.0, 0.02,    "先端饱和度"),
    ("color", "apex_lightness",          0.0, 1.0, 0.02,    "先端明度"),
    ("color", "gradient_strength",       0.0, 1.0, 0.02,    "基→先端渐变强度"),
    ("color", "base_blotch_strength",    0.0, 1.0, 0.02,    "基部斑块强度"),
    ("color", "variation_noise_strength", 0.0, 1.0, 0.02,    "色彩噪声强度"),
    # ---- material ----
    ("material", "roughness",            0.02, 1.0, 0.02,   "粗糙度"),
    ("material", "gloss_strength",       0.0, 1.0, 0.02,    "光泽强度"),
    ("material", "clearcoat",            0.0, 1.0, 0.02,    "清漆层"),
    ("material", "sss_strength",         0.0, 1.0, 0.02,    "次表面强度"),
    ("material", "translucency",         0.0, 1.0, 0.02,    "透光"),
    ("material", "velvet_sheen",         0.0, 1.0, 0.02,    "绒光"),
]

STEM_ENUM_META = [
    ("geometry", "cross_section", "横截面", list(CROSS_SECTIONS)),
    ("geometry", "habit", "生长姿态", list(HABITS)),
    ("geometry", "branching_pattern", "分枝方式", list(BRANCHING_PATTERNS)),
    ("geometry", "crown_form", "树冠形态", list(CROWN_FORMS)),
    ("geometry", "crown_mode", "树冠算法", ["legacy", "envelope"]),
    ("geometry", "crown_profile", "冠形档案", ["false", "true"]),
    ("geometry", "node_trace", "节痕类型", list(NODE_TRACES)),
    ("geometry", "bud_shape", "芽形", list(BUD_SHAPES)),
    ("geometry", "bud_arrangement", "芽序", list(BUD_ARRANGEMENTS)),
    ("geometry", "spine_position", "刺着生位置", list(SPINE_POSITIONS)),
    ("geometry", "woodiness", "木质化", ["herbaceous", "semi_woody", "woody"]),
    ("surface", "stem_surface", "茎表面", ["smooth", "ribbed", "fissured",
        "glandular_dotted", "glabrous", "pubescent", "spiny", "waxy", "papery"]),
    ("surface", "bark_texture", "树皮纹理", ["smooth", "reticulate", "tuberculate",
        "verrucose", "spiny", "ribbed", "maculate", "striate", "foveolate", "rugose"]),
    ("surface", "trichome_type", "毛类型", ["none", "glabrous", "pubescent",
        "villous", "tomentose", "glandular_hairy", "hispid", "stellate", "lepidote"]),
    ("surface", "surface_quality", "表面质感", ["waxy", "glossy", "velvety",
        "succulent", "thin_membranous", "translucent", "wrinkled"]),
]

BUD_PARAM_META = [
    ("bud_stage",     0.0, 1.0, 0.01, "发育阶段 (0=花蕾 1=盛开)"),
    ("bud_slenderness", 0.6, 1.6, 0.02, "花苞细长倍率"),
    ("bud_twist",     0.0, 1.0, 0.02, "芽内螺旋卷折"),
    ("bud_crinkle",   0.0, 1.0, 0.02, "压缩皱褶强度"),
    ("sepal_wrap",    0.5, 1.0, 0.02, "萼片包裹度"),
    ("bud_green_mix", 0.0, 1.0, 0.02, "花苞掺绿强度"),
]

BUD_ENUM_META = [
    ("bud_shape", "花苞形状", list(BUD_SHAPES)),
]

ORGAN_TOGGLES = [
    ("show_calyx", "萼片"),
    ("show_receptacle", "花托"),
    ("show_stamens", "雄蕊"),
    ("show_pistil", "雌蕊"),
    ("show_nectary", "蜜腺"),
    ("show_ovules", "胚珠"),
]

ORGAN_PARAM_META = [
    ("receptacle_radius_mm", 0.3, 8.0, 0.1, "花托半径 (mm)"),
    ("receptacle_height_mm", 0.2, 12.0, 0.1, "花托高度 (mm)"),
    ("stamen_count",        0, 120, 1,      "雄蕊数"),
    ("stamen_whorls",       1, 4, 1,        "雄蕊轮数"),
    ("filament_length_mm",  0.0, 60.0, 0.2, "花丝长 (mm)"),   # 大花类可到 40–50mm
    ("filament_curve",     -1.0, 1.0, 0.02, "花丝弧度"),
    ("anther_length_mm",    0.2, 6.0, 0.1,  "花药长 (mm)"),
    ("anther_width_mm",     0.1, 3.0, 0.05, "花药宽 (mm)"),
    ("stamen_insertion_ratio", 0.05, 1.0, 0.02, "雄蕊着生半径比"),
    ("carpel_count",        1, 10, 1,       "心皮数"),
    ("ovary_length_mm",     0.3, 10.0, 0.1, "子房长 (mm)"),
    ("ovary_width_mm",      0.2, 8.0, 0.1,  "子房宽 (mm)"),
    ("style_length_mm",     0.0, 60.0, 0.2, "花柱长 (mm)"),   # 大花类可到 40mm
    ("style_curve",        -1.0, 1.0, 0.02, "花柱弧度"),
    ("stigma_size_mm",      0.1, 5.0, 0.05, "柱头大小 (mm)"),
    ("n_sepal",             0, 16, 1,      "萼片数"),
    ("calyx_scale",         0.2, 1.2, 0.02, "萼片相对瓣长"),
    ("calyx_opening_deg",   0.0, 80.0, 1.0, "萼片张开角 (°)"),
    ("calyx_width_ratio",   0.15, 1.0, 0.02, "萼片宽/长比"),
    ("calyx_base_width",    0.0, 0.95, 0.02, "萼片基部宽度 (支撑)"),
    ("calyx_vein_count",    1, 15, 1,      "萼片主脉数"),
    ("nectary_radius_mm",   0.2, 4.0, 0.05, "蜜腺半径 (mm)"),
    ("nectary_height_mm",   0.05, 2.0, 0.02, "蜜腺高度 (mm)"),
    ("ovule_count",         1, 40, 1,      "胚珠数"),
    ("ovule_size_mm",       0.05, 1.0, 0.02, "胚珠大小 (mm)"),
]

ORGAN_ENUM_META = [
    ("receptacle_shape", "花托形状", list(RECEPTACLE_SHAPES)),
    ("anther_attach", "花药着生", list(ANTHER_ATTACH)),
    ("stigma_type", "柱头类型", list(STIGMA_TYPES)),
    ("ovary_position", "子房位置", list(OVARY_POS)),
    ("stamen_arrangement", "雄蕊排列", ["whorl", "spiral"]),
    ("placentation", "胎座式", list(PLACENTATION)),
    ("calyx_base_shape", "萼片基部形状", list(BASE_SHAPES)),
    ("calyx_apex_shape", "萼片顶端形状", list(APEX_SHAPES)),
]

# ── 花被卷叠式：植物学含义 + 3D 实现口径（单一事实源；UI 回显 + docs/10 引用）
#   2026-11-07 振东：「我不知道对应的植物学意义是什么，web 形态上我也没懂」
AESTIVATION_INFO = {
    "auto": dict(
        name="自动",
        botany="按「枚数 × 轮数」自动选：n≤4 ⇒ 镊合状；n≥5 ⇒ 覆瓦状（多数被子植物的经验规则）",
        shape="不改几何，只决定下面 5 种里的哪一种生效",
        effect="无额外径向层差；边缘卷压方向由生效的卷叠式决定"),
    "valvate": dict(
        name="镊合状",
        botany="花被片边缘**彼此相接但不重叠**，像合拢的手指（如郁金香、百合、锦葵科）",
        shape="各片同层、边缘只相接；无叠压位移",
        effect="径向层差 = 0；边缘卷压 = 0（overlap_amount 不适用）"),
    "imbricate": dict(
        name="覆瓦状",
        botany="边缘像屋瓦一样**依次压叠**：一片全在外、一片全在内、其余居中（无严格次序）",
        shape="第 1 片整体最外、第 2 片整体最内，其余同层；层差很小（只够显出压叠）",
        effect="径向层差 = min(overlap_amount, 0.5×着生半径)；边缘不卷"),
    "contorted": dict(
        name="旋转状",
        botany="每片**同侧边缘在外、另一侧在内**，整体成风车/漩涡（如棉花、夹竹桃）",
        shape="方位角整体错开半个扇区（180°/n），形成风车感；各片地位等价",
        effect="径向层差 = 0（靠**边缘卷压**而非半径分层）；边缘 roll = ±overlap_amount"),
    "quincuncial": dict(
        name="五数覆瓦状",
        botany="五数花的覆瓦状特例：**2 片在外、2 片在内、1 片两缘都被压**（如蔷薇科部分）",
        shape="按 5 片一组循环分配层差；n 不是 5 的倍数时截断（会出现不对称）",
        effect="径向层差 = overlap_amount（受同一上限夹住），按 [外,外,内,内,中] 循环"),
    "cochlear": dict(
        name="螺卷状",
        botany="**一片最大、整体在最外**，其余依次被它压住、逐片内卷（如豌豆、旱金莲）",
        shape="一条**单调递减**的层差梯级（外→内），方位角仍按 360/n 等分",
        effect="径向层差 = linspace(+1…−1)×overlap_amount（受上限夹住）；不是叶序螺旋"),
}


FLOWER_ENUM_META = [
    ("whorl_z_mode", "轮间着生高度", ["flat", "dome", "cup", "staggered"]),
    ("self_rotation_mode", "自转角模式", list(SELF_ROT_MODES)),
    ("arrangement", "花部排列", list(ASSEMBLY_KINDS)),
    ("aestivation", "花被卷叠式", list(AESTIVATIONS)),
    ("symmetry", "对称性", list(SYMMETRIES)),
]



# ───────────── 枚举选项「并集」：schema 枚举 ∪ 词表/手写选项（2026-11-07）─────────────
# 起因：`stem.surface_quality` 手写 7 项，但 `schemas/stem.schema.json` 有 17 项
# （含 `glabrous`）⇒ preset 写了 `glabrous` 在 web 面板里**选不到**（下拉里没这个选项），
# 于是「preset→web」映射出现无法复现的值。叶形/脉序同类问题各缺 6 / 9 项。
# 规则：**schema 是契约源** ⇒ web 选项 = 原选项 ∪ schema 枚举值（只增不减，避免破坏既有值）。
_ENUM_UNION = {}


def _schema_enum_values(schema_name, key):
    import json as _json
    fp = str(ROOT / "schemas" / (schema_name + ".schema.json"))
    try:
        d = _json.load(open(fp, encoding="utf-8"))
    except Exception:
        return []
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == key and isinstance(v, dict) and isinstance(v.get("enum"), list):
                    found.extend([x for x in v["enum"] if x is not None])
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d)
    return list(dict.fromkeys(found))


def _augment_choices(meta, schema_name):
    """[(key, label, choices)] 或 [(mod,key,label,choices)] → 选项补全为 schema 并集。"""
    out = []
    for e in meta:
        e = list(e)
        ci = len(e) - 1
        old = list(e[ci])
        extra = [x for x in _schema_enum_values(schema_name, e[1] if len(e) >= 4 else e[0])
                 if x not in old]
        e[ci] = old + extra
        out.append(tuple(e))
    return out


def _apply_enum_union():
    global STEM_ENUM_META, LEAF_ENUM_META, FLOWER_ENUM_META, ORGAN_ENUM_META, INFL_ENUM_META, BUD_ENUM_META
    STEM_ENUM_META = _augment_choices(STEM_ENUM_META, "stem")
    LEAF_ENUM_META = _augment_choices(LEAF_ENUM_META, "leaf")
    FLOWER_ENUM_META = _augment_choices(FLOWER_ENUM_META, "flower")
    ORGAN_ENUM_META = _augment_choices(ORGAN_ENUM_META, "flower")
    INFL_ENUM_META = _augment_choices(INFL_ENUM_META, "inflorescence")
    BUD_ENUM_META = _augment_choices(BUD_ENUM_META, "bud")


def _coerce_field(val, ftype):
    """按 dataclass 字段类型转换 preset 的值（字符串 → bool/int/float/tuple）。"""
    t = ftype if isinstance(ftype, str) else getattr(ftype, "__name__", "str")
    # ⚠ preset 的值多是 **list 包**（["True"] / ["0.85"]）⇒ 先拆包，
    #   否则 bool 判定会拿到 "[true]" ⇒ **True 被写成 False**（2026-11-05 振东）
    if isinstance(val, (list, tuple)) and len(val) == 1:
        val = val[0]
    try:
        if t == "bool":
            return bool(str(val).strip().lower() in ("true", "1", "yes", "on"))
        if t == "int":
            return int(float(val))
        if t == "float":
            return float(val)
        if t == "tuple":
            if isinstance(val, (list, tuple)):
                # ["28,0.42,0.34"]（单元素字符串列表）⇒ 拆开
                if len(val) == 1 and isinstance(val[0], str) and "," in val[0]:
                    val = val[0]
                else:
                    return tuple(val)
            return tuple(float(x) for x in str(val).replace(";", ",").split(","))
        if t == "str":
            return None      # 枚举类字段不走通用搬运（避免塞进非法值）
    except Exception:
        return None
    return None


def _apply_section(obj, qs: dict, skip=()) -> list:
    """**通用搬运**：把 qs（扁平 preset 参数）里的同名键搬进 dataclass 实例。

    2026-11-05 振东：「把不生效的找到原因、让他生效」
    ⇒ 之前 `_apply_*` 只手写了少数字段 ⇒ 其余 preset 参数**读了但没生效**
       （calyx_scale / n_sepal / show_* / nectary_* / ovule_* / pedicel_* …几十个）。
    ⇒ 改成通用搬运：**以后新增参数自动生效**，不必再一个个手写。
    返回本次搬运的字段名（便于排查）。
    """
    import dataclasses
    done = []
    for f in dataclasses.fields(obj):
        if f.name in skip or f.name not in qs:
            continue
        v = _coerce_field(qs[f.name], f.type)
        if v is None:
            continue
        try:
            setattr(obj, f.name, v)
            done.append(f.name)
        except Exception:
            pass
    return done


# **物种档案词表 → 内核词表**（preset 里沿用档案的写法，内核在 2026-10 改过名）
#   实测：`viola_tricolor_wip` 的 petal 段写 `pigment_pattern: "throat"`，
#   内核白名单只有 `throat_distinct` ⇒ `/api/flower?preset=...` 直接 500。
_ENUM_ALIAS = {
    "throat": "throat_distinct",
    "apex_heavy": "tip_heavy",
    "center_heavy": "uniform",
}


def _enum_fields() -> dict:
    try:
        from engine.morph.sources import _ENUM_FIELDS as _EF
        return _EF
    except Exception:
        return {}


def _apply(qs: dict, s: Sources) -> Sources:
    """把 query / 预设里的参数落到 `Sources` 上。

    **通用实现**（2026-11-03 修）：原实现只遍历 `PARAM_META` 里登记过的字段，
    于是**不在 META 里的 Sources 参数会被静默忽略** —— 例如
    `throat_depig_strength`（喉部去色素强度）在预设里写了 0.0，实际仍是 1.0，
    导致郁金香花心被强制去色成白（花瓣基部出现白色条纹）。
    现在按 `dataclasses.fields(Sources)` 全字段覆盖，按**字段现有类型**转换，
    并用 `sources._BOUNDS` 做生物学硬边界夹取。
    """
    import dataclasses as _dc
    try:
        from engine.morph.sources import _BOUNDS as _BND
    except Exception:
        _BND = {}
    for f in _dc.fields(Sources):
        name = f.name
        # 平铺键优先；否则读 `flower.<name>`（preset 载入后是前缀形式）
        _k = name if name in qs else ("flower." + name if ("flower." + name) in qs else None)
        if _k is None:
            continue
        raw = qs[_k]
        val = raw[0] if isinstance(raw, (list, tuple)) else raw
        cur = getattr(s, name, None)
        try:
            if isinstance(cur, bool):
                if isinstance(val, str):
                    setattr(s, name, val.strip().lower() in ("1", "true", "on", "yes"))
                else:
                    setattr(s, name, bool(float(val)))
            elif isinstance(cur, int):
                v = int(round(float(val)))
                if name in _BND:
                    lo, hi = _BND[name][0], _BND[name][1]
                    v = max(int(lo), min(int(hi), v))
                setattr(s, name, v)
            elif isinstance(cur, float):
                v = float(val)
                if name in _BND:
                    lo, hi = _BND[name][0], _BND[name][1]
                    v = max(float(lo), min(float(hi), v))
                setattr(s, name, v)
            elif isinstance(cur, tuple):
                parts = ([float(x) for x in str(val).split(",")]
                         if isinstance(val, str) else [float(x) for x in val])
                if len(parts) == len(cur):
                    setattr(s, name, tuple(parts))
            elif isinstance(cur, str):
                _v = str(val)
                _allowed = _enum_fields().get(name)
                if _allowed is not None:
                    _v = _ENUM_ALIAS.get(_v, _v)
                    if _v not in _allowed:
                        continue          # 不认识的枚举 ⇒ 保留默认，不把非法值送进 validate()
                setattr(s, name, _v)
        except Exception:
            continue
    s.nu, s.nv = NU, NV
    _apply_section(s, qs)
    return s


def _apply_flower(qs: dict) -> FlowerParams:
    fp = FlowerParams()
    for name, lo, hi, step, _ in FLOWER_PARAM_META:
        if name in qs:
            try:
                raw = float(qs[name][0])
                raw = max(lo, min(hi, raw))
                setattr(fp, name, int(round(raw)) if name in ("petal_count", "whorls")
                        else raw)
            except Exception:
                pass
    for name, _label, choices in FLOWER_ENUM_META:
        if name in qs and qs[name][0] in choices:
            setattr(fp, name, qs[name][0])
    if "symmetry_lock" in qs:
        fp.symmetry_lock = qs["symmetry_lock"][0] in ("1", "true", "on")
    for _bk, _ in FLOWER_BOOL_META:
        if _bk in qs:
            setattr(fp, _bk, str(qs[_bk][0]).strip().lower() in ("1", "true", "on", "yes"))
    # **种子化缺省值**（docs/122 §4）：preset 没写的连续参数，
    # 按 seed 在合法区间内围绕默认取值 ⇒ 不再"全是默认值"。
    from engine.plant.seeded_defaults import apply_seeded_variation
    _jitter_fp = True
    # **花的 RNG 种子**：FlowerParams.seed 默认写死(20261102) ⇒ 花瓣随机不变
    try:
        _sd = int(qs.get("seed", ["0"])[0]) if _rnd_on else 0
        if _sd:
            fp.seed = _sd
    except Exception:
        pass
    _apply_section(fp, qs)
    if _jitter_fp:
        apply_seeded_variation(fp, qs, "flower")   # 搬运后再抖（否则被覆盖）
    return fp


def _res_policy(fp, n_inst=1):
    """**整条链共用的分辨率策略**（唯一事实源 · docs/139）。

    只看两件事：
      · 单朵的瓣数（决定**单片花瓣**网格多大）
      · 这朵花在场景里出现几次（出现多次 ⇒ 整体降配，控制面数）

    ⚠ 策略**不能**各层各算一套：花瓣 tab / 花朵 tab / 花序 tab / 整株 tab
      若分辨率不同 ⇒ 缓存键不同 ⇒ 缓存永远不命中 ⇒ **等于没复用**，
      而且各 tab 的模型几何不一样（切 tab 时"变形"）。
    """
    nu, nv = FLOWER_NU, FLOWER_NV
    n = max(1, int(n_inst))
    # ⚠ 实例数降级阈值（2026-11-05 改）：150 朵花的风信子若按旧阈值
    #   （>120 ⇒ 12×9）花瓣会粗到看不出形状 ⇒ 电影级渲染直接露馅。
    #   现在 150 朵 → 20×16（仍比 40 朵的 24×20 轻，但形状可看）。
    if n > 200:
        nu, nv = min(nu, 16), min(nv, 12)
    elif n > 60:
        nu, nv = min(nu, 20), min(nv, 16)
    elif n > 12:
        nu, nv = min(nu, 24), min(nv, 20)
    # ⚠ **再套一层引擎的降分辨率规则**（engine/flower/build_flower.py 的 n_total 分支）：
    #   引擎在算花瓣缓存键**之前**就会把 s.nu/s.nv 降下去 ⇒ 若这里不提前降，
    #   引擎算出的键与本函数算出的键不同 ⇒ 花瓣 tab 与花朵**命中不到同一份**。
    n_total = int(getattr(fp, "petal_count", 1)) * int(getattr(fp, "whorls", 1))
    if n_total > 200:
        nu, nv = min(nu, 12), min(nv, 9)
    elif n_total > 60:
        nu, nv = min(nu, 16), min(nv, 12)
    elif n_total > 24:
        nu, nv = min(nu, 22), min(nv, 17)
    return nu, nv


def _chain_ctx(qs: dict):
    """**链上统一参数**（花瓣 / 花朵 / 花序 / 整株 共用同一份）。

    返回 (s, fp, op, ip)：
      · 参数一律走**分区视图**（`_section_qs`）⇒ 平铺键与 `flower.` 前缀键
        解析出同一组有效值（web 端两个 tab 的发送方式不同）。
      · `op` 规范化：**花不带花柄**（柄是植株器官，由装配层 `_peduncle_mesh` 长）
        ⇒ 四级的 `op` 完全一致 ⇒ 缓存键一致。
      · 分辨率由 `_res_policy` 统一决定 ⇒ 四级模型逐位一致。
    """
    # ⚠ **先加载 preset**：链上四级必须基于**同一份** preset 分区值，
    #   否则花瓣/花朵 tab（不带 preset）与整株 tab 算出的有效值不同 ⇒ 键不同。
    if "preset" in qs and "__sections__" not in qs:
        qs = _load_preset(qs)
    _q_f = _section_qs(qs, "flower")
    _q_o = _section_qs(qs, "organ")
    _q_i = _section_qs(qs, "inflorescence")
    fp = _apply_flower(_q_f)
    op = _apply_organ(_q_o)
    ip = _apply_infl(_q_i)
    import copy as _cp
    op = _cp.copy(op)
    # **花梗开关**：花朵/全花 tab 显式要花梗时不能再一刀切抹掉（2026-11-25 bug：花梗不显示）
    # 整株仍由装配层 `_peduncle_mesh` 长柄，这里只认显式请求（show_pedicel=1 / pedicel_length_mm>0）
    # **花不带花梗**（2026-12-07 定则）：花柄是植株器官，一朵花一根，
    # 由装配层 `_peduncle_mesh` 从宿主表面长到花托；器官层永不自带梗。
    # 旧实现读平铺键 `show_pedicel` 判「显式要梗」，但前端按分区发 `organ.show_pedicel`
    # ⇒ 永远读不到 ⇒ 恒关（既开不了也关不掉）。这里直接写死，不再留死参数。
    op.show_pedicel = False
    op.pedicel_length_mm = 0.0
    s = _apply(_q_f, Sources(**PRESETS["violet"]))
    s = _apply_petal_lwr(_q_f, s)
    s.nu, s.nv = _res_policy(fp, ip.flower_count)
    return s, fp, op, ip


def _qs_fingerprint(qs: dict) -> str:
    """整株级缓存键 = **全部生效参数**的指纹（与 preset 无关的原始 query）。"""
    import hashlib as _hl
    _items = []
    for k, v in sorted(qs.items()):
        if str(k).startswith("__"):
            continue
        if isinstance(v, (list, tuple)):
            v = "|".join(str(x) for x in v)
        _items.append("%s=%s" % (k, v))
    return _hl.md5(("&".join(_items)).encode("utf-8")).hexdigest()[:20]


def _chain_stats() -> dict:
    """**链上四级缓存命中统计**（花瓣 → 花朵 → 花序 → 整株）。

    切 tab 时若命中数增加 ⇒ 该级**复用**了下一级的模型（没重新生成）。
    """
    from engine.flower.cache import petal_cache, flower_cache, infl_cache, plant_cache
    out = {}
    for name, c in (("petal", petal_cache), ("flower", flower_cache),
                    ("infl", infl_cache), ("plant", plant_cache)):
        st = c.stats()
        out[name] = {"hits": int(st["hits"]), "miss": int(st["miss"]),
                     "size": int(st["size"])}
    return out


def _petal_cached(s, single_sided=True):
    """**花瓣级**：花瓣 tab 与花朵里的花瓣共用**同一份**网格（克隆）。

    ⇒ 「花朵复用花瓣模型」这条链的入口（engine/flower/cache.py::petal_cache）。
    """
    from engine.morph.build import build_petal_mesh
    from engine.flower import build_flower as _bf
    from engine.flower.cache import sig, petal_cache
    # **键与引擎内部完全一致**（engine/flower/build_flower.py 的 pm_key）
    # ⇒ 花瓣 tab 与花朵里的花瓣命中**同一条缓存**（同一份网格）。
    from engine.mesh import lod as _lod
    from engine.flower import lowpoly as _lp
    _lr = _lod.get_ratio()
    _key = sig({**s.to_dict(), "_kind": "petal",
                "nu": s.nu, "nv": s.nv, "lod": round(_lr, 4),
                "lp": _lp.fingerprint()})
    _hit = petal_cache.get(_key)
    if _hit is not None:
        return _hit
    # 低模开启时 `bf.build_petal_mesh` 已被补丁成圆盘瓣（与花朵里同一份）；
    # 通用 morph.build 入口不被补丁（叶片也调它，不能换），高模时才用它。
    gen = _bf.build_petal_mesh if _lp.ENABLED else build_petal_mesh
    m = gen(s, single_sided=True)
    m = _lod.apply_to(m)          # 花瓣 tab 与花朵/整株复用**同一份**减面花瓣
    petal_cache.put(_key, m)
    return m


def generate(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    _apply_lowpoly_qs(qs)
    s, _fp, _op, _ip = _chain_ctx(qs)
    m = _petal_cached(s)   # 与花朵里的花瓣**同一份**（键一致 ⇒ 命中复用）
    m = _finalize_mesh(m)

    # 单花瓣无 merge 推出来的 mat_ranges：自带卡属性且口径=card 时补一整段卡材质；
    # color 口径回落 shader 顶点色。
    if not getattr(m, "mat_ranges", None) and getattr(m, "n_faces", 0):
        from engine.flower.organs import _mat_label as _ml
        _lbl = _ml(m)
        _surf = "color"
        for _attr in ("leaf_quad", "petal_quad", "flower_quad", "organ_quad"):
            _d0 = getattr(m, _attr, None)
            if isinstance(_d0, dict) and _d0.get("surface"):
                _surf = str(_d0["surface"]).strip().lower()
        if _lbl not in ("leaf", "flower", "stem") and _surf != "color":
            m.mat_ranges = [(0, int(m.n_faces), _lbl)]

    def r(arr, nd=4):
        return [round(float(x), nd) for x in arr.ravel()]

    # 厚度归一化（0=最薄 1=最厚）——用于 shader 的 SSS/透光衰减
    # 片状低模的花瓣厚度是标量（12v 单面片）⇒ 先摊成 1-D，别让 `for x in scalar` 抛 TypeError
    th = np.atleast_1d(np.asarray(m.thickness, dtype=np.float32))
    tmin, tmax = float(th.min()), float(th.max())
    thick_n = (th - tmin) / max(tmax - tmin, 1e-9)

    return {
        "positions": r(m.positions),
        "normals": r(m.normals),
        "uvs": r(m.uvs),
        "colors": r(m.albedo),
        "rough": r(m.rough),
        "trans": r(m.trans),
        "sheen": r(m.sheen),
        "spec": r(m.spec),
        "tint": r(m.tint),
        "thick": [round(float(x), 4) for x in thick_n],
        # 索引动辄 50 万个：Python 层逐元素 int() 要 0.1 s，numpy tolist 直接出 int
        "indices": np.asarray(m.faces, np.int64).ravel().tolist(),
        "groups": [{"mat": str(mn), "start": int(a) * 3, "count": int(b - a) * 3}
                   for (a, b, mn) in (getattr(m, "mat_ranges", None) or [])],
        "stats": {
            "chain": _chain_stats(),
            "verts": int(m.n_verts),
            "tris": int(m.n_faces),
            **_DECIMATE_STATS,
            "length_mm": float(s.length_mm),
            "kappa": float(m.fields.state.get("kappa_t_max", 0)),
            "wave_mm": float(m.fields.state.get("wavelength_mm", 0)),
            "amp_mm": float(m.fields.state.get("amp_max_mm", 0)),
            "midrib_mm": float(m.fields.state.get("midrib_depth_mm", 0)),
            "thick_min_mm": tmin, "thick_max_mm": tmax,
        },
    }


def _whorl_plan_dict(fp) -> dict:
    """逐轮自适应方案（web 回显 + 数字验收）。"""
    try:
        from engine.flower.whorl_rules import derive_whorl_plan
        return derive_whorl_plan(int(fp.petal_count), int(fp.whorls),
                                 float(fp.opening_angle_deg),
                                 str(getattr(fp, "whorl_z_mode", "dome")))
    except Exception:
        return {}


def generate_flower(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    # **花朵层也要认 preset 的 `flower_workflow`**：`_apply_lowpoly_qs` 改的是引擎级
    # 全局开关，不在这里显式设一遍，L2 会不会出低模就取决于上一个请求碰过谁
    # （实测：先看花瓣层再回花朵层 = 245 顶点，直接开 = 9184 顶点，同一份 preset）。
    _apply_lowpoly_qs(qs)
    # 支持 ?preset=<name>：预设的 flower 段覆盖同名 query 参数
    if "preset" in qs:
        qs = _load_preset(qs)
    # **花朵层（L2）滑杆走 `flower.*` 前缀**：页面 buildQS 按分区加前缀，
    # 而这里原先只读平铺键 ⇒ 整层滑杆全部失效（20/75/95 张开角返回同一份网格）。
    _q = _sec_flat(qs, "flower")
    # 花瓣层的源参数（`pigment_pattern` 这类）仍按**平铺键**解析（_apply 的基线行为）；
    # 只有花朵层自己的装配/形态参数吃 `flower.*` 前缀 —— 混在同一个视图里会把
    # 花瓣层的非法枚举值带进来（实测 `pigment_pattern=throat` 直接 500）。
    # **花分区颜色覆盖平铺键**（2026-12-01 振东报"花和叶子颜色互相影响"）：
    #   `_apply(qs, ...)` 走平铺键，而预设压平是 stem→leaf→flower 的 setdefault ⇒
    #   leaf 段那条 `base_color_hsl`（bingdi: 110,0.45,0.22）先把花花的
    #   `350,0.90,0.78` 顶掉，花朵层整朵被画成叶绿。
    #   这里只把**颜色三项**从花分区提上来（不动其它键，避免把花瓣层的非法枚举灌进来）。
    _q_col = dict(qs)
    _sec_fl = (qs.get("__sections__") or {}).get("flower") or {}
    _qkeys0 = qs.get("__query_keys__") or set()
    for _ck in ("base_color_hsl", "throat_color_hsl", "pigment_class"):
        _pk = "flower." + _ck
        if _pk in _qkeys0:                # 分区前缀 query（最精确）：直接用
            _q_col[_ck] = qs.get(_pk)
            continue
        if _ck in _qkeys0:
            continue                      # 平铺 query（页面主色滑杆/URL）优先于预设分区
        if _ck in _sec_fl:
            _q_col[_ck] = ([_sec_fl[_ck]] if isinstance(_sec_fl[_ck], str)
                           else list(_sec_fl[_ck]))
    s = _apply(_q_col, Sources(**PRESETS["violet"]))
    s.nu, s.nv = FLOWER_NU, FLOWER_NV
    fp = _apply_flower(_q)
    # **quad 工作流的花朵层**：这张 preset 的花就是一张 α 卡（`flower_quad_tex`），
    # 建 3D 花只会得到一朵和整株里那张卡**形状完全不同**的东西。
    # 这里直接出卡，并回 `flower_quad` 元数据给页面挑材质。
    _wf_l2 = _plant_flower_workflow(qs)
    if _wf_l2 == "quad":
        from engine.leaf.quad import build_flower_quad, load_tex_meta
        _ftex2 = str(qs.get("flower_quad_tex", [""])[0] or "")
        _fm2 = load_tex_meta(_ftex2) if _ftex2 else {}
        _fz2 = float(qs.get("flower_quad_size_mm", [30])[0] or 30)
        _fc2 = str(qs.get("flower_quad_cross", [""])[0] or "").strip().lower() not in ("0", "false", "no", "off", "")
        m = build_flower_quad(_fz2, _fm2.get("aspect_h_over_w", 1.0), tex=_ftex2, cross=_fc2)
        m = _finalize_mesh(m)
        return _mesh_payload(m, {"kind": "flower_quad", "flower_workflow": "quad",
                                 "flower_quad_size_mm": _fz2,
                                 "flower_quad_tex": _ftex2})
    m = build_flower_mesh(s, fp)
    m = _organ_decimate(qs, "decimate_petal", m)     # 花瓣独立减面
    try:
        from engine.mesh import lod as _lod
        if _lod.get_ratio() < 0.999:
            m._lod_applied = True      # 花瓣已按 ratio 减面 ⇒ 不再对整朵二次减
    except Exception:
        pass
    m = _finalize_mesh(m)

    # 穿插高亮：把相交三角形的顶点染红（调试/验收用）
    highlight = qs.get("highlight_pen", ["0"])[0] in ("1", "true", "on")
    pen_count = 0
    if highlight:
        from engine.flower._counter import count_pairs
        from engine.flower._tritri import moller_tt_arrays
        pov = np.repeat(np.arange(m.petal_count), m.petal_mesh.n_verts)
        tris = m.positions[m.faces]
        tpet = pov[m.faces[:, 0]]
        tcen = tris.mean(1)
        cell = 2.5
        lo = tcen.min(0) - cell
        key = np.floor((tcen - lo) / cell).astype(np.int64)
        dims = key.max(0) + 1
        flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]
        ob = np.argsort(flat, kind="stable"); fs = flat[ob]
        uq, st, ct = np.unique(fs, return_index=True, return_counts=True)
        ci, cj = [], []
        for s_, c_ in zip(st, ct):
            if c_ < 2 or c_ > 220:
                continue
            grp = ob[s_:s_ + c_]
            gi, gj = np.meshgrid(grp, grp, indexing="ij")
            mk = gi < gj
            ci.append(gi[mk]); cj.append(gj[mk])
        if ci:
            I = np.concatenate(ci); J = np.concatenate(cj)
            keep = tpet[I] != tpet[J]
            I, J = I[keep], J[keep]
            if len(I):
                hit = moller_tt_arrays(tris[I], tris[J])
                I, J = I[hit], J[hit]
                pen_count = int(len(I))
                bad = np.zeros(len(m.positions), bool)
                bad[m.faces[I].ravel()] = True
                bad[m.faces[J].ravel()] = True
                m.albedo = np.array(m.albedo, dtype=np.float32, copy=True)
                m.albedo[bad] = np.array([1.0, 0.02, 0.02], np.float32)

    def r(arr, nd=4):
        return [round(float(x), nd) for x in arr.ravel()]

    # 片状低模的花瓣厚度是标量（12v 单面片）⇒ 先摊成 1-D，别让 `for x in scalar` 抛 TypeError
    th = np.atleast_1d(np.asarray(m.thickness, dtype=np.float32))
    tmin, tmax = float(th.min()), float(th.max())
    thick_n = (th - tmin) / max(tmax - tmin, 1e-9)

    return {
        "positions": r(m.positions),
        "normals": r(m.normals),
        "uvs": r(m.uvs),
        "colors": r(m.albedo),
        "rough": r(m.rough),
        "trans": r(m.trans),
        "sheen": r(m.sheen),
        "tint": r(m.tint),
        "thick": [round(float(x), 4) for x in thick_n],
        # 索引动辄 50 万个：Python 层逐元素 int() 要 0.1 s，numpy tolist 直接出 int
        "indices": np.asarray(m.faces, np.int64).ravel().tolist(),
        "stats": {
            "chain": _chain_stats(),
            "verts": int(m.n_verts),
            "tris": int(m.n_faces),
            **_DECIMATE_STATS,
            "petals": int(m.petal_count),
            "length_mm": float(s.length_mm),
            "kappa": float(m.petal_mesh.fields.state.get("kappa_t_max", 0)),
            "wave_mm": float(m.petal_mesh.fields.state.get("wavelength_mm", 0)),
            "amp_mm": float(m.petal_mesh.fields.state.get("amp_max_mm", 0)),
            "midrib_mm": float(m.petal_mesh.fields.state.get("midrib_depth_mm", 0)),
            "thick_min_mm": tmin, "thick_max_mm": tmax,
            "pen_pairs": pen_count,
            "diameter_mm": float(np.ptp(m.positions[:, 0])),
            "height_mm": float(np.ptp(m.positions[:, 1])),
            "whorl_plan": _whorl_plan_dict(fp),
        },
    }


# ── 植株装配层（DP-13）：/api/plant 的**平铺键** + 默认值（单一事实源）
#   ⚠ 这些键必须由客户端显式发送：服务端 `qs.get("flower_mode", ["none"])`
#   ⇒ 不发就默认"无花"（2026-11-07 抓到的 web 端"整株不长花"根因）。
PLANT_PARAM_META = [
    # key, min, max, step, default, label
    ("flower_density",          0.0, 300.0, 0.5,  2.0,  "花序密度 (个/米)"),
    ("flower_scale",            0.1, 20.0, 0.1,  1.0,  "花序缩放"),
    ("flower_to_plant_ratio",   0.0, 0.5, 0.01, 0.0,  "花/株比（瓣长÷株高，0=独立标定）"),
    ("head_droop_deg",          0.0, 180.0, 1.0, 0.0,  "花头下垂角 (°)"),
    ("head_droop_auto",         0.0, 1.0,  1.0,  0.0,  "花头自动下垂 (0/1)"),
    ("flower_quad_size_mm",     10.0, 300.0, 1.0, 30.0, "花卡边长 (mm，quad 花方片)"),
    ("flower_tilt_deg",         0.0, 80.0, 1.0,  20.0, "花序倾角 (°)"),
    ("flower_tilt_jitter_deg",  0.0, 30.0, 1.0,   8.0, "倾角抖动 (°)"),
    ("flower_scale_jitter",     0.0, 0.5, 0.01,  0.12, "花朵大小抖动 (±σ)"),
    ("flower_roll_jitter_deg",  0.0, 180.0, 1.0, 35.0, "花朵自转抖动 (°)"),
    # **花柄 = 一朵花一根**（2026-12-07）：整株唯一的梗控制组。
    # 长度是「基准」，每根实际长 = 基准 × 花序档位比例（sessile 0 / pedicellate 1.0 …）；
    # 0 = 明确无柄。默认取 pedicellate 档原值 2.5，未写此键的 preset 外观不变。
    ("flower_peduncle_mm",          0.0, 200.0, 0.5,  2.5, "花柄长 (mm，一朵一根；0=无柄)"),
    ("flower_peduncle_radius_mm",   0.1,   3.0, 0.05, 0.65, "花柄半径 (mm)"),
    ("flower_peduncle_droop_deg",   0.0, 179.0, 1.0,  0.0, "花柄下垂 (°，0=自动)"),
    # **茎上团簇撒点半径**（2026-12-07 振东）：一簇多朵花共用一个簇根（茎面点），
    # n 个梗根撒在半径该值的圆盘里（等面积 + 方位均分）⇒ 一簇看着是一束。
    # 只作用于 axis_body=compressed 的团簇（umbel / 头状）；轴上开花不受影响。
    # 0 = 全部重合在簇根（旧行为：梗根穿成一根针尖）。
    ("flower_cluster_spread_mm",    0.0,  20.0, 0.1,  2.0, "团簇撒点半径 (mm，仅茎上团簇)"),
    # flower_count 已去重：只由「花序」tab 持有（1–200）；整株 tab 不再重复控件，
    # 同一键两套上限（1–30 / 1–200）会互相覆盖。保存/解析链路仍读平铺键。
    ("flower_maturity",         0.05, 1.0, 0.05,  1.0,
     "花朵成熟度（0=花蕾 1=盛开）"),   # 2026-11-07 补：未钉死 ⇒ 按 seed 派生(0.35–1.0) ⇒ 整株花看着小/半开
    # **长出花的地方不产生叶**（2026-11-18 用户）：以每朵花自身包围球为心，
    # 半径 = 花半径 + 净距（净距 0 ⇒ 自动 = coef × 花径）。
    ("flower_leaf_clearance_mm",  0.0, 200.0, 1.0, 0.0, "花周叶净距 (mm，0=自动)"),
]
PLANT_ENUM_META = [
    ("flower_mode", "着生模式", ["none", "terminal", "axillary", "both"], "terminal"),
    # 荷花/睡莲这类「花有独立花梗、叶有独立叶柄」的水生植物：
    # 混在一株里没有植物学依据（花和叶不共茎）⇒ 提供整株级开关，分开生成
    ("leaves_mode", "叶片生成", ["on", "off"], "on"),
    # 2026-11-29：花序在**每根当年生枝梢**各克隆一簇（不是只有顶端那一簇）。
    # 关（默认）时保持既有口径；开＝"满枝开花"，用于流萤/烟花一类造物。
    ("flower_axillary_per_branch", "腋生逐枝成簇", ["off", "on"], "off"),
]


INFL_PARAM_META = [
    # ⚠ 上限 30 太小：绣球一个小花序有 40+ 朵（2026-11-03）
    ("flower_count",      1, 200, 1,  "花朵数"),
    # ⚠ 上限 120 截断长总状/下垂穗（紫藤 FRPS 序长 150–300mm）⇒ 放宽到 300。
    ("axis_length_mm",    5.0, 300.0, 1.0, "花序轴长 (mm)"),
    # ⚠ 上限 3 mm 时"密总状花序"（风信子/丁香）根本做不出粗花柱：
    #   预设写 20 mm ⇒ 被夹到 3 mm ⇒ 花柱永远是细的（用户 2026-11-05 反馈）。
    #   schema 未登记上下限 ⇒ 这里放宽到 60 mm（菊科头状花序另走 capitulum_*）。
    ("axis_radius_mm",    0.1, 60.0, 0.5, "花序轴半径 (mm)"),
    # 轴体归属（docs/232）：continuum 时轴半径由**茎梢半径 × 该比值**派生，
    # 上面的绝对 axis_radius_mm 只作 L2 单器官预览的兜底。
    ("axis_radius_ratio", 0.0, 1.5, 0.02, "轴半径/茎梢半径比（continuum 派生）"),
    ("branch_angle_deg",  0.0, 85.0, 1.0, "花梗张角 (°)"),
    ("spread_deg",        30.0, 180.0, 0.5, "螺旋发散角 (°)"),
    # 每节花数（docs/232 §3）：1 互生 / 2 对生 / ≥3 轮生
    ("per_node",          1, 12, 1, "每节花数"),
    # 每节苞片数（0 = 无）
    ("bract_per_node",    0, 6, 1, "每节苞片数"),
    ("axis_droop_deg",    0.0, 180.0, 1.0, "序轴下垂俯仰角 (°)"),
    # ⚠ 上限要够大：向日葵的花托半径 ~100mm（直径 200mm+），
    #   原来钳在 40mm ⇒ 预设里写 105 会被静默截断（2026-11-03）。
    ("capitulum_radius_mm", 2.0, 200.0, 0.5, "头状花托半径 (mm)"),
    # 花托**穹面高度**比：0.18=浅盘（向日葵），0.5≈半球（绣球）
    ("capitulum_dome_height_frac", 0.02, 1.0, 0.01, "花托穹面高度比"),
    # ---- docs/114 头状花序形态轴 ----
    ("capitulum_disc_radius_frac", 0.2, 1.0, 0.01, "盘花铺盘半径比"),
    ("capitulum_floret_tilt_base", 0.0, 90.0, 1.0, "盘花中心倾角 (°)"),
    ("capitulum_floret_tilt_gain", 0.0, 90.0, 1.0, "盘花外缘倾角增量 (°)"),
    ("disc_floret_size_mm", 0.0, 20.0, 0.1, "单枚盘花花冠直径 (mm)"),
    ("disc_floret_lobes", 0, 8, 1, "盘花花冠裂片数"),
    ("ray_floret_count", 0, 200, 1, "舌状花每轮片数"),
    ("ray_whorl_count", 0, 4, 1, "舌状花轮数"),
    ("ray_floret_length_mm", 0.0, 80.0, 0.1, "单枚舌状花长 (mm)"),
    ("ray_floret_width_mm", 0.0, 40.0, 0.1, "单枚舌状花最宽处 (mm)"),
]

INFL_ENUM_META = [
    ("inflorescence_type", "花序类型", list(INFLORESCENCE_TYPES)),
    # ⚠ 旧词表漏了 `none` ⇒「不建中心体」这个逃生口在 UI 里根本选不到（docs/232）。
    ("axis_shape", "中心体形态", ["tube", "capsule", "cone", "spindle", "sphere", "none"]),
    # 轴体归属：决定这根轴**由谁造**（茎延拓 / 细轴 / 肉质轴 / 花托 / 不建）
    ("axis_body", "轴体归属", ["legacy", "continuum", "slender", "fleshy", "receptacle", "none"]),
    # 每节花位的方位角规则（docs/234 §5 机制覆盖；空串 = 跟随类型档案）
    ("axis_pattern", "花序排布", ["spiral", "whorled", "alternate", "opposite", "distichous"]),
    ("capitulum_shape", "花盘形状", list(CAPITULUM_SHAPES)),
    ("disc_floret_style", "盘花花冠形态", list(DISC_FLORET_STYLES)),
]

# 花序 tab 分组（docs/114 四轴 A1/A2/A3/A4 + docs/136 中心体）。
# 静态骨架；前端按 `infl_matrix` 逐类型隐藏/置灰不适用项。
# A3 总苞（involucre_rows）与三通道色（disc/ray/involucre_color_hsl）是已登记 GAP，
# 本轮不补控件（见 docs/114 §2.6）。
INFL_BOOL_META = [
    # 轴只做数学载体，网格已彻底取消（2026-11-30 振东）⇒ 不再暴露开关
]

INFL_GROUPS = [
    ("类型与数量", ["flower_count"], ["inflorescence_type"]),
    ("中心轴", ["axis_length_mm", "axis_radius_mm"], ["axis_shape"]),
    ("排列", ["branch_angle_deg", "spread_deg"], []),
    ("花盘形状 · A4", ["capitulum_radius_mm", "capitulum_dome_height_frac"],
     ["capitulum_shape"]),
    ("盘花 · A1", ["disc_floret_size_mm", "disc_floret_lobes",
                   "capitulum_disc_radius_frac", "capitulum_floret_tilt_base",
                   "capitulum_floret_tilt_gain"], ["disc_floret_style"]),
    ("舌状花 · A2", ["ray_floret_count", "ray_whorl_count",
                     "ray_floret_length_mm", "ray_floret_width_mm"], []),
]


def _apply_infl(qs: dict) -> InflorescenceParams:
    ip = InflorescenceParams()
    for name, lo, hi, step, _ in INFL_PARAM_META:
        if name in qs:
            try:
                v = max(lo, min(hi, float(qs[name][0])))
                _ints = ("flower_count", "disc_floret_lobes", "ray_floret_count",
                         "ray_whorl_count", "per_node", "bract_per_node")
                setattr(ip, name, int(round(v)) if name in _ints else v)
            except Exception:
                pass
    for name, _lb in INFL_BOOL_META:
        if name in qs:
            raw = str(qs[name][0]).strip().lower()
            setattr(ip, name, raw not in ("0", "false", "off", "no", ""))
    for name, _lb, choices in INFL_ENUM_META:
        # schema 键名带 `inflorescence_` 前缀（如 inflorescence_axis_pattern），
        # 引擎字段去前缀（axis_pattern）；两种键名都收，过闸与接线两不误。
        if name in qs:
            raw = qs[name][0]
        elif ("inflorescence_" + name) in qs:
            raw = qs["inflorescence_" + name][0]
        else:
            continue
        if name == "inflorescence_type":
            # 原文留档：plan 层需要知道用户声明的是 panicle 而不是 raceme
            setattr(ip, "inflorescence_type_raw", str(raw or "").strip().lower())
            canonical, note = normalize_infl_type(raw)
            if canonical:
                setattr(ip, name, canonical)
            if note:
                _STATS.setdefault("infl_type_notes", []).append("%s: %s" % (raw, note))
        elif raw in choices:
            setattr(ip, name, raw)
    # **枚举哨兵归一化**：词表值 `"none"` ⇒ 引擎内部哨兵 `""`（不适用 ⇒ 旧路径，
    # 不生成花盘几何）。见 docs/114 附录。
    # ⚠ preset 不可写 `null`：resolve 回退链会把 null 当作未给 → 回落到词表默认值
    #   ⇒ 给总状花序凭空长出头状花序（实测 63,660 → 173,880 顶点）。
    for _f in ("capitulum_shape", "disc_floret_style"):
        if getattr(ip, _f, "") == "none":
            setattr(ip, _f, "")
    # 轴体归属（docs/232）：UI 下拉的 "legacy" ⇒ 引擎哨兵 ""（旧路径，产物逐字节不变）
    if str(getattr(ip, "axis_body", "") or "").strip().lower() == "legacy":
        ip.axis_body = ""
    # **颜色是元组**（"h,s,l"）⇒ 不能走上面的 float 分支，否则被静默吞掉
    # （表现：花托/花序轴永远是数据层默认的绿色，2026-11-03 向日葵实测）。
    if "color_hsl" in qs:
        try:
            parts = [float(x) for x in str(qs["color_hsl"][0]).split(",")]
            if len(parts) == 3:
                ip.color_hsl = (parts[0], parts[1], parts[2])
        except Exception:
            pass
    if "disc_color_hsl" in qs:
        try:
            parts = [float(x) for x in str(qs["disc_color_hsl"][0]).split(",")]
            if len(parts) == 3:
                ip.disc_color_hsl = (parts[0], parts[1], parts[2])
        except Exception:
            pass
    if "involucre_color_hsl" in qs:
        try:
            parts = [float(x) for x in str(qs["involucre_color_hsl"][0]).split(",")]
            if len(parts) == 3:
                ip.involucre_color_hsl = (parts[0], parts[1], parts[2])
        except Exception:
            pass
    # **总苞轮次**：从预设的 capitulum 段读（JSON 数组，逐行透传）
    rows = qs.get("involucre_rows")
    if rows:
        raw = rows
        if isinstance(raw, (list, tuple)) and len(raw) == 1 \
                and isinstance(raw[0], (list, tuple)):
            raw = raw[0]          # 预设分区里的列表会被包一层
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = None
        if isinstance(raw, (list, tuple)) and raw \
                and isinstance(raw[0], dict):
            ip.involucre_rows = tuple(dict(r) for r in raw)
    # **种子化缺省值**（docs/122 §4）：preset 没写的连续参数，
    # 按 seed 在合法区间内围绕默认取值 ⇒ 不再"全是默认值"。
    from engine.plant.seeded_defaults import apply_seeded_variation
    apply_seeded_variation(ip, qs, "infl")
    return ip


def _petal_lwr_override(qs: dict):
    """`petal_length_width_ratio`（宽/长）→ `Sources.growth_anisotropy`（长/宽）。

    返回 None = 不覆盖，由 `_apply` 的结果说了算。

    **优先级（2026-12-07 修）**：客户端显式给了 `growth_anisotropy`（花瓣 tab 的
    「长宽比」滑杆）⇒ 滑杆优先；否则才回落到 preset 顶层的 `petal_length_width_ratio`。

    旧版无条件覆盖 ⇒ 273 张 preset 上这根滑杆全是死的（拖到底，生成用的
    growth_anisotropy 每次都被 preset 值顶回去），而且 `/api/preset-values` 走的是
    `_apply`、不含这层覆盖 ⇒ 面板上显示的数字和真正拿去建模的数字根本不是同一个。
    """
    # `_load_preset` 会把 preset 的键也压进平铺 qs，只有 `__query_keys__` 才知道
    # 哪些是「客户端真的发了」⇒ 有它就按它判，没有（裸 query）按键存在判。
    qk = qs.get("__query_keys__")
    explicit = (("growth_anisotropy" in qs) or ("flower.growth_anisotropy" in qs)
                if qk is None else
                ("growth_anisotropy" in qk) or ("flower.growth_anisotropy" in qk))
    if explicit:
        return None
    v = qs.get("petal_length_width_ratio")
    if not v:
        return None
    try:
        _v = float(v[0] if isinstance(v, (list, tuple)) else v)
    except Exception:
        return None
    if _v <= 0:
        return None
    return float(np.clip(1.0 / _v, 1.0, 6.0))


def _apply_petal_lwr(qs: dict, s):
    """花瓣**独立长宽比**（修 P0-5 压平撞名）。

    键 `petal_length_width_ratio`（宽/长），只作用于花瓣的 Sources；
    不再让花瓣宽度继承叶的 `length_width_ratio`。滑杆显式给值时以滑杆为准，
    见 `_petal_lwr_override` 的优先级说明。
    """
    _ov = _petal_lwr_override(qs)
    if _ov is not None:
        s.growth_anisotropy = _ov
    return s


_RND_CACHE = {}

def _RND_ENABLED():
    """随机总开关：数据层默认 + **请求级 override**（docs/220 §4-5，前端可现场开关）。"""
    try:
        from engine.plant.seeded_defaults import is_enabled
        return is_enabled()
    except Exception:
        return True


def _height_gain(qs: dict) -> float:
    """**seed 派生的株高个体系数**：preset 的株高是物种特征，个体高矮由 seed 给。"""
    try:
        seed = int(qs.get("seed", ["0"])[0])
    except Exception:
        seed = 0
    if not qs.get("seed"):
        return 1.0
    if _RND_ENABLED() is False:
        return 1.0
    # **preset 可钉死成熟度**（2026-11-05 振东：石榴常被生成成半开青蕾 ⇒ 花不是猩红）
    for _k in ("flower_maturity", "bloom_maturity"):
        if _k in qs:
            try:
                _v = qs[_k]
                return float(_v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v)
            except Exception:
                pass
    from engine.plant.seeded_defaults import _u01
    lo = float(_d("plant.variation.height_gain_min"))
    hi = float(_d("plant.variation.height_gain_max"))
    return lo + (hi - lo) * _u01(seed, "plant.height_gain")


def _flower_maturity(qs: dict, cluster_seed: int) -> float:
    """**花成熟度**（0=花蕾 1=盛开），按**簇**取值（同簇同开）。

    · preset 可**钉死**（`flower_maturity` / `bloom_maturity`）⇒ 永远盛开
      （2026-11-05 振东：石榴等若由 seed 派生会变成半开青蕾，花色被拉绿）
    · 未钉死 ⇒ 按 seed 派生（个体差异）
    """
    # **preset 钉死优先**（放在最前，避免被 seed 派生覆盖）
    for _k in ("flower_maturity", "bloom_maturity"):
        if _k in qs:
            try:
                _v = qs[_k]
                return float(_v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v)
            except Exception:
                pass
    # **预览固定满开**（2026-11-18）：maturity<1 会让 `full.py` 把花瓣色相往红拉、
    #   饱和度/明度一起压（`maturity_bud_green_mix`）⇒ 整株里的花是褐的，而 L2/L3 两个
    #   tab 建花时根本没有 maturity 这道工序 ⇒ 同一个 preset 两套花色。
    #   振东的原话是「花苞一直不需要」；预览要的是"这朵花长什么样"，个体成熟度差异不该
    #   在预览里冒充花色。preset 想钉死成熟度时仍按它（石榴那类必须盛开）。
    return 1.0


def _jitter_gain(qs: dict) -> float:
    """**seed 派生的抖动增益**（2026-11-05）。

    布局随机性只来自 jitter 类参数；若 preset 显式把它们写小，
    seed 几乎不产生视觉差异（实测两 seed 最大点位移仅 11.8mm / 株高1237mm = 1%）。
    ⇒ 用 seed 派生 0.6–2.2 的增益放大所有抖动幅度：
      同 seed ⇒ 同布局（可复现）；换 seed ⇒ 同一物种的不同姿态。
    数据层：plant.variation.jitter_gain_min / _max
    """
    if _RND_ENABLED() is False:
        return 1.0
    try:
        seed = int(qs.get("seed", ["0"])[0])
    except Exception:
        seed = 0
    if not qs.get("seed"):
        return 1.0
    from engine.plant.seeded_defaults import _u01
    lo = float(_d("plant.variation.jitter_gain_min"))
    hi = float(_d("plant.variation.jitter_gain_max"))
    return lo + (hi - lo) * _u01(seed, "jitter_gain")


def _apply_organ(qs: dict) -> FlowerOrganParams:
    op = FlowerOrganParams()
    for name, lo, hi, step, _ in ORGAN_PARAM_META:
        if name in qs:
            try:
                v = max(lo, min(hi, float(qs[name][0])))
                setattr(op, name, int(round(v)) if name in
                        ("stamen_count", "stamen_whorls", "carpel_count") else v)
            except Exception:
                pass
    # 花器官渲染档（docs/216 §14）：字符串键不进 ORGAN_ENUM_META，单独接
    for _sk, _vals in (("organ_render", ("mesh", "pom_card")),):
        if _sk in qs:
            _sv = str(qs[_sk][0] if isinstance(qs[_sk], (list, tuple)) else qs[_sk]).strip().lower()
            if _sv in _vals:
                setattr(op, _sk, _sv)
    for _tk in ("organ_card_tex",):
        if _tk in qs:
            _tv = qs[_tk][0] if isinstance(qs[_tk], (list, tuple)) else qs[_tk]
            setattr(op, _tk, str(_tv))
    for name, _lb, choices in ORGAN_ENUM_META:
        if name in qs and qs[name][0] in choices:
            setattr(op, name, qs[name][0])
    # **色键接线**（原先 organ 的 *_color_hsl 全是**死键**：
    # 写进 preset 不报错也不生效 —— 例如 anther_color_hsl 写 "48,0.85,0.58"
    # 而生效值仍是默认 (48,0.85,0.6)。子代理 AST 核对时发现，现补上。）
    for _ck in ("receptacle_color_hsl", "pedicel_color_hsl", "anther_color_hsl",
                "filament_color_hsl", "ovary_color_hsl", "style_color_hsl",
                "stigma_color_hsl", "calyx_color_hsl", "bract_color_hsl",
                "nectary_color_hsl", "ovule_color_hsl"):
        if _ck in qs:
            try:
                _v = [float(x) for x in str(qs[_ck][0]).split(",")]
                if len(_v) == 3:
                    setattr(op, _ck, tuple(_v))
            except Exception:
                pass
    for name, _lb in ORGAN_TOGGLES:
        if name in qs:
            # **JSON 的 true/false 是 Python bool**，旧写法只认字符串
            # ("1","true","on") ⇒ preset 里的 true 一律被判 False ⇒
            # show_calyx / show_stamens / show_pistil 全部被静默关掉。
            _v = qs[name][0]
            if isinstance(_v, bool):
                _on = _v
            elif isinstance(_v, (int, float)):
                _on = bool(_v)
            else:
                _on = str(_v).strip().lower() in ("1", "true", "on", "yes")
            setattr(op, name, _on)
    # **种子化缺省值**（docs/122 §4）：preset 没写的连续参数，
    # 按 seed 在合法区间内围绕默认取值 ⇒ 不再"全是默认值"。
    from engine.plant.seeded_defaults import apply_seeded_variation
    _apply_section(op, qs)
    apply_seeded_variation(op, qs, "organ")   # 搬运后再抖（否则被覆盖）
    return op


def generate_full(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    _apply_lowpoly_qs(qs)
    s, fp, op, _ip = _chain_ctx(qs)
    # **自动调参**（autotune=1）：把 web 端的手工微调变成自动搜索
    if str(qs.get("autotune", ["0"])[0] if isinstance(qs.get("autotune"), list) else qs.get("autotune")).strip().lower() in ("1", "true", "on", "yes"):
        try:
            _best, _rep = _autotune_flower(qs)
            for _k, _v in (_best or {}).items():
                if hasattr(fp, _k):
                    setattr(fp, _k, float(_v))
            _STATS["autotune"] = _rep
        except Exception as _e:
            _STATS["autotune_error"] = str(_e)
    # ⚠ 分辨率已由 `_res_policy` 统一决定（链上唯一事实源）⇒
    #   花朵 tab 与花序里的花**同一份模型**（缓存键相同 ⇒ 命中复用）。
    m = build_full_flower(s, fp, op)
    # **单花默认不减面**（2026-12-12）：`decimate_mesh` 返回的新网格只带
    # 几何/法线/颜色，**UV 会退成全 0、`mat_ranges` 也会丢** ⇒ 花朵 tab 里
    # 前端"按 UV 有无拆花瓣/器官"必然判错（花瓣被丢进器官材质 ⇒ 整片黑瓣），
    # 段表也退化成整朵 flower。单花本体才 4k 面，不减面不构成压力；
    # 要减就显式传 `decimate_flower=0.x`。
    if str(qs.get("decimate_flower", [""])[0] if isinstance(qs.get("decimate_flower"), list) else qs.get("decimate_flower") or "").strip():
        m = _organ_decimate(qs, "decimate_flower", m)    # 整花独立减面（显式）

    def r(arr, nd=4):
        # 逐元素 round 在整株档要跑 250 万次 Python 调用（实测 0.69s，占生成 ~24%）；
        # numpy 一次性取整再 tolist 只要 0.07s，取值一致（同样 nd 位小数）。
        return np.round(np.asarray(arr, dtype=np.float64).ravel(), nd).tolist()

    th = np.asarray(m.thickness, np.float32)
    tmin, tmax = float(th.min()), float(th.max())
    thick_n = (th - tmin) / max(tmax - tmin, 1e-9)

    return {
        "positions": r(m.positions), "normals": r(m.normals),
        "uvs": (r(m.uvs) if getattr(m, "uvs", None) is not None
                else r(np.zeros((m.n_verts, 2)))),
        "colors": r(m.albedo), "rough": r(m.rough), "trans": r(m.trans),
        "sheen": r(m.sheen), "tint": r(m.tint), "thick": r(thick_n, 4),
        # 索引动辄 50 万个：Python 层逐元素 int() 要 0.1 s，numpy tolist 直接出 int
        "indices": np.asarray(m.faces, np.int64).ravel().tolist(),
        # 部件 → 材质段（docs/217 §9.3）：花瓣/器官卡段挂 α 卡，其余走顶点色 shader
        "groups": [{"mat": str(mn), "start": int(a) * 3, "count": int(b - a) * 3}
                   for (a, b, mn) in (getattr(m, "mat_ranges", None) or [])],
        "stats": {
            "chain": _chain_stats(),
            "verts": int(m.n_verts), "tris": int(m.n_faces),
            "petals": int(m.petal_mesh.petal_count),
            "diameter_mm": float(np.ptp(m.positions[:, 0])),
            "height_mm": float(np.ptp(m.positions[:, 1])),
            "whorl_plan": _whorl_plan_dict(fp),
            "length_mm": float(s.length_mm),
            "thick_min_mm": tmin, "thick_max_mm": tmax,
            "kappa": float(m.petal_fields.state.get("kappa_t_max", 0)),
            "wave_mm": float(m.petal_fields.state.get("wavelength_mm", 0)),
            "amp_mm": float(m.petal_fields.state.get("amp_max_mm", 0)),
            "midrib_mm": float(m.petal_fields.state.get("midrib_depth_mm", 0)),
            "receptacle_h": float(getattr(m, "receptacle_height", 0.0)),
        },
    }


def _flower_lowpoly_requested(qs: dict) -> bool:
    """花朵/整株共用的实体低模判定（显式开启时优先于 quad）。"""
    v = (qs or {}).get("flower_lowpoly", ["0"])
    if isinstance(v, (list, tuple)):
        v = v[0] if v else "0"
    return str(v).strip().lower() in ("1", "true", "on", "yes")


# ---------------------------------------------------------------- 模态可见性矩阵
# docs/216 §5.2：blade 模态下高模独占参数**成组隐藏**（不是置灰 —— 置灰仍占屏）。
_BLADE_KEEP_LEAF = {
    "ref_length_mm", "length_width_ratio", "widest_point", "outline_shape",
    "apex", "base", "symmetry", "leaf_mode", "quad_tex",
    "lowpoly_topology", "lowpoly_nu", "lowpoly_nv", "lowpoly_fold_deg",
    "lowpoly_curl_ratio", "lowpoly_cup_ratio", "lowpoly_twist_deg",
    "lowpoly_derive", "lowpoly_single_sided", "lowpoly_blade_surface",
}
_BLADE_HIDE_LEAF_GROUPS = ("叶缘", "叶脉", "表面", "低模叶法线平滑", "低模叶（圆盘 · 80F）")


def _preset_mode_matrix(name: str, q: dict) -> dict:
    """返回当前 preset 的片状器官模态与面板可见性。

    `groups`：每一组高模参数 → 是否可见（前端按 `false` 从 DOM 隐藏，不留空格）。
    """
    leaf_mode = "mesh"
    flower_wf = "lowpoly"
    organ_render = "mesh"
    if name:
        pth = os.path.join(ROOT, "presets", name if name.endswith(".json") else name + ".json")
        if os.path.exists(pth):
            d = json.load(open(pth, encoding="utf-8"))
            leaf_mode = str((d.get("leaf") or {}).get("leaf_mode") or "mesh").lower()
            flower_wf = str(d.get("flower_workflow") or "lowpoly").lower()
            organ_render = str((d.get("flower") or {}).get("organ_render") or "mesh").lower()
    # query 覆盖（页面顶部的模式切换立刻生效，不等 preset 落盘）
    lm_q = str((q.get("leaf_mode") or [""])[0] or "").lower()
    fw_q = str((q.get("flower_workflow") or [""])[0] or "").lower()
    og_q = str((q.get("organ_render") or [""])[0] or "").lower()
    if lm_q:
        leaf_mode = lm_q
    if fw_q:
        flower_wf = fw_q
    if og_q in ("mesh", "pom_card"):
        organ_render = og_q
    blade = leaf_mode == "blade"
    _bs = str((q.get("lowpoly_blade_surface") or q.get("leaf.lowpoly_blade_surface") or [""])[0] or "").lower()
    if not _bs and name:
        try:
            _pth0 = os.path.join(ROOT, "presets", name if name.endswith(".json") else name + ".json")
            with open(_pth0, encoding="utf-8") as _fh0:
                _pd0 = json.load(_fh0)
            _lp0 = (_pd0.get("leaf") or {}).get("lowpoly") or \
                   (_pd0.get("flower") or {}).get("lowpoly") or {}
            _bs = str(_lp0.get("blade_surface") or "").lower()
        except Exception:
            _bs = ""
    blade_surface = _bs if _bs in ("color", "card") else "color"
    return {
        "leaf_mode": leaf_mode,
        "flower_workflow": flower_wf,
        "blade_surface": blade_surface,
        "blade": blade,
        "badge": ("低模片状模式（blade）" if blade else
                  ("方片模式（quad）" if leaf_mode == "quad" else "高模网格模式（mesh）")),
        "groups": {
            "leaf_shape_full": not blade,
            "leaf_margin": not blade,
            "leaf_venation": not blade,
            "leaf_surface": not blade,
            "leaf_lowpoly_disk": not blade,
            "leaf_normal_smooth": not blade,
            "blade_params": blade,
        },
        "hidden_leaf_keys": sorted(k for k in _BLADE_KEEP_LEAF
                                  if k.startswith(("outline", "apex", "base", "symm"))),
        "organ_render": organ_render,
        "organ_badge": {"mesh": "实体花器官（mesh）",
                        "pom_card": "花心卡 + 视差（POM）"}.get(organ_render, organ_render),
        "tri_budget": {"grid12": 12, "grid20": 24, "disk": 80,
                       "organ_mesh": 1230, "organ_pom_card": 6},
    }


def _apply_lowpoly_qs(qs: dict) -> bool:
    """?flower_lowpoly=1 ⇒ 套用低模器官改造（圆盘瓣/六边花药/条带花丝/减面花托/低模雌蕊）。

    显式给了 `flower_lowpoly` 就以它为准；**没给就认 preset 的 `flower_workflow`**
    （2026-11-14 修：preset 写 flower_workflow=lowpoly 时旧实现不套低模，
    整株花其实还是高模 —— 花 19,288 顶点、雌蕊 1,048 面）。
    """
    from engine.flower import lowpoly as _lp
    _wf = (qs or {}).get("flower_workflow", [""])
    _wf = _wf[0] if isinstance(_wf, (list, tuple)) and _wf else _wf
    _wf = str(_wf).strip().lower()
    if not _wf and (qs or {}).get("preset"):
        # query 没显式给 ⇒ 认 preset 的 flower_workflow（花 tab 只发 preset 时必须走这条）
        try:
            _name = (qs["preset"][0] if isinstance(qs["preset"], (list, tuple))
                     else qs["preset"])
            _pth = os.path.join(ROOT, "presets", str(_name) + ".json")
            with open(_pth, encoding="utf-8") as _fh:
                _wf = str(json.load(_fh).get("flower_workflow") or "").strip().lower()
        except Exception:
            _wf = ""
    on = _flower_lowpoly_requested(qs)
    if _wf in ("lowpoly", "blade"):
        on = True          # 显式工作流优先于旧布尔别名（blade 必须能盖过 flower_lowpoly）
    if _wf in ("high", "mesh"):
        # 显式高模：不套任何低模补丁，覆盖陈旧的 flower_lowpoly 别名
        # ⚠ 2026-11-29：页面「实体花」下发的是 `mesh`（不是 `high`），旧实现只认 high
        #   ⇒ 整株一直走低模圆盘，而花朵 tab 走高模，两个 tab 的同一朵花不是同一份网格。
        _lp.set_workflow("high")
        _lp.set_enabled(False)
        return False
    if on and _wf == "blade":
        # blade 花瓣：四参数从 query（`lowpoly_*`）注入；缺省走数据层。
        # preset 的 flower.lowpoly 子块（docs/216 §4.4）经 _load_preset 平铺成 qs["lowpoly"] dict，
        # 作为物种级基线先注入，query 显式键在后面的循环里覆盖它。
        _bp = {}
        _lp0 = (qs or {}).get("lowpoly")
        if isinstance(_lp0, (list, tuple)):
            _lp0 = _lp0[0] if _lp0 else None
        if isinstance(_lp0, dict):
            _bp.update({str(k): v for k, v in _lp0.items()})
        for _k in ("topology", "nu", "nv", "fold_deg", "curl_ratio",
                   "cup_ratio", "twist_deg", "derive", "single_sided",
                   "blade_surface"):
            # 花专属前缀优先：叶与花共用 flat `lowpoly_topology` 时，
            # 花的拓扑/表面口径不能被叶的选择顶掉（损失：整株同时出现两种口径）
            for _key in ("flower.lowpoly_" + _k, "lowpoly_" + _k):
                if _key in (qs or {}):
                    _v = qs[_key]
                    _v = _v[0] if isinstance(_v, (list, tuple)) and _v else _v
                    if _k in ("nu", "nv") and str(_v).strip() in ("0", "", "None"):
                        continue      # 0/空 = 未给 ⇒ 由 topology 决定
                    _bp[_k] = _v
                    break
        # **花瓣 α 卡**（docs/216 §13）：路径进 blade 参数 ⇒ 几何改成卡匹配矩形
        _pq = ""
        for _key in ("petal_quad_tex", "flower.petal_quad_tex"):
            if _key in (qs or {}):
                _v = qs[_key]
                _pq = str(_v[0] if isinstance(_v, (list, tuple)) and _v else _v or "")
                break
        if not _pq and (qs or {}).get("preset"):
            try:
                _name = (qs["preset"][0] if isinstance(qs["preset"], (list, tuple))
                         else qs["preset"])
                with open(os.path.join(ROOT, "presets", str(_name) + ".json"),
                          encoding="utf-8") as _fh:
                    _pq = str((json.load(_fh).get("flower") or {}).get("petal_quad_tex") or "")
            except Exception:
                _pq = ""
        if _pq:
            _bp["petal_quad_tex"] = _pq
        _lp.set_blade_params(_bp or None)
        _lp.set_workflow("blade")
        # 2026-12-12：器官档与花瓣产线解耦。preset `flower.organ_render="mesh"` ⇒ 花托/雄蕊/雌蕊
        # 留在高模（约 1,230 三角/朵），不被 blade 一起降成 6 三角花药方片。
        # 不显式指定时，页面 `flower.organ_render` 参数同样生效。
        _org_mesh = None
        for _ok in ("flower.organ_render", "organ_render"):
            if _ok in (qs or {}):
                _ov = qs[_ok]
                _org_mesh = str((_ov[0] if isinstance(_ov, (list, tuple)) and _ov else _ov) or "")
                break
        if _org_mesh is None and (qs or {}).get("preset"):
            try:
                _nm = (qs["preset"][0] if isinstance(qs["preset"], (list, tuple)) else qs["preset"])
                with open(os.path.join(ROOT, "presets", str(_nm) + ".json"), encoding="utf-8") as _fh:
                    _org_mesh = str(((json.load(_fh).get("flower") or {}).get("organ_render")) or "")
            except Exception:
                _org_mesh = ""
        try:
            _lp.set_organ_high(str(_org_mesh).strip().lower() == "mesh")
        except Exception:
            pass
    else:
        _lp.set_workflow("lowpoly" if on else "high")
    return on


def _plant_flower_workflow(qs: dict) -> str:
    """整株花朵分流：high / lowpoly / blade / quad 四态直通；缺省回落 lowpoly。"""
    wf = (qs or {}).get("flower_workflow", ["lowpoly"])
    if isinstance(wf, (list, tuple)):
        wf = wf[0] if wf else "lowpoly"
    wf = str(wf).strip().lower()
    if wf in ("mesh", "high"):
        return "high"        # 页面「实体花」= mesh，引擎侧叫 high（2026-11-29 对齐）
    if wf in ("lowpoly", "blade", "quad"):
        return wf            # 显式工作流最高优先
    return "lowpoly"




def _organ_decimate(qs: dict, key: str, mesh):
    """**器官级独立减面**（2026-11-14 振东：各部位要独立设置，叶低模不能带累茎）。

    键：`decimate_stem` / `decimate_leaf` / `decimate_flower` / `decimate_petal`
    （也认 `stem.` / `leaf.` / `flower.` 前缀）。缺省 = 1.0（该器官不减）。
    ⚠ 与请求级 `?decimate=` 独立：器官级先跑，请求级再对整体跑一次；两者互不继承。
    """
    if mesh is None:
        return mesh
    v = None
    for kk in (key,):
        if kk in qs:
            v = qs[kk]
        else:
            for pre in ("stem.", "leaf.", "flower.", "petal.", "organ."):
                if pre + key.replace("decimate_", "") in qs:
                    v = qs[pre + key.replace("decimate_", "")]
                    break
    try:
        if isinstance(v, (list, tuple)):
            v = v[0] if v else None
        r = float(v) if v is not None and str(v) != "" else 1.0
    except Exception:
        r = 1.0
    if r >= 0.999:
        return mesh
    try:
        from engine.mesh.decimate import decimate_mesh
        out = decimate_mesh(mesh, ratio=max(0.02, min(r, 1.0)))
        # 减面只返回几何/法线/颜色 ⇒ 原网格上的语义属性（petal_count/thickness/
        # leaf_base_point 等）必须原样带过来，否则上层读属性直接 AttributeError。
        for _a, _v in list(vars(mesh).items()):
            if _a in ("positions", "faces", "normals", "colors", "uvs", "kind"):
                continue
            try:
                if not hasattr(out, _a):
                    setattr(out, _a, _v)
            except Exception:
                pass
        try:
            n0 = len(mesh.faces)
        except Exception:
            n0 = 0
        _STATS.setdefault("organ_decimate", []).append(
            (key, n0, len(out.faces), round(r, 3)))
        return out
    except Exception as _e:
        _STATS.setdefault("organ_decimate_err", []).append((key, str(_e)))
        return mesh


def _apply_leaf_normal_qs(qs: dict) -> None:
    """低模叶法线平滑参数（web 端可调）：模式 / 折角门限 / 扩散迭代 / 强度 / λ。

    键既可平铺（`normal_crease_deg`），也可带前缀（`leaf.normal_crease_deg`）。
    未给的项由数据层 `leaf.coef.normal_*` 兜底（不写死在这里）。
    """
    from engine.leaf import lowpoly as _llp

    def _g(key):
        for kk in (key, "leaf." + key):
            if kk in qs:
                v = qs[kk]
                return (v[0] if isinstance(v, (list, tuple)) and len(v) else v)
        return None

    def _f(key):
        v = _g(key)
        try:
            return float(v) if v is not None and str(v) != "" else None
        except Exception:
            return None

    _llp.set_normal_opts(mode=_f("normal_mode"), crease_deg=_f("normal_crease_deg"),
                        iters=_f("normal_iters"), blend=_f("normal_blend"),
                        lambda_=_f("normal_lambda"))


def _leaf_lowpoly_on(qs: dict) -> bool:
    """低模叶开关：query `leaf_lowpoly=1` 或 preset `leaf.leaf_lowpoly=true`。

    振东 2026-11-14：「叶子的低模模型无法进入整株逻辑，会自动回退到高模」
    ⇒ 叶片 tab 与整株必须读**同一个**开关，且两条分支都要真的调用 build_leaf_lowpoly。
    """
    for k in ("leaf_lowpoly", "leaf.leaf_lowpoly", "leaf.workflow"):
        v = (qs or {}).get(k)
        if v in (None, "", []):
            continue
        if isinstance(v, (list, tuple)):
            v = v[0] if v else ""
        t = str(v).strip().lower()
        if t in ("1", "true", "yes", "on", "lowpoly"):
            return True
    return False


def _set_decimate_from_qs(qs: dict):
    """从 query 里取 ?decimate=（0–1）设置**请求级**减面比例。

    必须在每个公开生成入口调用（HTTP 路由与 Python API 两条路径都要生效；
    只在 do_GET 里设会出现「CLI/函数调用 ?decimate 不生效」的静默问题）。
    """
    global _DECIMATE_RATIO, _DECIMATE_ERR
    try:
        _DECIMATE_RATIO = float((qs or {}).get("decimate", [1])[0])
    except Exception:
        _DECIMATE_RATIO = 1.0
    try:
        _DECIMATE_ERR = float((qs or {}).get("decimate_err", [0])[0])
    except Exception:
        _DECIMATE_ERR = 0.0
    # **器官级** ratio 必须在这里设（每个生成入口开头）——否则花瓣缓存键拿不到新 ratio，
    # 链上继承会拿到上一次请求的缓存（实测 dec=0.5 之后 0.25/0.1 都返回同一份网格）
    try:
        from engine.mesh import lod as _lod
        _lod.set_ratio(_DECIMATE_RATIO if _DECIMATE_ERR <= 0 else 1.0)
    except Exception:
        pass
    global _PAYLOAD_FULL
    _PAYLOAD_FULL = str((qs or {}).get("ch", [""])[0]).lower() in ("full", "all")


# 载荷通道开关：`tint`（逐顶点三通道，整株档约 3 MB）默认不发，前端回退成顶点色；
# `thick`（归一化厚度，1 通道）**必须发** —— 它是前端 aData.x，缺了会让整片网格消失。
# `?ch=full` 带全通道（导出/离线工具用）。
_PAYLOAD_FULL = False

# 减面级别（请求级，由 do_GET 从 ?decimate= 写入；1.0 = 不减面）
_DECIMATE_RATIO = 1.0
_DECIMATE_ERR = 0.0        # 误差预算模式：>0 时按「bbox 对角线 × 该比例」作允许误差（mm）
_DECIMATE_STATS = {}


def _decimate_if_needed(m):
    """按请求的 ?decimate= 比例做 QEM 减面（保持形态，级别用户可控）。

    返回减面后的网格（ratio>=0.999 时原样返回）。统计写进 stats：
    `tris_before` / `verts_before` / `decimate`。
    """
    global _DECIMATE_STATS
    _DECIMATE_STATS = {}
    # 让**器官级**网格也按 ratio 生成（花瓣/叶/茎）⇒ 花朵/整株天然继承
    try:
        from engine.mesh import lod as _lod
        # 误差预算模式（decimate_err）在 payload 层统一做；比例模式在**器官级**做（可继承）
        _lod.set_ratio(_DECIMATE_RATIO if _DECIMATE_ERR <= 0 else 1.0)
    except Exception:
        pass
    # 误差预算模式（面数由形状复杂度决定；平坦+密集区先塌）
    try:
        err_rel = float(_DECIMATE_ERR)
    except Exception:
        err_rel = 0.0
    if err_rel > 0.0:
        P = np.asarray(m.positions, np.float64)
        diag = float(np.linalg.norm(np.ptp(P, axis=0))) if len(P) else 0.0
        if diag > 1e-9:
            from engine.mesh.decimate import decimate_mesh
            out = decimate_mesh(m, error_budget=err_rel * diag)
            for k, v in vars(m).items():
                if k not in {"positions", "faces", "normals", "albedo", "rough", "trans",
                             "sheen", "spec", "tint", "thickness", "n_verts", "n_faces",
                             "kind", "uvs", "fields"} and not hasattr(out, k):
                    setattr(out, k, v)
            if getattr(m, "fields", None) is not None:
                out.fields = m.fields
            _DECIMATE_STATS = {"tris_before": int(m.n_faces), "verts_before": int(m.n_verts),
                               "decimate_err": round(err_rel, 4),
                               "decimate_budget_mm": round(err_rel * diag, 3)}
            return out
    try:
        ratio = float(_DECIMATE_RATIO)
    except Exception:
        return m
    if ratio >= 0.999 or getattr(m, "n_faces", 0) < 8:
        return m
    from engine.mesh.decimate import decimate_mesh
    out = decimate_mesh(m, ratio=ratio)
    # 保留原网格上的**附加属性**（petal 的 fields / uvs / 各类 state）——
    # 这些是统计与贴图用的元数据，减面不该丢
    _keep = {"positions", "faces", "normals", "albedo", "rough", "trans",
             "sheen", "spec", "tint", "thickness", "n_verts", "n_faces", "kind",
             "uvs", "fields"}
    for k, v in vars(m).items():
        if k not in _keep and not hasattr(out, k):
            setattr(out, k, v)
    if getattr(m, "fields", None) is not None:
        out.fields = m.fields
    _DECIMATE_STATS = {"tris_before": int(m.n_faces), "verts_before": int(m.n_verts),
                       "decimate": round(ratio, 3)}
    return out


def _drop_uv_if_mismatch(m):
    """焊接/清理会改变顶点数 ⇒ uv 长度不匹配时必须丢弃（否则贴图错位）。"""
    uv = getattr(m, "uvs", None)
    if uv is not None and len(uv) != int(getattr(m, "n_verts", 0)):
        m.uvs = None
    return m


def _finalize_mesh(m):
    """**输出前统一收拾网格**：焊重复顶点 + 去退化面（docs/148 R1/R2），然后按需减面。

    若网格在**器官级**已经按 ratio 减过面（`_lod_applied`，见 engine/mesh/lod.py），
    这里只清理、不再减（否则等于连减两次 = ratio²，四级数量对不上）。
    """
    try:
        from engine.mesh.clean import weld_and_clean
        _before = m
        _pre_uv = getattr(m, "uvs", None)
        m = weld_and_clean(m)
        if _pre_uv is not None:
            # weld_and_clean 自己会把 `uvs` 按代表点重映射（见 engine/mesh/clean.py）；
            # 只有它没带出来时才回填旧数组，再按长度校验（不一致就丢弃，避免贴图错位）
            if getattr(m, "uvs", None) is None:
                m.uvs = _pre_uv
            _drop_uv_if_mismatch(m)
        # 清理会生成新 OrganMesh：把原网格的**附加元数据**（fields/state 等）搬过去
        for k, v in vars(_before).items():
            if k not in {"positions", "faces", "normals", "albedo", "rough", "trans",
                         "sheen", "spec", "tint", "thickness", "n_verts", "n_faces",
                         "kind", "uvs"} and not hasattr(m, k):
                setattr(m, k, v)
        if getattr(_before, "fields", None) is not None:
            m.fields = _before.fields
    except Exception:
        pass
    if getattr(m, "_lod_applied", False):
        # 器官级减面：网格已是减面结果，补偿一个回读值（前端 stats 显示用）
        try:
            from engine.mesh import lod as _lod
            _r = _lod.get_ratio()
            if _r < 0.999:
                _DECIMATE_STATS.setdefault("decimate", round(_r, 3))
        except Exception:
            pass
        return m
    # **带卡材质段的网格不减面**（docs/217 §9.2 N1 的整株侧）：mat_ranges 是按面
    # 序号记的，QEM 改面数后段边界必错位（实测整株 59,964 面却盖了 83,040 面 ⇒
    # 花瓣卡被错贴到茎上）。宁可多 40% 三角，也不许把贴图段贴错。
    if getattr(m, "mat_ranges", None):
        _DECIMATE_STATS["decimate_skipped"] = "card_segments"
        return m
    return _decimate_if_needed(m)


# ── 二进制载荷收集器（docs/238 §7 拍板项：base64 → ArrayBuffer 直传）──────────────
# 旧口径（A-06）已经把「逐数字文本」换成 base64，但浏览器侧还要 atob + 逐字节码点搬运，
# 整株 3 MB 载荷解出前会先产生一个等长 JS 字符串。这里再往前走一步：
#   · 生成线程在内嵌 `b64()` 处把原始字节丢进本线程的 sink，JSON 里只留 {bin, off, len}；
#   · 响应体 = "PMSH" + jsonLen + padLen + JSON + pad + 连续字节块，
#     前端一次 arrayBuffer() 后在原 buffer 上开 Float32Array/Uint32Array 视图（零拷贝）。
# 为什么用 threading.local：ThreadingHTTPServer 每请求一线程，生成是同步跑在本线程里的；
#   若某次调用没有 sink（脚本导入 generate_plant 直接算、或 export-ply 这类内部消费），
#   `b64()` 自动回落 base64 老口径，内部调用方拿到的数据结构不变。
_BIN_CTX = threading.local()


class _BinSink:
    __slots__ = ("chunks", "total")

    def __init__(self):
        self.chunks = []
        self.total = 0

    def add(self, raw: bytes):
        off = self.total
        self.chunks.append(raw)
        self.total += len(raw)
        return off, len(raw)


class _bin_buffer:
    """`with _bin_buffer() as sink:` —— 作用域内 b64() 走二进制。"""

    def __enter__(self):
        self._prev = getattr(_BIN_CTX, "sink", None)
        self.sink = _BinSink()
        _BIN_CTX.sink = self.sink
        return self.sink

    def __exit__(self, *exc):
        _BIN_CTX.sink = self._prev
        return False


def _bin_sink():
    return getattr(_BIN_CTX, "sink", None)


def _coalesce_mat_ranges(mr):
    """相邻同材质段合并：整株 merge 后 5 万片叶各带一段 mat_ranges，
    原样发 groups 会让前端建 5 万个 BufferGeometry/Mesh（8.9 万 draw call）。
    这里只按段边界合并，不改顶点/索引，材质边界不变。"""
    out = []
    for a, b, mn in (mr or []):
        a, b = int(a), int(b)
        if b <= a:
            continue
        if out and str(out[-1][2]) == str(mn) and int(out[-1][1]) == a:
            out[-1] = (out[-1][0], b, out[-1][2])
        else:
            out.append((a, b, mn))
    return out


def _mesh_payload(m, extra_stats=None, finalize=True, inst_leaf=None):
    _before = int(getattr(m, "n_faces", 0) or 0)
    if finalize:
        m = _finalize_mesh(m)
    _after = int(getattr(m, "n_faces", 0) or 0)
    if _before != _after:
        print("[decimate] %s: tris %d → %d (ratio %.2f)" %
              (extra_stats.get("kind", "mesh") if isinstance(extra_stats, dict) else "mesh",
               _before, _after, _DECIMATE_RATIO), flush=True)
    def r(arr, nd=4):
        # 逐元素 round 在整株档要跑 250 万次 Python 调用（实测 0.69s，占生成 ~24%）；
        # numpy 一次性取整再 tolist 只要 0.07s，取值一致（同样 nd 位小数）。
        return np.round(np.asarray(arr, dtype=np.float64).ravel(), nd).tolist()

    def b64(arr, dtype=np.float32, nd=None, k=1):
        """**二进制载荷**（docs/238 A-06 → 本轮 ArrayBuffer 直传）。

        口径：请求作用域内有 `_bin_buffer` 时，字节直接进 sink（JSON 只留
        `{bin, off, len, n, k, dt}`，前端在原 ArrayBuffer 上开视图，零拷贝）；
        作用域外（脚本直接调、导出管线消费）回落 base64，数据结构对内部调用方不变。
        """
        a = np.asarray(arr, dtype=dtype).ravel()
        if nd is not None:
            a = np.round(a, nd).astype(dtype)
        a = np.ascontiguousarray(a)
        n = int(a.size // max(int(k), 1))
        sink = _bin_sink()
        if sink is not None:
            off, ln = sink.add(a.tobytes())
            return {"bin": len(sink.chunks) - 1, "off": int(off), "len": int(ln),
                    "n": n, "k": int(k), "dt": "u32" if a.dtype == np.uint32 else "f32"}
        return {"b64": base64.b64encode(a.tobytes()).decode("ascii"),
                "n": n, "k": int(k)}

    th = np.asarray(m.thickness, np.float32)
    tmin, tmax = float(th.min()), float(th.max())
    thick_n = (th - tmin) / max(tmax - tmin, 1e-9)
    st = {
        "chain": _chain_stats(),
        "verts": int(m.n_verts), "tris": int(m.n_faces),
        **_DECIMATE_STATS,
        "diameter_mm": float(np.ptp(m.positions[:, 0])),
        "height_mm": float(np.ptp(m.positions[:, 1])),
        "thick_min_mm": tmin, "thick_max_mm": tmax,
    }
    if extra_stats:
        st.update(extra_stats)
    # 单部件网格（单叶 / 花瓣 tab）没有 merge 推出来的 mat_ranges：
    # 自带卡属性（leaf_quad / petal_quad / flower_quad …）时补一整段卡材质，
    # 前端才会挂 α 卡；纯实体部件回落 shader 段标签。
    if not getattr(m, "mat_ranges", None) and getattr(m, "n_faces", 0):
        from engine.flower.organs import _mat_label as _ml
        _lbl = _ml(m)
        _surf = "color"
        for _attr in ("leaf_quad", "petal_quad", "flower_quad", "organ_quad"):
            _d0 = getattr(m, _attr, None)
            if isinstance(_d0, dict) and _d0.get("surface"):
                _surf = str(_d0["surface"]).strip().lower()
        if _lbl not in ("leaf", "flower", "stem") and _surf != "color":
            m.mat_ranges = [(0, int(m.n_faces), _lbl)]

    def enc(arr, ncomp, nd=4):
        """**按器官恒定的通道压成游程**（docs/207 §4.13）。

        整株是 merge 出来的单网格：albedo/rough/trans/sheen/tint/thick/uvs 在**每个器官
        部件内部是常量**，逐顶点下发纯属重复。这里按顶点序列做游程编码，run 数太多
        （真逐顶点变化，比如叶片渐变）就退回二进制数组，两条路前端都认。
        返回：`{"n","k","runs":[[count, v0..vk-1], ...]}` 或 `{"b64","n","k"}`。
        """
        a = np.round(np.asarray(arr, dtype=np.float64).ravel(), nd)
        n = int(a.size // ncomp)
        if n <= 0:
            return []
        m2 = a.reshape(n, ncomp)
        same = np.all(m2[1:] == m2[:-1], axis=1) if n > 1 else np.zeros(0, bool)
        starts = np.flatnonzero(np.r_[True, ~same])
        counts = np.diff(np.r_[starts, n])
        if len(starts) * 2 >= n:                 # 平均 run < 2 顶点 ⇒ 压不动，走二进制
            return b64(m2.astype(np.float32), k=ncomp)
        runs = [[int(c)] + m2[s].tolist() for c, s in zip(counts, starts)]
        return {"n": n, "k": ncomp, "runs": runs}

    # COLOR_0 = RGBA：RGB 顶点色，A = flex 摆幅权重（0 锚定 → 1 最大摆动）。
    # flex 并入顶点色 alpha，不再单独下发通道。
    _rgb = np.asarray(m.albedo, np.float32).reshape(m.n_verts, 3)
    _fl = (np.zeros(m.n_verts, np.float32) if getattr(m, "flex", None) is None
           else np.asarray(m.flex, np.float32).reshape(-1))
    _rgba = np.concatenate([_rgb, _fl.reshape(-1, 1)], axis=1)
    # 实例化叶：同一份真实叶模板 + 逐叶矩阵/色偏，前端用 InstancedMesh 画。
    # 这一步只换传输与绘制形态，模板几何与逐叶变换都来自正式 generate_plant 管线。
    if inst_leaf:
        try:
            _tpl = inst_leaf["mesh"]
            _cnt = int(inst_leaf.get("count", 0) or 0)
            _trgb = np.asarray(_tpl.albedo, np.float32).reshape(_tpl.n_verts, 3)
            _tfl = (np.zeros(_tpl.n_verts, np.float32) if getattr(_tpl, "flex", None) is None
                    else np.asarray(_tpl.flex, np.float32).reshape(-1))
            _trgba = np.concatenate([_trgb, _tfl.reshape(-1, 1)], axis=1)
            _tth = np.asarray(_tpl.thickness, np.float32)
            _tthn = (_tth - float(_tth.min())) / max(float(_tth.max() - _tth.min()), 1e-9)
            st["instanced_leaf"] = {
                "count": _cnt,
                "tpl_verts": int(_tpl.n_verts), "tpl_tris": int(_tpl.n_faces),
                # 模板子网格通道沿用主载荷同一套解码器（bin/runs/b64 三条路都认）
                "positions": b64(_tpl.positions, np.float32, nd=2, k=3),
                "normals": b64(_tpl.normals, np.float32, nd=3, k=3),
                "uvs": enc(_tpl.uvs if getattr(_tpl, "uvs", None) is not None
                           else np.zeros((_tpl.n_verts, 2)), 2),
                "colors": enc(_trgba, 4),
                "rough": enc(_tpl.rough, 1), "trans": enc(_tpl.trans, 1),
                "sheen": enc(_tpl.sheen, 1),
                "thick": enc(_tthn, 1),
                "indices": b64(np.asarray(_tpl.faces, np.uint32).ravel(), np.uint32, k=1),
                "matrices": b64(inst_leaf["matrices"], np.float32, k=16),
                "tints": b64(inst_leaf["tints"], np.float32, k=2),
                "style": str(inst_leaf.get("style") or "mesh"),
            }
            # HUD 的顶点/三角口径报「实际渲染量」（模板 × 实例数 + 非叶网格）
            st["body_verts"] = int(m.n_verts); st["body_tris"] = int(m.n_faces)
            st["verts"] = int(m.n_verts) + _cnt * int(_tpl.n_verts)
            st["tris"] = int(m.n_faces) + _cnt * int(_tpl.n_faces)
        except Exception as _ie:
            import traceback
            traceback.print_exc()
            st["instanced_leaf_error"] = repr(_ie)[:200]
    # 位置/法线是逐顶点变化的，走原始数组（精度按通道各自定：mm 级 0.01、法线 0.001）
    return {
        # 二进制（A-06）：positions 用 float32 + 0.01 mm 量化，normals 用 float32 + 3 位小数
        "positions": b64(m.positions, np.float32, nd=2, k=3),
        "normals": b64(m.normals, np.float32, nd=3, k=3),
        "uvs": enc(m.uvs if getattr(m, "uvs", None) is not None
                   else np.zeros((m.n_verts, 2)), 2),
        "colors": enc(_rgba, 4), "rough": enc(m.rough, 1), "trans": enc(m.trans, 1),
        "sheen": enc(m.sheen, 1),
        # **thick 必须一直发**：前端拿它填 aData.x（Beer-Lambert 厚度）。
        # 瘦载荷把通道置空 ⇒ 前端读 undefined ⇒ aData 全 NaN ⇒ 整株/茎整片空绘制（docs/217 §9.4）。
        # tint 是 3 通道、体积最大，瘦载荷省略，前端回退成顶点色（不损失主视觉）。
        "tint": (enc(m.tint, 3) if _PAYLOAD_FULL else []),
        "thick": enc(thick_n, 1),
        # 索引：uint32 原始字节（最大的一段，旧口径逐数字 tolist 后 50 万面 ≈ 6 MB 文本）
        "indices": b64(np.asarray(m.faces, np.uint32).ravel(), np.uint32, k=1),
        # **部件 → 材质段**（docs/217 §9.3）：前端按段给 α 卡挂贴图，
        # start/count 是「索引数组」单位（= 面 * 3），与 three.BufferGeometry.groups 同口径。
        # 同材质相邻段合并：避免 5 万片叶生成 5 万个 Mesh。
        "groups": [{"mat": str(mn), "start": int(a) * 3, "count": int(b - a) * 3}
                   for (a, b, mn) in _coalesce_mat_ranges(getattr(m, "mat_ranges", None) or [])],
        "stats": st,
    }


def generate_inflorescence(qs: dict) -> dict:
    """花序 tab 的载荷。

    ⚠ **与整株 tab 用同一份花序网格**（`_build_inflorescence_template` + 缓存）：
      · 参数一律走**分区视图** ⇒ 花序 tab 的平铺键与整株 tab 的
        `inflorescence.` 前缀键解析出**同一组有效值**；
      · 整株路径**克隆**缓存里的网格 ⇒ 切 tab 不重新生成、几何逐位一致
        （此前两条路径参数来源不同 ⇒ 花序在整株里被拉长变形）。
    """
    # ⚠ 顺序：**先解析 preset，再决定减面/低模开关，最后建模板**。
    #   旧实现先 `_set_decimate_from_qs(qs)` 再建模板，且**从不调用 `_apply_lowpoly_qs`**
    #   ⇒ 低模开关沿用上一个请求的进程级全局值：
    #   同一 URL 先看花序 = 150,084 三角（高模花），先看花朵/整株再切回来 = 13,728（低模花），
    #   切 tab 花序就变样（用户 2026-11-29 报的「切到整株花序就错」）。
    _q = _load_preset(qs) if ("preset" in qs and "__sections__" not in qs) else qs
    _set_decimate_from_qs(_q)
    _apply_lowpoly_qs(_q)          # 与花朵/整株同一套判据（显式 flower_workflow 优先）
    m, n = _build_inflorescence_template(_q, preview_spine=True)
    _ip = _apply_infl(_section_qs(_q, "inflorescence"))
    try:
        from engine.mesh import lod as _lod
        if _lod.get_ratio() < 0.999:
            m._lod_applied = True
    except Exception:
        pass
    extra = {"flowers": int(n), "infl_type": _ip.inflorescence_type}
    extra.update(_infl_plan_payload(_q, want_full=(qs.get("plan") or [""])[0] in ("1", "true")))
    return _mesh_payload(m, extra)


def _infl_plan_payload(qs: dict, want_full: bool = False) -> dict:
    """花序布局（FloralPlan）载荷（docs/234 · T17）。

    · 默认只回摘要（体积小，前端够用）；
    · `plan=1` 回完整节点表；
    · 引擎未实现的类型必须**显式**回报 `plan_error`，不许装作没有（D5）。
    """
    try:
        from engine.flower.inflorescence_plan import plan_inflorescence
        # ⚠ 先加载 preset 再取分区：HTTP 请求里只有显式参数，
        #   不走 preset 解析丹参会被算成 5 花 40mm（实测），与模板几何不同源。
        #   注意 `_chain_ctx` 返回的 s 是**花瓣侧** StemParams，不是整株茎，不能拿来当脊柱。
        q = _load_preset(qs) if ("preset" in qs and "__sections__" not in qs) else qs
        _sp = _apply_stem(_section_qs(q, "stem"))
        ip = _apply_infl(_section_qs(q, "inflorescence"))
        plan = plan_inflorescence(ip, sp=_sp)
        d = plan.to_dict()
        summary = {
            "type": d["meta"]["type"],
            "compound": bool(d["meta"].get("compound")),
            "mech": d["meta"]["mech"],
            "n_nodes": d["meta"]["n_nodes"],
            "n_branches": d["meta"].get("n_branches"),
            "flowers": d["meta"]["total_flowers"],
            "zone": d["zone"],
            "degraded_from": d["meta"].get("degraded_from"),
        }
        out = {"plan_summary": summary}
        if want_full:
            out["plan"] = d
        return out
    except NotImplementedError as e:
        return {"plan_summary": None, "plan_error": str(e)}
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"plan_summary": None, "plan_error": "%s: %s" % (type(e).__name__, e)}

def _apply_bud(qs: dict) -> BudParams:
    bp = BudParams()
    for name, lo, hi, step, _ in BUD_PARAM_META:
        if name in qs:
            try:
                setattr(bp, name, max(lo, min(hi, float(qs[name][0]))))
            except Exception:
                pass
    for name, _lb, choices in BUD_ENUM_META:
        if name in qs and qs[name][0] in choices:
            setattr(bp, name, qs[name][0])
    return bp


def _apply_stem(qs: dict) -> StemParams:
    # 随机总开关（数据层默认 + 请求级 override）：关闭时 seed 不再驱动骨架 RNG
    _rnd_on = _RND_ENABLED()
    """按模块分发到 StemParams 的嵌套结构（geometry/assembly/surface/color/material）。"""
    import dataclasses
    sp = StemParams()
    ints = {"rib_count", "internode_count", "node_ring_count", "branch_order",
            "bud_count", "bud_scale_count", "ring_count", "gland_dot_count",
            "spine_count", "count", "max_branches", "leaf_max_stations", "spur_level", "spur_nodes",
            "leaf_min_order"}
    bools = {"is_pith_solid", "culm", "has_lenticels", "has_thorns", "lignified",
             "no_side_branches", "stable_skeleton", "terminal_bud", "bark_uv_map",
             "open_tip", "tapered_tip", "crown_profile"}
    for mod, key, lo, hi, step, _lb in STEM_PARAM_META:
        if key not in qs:
            continue
        try:
            v = max(lo, min(hi, float(qs[key][0])))
        except Exception:
            continue
        if v < 0.0:
            v = -1.0                      # 哨兵：-1 = 自动（docs/193 §2.11），负值一律归一
        if key in ints:
            v = int(round(v))
        # geometry 在 StemParams 上是扁平的；assembly/surface/color/material 是嵌套的
        target = sp if mod == "geometry" else getattr(sp, mod)
        setattr(target, key, v)
    for mod, key, _lb, choices in STEM_ENUM_META:
        if key in qs and qs[key][0] in choices:
            target = sp if mod == "geometry" else getattr(sp, mod)
            setattr(target, key, qs[key][0])
    # **seed 传递**（振东 2026-11-07：每次生成的茎要不一样）：
    # `?seed=`（web 每次加载随机）→ StemParams.global_seed ⇒ 弯曲噪声/表面细节换种子
    try:
        _sd = int((qs.get("seed") or ["0"])[0])
        if _sd:
            sp.global_seed = _sd
    except Exception:
        pass
    # **花茎段**（docs/116）：预设里用 `flower_stem.<字段>` 前缀，
    # 避免与 geometry 的扁平键撞名（如 `bend_deg` / `count`）。
    _fs_ints = ("bearing_nodes", "bearing_branch_orders")
    _fs_bools = ("enabled", "bear_capitulum")
    for key, val in list(qs.items()):
        if not key.startswith("flower_stem."):
            continue
        name = key.split(".", 1)[1]
        if not hasattr(sp.flower_stem, name):
            continue
        if name in _fs_bools:
            setattr(sp.flower_stem, name,
                    str(val[0]).lower() in ("1", "true", "yes", "on"))
        elif name in _fs_ints:
            try:
                setattr(sp.flower_stem, name, tuple(int(x) for x in val))
            except Exception:
                pass
        elif name == "bearing_mode":
            if str(val[0]) in FLOWER_BEARING_MODES:
                setattr(sp.flower_stem, name, str(val[0]))
        else:
            try:
                setattr(sp.flower_stem, name, float(val[0]))
            except Exception:
                pass
    # 布尔参数（culm / is_pith_solid / lignified …）：不走 min/max 滑条
    for key in bools:
        if key not in qs:
            continue
        val = str(qs[key][0]).lower() in ("1", "true", "yes", "on")
        if hasattr(sp, key):
            setattr(sp, key, val)
        else:
            for mod in ("surface", "color", "material", "assembly"):
                tgt = getattr(sp, mod, None)
                if tgt is not None and hasattr(tgt, key):
                    setattr(tgt, key, val)
                    break
    # **种子化缺省值**（docs/122 §4）：preset 没写的连续参数，
    # 按 seed 在合法区间内围绕默认取值 ⇒ 不再"全是默认值"。
    from engine.plant.seeded_defaults import apply_seeded_variation
    _jitter_sp = True
    # **顶端色默认继承茎身色**（2026-11-05 振东：茎顶一圈颜色不一致）
    #   引擎按 u 渐变到 apex 色；preset 没显式写 ⇒ 用数据层默认的暗绿
    #   ⇒ 茎尖一圈变色（视觉上像"另一个部位的零件"）。preset 写了就尊重 preset。
    if not any(k in qs for k in ("apex_hue", "apex_saturation", "apex_lightness")):
        try:
            sp.color.apex_hue = float(sp.color.base_hue)
            sp.color.apex_saturation = float(sp.color.base_saturation)
            sp.color.apex_lightness = float(sp.color.base_lightness)
        except Exception:
            pass
    # **把 preset 的 seed 接到茎的 RNG**（结构随机性的总开关）：
    # 茎的分支 RNG = sub_rng(sp.global_seed, "stem.branching")，
    # 而 global_seed 默认 0 ⇒ **任何 seed 下枝形完全相同**（实测）。
    # ⇒ preset 未显式写 global_seed 时，用 preset 的 seed。
    if "global_seed" not in qs and _rnd_on:
        try:
            _sd = int(qs.get("seed", ["0"])[0])
            if _sd:
                sp.global_seed = _sd
        except Exception:
            pass
    _apply_section(sp, qs)
    # ⚠ 抖动必须最后跑：_apply_section 会把 preset 值搬回来覆盖抖动（2026-11-25 实测）
    apply_seeded_variation(sp, qs, "stem")
    return sp



# ============================================================
# DP-12 叶（Leaf）
# ============================================================
from engine.leaf.params import (LEAF_OUTLINES, LEAF_MARGINS, LEAF_VENATIONS,
                                 LEAF_ARRANGEMENTS, LEAF_LAMINA_TYPES,
                                 LOBE_TYPES, APEX_SHAPES, BASE_SHAPES,
                                 LeafParams)

LEAF_PARAM_META = [
    ("geometry", "ref_length_mm",        5.0, 2000.0, 5.0,   "标尺 ref_length (mm)"),
    # 2026-11-08：上限 8 → 20（schema maximum 与叶构建器都是 20；8 太窄会让禾草类叶宽失真。
    # 禾草/莎草的长宽比 30–80 用「短叶」策略实现：叶长 120–150mm × lwr 20 ⇒ 叶宽 6–7.5mm）
    ("geometry", "length_width_ratio",   0.1, 20.0, 0.05,   "长宽比"),
    ("geometry", "widest_point",         0.05, 0.95, 0.01,  "最宽处位置 (0基→1尖)"),
    ("geometry", "petiole_length",       0.0, 5.0, 0.01,    "叶柄长 (×ref_length)"),  # 2026-11-07：对齐 schema 上限 5（荷叶柄/叶长 2.5–5）
    ("geometry", "petiole_ratio",        0.0, 1.0, 0.01,    "叶柄插入叶片比"),
    ("geometry", "petiole_diameter",     0.001, 0.05, 0.001, "叶柄直径 (×ref_length)"),
    ("geometry", "phyllotaxy_angle_deg", 0.0, 360.0, 0.5,   "叶序角 (°)"),
    ("geometry", "internode_length",     0.01, 1.0, 0.01,   "节间长 (×ref_length)"),
    ("geometry", "leaf_angle_deg",       0.0, 180.0, 1.0,   "叶与茎夹角 (°)"),
    ("geometry", "leaf_thickness",       0.0005, 0.02, 0.0005,"叶厚 (×ref_length)"),
    ("geometry", "lobe_depth",           0.0, 0.9, 0.01,     "裂深 (深入局部半宽比)"),
    ("geometry", "lobe_count",           0, 24, 1,           "裂片数"),
    ("geometry", "leaflet_count",        1, 40, 1,           "小叶数 (复叶)"),
    ("geometry", "leaflet_size",    0.05, 1.0, 0.01,          "小叶长 ÷ 叶轴长 (蕨类短/棕榈长)"),
    ("assembly", "curvature_deg",  -120.0, 120.0, 1.0,        "整体拱垂角 (正=下垂, 蕨/棕榈/禾草)"),
    ("assembly", "curl_radius_ratio", 0.0, 0.9, 0.01,         "叶尖卷曲半径 (×叶长, 0=关)"),
    ("assembly", "curl_turns",     -2.5, 2.5, 0.05,            "叶尖卷曲圈数 (+正面卷 / −背面翻)"),
    ("assembly", "curl_start_ratio", 0.0, 0.9, 0.01,           "起卷位置 (叶长占比)"),
    ("assembly", "curl_gap_ratio",  0.0, 1.0, 0.05,            "卷曲圈间隙 (×叶厚)"),
    ("geometry", "asymmetry_amount",     0.0, 1.0, 0.01,     "不对称量"),
    ("geometry", "rachis_length",        0.0, 1.0, 0.01,     "叶轴长 (复叶)"),
    ("geometry", "stipule_length",       0.0, 0.5, 0.005,    "托叶长 (×ref_length)"),
    ("geometry", "stipule_width",        0.0, 0.5, 0.005,    "托叶宽 (×ref_length)"),
    ("geometry", "stipule_direction",    0.0, 90.0, 1.0,     "托叶张角 (°)"),
    ("margin", "margin_depth",           0.0, 0.3, 0.005,    "叶缘起伏幅度"),
    ("margin", "margin_frequency",       1.0, 60.0, 1.0,     "叶缘起伏周期数"),
    ("margin", "margin_irregularity",    0.0, 1.0, 0.01,     "叶缘不规则度"),
    ("margin", "margin_curl_angle_deg",  -90.0, 90.0, 1.0,   "叶缘卷曲角 (°)"),
    ("venation", "secondary_vein_count", 0, 30, 1,           "单侧侧脉数"),
    ("venation", "secondary_vein_angle_deg", 5.0, 80.0, 1.0, "侧脉分叉角 (°)"),
    ("venation", "reticulation_density",  0.0, 1.0, 0.01,     "细网脉密度"),
    ("venation", "vein_width",           0.0, 0.1, 0.001,    "脉宽 (×ref_length)"),
    ("venation", "vein_opacity",         0.0, 1.0, 0.01,     "脉不透明度"),
    ("venation", "vein_bump_strength",   0.0, 1.0, 0.01,     "脉凸起强度"),
    ("venation", "vein_color_delta",     -1.0, 1.0, 0.01,    "脉色明度偏移"),
    ("surface", "pubescence_density",    0.0, 1.0, 0.01,     "毛层密度"),
    ("surface", "pubescence_length",     0.0, 0.1, 0.001,    "毛长 (×ref_length)"),
    ("surface", "micro_noise_frequency", 1.0, 200.0, 1.0,    "微噪声频率"),
    ("surface", "micro_noise_amplitude", 0.0, 0.05, 0.001,   "微噪声幅度"),
    ("color", "base_hue",                0.0, 360.0, 1.0,    "基部色相 (°)"),
    ("color", "base_saturation",         0.0, 1.0, 0.01,     "基部饱和度"),
    ("color", "base_lightness",          0.0, 1.0, 0.01,     "基部明度"),
    ("color", "apex_hue",                0.0, 360.0, 1.0,    "先端色相 (°)"),
    ("color", "apex_saturation",         0.0, 1.0, 0.01,     "先端饱和度"),
    ("color", "apex_lightness",          0.0, 1.0, 0.01,     "先端明度"),
    ("color", "gradient_strength",       0.0, 1.0, 0.01,     "方向梯度强度"),
    ("color", "base_blotch_strength",    0.0, 1.0, 0.01,     "基部斑驳强度"),
    ("color", "variation_noise_strength",0.0, 1.0, 0.01,     "低频斑驳强度"),
    # 逐叶颜色抖动（2026-12-01 振东："网页端要有开关和可调的地方"）
    # 这两条是**整片叶**的色相/明度偏移（不是叶内渐变），值在 `_tint_part` 里乘进顶点色：
    #   色相 σ：0.06 ≈ ±22°（1σ）；明度 σ：0.11 ≈ ±11%
    ("color", "hue_jitter",              0.0, 0.25, 0.005,   "逐叶色相抖动 σ (0.06≈±22°)"),
    ("color", "value_jitter",            0.0, 0.50, 0.01,    "逐叶明度抖动 σ (0.11≈±11%)"),
    ("material", "roughness",            0.0, 1.0, 0.01,     "粗糙度"),
    ("material", "gloss_strength",       0.0, 1.0, 0.01,     "光泽强度"),
    ("material", "clearcoat",            0.0, 1.0, 0.01,     "清漆层"),
    ("material", "sss_strength",         0.0, 1.0, 0.01,     "次表面散射"),
    ("material", "translucency",         0.0, 1.0, 0.01,     "透光性"),
    ("material", "normal_strength",      0.0, 2.0, 0.01,     "法线强度"),
    ("material", "velvet_sheen",         0.0, 1.0, 0.01,     "绒光"),
    ("material", "anisotropy",           0.0, 1.0, 0.01,     "各向异性"),
    ("assembly", "count",                1, 12, 1,           "单节叶数"),
    ("assembly", "radial_start_deg",     0.0, 360.0, 1.0,    "起始方位角 (°)"),
    ("assembly", "radial_step_deg",      0.0, 360.0, 1.0,    "径向步进 (°)"),
    ("assembly", "radial_jitter_deg",    0.0, 45.0, 0.5,     "方位抖动 (°)"),
    ("assembly", "tilt_deg",              0.0, 180.0, 1.0,    "张开角 (°)"),
    ("assembly", "tilt_jitter_deg",      0.0, 30.0, 0.5,     "张开角抖动 (°)"),
    ("assembly", "scale",                0.05, 2.0, 0.01,    "缩放"),
    ("assembly", "scale_jitter",         0.0, 1.0, 0.01,     "缩放抖动"),
    ("assembly", "roll_jitter_deg",      0.0, 90.0, 0.5,      "绕叶轴自转抖动 (°)"),
    ("assembly", "phase",                0.0, 360.0, 1.0,    "相位 (°)"),
    # —— 低模片状（docs/216）：只在 blade 模态显示，值域与 schemas/leaf.schema.json 一致
    ("geometry", "lowpoly_fold_deg", -45.0, 45.0, 0.5, "低模·横向V折角 (°)"),
    ("geometry", "lowpoly_curl_ratio", -0.5, 0.5, 0.01, "低模·端部下卷 (×叶长)"),
    ("geometry", "lowpoly_cup_ratio", -1.5, 1.5, 0.01, "低模·横向杯形 (×半宽)"),
    ("geometry", "lowpoly_twist_deg", -30.0, 30.0, 0.5, "低模·绕轴扭转 (°)"),
    ("geometry", "lowpoly_nu", 0.0, 12.0, 1.0, "低模·横向顶点数 (0=按档)"),
    ("geometry", "lowpoly_nv", 0.0, 12.0, 1.0, "低模·长轴顶点数 (0=按档)"),
]

def _enum_values(name):
    """词表值集合（P2 唯一词表源：schemas/enums/<name>.json）。"""
    return tuple(_enum_read(name)[0])


def _enum_read(name):
    """返回 (值集合, {值: 中文标签})。

    标签直接取词表里的 `label_cn`（`docs/00` 规定的唯一来源），
    不用前端/服务端手维护的字典 —— 手维护的字典必然漏。
    """
    import json as _json
    p = ROOT / "schemas/enums" / (name + ".json")
    try:
        d = _json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return (), {}
    vals = d.get("values") or d.get("enum") or []
    out, labels = [], {}
    for v in vals:
        if isinstance(v, dict):
            val = v.get("value")
            cn = v.get("label_cn") or v.get("label") or val
            if val:
                out.append(val)
                labels[val] = cn
        else:
            out.append(v)
            labels[v] = cn
    return tuple(x for x in out if x), labels


def _labels_for(name, fallback=None):
    _, lb = _enum_read(name)
    if fallback:
        lb = dict(lb)
        lb.update(fallback)
    return lb


LEAF_SYMMETRIES = _enum_values("symmetry") or ("symmetric", "asymmetric", "oblique_base")
LEAF_LOBE_PATTERNS = _enum_values("lobe_pattern") or ("opposite", "alternate", "pinnatifid", "decurrent", "palmatifid")
LEAF_SURFACES = _enum_values("leaf_surface") or ("glabrous", "pubescent", "glaucous", "rugose", "plicate", "punctate")
SURFACE_QUALITIES = _enum_values("surface_quality") or ("smooth", "waxy", "velvety", "wrinkled", "frosted")
TRICHOME_TYPES = _enum_values("trichome_type") or ("none", "glandular", "stellate", "simple", "branched")

LEAF_BOOL_META = [
    # 逐叶颜色抖动的**总开关**（2026-12-01）：关掉 = 每片叶同一个色；
    # 开着时强度由上面两条 σ 决定（σ 都是 0 时也等价于关）。
    ("spur_jitter_enable", "逐叶颜色抖动（总开关）"),
]

LEAF_ENUM_META = [
    ("geometry", "outline_shape", "叶形", list(LEAF_OUTLINES)),
    ("geometry", "apex", "叶尖", list(APEX_SHAPES)),
    ("geometry", "base", "叶基", list(BASE_SHAPES)),
    ("geometry", "symmetry", "对称性", list(LEAF_SYMMETRIES)),
    ("geometry", "lamina_type", "叶型", list(LEAF_LAMINA_TYPES)),
    ("geometry", "leaf_arrangement", "叶序", list(LEAF_ARRANGEMENTS)),
    ("geometry", "lobe_pattern", "裂片排列", list(LEAF_LOBE_PATTERNS)),
    ("geometry", "lobe_type", "裂型", list(LOBE_TYPES)),
    ("margin", "margin_type", "叶缘", list(LEAF_MARGINS)),
    ("venation", "venation", "脉序", list(LEAF_VENATIONS)),
    ("surface", "leaf_surface", "叶面", list(LEAF_SURFACES)),
    ("surface", "surface_quality", "表面质感", list(SURFACE_QUALITIES)),
    ("surface", "trichome_type", "毛被类型", list(TRICHOME_TYPES)),
    ("geometry", "lowpoly_topology", "低模拓扑档", ["grid12", "grid20", "disk"]),
    ("geometry", "lowpoly_blade_surface", "blade 材质口径", ["color", "card"]),
]

# 每个枚举的中文标签：取自词表自带的 label_cn（唯一词表源）
_LEAF_ENUM_LABEL_SRC = {
    "outline_shape": "leaf_outline", "apex": "apex", "base": "base",
    "symmetry": "symmetry", "lamina_type": "leaf_lamina",
    "leaf_arrangement": "leaf_arrangement", "lobe_pattern": "lobe_pattern",
    "lobe_type": "lobe_type", "margin_type": "leaf_margin",
    "venation": "leaf_venation", "leaf_surface": "leaf_surface",
    "surface_quality": "surface_quality", "trichome_type": "trichome_type",
}
LEAF_ENUM_LABELS = {
    "lowpoly_topology": {"grid12": "grid12 · 12 三角",
                        "grid20": "grid20 · 24 三角",
                        "disk": "旧圆盘 · 80 三角"},
    **{k: _labels_for(v, LABELS) for k, v in _LEAF_ENUM_LABEL_SRC.items()}}


def _load_preset(qs: dict) -> dict:
    """加载 presets/<name>.json，返回合并后的 query（query 中显式给出的键优先）。"""
    name = (qs.get("preset") or [None])[0]
    if not name:
        return qs
    # 工作台临时场景：preset 键直接给绝对路径（--preset-json 落 /tmp）
    if os.path.isabs(str(name)) and os.path.exists(str(name)):
        pth = Path(str(name))
    else:
        pth = ROOT / "presets" / (str(name) + ".json")
    if not pth.exists():
        raise FileNotFoundError("preset 不存在: %s" % pth)
    cfg = json.load(io.open(pth, encoding="utf-8"))
    merged = {k: list(v) if isinstance(v, (list, tuple)) else [v]
              for k, v in cfg.items() if not str(k).startswith("_")}
    merged.pop("species_hint", None)
    # 预设的分区：stem / leaf / flower / inflorescence / organ
    # **花专属键只认 flower 段**（2026-12-01）：leaf 段里也常写一条 `base_color_hsl`
    # （叶自己的基色，引擎其实只读 `color.base_hue`，这条是死数据），压平时它先到
    # ⇒ 把花花的颜色顶掉（bingdi：花 350,… 被子叶 110,… 覆盖 ⇒ 整朵花开成叶绿）。
    _FLOWER_ONLY = ("base_color_hsl", "throat_color_hsl", "pigment_class",
                    "pigment_pattern", "sheen_distribution")
    for sec in ("stem", "leaf", "flower", "inflorescence", "organ", "capitulum"):
        for k, v in (cfg.get(sec) or {}).items():
            if k in _FLOWER_ONLY and sec != "flower":
                continue
            merged.setdefault(k, [v])
    for k, v in qs.items():
        merged[k] = v           # 显式 query 覆盖 preset
    # ⚠ **分区必须原样保留**：stem 与 leaf 有大量**同名键**
    #（`ref_length_mm` / `count` / `scale` / `tilt_deg` …），压平后只能保留一个值
    #（原实现用 setdefault → 先到的 stem 赢，leaf 的值被静默丢弃）。
    # 实测后果：薰衣草叶 ref_length_mm=45 被丢 → 用了茎的 600 → 叶子长 13 倍。
    merged["__sections__"] = cfg
    merged["__query_keys__"] = set(qs.keys())
    return merged


def _organ_qs(qs: dict, section: str) -> dict:
    """取某个器官分区的参数视图（分区值优先，但 query 显式给出的键最高优先）。"""
    out = dict(qs)
    sec = (qs.get("__sections__") or {}).get(section) or {}
    qkeys = qs.get("__query_keys__") or set()
    for k, v in sec.items():
        if k in qkeys:
            continue
        out[k] = list(v) if isinstance(v, (list, tuple)) else [v]
    return out


def _sec_flat(qs: dict, section: str) -> dict:
    """**平铺 + 分区前缀合并**：前缀键去前缀后覆盖同名平铺键，其余平铺键保留。

    与 `_section_qs` 的区别：那个只给「本分区」的参数集合（预设分区 + 前缀查询），
    会丢掉其它分区的平铺键；花朵层（`/api/flower`）既要吃花瓣层的平铺参数
    （`auxin_peak_pos` 等），又要吃 `flower.*` 前缀——所以用这个合并视图。
    """
    pre = section + "."
    # 只认**该层自己的参数白名单**：`flower.` 前缀下也可能带花瓣层的键
    # （`flower.pigment_pattern=throat`），无脑覆盖会把非法枚举灌进花瓣源参数 ⇒ 500。
    known = {n for n, _a, _b, _c, _d in FLOWER_PARAM_META}
    known |= {n for n, _a, _b in FLOWER_ENUM_META}
    known |= {n for n, _a in FLOWER_BOOL_META}
    known |= {"symmetry_lock"}
    out = dict(qs)
    for k, v in qs.items():
        if k.startswith(pre) and k[len(pre):] in known:
            out[k[len(pre):]] = v
    return out


def _section_qs(qs: dict, section: str) -> dict:
    """某个分区的参数视图 = preset 分区值 + **带分区前缀的 query 值**（最高优先）。

    为什么需要前缀：stem 与 leaf 有大量**同名键**（`count` / `ref_length_mm` /
    `scale` / `tilt_deg` …）。web 端把各模块的滑杆拍平成一个 query ⇒ 同名键互相覆盖
    （实测：郁金香 leaf.count=3 被 stem.count=1 顶掉 ⇒ web 里只长 1 片叶）。
    前缀（`stem.count` / `leaf.count`）让同名键各归各家。
    """
    out = _organ_qs(qs, section)
    pre = section + "."
    for k, v in qs.items():
        if k.startswith(pre):
            out[k[len(pre):]] = v
    return out


def _apply_leaf(qs: dict):
    # 随机总开关（数据层默认 + 请求级 override）：关闭时 seed 不再驱动骨架 RNG
    _rnd_on = _RND_ENABLED()
    """按模块分发到 LeafParams（geometry 扁平 / 其余嵌套）。"""
    import dataclasses
    from engine.leaf.params import LeafParams
    lp = LeafParams()
    ints = {"lobe_count", "leaflet_count", "secondary_vein_count",
            "midrib_count", "count", "margin_frequency"}
    for mod, key, lo, hi, step, _lb in LEAF_PARAM_META:
        if key not in qs:
            continue
        try:
            v = max(lo, min(hi, float(qs[key][0])))
        except Exception:
            continue
        if key in ints:
            v = int(round(v))
        # `hue_jitter` / `value_jitter` 这类键**登记在 color 组**（用户要在「颜色」里找到），
        # 但 LeafParams 上是**扁平字段**（不在 lp.color 子对象里）⇒ 子对象没有就落回扁平。
        target = lp if mod == "geometry" else getattr(lp, mod)
        if not hasattr(target, key):
            target = lp
        setattr(target, key, v)
    for mod, key, _lb, choices in LEAF_ENUM_META:
        if key in qs and qs[key][0] in choices:
            target = lp if mod == "geometry" else getattr(lp, mod)
            if not hasattr(target, key):
                target = lp
            setattr(target, key, qs[key][0])
    # **低模片状（docs/216）**：四参数 + 拓扑 + 派生开关
    _LOW_NUM = ("lowpoly_fold_deg", "lowpoly_curl_ratio", "lowpoly_cup_ratio",
                "lowpoly_twist_deg", "lowpoly_nu", "lowpoly_nv")
    for _k in _LOW_NUM:
        if _k in qs:
            try:
                _v = float(qs[_k][0])
                setattr(lp, _k, int(round(_v)) if _k in
                        ("lowpoly_nu", "lowpoly_nv") else _v)
            except Exception:
                pass
    if "lowpoly_topology" in qs:
        _t = str(qs["lowpoly_topology"][0] or "").strip().lower()
        if _t in ("grid12", "grid20", "disk"):
            lp.lowpoly_topology = _t
    if "lowpoly_blade_surface" in qs:
        _s = str(qs["lowpoly_blade_surface"][0] or "").strip().lower()
        if _s in ("color", "card"):
            lp.lowpoly_blade_surface = _s
    # **历史口径回落**（docs/193 §2.10）：`leaf_lowpoly=1` 的既有 preset（acer/portulaca…）产物是
    # 80F 圆盘；数据层 lowpoly.topology 默认是 grid12（blade 的本体），不显式给拓扑时不能把
    # 低模叶静默换成 12 三角薄网格。显式 topology / blade 产线才走 grid。
    _llp_on = str((qs.get("leaf_lowpoly") or ["0"])[0] if isinstance(qs.get("leaf_lowpoly"), (list, tuple)) and qs.get("leaf_lowpoly") else (qs.get("leaf_lowpoly") or "0")).strip().lower()
    if (_llp_on in ("1", "true", "on", "yes") and "lowpoly_topology" not in qs
            and str(getattr(lp, "leaf_mode", "mesh")).strip().lower() != "blade"):
        lp.lowpoly_topology = "disk"
    for _k in ("lowpoly_derive", "lowpoly_single_sided"):
        if _k in qs:
            _v = str(qs[_k][0]).strip().lower()
            setattr(lp, _k, _v not in ("0", "false", "no", "off", ""))
    # **短枝抖动（docs/164）**：数值 + 布尔混排，单独读取（不进 LEAF_PARAM_META）
    _SPUR_NUM = ("spur_scale_jitter", "spur_scale_gradient", "spur_twist_jitter_deg",
                 "spur_pitch_jitter_deg", "spur_anchor_jitter_mm", "spur_anchor_radial_mm",
                 "spur_divergence_jitter_deg", "spur_internode_jitter_mm",
                 "hue_jitter", "value_jitter")
    for _k in _SPUR_NUM:
        if _k in qs:
            try:
                setattr(lp, _k, float(qs[_k][0]))
            except Exception:
                pass
    if "spur_jitter_enable" in qs:
        _v = str(qs["spur_jitter_enable"][0]).strip().lower()
        lp.spur_jitter_enable = _v not in ("0", "false", "no", "off", "")
    # **可选叶工作流（docs/159）**：`leaf_mode` / `quad_tex` / `quad_cross` 是非数值键，
    # 与 `flower_stem.*` 同风格单独读取（不污染 LEAF_PARAM_META 的数值表）
    try:
        _lm = str((qs.get("leaf_mode") or [""])[0] or "").strip().lower()
        if _lm in ("mesh", "quad", "blade"):
            lp.leaf_mode = _lm
        _qt = (qs.get("quad_tex") or [""])[0]
        if _qt:
            lp.quad_tex = str(_qt)
        if "quad_cross" in qs:
            _qc = str(qs["quad_cross"][0]).strip().lower()
            lp.quad_cross = _qc not in ("0", "false", "no", "off", "")
    except Exception:
        pass
    # **方片片数**（docs/159）：`quad_planes` 是 int 且不在 LEAF_PARAM_META 里 ⇒ 单独接线
    # （此前 preset 写了 quad_planes 但 engine 只吃 dataclass 默认值 1，静默失效）
    if "quad_planes" in qs:
        try:
            lp.quad_planes = int(round(max(1.0, min(3.0, float(qs["quad_planes"][0])))))
        except Exception:
            pass
    # 连续过渡（DP-12 §2.5）：blend_<dim>_to / blend_<dim>_t
    from engine.leaf.blend import can_blend
    blend = {}
    for dim in ("apex", "base", "margin", "venation"):
        to = qs.get("blend_%s_to" % dim, [None])[0]
        if not to:
            continue
        try:
            t = float(qs.get("blend_%s_t" % dim, ["0"])[0])
        except Exception:
            continue
        t = min(max(t, 0.0), 1.0)
        if t <= 0.0:
            continue
        blend[dim] = {"to": to, "t": t}
    lp.blend = blend
    # **种子化缺省值**（docs/122 §4）：preset 没写的连续参数，
    # 按 seed 在合法区间内围绕默认取值 ⇒ 不再"全是默认值"。
    from engine.plant.seeded_defaults import apply_seeded_variation
    apply_seeded_variation(lp, qs, "leaf")
    # **叶的 RNG 种子**：leaf.global_seed 默认写死在数据层(20261103)
    # ⇒ 换 preset.seed 叶片细节不变。preset 未显式写时，用 preset 的 seed。
    try:
        _sd = int(qs.get("seed", ["0"])[0]) if _rnd_on else 0
        if _sd:
            lp.global_seed = _sd
    except Exception:
        pass
    # **抖动增益**（seed 派生）：放大叶序抖动 ⇒ 换 seed 出不同枝形
    _g = _jitter_gain(qs)
    try:
        lp.assembly.tilt_jitter_deg = float(lp.assembly.tilt_jitter_deg) * _g
        lp.assembly.radial_jitter_deg = float(lp.assembly.radial_jitter_deg) * _g
    except Exception:
        pass
    return lp


def generate_leaf(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    """单叶（叶片 + 叶柄 + 托叶）。"""
    qs = _load_preset(qs)
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.petiole import build_petiole, build_stipules
    from engine.flower.organs import merge
    # **叶片层（L6）同一口径**：`_apply_leaf` 只认平铺键，而页面按分区发 `leaf.xxx`
    # ⇒ 滑杆全部失效；更糟的是 preset 摊平时 `ref_length_mm`/`count`/`scale`/`tilt_deg`
    # 这些 stem/leaf 同名键先到先得（stem 段在前），L6 拿到的其实是**茎**的值。
    # 走 `_section_qs(qs,"leaf")`：preset 的 leaf 分区 + 前缀 query（最高优先）。
    lp = _apply_leaf(_section_qs(qs, "leaf"))
    # **方片叶（quad）**：叶 tab 也要出 α-cutout 卡。
    #   旧实现只在整株装配里认 leaf_mode，叶 tab 永远建 3D 网格叶 ⇒ quad 预设的叶 tab
    #   既没有 UV 也不是卡形，按叶图渲染只会被 α 裁成空白（用户实测空白视口）。
    if str(getattr(lp, "leaf_mode", "mesh")).strip().lower() == "quad":
        from engine.leaf.quad import build_leaf_quad_from_params
        from engine.flower.organs import OrganMesh as _OMq
        lam_q = build_leaf_quad_from_params(lp)
        pet = _OMq(np.zeros((0, 3)), np.zeros((0, 3), np.int32),
                   np.zeros((0, 3)), np.zeros((0, 3)))   # 贴图自带叶柄，不叠 3D 叶柄
        m_q = _mesh_payload(lam_q, {"leaf_mode": "quad",
                                    "ref_length_mm": float(lp.ref_length_mm),
                                    "outline_shape": str(lp.outline_shape)})
        return m_q
    pet = build_petiole(lp)
    if str(getattr(lp, "leaf_mode", "mesh")).strip().lower() == "blade":
        # 低模片状（docs/216）：极简网格 + UV（α 卡承载轮廓/锯齿）
        from engine.flower.organs import OrganMesh as _OMb
        if str(getattr(lp, "lowpoly_topology", "")).strip().lower() == "disk":
            # 旧圆盘拓扑（49v/80f）：复用花瓣低模同一套极坐标扇面，保留 3D 叶柄
            _apply_leaf_normal_qs(qs)
            from engine.leaf.lowpoly import build_leaf_lowpoly
            lam = build_leaf_lowpoly(lp)
        else:
            from engine.leaf.blade import build_blade_leaf_mesh
            lam = build_blade_leaf_mesh(lp)
            pet = _OMb(np.zeros((0, 3)), np.zeros((0, 3), np.int32),
                       np.zeros((0, 3)), np.zeros((0, 3)))   # 卡自带叶柄，不叠 3D 叶柄
    elif _leaf_lowpoly_on(qs):
        _apply_leaf_normal_qs(qs)
        _topo_l = str(getattr(lp, "lowpoly_topology", "")).strip().lower()
        if _topo_l in ("grid12", "grid20"):
            # 薄网格档（12 / 24 三角）：轮廓与锯齿全靠叶 α 卡，坐标同高模叶（基部在原点）；
            # 3D 叶柄**保留**（这条产线是"把网格叶降成薄片"，不是卡自带叶柄的 quad/blade）
            from engine.leaf.blade import build_blade_leaf_mesh
            lam = build_blade_leaf_mesh(lp)
        else:
            from engine.leaf.lowpoly import build_leaf_lowpoly
            lam = build_leaf_lowpoly(lp)      # 圆盘低模（与花瓣同一拓扑 80F）
    else:
        lam = build_leaf_lamina(lp)
    # **接合**：叶片原点 = 叶柄-叶片连接处（docs/00 §2.2），
    # 必须平移到叶柄的 leaf_base_point；否则叶柄 y∈[0,L] 会整段埋进叶片 y∈[0,30]。
    base = np.asarray(getattr(pet, "leaf_base_point", np.zeros(3)), np.float64)
    # ⚠ 顺序：盾形叶必须先**绕自身中心旋转**再平移（先平移后旋转会把叶片甩到 1m 外）
    # 盾形叶（peltate，荷叶）：叶柄**垂直**于叶片、接在叶片**下表面中心**。
    # 做法：叶片绕 X 轴 −90°（叶面法线 +Z → 叶柄轴 +Y），再把叶心放到叶柄顶端；
    # 叶柄保持沿 +Y（装配层约定：原点=叶柄基部、+Y=叶柄生长方向），不旋转叶柄。
    # ⚠ 旧实现对**叶柄**做旋转 + 把 base 归零 ⇒ 叶柄从叶心向下垂、叶面却留在叶柄**基部**，
    #    等于叶片长在茎上（不是荷叶）；且叶柄与叶面共面（不垂直）。
    from engine.mesh import lod as _lod
    pet = _lod.apply_to(pet)
    lam = _lod.apply_to(lam)
    from engine.leaf.params import resolve_leaf_outline
    if resolve_leaf_outline(str(lp.outline_shape)).get("base_override") == "peltate" or str(lp.base) == "peltate":
        # 叶面法线 +Z → +Y（叶柄轴）；叶片平面转为水平
        Rx = np.array([[1.0, 0.0, 0.0],
                       [0.0, 0.0, 1.0],
                       [0.0, -1.0, 0.0]])
        lam.positions = lam.positions @ Rx.T
        if getattr(lam, "normals", None) is not None and len(lam.normals):
            lam.normals = lam.normals @ Rx.T
        lam.positions = lam.positions + base      # 叶心 = 叶柄顶端
    else:
        lam.positions = lam.positions + base
    parts = [lam]
    if pet.n_verts:
        parts.append(pet)
    stp = build_stipules(lp)
    stp = _lod.apply_to(stp)
    if stp.n_verts:
        parts.append(stp)
    m = merge(parts)
    m = _organ_decimate(qs, "decimate_leaf", m)     # 叶独立减面（不继承茎/花）
    m.kind = "lamina"          # 柄/托叶/叶身同一叶材质组，不落入 stem
    if _lod.get_ratio() < 0.999:
        m._lod_applied = True
    from engine.leaf.blend import can_blend, resolve_blend
    bspec = resolve_blend(lp.blend)
    blind = {d: {"to": v["to"], "t": v["t"],
                 "ok": bool(can_blend(d, getattr(lp, d) if d in ("apex", "base")
                                      else getattr(getattr(lp, d), d if d != "margin" else "margin_type"),
                                      v["to"]))}
             for d, v in bspec.items()}
    return _mesh_payload(m, {"ref_length_mm": lp.ref_length_mm,
                             "petiole_length_mm": float(getattr(pet, "petiole_length_mm", 0.0)),
                             "petiole_base_y": base[1],
                             "blend": blind})


def _leaf_frame(insertion_axis, leaf_axis):
    """叶的装配标架：局部 +Y = 叶柄方向，+Z = 叶面法线。

    **双向量对齐**（不是一个旋转轴）：先定 +Y，再用 +Z 在垂直于 +Y 的平面内定向，
    最后 +X = Y × Z。只对齐一个轴会丢掉「叶往哪边长」的��息。
    """
    y = np.asarray(insertion_axis, np.float64)
    n = np.linalg.norm(y)
    y = y / n if n > 1e-12 else np.array([0.0, 1.0, 0.0])
    z = np.asarray(leaf_axis, np.float64)
    z = z - y * float(np.dot(z, y))
    nz = np.linalg.norm(z)
    z = z / nz if nz > 1e-12 else np.array([0.0, 0.0, 1.0])
    x = np.cross(y, z)
    nx = np.linalg.norm(x)
    x = x / nx if nx > 1e-12 else np.array([1.0, 0.0, 0.0])
    return np.stack([x, y, z], axis=1)      # 列 = 局部轴在世界坐标中的像


def _flower_stem_segment(station, sp, fs, stem_mesh, head_radius_mm=0.0):
    """在**着生站**上长一段花茎段（docs/116）。

    返回 `(mesh, tip_point, tip_tangent, bend_dir)`；`tip_tangent` 决定花盘朝向。
    半径 = 站上的**主茎局部半径** × `diameter_ratio_base/tip`
    ⇒ 花茎段与主茎**共用半径基准**，不会各长各的。
    """
    import numpy as _np
    from engine.stem.flowerstem import build_flower_stem, flower_stem_frame
    # 颜色：取主茎网格上最靠近着生点的顶点色（保证同株同色）
    col = (0.2, 0.45, 0.18)
    try:
        P = _np.asarray(stem_mesh.positions, _np.float64).reshape(-1, 3)
        A = _np.asarray(stem_mesh.albedo, _np.float64).reshape(-1, 3)
        base = _np.asarray(station.get("position", (0, 0, 0)), _np.float64)
        i = int(_np.argmin(((P - base[None, :]) ** 2).sum(axis=1)))
        col = tuple(float(x) for x in A[i])
    except Exception:
        pass
    # **花托外沿总是比茎粗**（向日葵 86 mm 花托 vs 25 mm 茎）⇒ 不膨大、不喇叭，
    # 花托**直接覆在茎尖上**（轴心重合、法向一致，见 docs/116）。只有花托比茎
    # **细**时（微型头）才需要一段收细的过渡环。
    from engine.stem.flowerstem import flower_stem_frame
    L = float(fs.length_ratio) * float(sp.ref_length_mm)
    r0 = float(station["radius"])
    r1 = float(head_radius_mm) if float(head_radius_mm) > 0 else r0
    if r1 >= r0:
        _d1, _d2, _t0 = flower_stem_frame(station, fs)
        return None, np.asarray(station["position"], np.float64), np.asarray(
            station["tangent"], np.float64)
    p0 = copy_module = __import__("copy").deepcopy(fs)
    p0.bend_deg = 0.0                     # 过渡环走直线（弯曲已在茎轴线里）
    mesh, tip, tan = build_flower_stem(station, p0, L, r0, r1, col)
    return mesh, tip, tan


def _place_mesh(mesh, R, t, scale=1.0):
    """就地变换网格的位置与法线。"""
    if mesh.n_verts == 0:
        return mesh
    sc = float(scale)
    mesh.positions = (mesh.positions * sc) @ R.T + np.asarray(t, np.float64)
    if getattr(mesh, "normals", None) is not None and len(mesh.normals):
        mesh.normals = mesh.normals @ R.T
        ln = np.linalg.norm(mesh.normals, axis=1, keepdims=True)
        mesh.normals = mesh.normals / np.maximum(ln, 1e-12)
    return mesh


def _roll_local(R, axis_local, deg):
    """在已对齐的装配标架 R 上，绕**局部**轴（默认局部 +Y，器官长轴）自转 deg 度。

    旋转只作用于器官几何自身，着生点 t 不变（局部原点缩放/自转后再平移），
    因此花柄与花、叶柄与叶的连接保持原位，不会脱柄。
    """
    th = np.deg2rad(float(deg))
    if abs(th) < 1e-12:
        return R
    ax = np.asarray(axis_local, np.float64)
    ax = ax / max(float(np.linalg.norm(ax)), 1e-12)
    c, s = np.cos(th), np.sin(th)
    x, y, z = ax
    K = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    Rl = np.eye(3) + s * K + (1.0 - c) * (K @ K)
    return R @ Rl


# ---- 花序网格缓存（整株复用花序 tab 已建好的那份，**不重新生成**）----
# 用户定则（2026-11-05）：「从花序组装 tab 切换到整株，不应该重新生成花序，
# 应该克隆或者就是用之前的那���就行」⇒ 两条路径共用**一份**网格，命中即克隆。
# ---- **分层模型链**（docs/139）：petal → flower → infl → plant ----
# 每一级的几何都来自**下一级缓存里的那一份**（克隆）⇒
# 切 tab 不重新生成，各层几何天然一致。
# 缓存本体在引擎里（engine/flower/cache.py），这里只是取用 + 计数。
from engine.flower.cache import (petal_cache, solve_cache, flower_cache,   # noqa: E402
                                  infl_cache, plant_cache)
_INFL_CACHE = infl_cache          # 花序级（引擎那一份）
_INFL_CACHE_MAX = 12
_INFL_CACHE_HITS = 0      # 命中次数（整株复用花序 tab 的网格 ⇒ 命中）


def _cache_fingerprint(*objs) -> str:
    """参数指纹（有效参数 ⇒ 键）。同一组有效值 ⇒ 同一个网格。"""
    import hashlib
    import json
    parts = []
    for o in objs:
        if hasattr(o, "__dataclass_fields__"):
            d = {k: getattr(o, k) for k in sorted(o.__dataclass_fields__)}
        elif hasattr(o, "__dict__"):
            d = {k: v for k, v in sorted(o.__dict__.items())
                 if not k.startswith("__")}
        else:
            d = {"v": str(o)}
        parts.append(json.dumps(d, default=str, sort_keys=True))
    return hashlib.md5("|".join(parts).encode("utf-8", "replace")).hexdigest()


def _station_at_s(spine, s_mm: float):
    """在脊柱上按**弧长**取站点（线性插值）。

    花序 zone 的语义是「占主茎顶部 consumes 那一段」，所以花序的摆放点必须是
    `s = H - consumes`，不是茎顶。茎到哪儿花就长到哪儿，不为花加长茎。
    """
    import numpy as _np
    pts = [_np.asarray(k["position"], _np.float64).reshape(3) for k in spine]
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + float(_np.linalg.norm(pts[i] - pts[i - 1])))
    total = cum[-1]
    s = max(0.0, min(float(s_mm), total))
    i = int(_np.searchsorted(cum, s))
    if i <= 0:
        i = 1
    if i >= len(pts):
        i = len(pts) - 1
    t = (s - cum[i - 1]) / max(cum[i] - cum[i - 1], 1e-9)
    out = {}
    for key in ("position", "tangent", "U", "V"):
        a = _np.asarray(spine[i - 1].get(key), _np.float64).reshape(3)
        b = _np.asarray(spine[i].get(key), _np.float64).reshape(3)
        out[key] = a + (b - a) * t
    out["radius"] = float(spine[i - 1].get("radius", 0.0)) * (1 - t) + \
        float(spine[i].get("radius", 0.0)) * t
    out["s_mm"] = s
    out["total_mm"] = total
    return out


def _build_inflorescence_template(qs: dict, preview_spine: bool = False, sp_override=None):
    """构造**一个**花序模板（整株里克隆用）。

    DP-13 装配层：整株里每个花序的参数相同 → 只生成一次，其余 clone + 变换
    （同叶的优化策略，见 docs/99 §2.4.11）。
    """
    from engine.flower.full import build_full_flower   # noqa: F811
    from engine.flower.organs import clone_mesh
    # ⚠ **一律走分区视图**（`_section_qs`）：花序 tab 发平铺键、整株 tab 发
    #   `flower.` / `inflorescence.` 前缀键 ⇒ 两条路径解析出的**有效值必须相同**。
    #   （此前：花序 tab 走平铺、整株 tab 走分区 ⇒ 同一朵花在整株里被拉长变形。）
    _q_flower = _section_qs(qs, "flower")
    # ⚠ **链上统一参数**（docs/139）：与花瓣/花朵/整株**同一份** s/fp/op/ip
    #   ⇒ 缓存键一致 ⇒ 花序里的花 = 花朵 tab 那一份的克隆（命中复用）。
    s, fp, op, ip = _chain_ctx(qs)
    # **L2 单器官预览**：continuum 的轴由整株里的茎延拓造，单看花序时没有那根管
    # ⇒ 预览态允许它画一根同剖面的细脊（否则花整簇悬空）。整株路径不开。
    if preview_spine and str(getattr(ip, "axis_body", "") or "").strip().lower() == "continuum":
        import copy as _cpi
        ip = _cpi.copy(ip)
        ip.preview_spine = True
    # **舌状花独立色通道**（docs/114 A2）：preset 用 `ray_color_hsl`，
    # 不用 `base_color_hsl` —— 后者会被贴图互校验门禁按"默认花色"核对
    # （默认 pigment_class=anthocyanin ⇒ 色相锁定），黄/白舌片会被误判。
    if "ray_color_hsl" in qs:
        try:
            _parts = [float(x) for x in str(qs["ray_color_hsl"][0]).split(",")]
            if len(_parts) == 3:
                s.base_color_hsl = (_parts[0], _parts[1], _parts[2])
        except Exception:
            pass
    # **花瓣独立长宽比**（引擎路径也要接，否则花瓣宽度继承叶的比例）
    # ⇒ s/fp/op/ip 已由 `_chain_ctx` 统一给出（分辨率同策略）。
    # 整株视图中花很小 → 降分辨率；但**单花顶生**（郁金香/百合这类）
    # 花是主视觉，不该降配，也不该把花被片数截断（郁金香 6 枚被截成 5 枚会出错）。
    # 分辨率已由 `_chain_ctx` 统一（链上唯一事实源）⇒ 四级模型逐位一致
    cache = {}

    # **quad 工作流**：序模板内每朵花 = 一张花 α 卡（与装配层逐朵路径同一模板），
    # 不建实体低模花；否则 terminal 多花序整簇克隆会把实体花 × 花数 × 序数放大爆面。
    _quad_tpl = None
    if _plant_flower_workflow(qs) == "quad":
        from engine.leaf.quad import build_flower_quad as _bfq, load_tex_meta as _ltm
        _qtex = str(qs.get("flower_quad_tex", [""])[0] or "")
        _qmeta = _ltm(_qtex) if _qtex else {}
        _qsize = float(qs.get("flower_quad_size_mm", [30])[0] or 30)
        _qcross = str(qs.get("flower_quad_cross", [""])[0] or "").strip().lower() not in ("0", "false", "no", "off", "")
        _quad_tpl = _bfq(_qsize, _qmeta.get("aspect_h_over_w", 1.0), tex=_qtex, cross=_qcross)

    def build_one(ped_len, with_pedicel):
        import copy as _cp
        if _quad_tpl is not None:
            return clone_mesh(_quad_tpl)
        key = (round(ped_len, 2), bool(with_pedicel))
        if key in cache:
            return cache[key]
        o = _cp.copy(op)
        # **花柄归属**（2026-11-30 修正）：此前一律 `show_pedicel=False`，理由是
        # 「柄是植株器官，由装配层长」——那条规则只对**逐 slot 装配**（`_assemble_plan_slots`）
        # 成立。整簇模板克隆这条路上，花序几何仍按 `ped` 把每朵花甩到 (dx,dy,dz)，
        # 却没有任何人给这朵花长柄 ⇒ 花悬在空气里（实测花到茎最近 35.8 单位）。
        # 所以：模板说 with_pedicel=True 就老老实实把柄造出来，长度用模板给的 ped_len。
        # **组织层永不自带梗**（2026-12-07）：模板只摆花的**位置**，
        # 连接件（花柄）由装配层按「一朵花一根」长；`with_pedicel` 仅为兼容旧调用保留。
        o.show_pedicel = False
        o.pedicel_length_mm = 0.0
        f = build_full_flower(s, fp, o)
        cache[key] = f
        return f

    # ---- docs/114 形态轴：盘花与舌状花各自的小花模板 ----
    from engine.geom.algo_registry import registry as _reg

    def _floret_builder(style, scale, radius_ratio, lobes, height_gain):
        """盘花：风格由词表 disc_floret_style 的 algorithm.params 决定。

        ⚠ **不给每枚盘花单独造花托**（show_receptacle=False）：
        旧实现每枚小花都带自己的小托 ⇒ 头状花序看起来像"刷子"（docs/105 §3）。
        """
        import copy as _cp
        p = _reg().params("disc_floret_style", style) if style else {}
        f = _cp.copy(fp)
        f.petal_count = int(p.get("petal_count", 5))
        f.opening_angle_deg = float(p.get("opening_deg", 18))
        f.whorls = 1
        f.symmetry_lock = True
        f.insertion_radius = 0.0
        sr = _cp.copy(s)
        sr.base_color_hsl = tuple(ip.disc_color_hsl)   # 盘花独立色（docs/105 F-03）
        if ip.disc_floret_size_mm > 0:
            sr.length_mm = float(ip.disc_floret_size_mm)
            sr.growth_anisotropy = float(np.clip(
                1.0 / max(float(p.get("width_ratio", 0.3)), 1e-3), 1.0, 6.0))
        o = _cp.copy(op)
        o.show_pedicel = False
        o.show_receptacle = False
        o.show_stamens = False
        o.show_pistil = False
        o.show_calyx = False      # 盘花无花萼
        return build_full_flower(sr, f, o)

    def _ray_builder(whorl_index, scale):
        """舌状花：一枚带状花被片（**直接用瓣片生成器**，不经花朵装配）。

        ⚠ 不能走 `build_full_flower`：花朵装配里 `opening_angle_deg` 会把花瓣
        绕 X 轴立起来（+Y → +Z），舌状花就变成一圈竖刺。
        瓣片生成器的局部 +Y = 舌片长轴，由 `radial_frame` 转成径向。
        """
        import copy as _cp
        from engine.morph.build import build_petal_mesh
        from engine.flower.organs import OrganMesh
        sr = _cp.copy(s)
        if ip.ray_floret_length_mm > 0:
            sr.length_mm = float(ip.ray_floret_length_mm)
            if ip.ray_floret_width_mm > 0:
                sr.growth_anisotropy = float(np.clip(
                    sr.length_mm / max(float(ip.ray_floret_width_mm), 1e-6),
                    1.0, 6.0))
        pm = build_petal_mesh(sr, single_sided=True)
        return OrganMesh(pm.positions, pm.faces, pm.normals, pm.albedo,
                         pm.rough, pm.trans, pm.sheen, pm.spec, pm.tint,
                         pm.thickness, kind="ligule")

    # ---- 缓存：命中即克隆（不重新生成）----
    # **必须把花瓣工作流指纹并进键**（docs/216 §11 踩坑 #1 的同类）：
    # 只按 fp/op/ip/s 的参数算键，high / lowpoly / blade 会共用同一条模板 ——
    # 先出圆盘低模，再切片状低模仍克隆旧网格（实测整株 53,949 三角一字不变）。
    try:
        from engine.flower.lowpoly import fingerprint as _lp_fp
        _lp_key = _lp_fp()
    except Exception:
        _lp_key = "na"
    # **花柄参数必须进缓存键**（2026-12-07 振东：柄长/粗细/下垂"都不起作用"）：
    # 这三项是整株级顶层键，不在任何 dataclass 里 ⇒ `_cache_fingerprint` 看不见，
    # 改滑杆仍命中同一条缓存网格（半径/长度/弯曲一字不变）。
    _ped_sig = "|".join(str(qs.get(_k)) for _k in (
        "flower_peduncle_mm", "flower_peduncle_radius_mm",
        "flower_peduncle_droop_deg", "flower_cluster_spread_mm")) \
        + "@col" + str(_STEM_SURF.get("COL"))
    _key = (str(_cache_fingerprint(fp, op, ip, s) or "") + "@" + str(_lp_key)
            + "@sp" + str(round(float(getattr(sp_override, "ref_length_mm", 0.0) or 0.0), 3))
            + "@ped" + _ped_sig)
    global _INFL_CACHE_HITS
    _hit = _INFL_CACHE.get(_key)
    if _hit is not None:
        _INFL_CACHE_HITS += 1
        return clone_mesh(_hit[0]), _hit[1]
    # docs/234 P2 · T19：几何改为**消费 FloralPlan**（规则层是布局唯一事实源）。
    # 未实现的类型必须炸出来，不许静默走旧分支当"降级近似"（D5）。
    _sp = None
    try:
        from engine.flower.inflorescence_plan import plan_inflorescence as _plan_inf
        _qp = _load_preset(qs) if ("preset" in qs and "__sections__" not in qs) else qs
        # ⚠ 必须与整株茎网格**同一份 sp**（含 _height_gain / open_tip 修改）：
        # 此前模板自己 _apply_stem 一份未修改的 sp ⇒ 花序脊柱与茎轴线不是同一条
        # 曲线（实测同 y 处 x 差 3.2mm）⇒ 花整体横偏出茎面，看着悬空。
        _sp = sp_override if sp_override is not None else _apply_stem(_section_qs(_qp, "stem"))
        # 整株级「团簇撒点半径」→ ip（section qs 里没有它，必须从整份 qs 取）
        _csq = _qp.get("flower_cluster_spread_mm")
        if _csq is not None:
            try:
                _csv = _csq[0] if isinstance(_csq, (list, tuple)) else _csq
                ip.cluster_spread_mm = max(0.0, min(20.0, float(_csv)))
            except Exception:
                pass
        _plan = _plan_inf(ip, sp=_sp)
    except NotImplementedError:
        raise
    except Exception:
        _plan = None
    # **每朵花一根低面数花柄**（2026-12-07 定则）：3 边三角截面、直梗 1 段
    # （6 面/根），颜色取茎干基色 ⇒ 整株里只有一套和茎同色的连接件。
    # 器官层 `build_pedicel` 是 24 边圆管（672 面/根），绝不能给花序用。
    _stem_hsl = None
    try:
        _spc = _sp if _sp is not None else (
            sp_override if sp_override is not None
            else _apply_stem(_section_qs(qs, "stem")))
        _stem_hsl = (float(_spc.color.base_hue), float(_spc.color.base_saturation),
                     float(_spc.color.base_lightness))
    except Exception:
        _stem_hsl = None
    _ped_r = 0.65
    try:
        _prq = qs.get("flower_peduncle_radius_mm")
        _prv = _prq[0] if isinstance(_prq, (list, tuple)) and _prq else _prq
        if _prv is not None:
            _ped_r = max(0.1, float(_prv))
    except Exception:
        pass

    # **下垂角**（2026-12-07 振东：原先模板路径根本没读它 ⇒ 滑杆无效）：
    # 显式给正角就用它；0/缺省 = 按柄长 + 花径自动解算（与簇装配同口径）。
    _ped_droop = None
    _flower_mm = 30.0
    try:
        _dq = qs.get("flower_peduncle_droop_deg")
        _dv = _dq[0] if isinstance(_dq, (list, tuple)) and _dq else _dq
        if _dv is not None and float(_dv) > 1e-6:
            _ped_droop = float(_dv)
    except Exception:
        _ped_droop = None
    try:
        _fq2 = qs.get("flower_quad_size_mm")
        if _fq2 is not None:
            _flower_mm = float(_fq2[0] if isinstance(_fq2, (list, tuple)) else _fq2)
    except Exception:
        pass

    def _ped_builder(host_pt, axis_v, L_mm):
        _h = np.asarray(host_pt, np.float64).reshape(3)
        _t = _h + np.asarray(axis_v, np.float64).reshape(3) * float(L_mm)
        _bd = _ped_droop if _ped_droop is not None else _auto_pedicel_droop(
            float(L_mm), _flower_mm)
        # 颜色：优先树干网格的真实顶点色（否则细梗比树干浅一档，看着像涂白）
        _pcol = _STEM_SURF.get("COL") or _stem_hsl
        _pm = _straight_pedicel(_h, _t, _ped_r, color_hsl=_pcol,
                                bend_deg=_bd)[0]
        if _pm is not None:
            _STATS["n_pedicels"] = int(_STATS.get("n_pedicels", 0)) + 1
        return _pm

    # **花柄基准 = 本簇最长那根**（与 `_assemble_plan_slots` 同口径）：
    # plan 只决定"谁长谁短"，整株「花柄长」决定最长那根的绝对长度。
    try:
        _pbq = qs.get("flower_peduncle_mm")
        _pbv = _pbq[0] if isinstance(_pbq, (list, tuple)) and _pbq else _pbq
        if _pbv is not None and _plan is not None:
            _pmax = 0.0
            for _nd in _plan.nodes:
                for _sl in _nd.slots:
                    _pmax = max(_pmax, float(_sl.pedicel_mm))
            if _pmax > 1e-9:
                _k = float(_pbv) / _pmax
                for _nd in _plan.nodes:
                    for _sl in _nd.slots:
                        _sl.pedicel_mm = float(_sl.pedicel_mm) * _k
    except Exception:
        pass

    m = build_inflorescence(build_one, ip, y_base=0.0,
                            build_one_ray=_ray_builder,
                            build_floret=_floret_builder, plan=_plan,
                            build_pedicel=_ped_builder)
    n = int(ip.flower_count)
    _INFL_CACHE.put(_key, (m, n))
    return clone_mesh(m), n



def _stem_apex_station(stem_m, sp):
    """造中央领导干**真实顶端**的 apex 站（供顶花着生）。

    2026-11-13 根因修复：旧实现从整株网格取最高一片顶点(band)求质心与平均距离。
    分枝圆冠树的最高顶点是**散布的不同枝梢**（实测 3 对枝梢横跨 ±400mm），并非
    领导干顶端 ⇒ 质心位置造假、半径被算成 281mm，腋花短枝据此被放大成 280mm
    八边形漏斗。现直接从主轴 frame(build_stem) 取真实梢点/切线/半径，保证任何
    配置下 apex 半径都 = 领导干梢半径（mm 级），大八边形在任何配置下都不再出现。
    """
    # ① 首选：主轴 frame 的真实梢点（与焊接网格同一环，距离 0）
    try:
        from engine.stem.stem import build_stem as _build_stem
        with _ENGINE_PATCH_LOCK:
            _main, _fr = _build_stem(sp)
        _pts, _tg, _U0, _V0, _rad = _fr
        c = np.asarray(_pts[-1], np.float64)
        t = np.asarray(_tg[-1], np.float64)
        t = t / max(np.linalg.norm(t), 1e-12)
        r = max(float(_rad[-1]), 1e-6)
        U = np.cross(t, np.array([0.0, 0.0, 1.0]))
        if np.linalg.norm(U) < 1e-6:
            U = np.cross(t, np.array([1.0, 0.0, 0.0]))
        U = U / max(np.linalg.norm(U), 1e-12)
        V = np.cross(t, U)
        return {"index": -1, "u": 1.0, "position": c, "tangent": t,
                "U": U, "V": V, "radius": r,
                "order": 0, "node_index": None, "apex": True}
    except Exception:
        pass
    # ② 兜底（build_stem 失败时）：位置/切线仍取 band，但半径强制夹到梢径量级，
    #    绝不允许用 band 平均距离把短枝放大。
    try:
        P = np.asarray(stem_m.positions, np.float64).reshape(-1, 3)
        if not len(P):
            return None
        ymax = float(P[:, 1].max())
        band = P[P[:, 1] >= ymax - max(1.0, 0.01 * (ymax - P[:, 1].min()))]
        c = band.mean(axis=0)
        r_safe = max(float(sp.diameter_tip) * float(sp.ref_length_mm) * 0.5, 1e-6)
        t = np.array([0.0, 1.0, 0.0])
        U = np.cross(t, np.array([0.0, 0.0, 1.0]))
        U = U / max(np.linalg.norm(U), 1e-12)
        V = np.cross(t, U)
        return {"index": -1, "u": 1.0, "position": c, "tangent": t,
                "U": U, "V": V, "radius": r_safe,
                "order": 0, "node_index": None, "apex": True}
    except Exception:
        return None


def _auto_pedicel_droop(L_mm, flower_mm):
    """花柄下垂角按**柄长 + 花大小**自动解算（重力悬臂梁的经验近似）。

    柄越长越柔、花越大越重 ⇒ 下垂越多；短柄小花近直立。系数全部在
    `flower.coef.pedicel_droop_*` 数据层；preset 显式 `pedicel_bend_deg` 优先，
    未配置时才走此缺省。
    """
    L = max(float(L_mm), 1e-3)
    D = max(float(flower_mm), 1e-3)
    tL = L / float(_d("flower.coef.pedicel_droop_length_ref_mm"))
    tD = D / float(_d("flower.coef.pedicel_droop_flower_ref_mm"))
    droop = (float(_d("flower.coef.pedicel_droop_base_deg"))
             + float(_d("flower.coef.pedicel_droop_length_gain")) * tL
             + float(_d("flower.coef.pedicel_droop_flower_gain")) * tD)
    return float(np.clip(droop, 0.0,
                         float(_d("flower.coef.pedicel_droop_max_deg"))))


def _peduncle_mesh(it, qs, sp, length_mm=None, droop_deg=None,
                   parent_tangent=None, parent_radius=None):
    """**花柄**：短枝上长出的一根细长分枝（条带截面），末端下垂；花插在柄的顶端。

    设计约定（用户 2026-11-05）：
        花本身**没有花柄**（``organ.show_pedicel=False``）；柄是**植株的器官**，
        从短枝长出、可下垂、末端有切线；花按"梗末端切线"对齐摆到柄顶 ⇒ 构造性连接。

    建模复用枝干子枝流程（``build_child_branch``），不再用器官层独立条带另建。
    返回 ``(mesh, tip, end_tangent, tip_radius_mm)``；tip 就是花的插入点。
    """
    from engine.stem.stem import build_child_branch
    host = it.get("host_attach_point")
    tip0 = np.asarray(it.get("insertion_point", [0, 0, 0]), np.float64)
    if host is None:
        return None, tip0, np.asarray(it.get("insertion_axis", [0, 1, 0]), np.float64), 0.0
    host = np.asarray(host, np.float64)
    d0 = _unit_vec(np.asarray(it.get("insertion_axis", [0, 1, 0]), np.float64))
    L = float(length_mm) if length_mm else float(
        qs.get("flower_peduncle_mm", [max(1.0, np.linalg.norm(tip0 - host))])[0])
    L = max(L, 1.0)
    droop = droop_deg if droop_deg is not None else float(
        qs.get("flower_peduncle_droop_deg",
               qs.get("pedicel_bend_deg", [_d("flower.coef.pedicel_bend_default_deg")]))[0])
    _r_at = float(it.get("radius") or it.get("host_radius") or parent_radius or 0.0)
    if _r_at <= 1e-6:
        _r_at = float(getattr(sp, "diameter_tip", 0.006)) * 1000.0 * 0.5
    r_host = max(_r_at, 0.5)
    # **细梗不许继承宿主粗度**：肉质花序轴的半径可达 20+ mm，若细梗按宿主半径起根，
    # 每朵花都会长出一圈喇叭裙（实测叠成 5–6 层黑环）。细梗起根 = 梗径本身。
    _ribbon_pre = True
    try:
        _prq0 = qs.get("flower_peduncle_radius_mm") or qs.get("pedicel_radius_mm")
        _prv0 = _prq0[0] if isinstance(_prq0, (list, tuple)) and _prq0 else _prq0
        if _prv0 is not None and float(_prv0) > 0.0:
            _ribbon_pre = False
    except Exception:
        pass
    # **柄径独立于宿主粗细**：花柄是着生在细梢上的花梗，粗细由花大小定，
    # 不再按宿主半径 ×ratio 放大 —— 否则挂主轴粗段上会被抬成 6mm+ 粗柄（违和）。
    # 柄半宽 = 瓣长 × peduncle_radius_flower_gain，clip 到 [min, max]。
    _sf, _, _, _ = _chain_ctx(qs)
    _fl = max(float(getattr(_sf, "length_mm", 10.0)), 1e-3)
    _gain = float(_d("flower.coef.peduncle_radius_flower_gain"))
    _rmin = float(_d("flower.coef.peduncle_radius_min_mm"))
    _rmax = float(_d("flower.coef.peduncle_radius_max_mm"))
    rid = float(np.clip(_fl * _gain, _rmin, _rmax))
    # **细梗语义**（2026-11-30 振东）：显式给 `pedicel_radius_mm` ⇒ 走圆管细梗，
    # 不再用「瓣长 × gain」的条带（条带 = 固定瓣长宽度、不随 flower_scale 缩，
    # 缩花后会在锥面上撑出一圈树皮色大薄片，看着像叶片）。
    _ribbon = True
    try:
        _prq = qs.get("flower_peduncle_radius_mm") or qs.get("pedicel_radius_mm")
        _prv = _prq[0] if isinstance(_prq, (list, tuple)) and _prq else _prq
        if _prv is not None and float(_prv) > 0.0:
            rid = float(np.clip(float(_prv), 0.1, 3.0))
            _ribbon = False
    except Exception:
        pass
    # 花柄条带**等宽**：短柄不做枝领膨大→渐细锥度，也不收末梢尖（末端要插花托）。
    if not _ribbon_pre:
        r_host = min(r_host, max(rid, 0.5))
    r1 = rid
    Tpar = _unit_vec(np.asarray(
        parent_tangent if parent_tangent is not None
        else it.get("insertion_axis", [0, 1, 0]), np.float64))
    if not _ribbon:
        # **直连花梗**：host（花序撒点）→ tip（花撒点），不再让子枝流程把梗掰回竖直
        _tip = host + d0 * float(L)
        _col = qs.get("pedicel_color_hsl")
        _col = _col[0] if isinstance(_col, (list, tuple)) and _col else _col
        _pm, _ptip, _ptan, _pr = _straight_pedicel(host, _tip, rid, color_hsl=_col,
                                                   bend_deg=droop)
        if _pm is not None:
            return _pm, _ptip, _ptan, _pr
    mesh, tip, tan, rtip = build_child_branch(
        host, Tpar, r_host, L, d0, sp,
        kind=("pedicel_ribbon" if _ribbon else "pedicel"), is_spur=False,
        ribbon=_ribbon,
        r0_mm=rid, r1_mm=r1, droop_deg=float(droop),
        lock_frame=True, no_taper=True)
    return mesh, tip, tan, float(rtip)


def _straight_pedicel(host, tip, radius_mm, color_hsl=None, n_theta=3,
                      bend_deg=0.0, n_seg=None, max_seg=10):
    """两根撒点之间的**细花梗**（2026-11-30 振东定则 + 面数铁律）。

    花序撒点 = `host`（承花节点表面），花撒点 = `tip`（slot 算出的花的着生点），
    花梗只负责把这两点连起来。

    面数（用户 2026-11-30 23:0x 定则）：
      * 横截面固定 **三角形**（n_theta=3），细梗在这个像素尺度上看不出棱；
      * 纵向段数 **按弯曲自动算**：直梗 = 1 段（3 个四边形 = 6 三角/根），
        有弯时按「每段转角 ≤ SEG_TURN_MAX_DEG」加段，上限 max_seg 段；
        弯心朝世界 -Y（重力方向），端点在 host/tip 上不动，只把中段鼓出去。
    返回 ``(mesh, tip, 末端切线, 半径)``。
    """
    import math as _math
    host = np.asarray(host, np.float64).reshape(3)
    tip = np.asarray(tip, np.float64).reshape(3)
    v = tip - host
    L = float(np.linalg.norm(v))
    if L < 1e-6:
        return None, tip, np.array([0.0, 1.0, 0.0]), 0.0
    T = v / L
    B = max(0.0, min(float(bend_deg or 0.0), 179.0))
    # 段数：直梗 1 段；弯曲按每段 ≤ 12° 递增，避免「一根细梗撒 10 圈」
    if n_seg is None:
        n_seg = int(np.clip(np.ceil(B / 12.0), 1, max_seg)) if B > 1e-3 else 1
    n_seg = int(max(1, min(int(n_seg), max_seg)))

    # 弯曲：二次贝塞尔，控制点在中点朝 -Y 偏，偏量由 sagitta = L/2·tan(B/2) 决定
    if B > 1e-3 and n_seg > 1:
        mid = 0.5 * (host + tip)
        down = np.array([0.0, -1.0, 0.0])
        # 去掉沿轴分量，得到纯横向的「下垂」方向
        lat = down - T * float(np.dot(down, T))
        if float(np.linalg.norm(lat)) < 1e-6:
            lat = np.cross(T, np.array([0.0, 0.0, 1.0]))
        lat = lat / max(float(np.linalg.norm(lat)), 1e-9)
        h = 0.5 * L * _math.tan(_math.radians(B) * 0.5)
        ctrl = mid + lat * h

        def _bez(f):
            return ((1.0 - f) ** 2) * host + 2.0 * (1.0 - f) * f * ctrl + (f ** 2) * tip

        def _dbez(f):
            return 2.0 * (1.0 - f) * (ctrl - host) + 2.0 * f * (tip - ctrl)
    else:
        def _bez(f):
            return host + T * (L * f)

        def _dbez(f):
            return np.array(T)

    r = float(np.clip(radius_mm, 0.05, 5.0))
    # **相位偏转 30°**：三角形三个顶点故意错开茎的顶点环。焊点按位置合并、
    # 不看朝向，一旦顶点逐点重合，梗的法线会被茎的法线顶掉 → 三角面变成硬边色块。
    ang = (np.linspace(0.0, 2.0 * np.pi, int(n_theta), endpoint=False)
           + np.pi / 6.0)
    pos, faces = [], []
    U = None
    for i in range(n_seg + 1):
        f = i / float(n_seg)
        Tn = _dbez(f)
        Tn = Tn / max(float(np.linalg.norm(Tn)), 1e-9)
        if U is None:
            ref = np.array([0.0, 0.0, 1.0]) if abs(Tn[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
            U = np.cross(Tn, ref)
        else:                                   # 平行传输：沿新切线正交化，避免扭转
            U = U - Tn * float(np.dot(U, Tn))
        U = U / max(float(np.linalg.norm(U)), 1e-9)
        Vv = np.cross(Tn, U)
        rr = r * (1.0 - 0.25 * f)               # 末端收细，接花托不露断口
        c = _bez(f)
        ring = (np.cos(ang)[:, None] * U[None, :] + np.sin(ang)[:, None] * Vv[None, :])
        pos.append(c[None, :] + ring * rr)
    pos = np.concatenate(pos, axis=0)
    nt = int(n_theta)
    for i in range(n_seg):
        for j in range(nt):
            a = i * nt + j
            b = i * nt + (j + 1) % nt
            c = (i + 1) * nt + j
            d = (i + 1) * nt + (j + 1) % nt
            faces.append((a, c, b))
            faces.append((b, c, d))
    faces = np.asarray(faces, np.int32)
    normals = np.zeros_like(pos)
    for i in range(n_seg + 1):
        c = _bez(i / float(n_seg))
        Tn = _dbez(i / float(n_seg))
        Tn = Tn / max(float(np.linalg.norm(Tn)), 1e-9)
        for j in range(nt):
            k = i * nt + j
            rad = pos[k] - c
            rad = rad - Tn * float(np.dot(rad, Tn))
            nn = float(np.linalg.norm(rad))
            normals[k] = rad / max(nn, 1e-9)

    # ⚠ `parse_color_spec` 返回 **HSL**（如 105,0.4,0.3），不是 RGB；
    # 直接当 RGB 用会把花梗染成 (1,0.4,0.3) 的浅粉——2026-11-30 振东报「花梗是白色」。
    rgb = np.array([0.30, 0.50, 0.22], np.float32)
    if color_hsl is not None:
        try:
            from engine.tex.color import parse_color_spec as _pcs, hsl_to_rgb as _h2r
            _spec = (color_hsl if isinstance(color_hsl, str)
                     else ",".join(str(x) for x in color_hsl))
            _c = _pcs(_spec)
            if _c:
                if len(_c) == 3 and float(_c[0]) > 1.5:      # H 超过 1 ⇒ 确认是 HSL
                    rgb = np.array(_h2r(float(_c[0]), float(_c[1]), float(_c[2])),
                                   np.float32)
                else:
                    rgb = np.array(_c, np.float32)
        except Exception:
            pass
    from engine.flower.organs import OrganMesh
    n = len(pos)
    m = OrganMesh(pos, faces, np.asarray(normals, np.float32),
                  np.tile(rgb, (n, 1)), kind="pedicel")
    Tend = _dbez(1.0)
    Tend = Tend / max(float(np.linalg.norm(Tend)), 1e-9)
    return m, tip, Tend, r


def _part_verts(m):
    return np.asarray(m.positions, np.float64).reshape(-1, 3)


class _Near:
    """骨架顶点的最近点索引（3D 均匀网格，批量展开查询）。

    **为什么要有它**（2026-12-07 实测）：`_min_gap` 原来每调一次就把整株骨架
    抽稀到 4000 点后暴力算一遍距离，单次 22 ms；`_flower_attach_fallback` 一株
    要调 870 次 ⇒ 累计 19.3 s，占整株生成时间（25.5 s）的 3/4。
    骨架在一次兜底里是同一个数组，索引建一次、查 870 次才对。

    口径：返回最近点的**原始下标**（不抽稀，比原来的 4000 点近似更准），
    与 `_min_gap` 一致只给全局最近的一对。距离 ≤ r 格的最近点必然落在
    r 环邻域内，所以先扫 1 环、不足再扫 2 环；2 环仍不足（骨架离得极远，
    通常只有落在包围盒外的点会这样）退回抽稀暴力，与旧口径精度相同。
    """

    __slots__ = ("B", "ok", "cell", "lo", "order", "uniq", "start", "dims")

    def __init__(self, B, target_cells=110):
        Bv = np.ascontiguousarray(np.asarray(B, np.float64).reshape(-1, 3))
        self.B = Bv
        self.ok = len(Bv) > 0
        if not self.ok:
            self.cell, self.lo = 1.0, np.zeros(3)
            self.dims = np.ones(3, np.int64)
            self.order = self.uniq = self.start = None
            return
        lo, hi = Bv.min(0), Bv.max(0)
        span = np.maximum(hi - lo, 1e-6)
        self.cell = float(max(span.max() / float(target_cells), 0.05))
        # 留一格 padding：查询点落在包围盒外一格内也能命中（花往树冠外伸很常见）
        self.lo = lo - self.cell
        ijk = np.floor((Bv - self.lo) / self.cell).astype(np.int64)
        self.dims = ijk.max(0) + 3
        lin = (ijk[:, 0] * self.dims[1] + ijk[:, 1]) * self.dims[2] + ijk[:, 2]
        order = np.argsort(lin, kind="stable")
        ls = lin[order]
        uniq, first = np.unique(ls, return_index=True)
        self.order = order
        self.uniq = uniq
        self.start = np.r_[first, len(ls)].astype(np.int64)

    def _pairs(self, ijk, off):
        """取 A 在偏移 off 那一格里的所有 (A 下标, B 下标) 对。"""
        nk = ijk + np.asarray(off, np.int64)
        ok = np.all((nk >= 0) & (nk < self.dims), axis=1)
        if not ok.any():
            return None
        ai = np.flatnonzero(ok)
        d1, d2 = int(self.dims[1]), int(self.dims[2])
        lin = (nk[ai, 0] * d1 + nk[ai, 1]) * d2 + nk[ai, 2]
        pos = np.searchsorted(self.uniq, lin)
        pos = np.minimum(pos, len(self.uniq) - 1)
        hit = self.uniq[pos] == lin
        if not hit.any():
            return None
        ai, pos = ai[hit], pos[hit]
        lens = (self.start[pos + 1] - self.start[pos]).astype(np.int64)
        if int(lens.sum()) == 0:
            return None
        base = self.start[pos]
        bj = self.order[np.repeat(base, lens)
                        + (np.arange(int(lens.sum()))
                           - np.repeat(np.cumsum(lens) - lens, lens))]
        return np.repeat(ai, lens), bj

    def query(self, A):
        """A:(n,3) → (gap, i, j)：整簇 A 里离骨架最近的那个点及其配对。"""
        Av = np.ascontiguousarray(np.asarray(A, np.float64).reshape(-1, 3))
        n = len(Av)
        if not self.ok or n == 0:
            return 1e9, 0, 0
        ijk = np.floor((Av - self.lo) / self.cell).astype(np.int64)
        best = np.inf
        best_i = best_j = 0
        for r in (1, 2):
            offs = [(ox, oy, oz)
                    for ox in range(-r, r + 1)
                    for oy in range(-r, r + 1)
                    for oz in range(-r, r + 1)
                    if not (r > 1 and max(abs(ox), abs(oy), abs(oz)) <= r - 1)]
            got = [p for p in (self._pairs(ijk, o) for o in offs) if p is not None]
            if got:
                ai = np.concatenate([g[0] for g in got])
                bj = np.concatenate([g[1] for g in got])
                D = ((Av[ai] - self.B[bj]) ** 2).sum(1)
                k = int(D.argmin())
                if D[k] < best:
                    best, best_i, best_j = float(D[k]), int(ai[k]), int(bj[k])
            if best <= (r * self.cell) ** 2:
                return float(np.sqrt(best)), best_i, best_j
        # 极远（落到包围盒两格以外）：退回抽稀暴力，口径与旧实现相同
        step = max(1, len(self.B) // 4000)
        for i, a in enumerate(Av):
            D = ((self.B[::step] - a) ** 2).sum(1)
            k = int(D.argmin())
            if D[k] < best:
                best, best_i, best_j = float(D[k]), i, k * step
        return float(np.sqrt(max(best, 0.0))), best_i, best_j


def _min_gap(A, B, cap=4000, near=None):
    """A、B 两簇顶点的最小距离 → (gap, i, j)。

    分块算，避免 n×m 撑爆内存。

    ⚠ **j 必须回到原数组下标**（2026-12-01 振东报 bug 的根因）：B 超过 cap 时
    内部抽稀成 `B[::step]`，若直接把抽稀下标当原下标返回，调用方拿 `S_stem[j]`
    取到的就是**几百上千毫米外的另一个顶点** ⇒ 兜底梗一头扎到旁边那棵枝上，
    画面上就是"花梗接去了别的花枝"。抽稀时同步记 `orig_idx`，返回原下标。
    """
    if A is None or B is None or len(A) == 0 or len(B) == 0:
        return 1e9, 0, 0
    # 索引支路：同一个大骨架被反复查询时走它（见 _Near 的说明）
    if near is not None:
        d, ii, jj = near.query(A)
        k = int(np.argmin(d))
        return float(d[k]), int(ii[k]), int(jj[k])
    step = 1
    if len(B) > cap:
        step = int(np.ceil(len(B) / float(cap)))
        B = B[::step]
    best = (1e30, 0, 0)
    for a in range(0, len(A), 256):
        Ab = A[a:a + 256]
        D = ((Ab[:, None, :] - B[None, :, :]) ** 2).sum(2)
        k = int(np.argmin(D))
        ii, jj = np.unravel_index(k, D.shape)
        if D[ii, jj] < best[0]:
            best = (float(D[ii, jj]), a + int(ii), int(jj))
    if best[0] >= 1e29:
        return 1e9, 0, 0
    return float(np.sqrt(best[0])), best[1], int(best[2]) * step


_PED_KINDS = ("pedicel", "pedicel_ribbon", "peduncle")


def _flower_attach_fallback(parts, qs, sp):
    """**花-茎兜底连接**：配置错了也不许花悬空（2026-12-01 振东）。

    参数可以错（承花节点被推到茎外、轴不落网格、slot 柄长给 0、模板原点算歪、
    预设直接抄别的物种），但画面上不能出现"花浮在空中、柄没接上"。
    所以这一层**不看参数，只量几何**：

      ① 每根花梗：到骨架（茎/枝/序轴）的最小距离 > 1.5 mm ⇒ 补一根梗接回去；
      ② 每朵网格花：到「骨架 + 所有花梗」的最小距离 > 0.04×花径（夹在 1.5–6 mm）
         ⇒ 从最近支撑点补一根梗插到花上；
      ③ α 卡花（`flower_quad`）跳过：2 面卡的四角本来就不在柄上，量角必然误判。

    补出来的梗与正常花梗同材质组、同截面规则（三角 3 边、1 段），
    颜色取 `pedicel_color_hsl`，缺省用茎基色。
    """
    try:
        from engine.flower.organs import _mat_label as _ml
    except Exception:
        return 0

    def _is_ped(m):
        return str(getattr(m, "kind", "") or "") in _PED_KINDS

    # **骨架 = 茎 + 一切结构件（叶柄/托叶/枝/序轴）**。
    #   只认 `_ml(m)=="stem"` 会把"花长在叶柄上"的物种（枫、桃、绣球…）整片误判：
    #   实测 acer_pictum_blade 20 根梗离茎 6–35 mm，其实每根都贴着叶柄，兜底一跑
    #   就往树干上打 20 根长针。叶柄/托叶也是真实器官，接上去不算悬空。
    _STRUCT_KINDS = ("petiole", "stipule", "stipules", "branch", "axis", "twig")
    stem_parts = [m for m in parts
                  if not _is_ped(m) and len(m.positions)
                  and str(getattr(m, "kind", "")) != "flower_quad"
                  and (_ml(m) == "stem"
                       or str(getattr(m, "kind", "") or "") in _STRUCT_KINDS)]
    ped_parts = [m for m in parts if _is_ped(m) and len(m.positions)]
    head_parts = [m for m in parts
                  if not _is_ped(m) and _ml(m) == "flower"
                  and str(getattr(m, "kind", "")) != "flower_quad"
                  and len(m.positions)]
    if not stem_parts:
        return 0

    S_stem = np.concatenate([_part_verts(m) for m in stem_parts], 0)

    # 诊断：这一层确实进来过，且看清了"几根梗 / 几朵花"（0 缺失 = 没跑到）
    _STATS["flower_connect_checked"] = [len(ped_parts), len(head_parts)]

    # 梗的颜色/粗细：与正常花梗同口径，调到 0 也不许变成 0 半径
    _col = qs.get("pedicel_color_hsl") or qs.get("organ.pedicel_color_hsl")
    if isinstance(_col, (list, tuple)):
        _col = _col[0] if _col else None
    if not _col:
        try:
            _col = "%g,%g,%g" % (float(sp.color.base_hue),
                                float(sp.color.base_saturation),
                                float(sp.color.base_lightness))
        except Exception:
            _col = None
    try:
        _r = float((qs.get("pedicel_radius_mm") or [1.2])[0] or 1.2)
    except Exception:
        _r = 1.2
    _r = float(np.clip(_r, 0.5, 2.0))

    n_add = 0

    def _ped_rad(m, cap=600):
        """实测一根梗的半径：顶点到自身主轴的**中位径向距离**。

        兜底梗若用全局 `pedicel_radius_mm` 画，本体被别的路径做细（减面/低模）
        时会比原梗粗一圈，接缝像贴了根管子。这里直接量原梗，接过缝看不出来。
        """
        P = _part_verts(m)
        if len(P) < 6:
            return _r
        if len(P) > cap:
            P = P[:: int(np.ceil(len(P) / float(cap)))]
        c = P.mean(0)
        Q = P - c
        try:
            _w, v = np.linalg.eigh(Q.T @ Q)
            d = v[:, int(np.argmax(_w))]
        except Exception:
            return _r
        d = d / max(float(np.linalg.norm(d)), 1e-9)
        rad = Q - np.outer(Q @ d, d)
        rr = float(np.median(np.linalg.norm(rad, axis=1)))
        return float(np.clip(rr, 0.3, 2.0)) if rr > 1e-6 else _r

    def _add(q, p, why, src="", pm=None):
        """补一根三角截面梗：q（支撑点）→ p（被接的端点）。

        `src` 记支撑点来自谁（stem / ped），写进诊断，避免"接错邻居"没人发现。
        半径按**被接那根梗本体实测**，且末端多插进梗里 1.2 mm（接缝不外露）。
        """
        nonlocal n_add
        q = np.asarray(q, np.float64).reshape(3)
        p = np.asarray(p, np.float64).reshape(3)
        span = float(np.linalg.norm(p - q))
        rr = _ped_rad(pm) if pm is not None else _r
        p2 = p
        if span > 1e-6:
            p2 = p + (p - q) / span * min(1.2, 0.45 * span)
        try:
            mm, _, _, _ = _straight_pedicel(q, p2, rr, _col,
                                            n_theta=3, bend_deg=0.0)
        except Exception:
            return False
        if mm is None or not getattr(mm, "n_verts", 0):
            return False
        parts.append(mm)
        n_add += 1
        _STATS.setdefault("flower_connect_why", []).append(
            "%s@%s %.1fmm" % (why, src, span))
        return True

    # ① 梗 → 骨架。
    #  ⚠ **只许接骨架，不许接别的梗**（2026-12-01 振东报 bug：花梗接到了旁边
    #    另一朵花的花梗上，看起来像"长到别人花上"）。原先支撑集把"已判定接上
    #    的梗"也塞进去，一根歪梗只要蹭到邻居的梗就算过关 ⇒ 花与花之间多出
    #    一根横杠。这里改成支撑点**恒取骨架**，且取骨架上的最近顶点（顶点本身
    #    就在茎表面，梗端不会扎进茎里或悬在茎外）。
    _tol_ped = max(1.5, 2.2 * _r + 1.0)
    # 骨架最近点索引：下面 870 次查询共用（原实现每次重扫整株，占生成时间 3/4）
    _near_stem = _Near(S_stem)
    _fixed = []          # 已被兜底接回骨架的梗：算"已生根"，花可以认它
    for pm in ped_parts:
        _P = _part_verts(pm)
        gap, i, j = _min_gap(_P, S_stem, near=_near_stem)
        if gap > _tol_ped:
            if _add(S_stem[j], _P[i], "pedicel_gap_%.1fmm" % gap, "stem", pm):
                _fixed.append(_P)

    # ② 花 → 骨架 + **自己那根梗**（不得跨到别的花/别的梗）。
    #  归属判定：花离哪根"已生根的梗"最近，那根就是它的柄；但那根梗本身离花
    #  太远（> 3×容差）时只认骨架，宁可从茎上补一根长梗，也不横穿到邻居花上。
    rooted = list(_fixed)          # 兜底补过的梗视同生根
    for pm in ped_parts:
        _P = _part_verts(pm)
        if any(_P is _F for _F in _fixed):
            continue
        if _min_gap(_P, S_stem, near=_near_stem)[0] <= _tol_ped * 1.5:
            rooted.append(_P)
    for hm in head_parts:
        H = _part_verts(hm)
        if len(H) < 3:
            continue
        diag = float(np.linalg.norm(H.max(0) - H.min(0)))
        tol = float(np.clip(0.05 * diag, 2.5, 8.0))
        gap_s, _i, j_s = _min_gap(H, S_stem, near=_near_stem)
        src, best = "stem", (gap_s, S_stem[j_s], H[_i])
        for _RP in rooted:
            g, _ii, jj = _min_gap(H, _RP)
            if g < best[0]:
                best = (g, _RP[jj], H[_ii])
                src = "ped"
        gap, anchor, hp = best
        # 花自己的梗在容差内 ⇒ 接上就完事；梗远到"够不着"就退回骨架，
        # 避免出现一根横跨两朵花的梗（那才是"接到别人花上"）。
        if src == "ped" and gap > max(3.0 * tol, 12.0):
            gap, _i, j_s = _min_gap(H, S_stem, near=_near_stem)
            anchor, hp, src = S_stem[j_s], H[_i], "stem"
        if gap > tol:
            _add(anchor, hp, "flower_gap_%.1fmm" % gap, src)

    return n_add


def _single_flower_mesh(qs: dict, stem_color=None):
    """**单朵花**（不含花柄）。

    花序簇里每朵花各自由植株长一根柄、插在柄顶 ⇒ 需要"单朵"网格，
    不能用整簇模板整体克隆（那会让 N 朵花共用 1 根柄）。
    """
    from engine.flower.full import build_full_flower
    # ⚠ **链上统一参数**（docs/139）：与花瓣/花朵/花序**同一份** s/fp/op
    #   ⇒ 整株里的花 = 花朵 tab 那一份的克隆（命中复用，不再重新生成）。
    _apply_lowpoly_qs(qs)
    s, fp, op, _ip = _chain_ctx(qs)
    # ---------- 管线层修正（2026-11-05 振东）----------
    # ⓿ **花色接线**（原先整株管线**根本没接** flower.base_color_hsl
    #    ⇒ 花瓣色落回数据层默认 ⇒ preset 写什么色都无效；
    #    只有 generate_inflorescence 用 ray_color_hsl 接过一次）
    try:
        from engine.tex.color import parse_color_spec as _pcs
        # ⚠ **花色必须从花分区取，不能读平铺 qs**（2026-12-01 振东报"花和叶子的颜色互相影响"）：
        #   预设里 leaf / flower 两段都可能写 `base_color_hsl`（bingdi：叶 110,0.45,0.22，
        #   花 350,0.90,0.78），`_load_preset` 按 stem→leaf→flower 压平，**叶的先到**
        #   ⇒ 平铺键是叶色，花被画成叶绿（实测 B 组顶点色与叶组逐位相同）。
        #   `_section_qs` 把本分区值盖在平铺值上，前缀 query（`flower.base_color_hsl`）
        #   优先级最高 ⇒ 花只认自己的色。
        _qf = _section_qs(qs, "flower")
        for _ck, _attr in (("base_color_hsl", "base_color_hsl"),
                           ("throat_color_hsl", "throat_color_hsl")):
            if _ck in _qf:
                _v = _qf[_ck]
                _spec = _v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v
                _hsl = _pcs(_spec)
                if _hsl:
                    setattr(s, _attr, tuple(float(x) for x in _hsl))
        if "pigment_class" in _qf:
            _v = _qf["pigment_class"]
            _pc = _v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v
            if _pc:
                s.pigment_class = str(_pc)
    except Exception:
        pass
    # ① 装配时**植株自己长花梗**（_peduncle_mesh）⇒ 花**不能再自带一根花柄**
    #    （否则两根柄叠在一起 ⇒ 花与茎之间多出一截"深绿分支"）
    op.show_pedicel = False
    # ② **闭花时花内器官不可见 ⇒ 不建**（子房/雌蕊/雄蕊）
    #    依据：张开角小 ⇒ 花被片合拢 ⇒ 看不到花心；若仍建，
    #    它们会从花瓣基部（都收在轴上）露出一截"绿托"。
    _hid = 1.0
    for _hk in ("hide_internal_when_closed",):
        if _hk in qs:
            try:
                _v = qs[_hk]
                _hid = float(_v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v)
            except Exception:
                pass
    if float(fp.opening_angle_deg) < 15.0 and _hid != 0.0:
        op.show_pistil = False
        op.show_stamens = False
    # ③ 花的绿色器官（花托/子房/花柄）**继承茎的颜色** ⇒ 与茎一致
    #    （原先是固定的绿 HSL ⇒ 与茎的色相/饱和度对不上 ⇒ 深绿一截）
    if stem_color is not None:
        _h, _sa, _li = stem_color
        op.pedicel_color_hsl = (_h, _sa, _li)
        op.receptacle_color_hsl = (_h, _sa, min(1.0, _li * 1.10))
        op.ovary_color_hsl = (_h, _sa, _li)
    # 分辨率：**要撑得住花瓣的兜形/卷边**（16×12 会把郁金香的卷边磨成尖片 ⇒ 看着炸开）
    # preset 可写 flower_mesh_nu / flower_mesh_nv（>0 覆盖数据层默认 64×48），
    # 用于"花很多 + 低模"：默认高分辨率单朵 45k 面，花量大时必须降到低模分辨率。
    _fnu = int(float(qs.get("flower_mesh_nu", ["0"])[0] or 0))
    _fnv = int(float(qs.get("flower_mesh_nv", ["0"])[0] or 0))
    s.nu = _fnu if _fnu > 0 else int(_d("plant.flower.mesh_nu"))
    s.nv = _fnv if _fnv > 0 else int(_d("plant.flower.mesh_nv"))
    fp.petal_count = min(int(fp.petal_count), 8)
    return build_full_flower(s, fp, op)


def _flower_bbox_diameter(mesh):
    """实体花模板包围盒的最大轴长 (mm) —— 簇内花-花避让的花径口径（含花冠，不含花萼的单独剔除不做）。"""
    if mesh is None:
        return 0.0
    try:
        P = np.asarray(mesh.positions, float)
        if P.size == 0:
            return 0.0
        ext = P.max(0) - P.min(0)
        return float(ext.max())
    except Exception:
        return 0.0


def _cluster_avoidance(n, D, L, br0_deg, bend_deg):
    """**簇内花-花避让闭式解算**：伞形簇 N 朵同柄长、同张角放射。

    相邻花心弦距 = 2·ρ_eff·sin(π/N)，其中有效水平外展半径
    ρ_eff = L·sin(br)·spread(bend)；spread(bend)=cos(bend·k) 是重力下垂
    对水平分量的折损（标定自 `_world_droop` 弧线，k 取数据层系数）。
    不穿插要求 2·ρ_eff·sin(π/N) ≥ 花径 D·间隙系数。

    杠杆顺序：① 保持植物学张角/下垂，够就不动；② 先外展张角到上限；
    ③ 再按环半径补柄长；④ 仍不足则收下收到下垂下限，再补柄长。
    返回 (张角 deg, 柄长 mm, 下垂 deg)。N≤1 或无花径/柄长时原样返回。
    """
    import math
    # ⚠ 2026-11-14：柄长 ≤0（无梗种，如马齿苋「花无梗」）时**不能再短路返回**，
    #   否则簇内 N 朵花同点重合、必然穿插；改让 L=0 参与解算 ⇒ 直接落到杠杆③
    #   「补柄长」，由花径 D / 花数 N 反推最小柄长（引擎自动长出花柄）。
    if n <= 1 or D <= 1e-6:
        return br0_deg, L, bend_deg
    gap = float(_d("flower.coef.cluster_flower_gap"))
    br_max = math.radians(float(_d("flower.coef.cluster_max_spread_deg")))
    ped_max = float(_d("flower.coef.cluster_peduncle_max_mm"))
    bend_min = math.radians(float(_d("flower.coef.cluster_min_droop_deg")))
    k_droop = float(_d("flower.coef.cluster_droop_spread_gain_k"))

    def spread(bend_rad):
        return max(math.cos(bend_rad * k_droop), 0.15)

    rho_req = (D * gap) / (2.0 * math.sin(math.pi / n))
    br0 = math.radians(br0_deg)
    bend = math.radians(bend_deg)

    def rho_eff(ln, br, bnd):
        return ln * math.sin(br) * spread(bnd)

    # ① 原样
    if rho_eff(L, br0, bend) >= rho_req - 1e-6:
        return br0_deg, L, bend_deg
    # ② 升张角（下垂不变）
    br_need = math.asin(min(rho_req / max(L * spread(bend), 1e-6), 1.0))
    br_used = min(br_need, br_max)
    if rho_eff(L, br_used, bend) >= rho_req - 1e-6:
        return math.degrees(br_used), L, bend_deg
    # ③ 补柄长（张角到上限，下垂不变）
    L_req = rho_req / max(math.sin(br_max) * spread(bend), 1e-6)
    if ped_max <= 0.0 or L_req <= ped_max:
        if ped_max > 0.0:
            return math.degrees(br_max), min(L_req, ped_max), bend_deg
        return math.degrees(br_max), L, bend_deg
    # ④ 收下收到下限，再补柄长
    bend = bend_min
    L_req = rho_req / max(math.sin(br_max) * spread(bend_min), 1e-6)
    L_used = min(L_req, ped_max) if ped_max > 0.0 else L
    return math.degrees(br_max), L_used, math.degrees(bend_min)


def _cluster_points(it, ip, n, jitter_deg, seed, spread_deg=None):
    """**在短枝顶端撒点**：一个簇里 N 朵花的点位与花柄方向（伞形放射）。

    返回 `[(dir, azimuth, length_ratio), ...]`，dir 为该点花柄的出射方向。
    `spread_deg` 给定则覆盖花序张角（簇内避让解算后的张角）；缺省读 `branch_angle_deg`。
    """
    ax = np.asarray(it.get("insertion_axis", (0.0, 1.0, 0.0)), np.float64)
    ax = ax / max(float(np.linalg.norm(ax)), 1e-9)
    U = np.cross(ax, np.array([0.0, 0.0, 1.0]))
    if float(np.linalg.norm(U)) < 1e-6:
        U = np.cross(ax, np.array([1.0, 0.0, 0.0]))
    U = U / max(float(np.linalg.norm(U)), 1e-12)
    V = np.cross(ax, U)
    rng = np.random.default_rng(seed)
    if spread_deg is None:
        br = float(np.deg2rad(getattr(ip, "branch_angle_deg",
                                      _d("flower.coef.cluster_spread_default_deg"))))
    else:
        br = float(np.deg2rad(spread_deg))
    out = []
    for k in range(max(1, n)):
        az = 2.0 * np.pi * k / max(1, n)
        if jitter_deg:
            az += float(np.deg2rad(rng.uniform(-jitter_deg, jitter_deg)))
        radial = U * np.cos(az) + V * np.sin(az)
        d = ax * np.cos(br) + radial * np.sin(br)
        d = d / max(float(np.linalg.norm(d)), 1e-12)
        out.append((d, az, 1.0))
    return out


_STATS = {}
_MATURITY_CACHE = {}
_LAST_PARTS = []
_LAST_FLOWER_PARTS = []


# ---------------------------------------------------------------- 器官级缓存
# 整株每次请求都会把「茎骨架 / 着生站 / 叶序」重算一遍，哪怕用户只改了一个花参数。
# 这三样只依赖各自的分区参数，所以按「解析后的参数对象 repr」做键缓存（docs/207 §4.12）。
# 只留最近几份：茎网格 ~3MB/份，够覆盖 换层/换花参数 的来回切。
_ORG_CACHE = {}
_ORG_CACHE_MAX = 6


def _org_key(*parts):
    """参数对象（dataclass / dict / 数字）→ 稳定缓存键。"""
    import hashlib
    h = hashlib.sha1()
    for x in parts:
        h.update(repr(x).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()


def _org_get(key):
    val = _ORG_CACHE.get(key)
    if val is None and key in _ORG_CACHE:
        pass
    return val


def _org_put(key, val):
    _ORG_CACHE[key] = val
    while len(_ORG_CACHE) > _ORG_CACHE_MAX:
        _ORG_CACHE.pop(next(iter(_ORG_CACHE)))


def _strip_stem_info_mesh(info):
    """站位消费完后，剥掉骨架信息里逐枝段的网格引用。

    branch_meshes / branches 节点上的 `mesh` 只在 host_stations 站位时读取；站位结果
    stations 是纯 dict，不再回引枝段网格。合并后的 stem_m 已承载全部枝段几何，缓存里
    再保留逐枝 mesh 就是 N 份重复几何 ⇒ 大株把 RSS 顶到数 GB。只删网格引用，保留
    order / kind / spur / length_mm 等统计字段。
    """
    if not isinstance(info, dict):
        return
    for key in ("branch_meshes", "branches"):
        for rec in (info.get(key) or []):
            if isinstance(rec, dict) and "mesh" in rec:
                rec["mesh"] = None


def _assemble_flower_cluster(qs, sp, it, ip, flower_one, parts, flower_pts, seed=0,
                             flower_anchors=None):
    """**一个花序簇的装配**（定则：先长柄，再在柄上撒点，花从点位长出）。

    ① 枝上着生点 ──长出──► 短枝 spur
    ② 短枝顶端 ──撒点──► N 个点位（伞形放射）
    ③ 每个点位 ──长出──► 一根花柄（植株器官，末端下垂）
    ④ 每根花柄顶端 ──插──► 一朵花（按柄末端切线对齐）

    ⇒ **花柄数 == 花数**（不再出现 1 柄 5 花、每朵悬空）。
    返回本簇的花数。
    """
    from engine.flower.organs import clone_mesh
    n_ped = 0
    host = np.asarray(it["host_attach_point"], np.float64)
    r_host = 1.5
    try:
        _stn = None
        _r_host = float(it.get("radius") or it.get("host_radius") or 1.5)
    except Exception:
        _r_host = 1.5
    # ① 短枝：**不再单独建 spur 圆管**。花柄直接从母枝着生点长出
    #    （梅等近无梗簇生：母枝 → 花柄 → 花；先长一根独立短枝会在花与茎之间
    #    多出一截粗绿锥，与花柄条带粗细/截面双跳变，2026-11-13 截图违和定位）。
    _mode = str(it.get("mode", "axillary") or "axillary").strip().lower()
    _stip = np.asarray(host, np.float64)
    _stan = _unit_vec(np.asarray(it.get("insertion_axis", (0, 1, 0)), np.float64))
    _srad = _r_host
    # ② 撒点
    n_pts = max(1, int(getattr(ip, "flower_count", 5)))
    jit = float(qs.get("flower_tilt_jitter_deg", ["8"])[0])
    scale = float(it.get("scale", 1.0))
    # 逐朵尺度/朝向随机（只作用于花几何，柄端着生点不动）。种子按簇 seed + 朵序派生。
    _sc_jit = float(qs.get("flower_scale_jitter", [_d("flower.placement.scale_jitter")])[0])
    _roll_jit = float(qs.get("flower_roll_jitter_deg", [_d("flower.placement.roll_jitter_deg")])[0])
    _roll_base = float(it.get("roll_deg", 0.0) or 0.0)
    # 柄长解析（簇内避让解算需要先拿到原柄长）
    ped_len = None
    # 优先级按层级：整株花柄是植株器官，顶层 `flower_peduncle_mm` 最高优先；
    # `organ.pedicel_length_mm` / 平铺 `pedicel_length_mm` 是单花视图的自带花梗
    # （O1 层，花朵 tab 用），仅作旧 preset 兜底，不许反过来遮蔽植株花柄。
    # 两套口径一起认（2026-11-14 振东报「web 拉花柄长度，整株不避让」）。
    for _k in ("flower_peduncle_mm", "pedicel_length_mm",
               "organ.pedicel_length_mm", "flower.pedicel_length_mm"):
        if _k in qs:
            try:
                _v = qs[_k]
                ped_len = float(_v[0] if isinstance(_v, (list, tuple)) and len(_v) else _v)
            except Exception:
                ped_len = None
            break
    if ped_len is None:
        ped_len = float(_d("flower.coef.peduncle_default_length_mm"))
    # **轴不落网格时的兜底花梗**（2026-11-30 振东报「花朵悬浮、没有花梗」）：
    # 轴体网格已被禁用（`axis_render` 废弃、`_plan_axis_body` 只回剖面），
    # 卡里再写 `flower_peduncle_mm=0` 就走「无柄 ⇒ 花坐在轴面」——可那个面现在是空的，
    # 整簇直接落在茎尖外侧、两花又被 branch_angle 甩到两侧 ⇒ 看上去悬空。
    # 规则：轴是实体形态（胶囊/锥/纺锤/球…）且半径>0 ⇒ 最少给一段梗接回茎尖。
    if ped_len <= 0.05:
        _ash = str(getattr(ip, "axis_shape", "tube") or "tube").lower()
        _ar = float(getattr(ip, "axis_radius_mm", 0.0) or 0.0)
        _abd = str(getattr(ip, "axis_body", "") or "").lower()
        if _ash not in ("none", "tube") and _ar > 0.0 and _abd not in ("continuum", "none"):
            ped_len = max(3.0, 2.0 * _ar)
    # 下垂角解析（避让解算需要原下垂角估算水平外展折损）
    _bend_q = None
    for _bk in ("flower_peduncle_droop_deg", "pedicel_bend_deg",
                "organ.pedicel_bend_deg", "flower.pedicel_bend_deg"):
        if qs.get(_bk) is not None:
            _bend_q = qs.get(_bk)
            break
    if _bend_q is not None:
        bend = float(_bend_q[0] if isinstance(_bend_q, (list, tuple)) else _bend_q)
    else:
        _sa, _, _, _ = _chain_ctx(qs)
        bend = _auto_pedicel_droop(ped_len, float(_sa.length_mm))
    # 花径 D（避让口径）：实体花模板包围盒最大轴 × 簇缩放；quad 用卡边长。
    _wf0 = _plant_flower_workflow(qs)
    if _wf0 == "quad":
        D = float(qs.get("flower_quad_size_mm", [30])[0] or 30)
    else:
        # 花径口径 = 包围盒最大轴，但不小于「花瓣展开直径」2×(瓣长×簇缩放)。
        # 低模花的包围盒只包住花冠内圈（实测 3.0 mm，而花瓣展开 10 mm）⇒ 只用包围盒
        # 会把避让半径算小一半，簇内照样穿插（2026-11-14 实测弦距 3.05 mm）。
        _D_bbox = _flower_bbox_diameter(flower_one) * scale
        try:
            _petal_len = float(getattr(_chain_ctx(qs)[0], "length_mm", 0.0))
        except Exception:
            _petal_len = 0.0
        D = max(_D_bbox, 2.0 * _petal_len * scale)
    # T-16/O-07：花头俯仰下垂。显式 head_droop_deg 优先；auto=1 走规则；默认 0 不俯仰。
    from engine.flower.head_droop import auto_head_droop, apply_head_droop  # noqa: E402
    _hd_q = qs.get("head_droop_deg")
    if _hd_q is not None:
        head_droop = float(_hd_q[0] if isinstance(_hd_q, (list, tuple)) else _hd_q)
    elif str(qs.get("head_droop_auto", ["0"])[0]).lower() in ("1", "true", "on", "yes"):
        head_droop = auto_head_droop(
            D, ped_len,
            base=float(_d("flower.coef.head_droop_base_deg")),
            diameter_gain=float(_d("flower.coef.head_droop_diameter_gain")),
            length_gain=float(_d("flower.coef.head_droop_length_gain")),
            diameter_ref_mm=float(_d("flower.coef.head_droop_diameter_ref_mm")),
            length_ref_mm=float(_d("flower.coef.head_droop_length_ref_mm")),
            max_deg=float(_d("flower.coef.head_droop_max_deg")))
    else:
        head_droop = 0.0
    # 类型归一化（前缀别名/未实现类型降级）；多花序模板判定与着生模式正交：
    # terminal/axillary 只决定长在枝顶还是叶腋，拓扑由花序类型决定。
    _t_type, _tnote = normalize_infl_type(getattr(ip, "inflorescence_type", ""))
    if _tnote and _tnote != "unsupported":
        _STATS.setdefault("infl_type_notes", []).append(
            "%s: %s" % (getattr(ip, "inflorescence_type", ""), _tnote))
    _multi = n_pts > 1 and _t_type not in ("capitulum", "solitary")
    if _mode == "terminal":
        _lean = _unit_vec(np.asarray(it.get("flower_axis",
                                            it.get("insertion_axis", (0.0, 1.0, 0.0))),
                                      np.float64))
        # **多花花序**（伞房/伞形/总状/穗状/聚伞）：整簇由 `build_inflorescence`
        # 按花序拓扑摆好，克隆到着生点 —— 不走逐朵放射撒点。头状 capitulum 由
        # 花茎段路径（flower_stem）接管。
        if not _multi:
            # **顶生单花**：花**直插茎顶** —— 花轴 = 茎顶切线 + `flower_tilt_deg` 的倾角。
            # 簇撒点张角对顶生单花无意义（只有一朵，没有簇可撒）⇒ 不撒歪。
            # 横滚基准 = 站标架的径向 U（`radial_ref`）。
            pts = [(_lean, 0.0, 1.0)]
            _roll_ref = np.asarray(it.get("radial_ref", (0.0, 0.0, 1.0)), np.float64)
        else:
            pts = []
            _roll_ref = np.asarray(it.get("flower_axis", (0.0, 0.0, 1.0)), np.float64)
    else:
        _is_cap = (_wf0 == "quad" and _t_type == "capitulum")
        if _multi and not _is_cap:
            # 腋生多花：序模板在下方整簇克隆，不走逐朵伞形撒点。
            pts = []
        elif _is_cap:
            # 头状花序：整花序一张卡，不存在逐朵花避让，保持原撒点。
            pts = _cluster_points(it, ip, n_pts, jit, seed)
        else:
            # **簇内花-花避让**：按花径 D / 花数 N / 柄长 L / 下垂角闭式解算
            # 张角、柄长、下垂角，保证相邻花心距 ≥ 花径×间隙系数；只避花冠，花萼不管。
            br0 = float(getattr(ip, "branch_angle_deg",
                                _d("flower.coef.cluster_spread_default_deg")))
            br_used, ped_len, bend = _cluster_avoidance(n_pts, D, ped_len, br0, bend)
            _STATS.setdefault("cluster_avoid", []).append(
                (n_pts, round(D, 1), round(br0, 1), round(br_used, 1),
                 round(ped_len, 1), round(bend, 1)))
            pts = _cluster_points(it, ip, n_pts, jit, seed, spread_deg=br_used)
        _roll_ref = np.asarray(it.get("flower_axis", (0.0, 0.0, 1.0)), np.float64)
    # 先分流再建模板：quad 不构建实体花；lowpoly 是整株默认及旧 mesh 的回落。
    _cluster_flower_wf = _plant_flower_workflow(qs)
    _flower_is_lowpoly = _cluster_flower_wf == "lowpoly"
    _flower_is_quad = _cluster_flower_wf == "quad"
    _STATS["flower_workflow"] = _cluster_flower_wf
    # **成熟度**（seed 派生，按簇）⇒ 该簇的花用对应成熟度建
    _mat = _flower_maturity(qs, int(seed))
    _fl = flower_one
    if (not _flower_is_quad) and _mat < 0.999:
        from engine.flower.full import build_full_flower as _bff
        # ⚠ 缓存键**必须包含全部参数指纹**：
        #   原来只用成熟度做键（"%.2f" % _mat）⇒ 任何其它花参数（length_mm /
        #   growth_anisotropy / 舌状花长宽 …）的改动都会拿到**旧花** ⇒
        #   表现为"改了没反应"（web 端滑杆不生效 + param_exec_check 误判死参数）。
        import hashlib as _hl
        _sig = _hl.md5(repr(sorted((str(_k), list(_v) if isinstance(_v, (list, tuple)) else _v)
                                    for _k, _v in qs.items())).encode("utf-8")).hexdigest()[:16]
        _key = "%.2f|%s" % (_mat, _sig)
        _cache = _MATURITY_CACHE.setdefault(_key, {})
        if "m" not in _cache:
            _s2 = _apply_petal_lwr(qs, _apply(qs, Sources(**PRESETS["violet"])))
            _s2.nu, _s2.nv = 16, 12
            _cache["m"] = _bff(_s2, _apply_flower(qs), _apply_organ(qs), maturity=_mat)
        _fl = _cache["m"]
    _fq_tpl = None
    if _flower_is_quad:
        from engine.leaf.quad import build_flower_quad, load_tex_meta
        _ftex = str(qs.get("flower_quad_tex", [""])[0] or "")
        _fmeta = load_tex_meta(_ftex) if _ftex else {}
        _fsize = float(qs.get("flower_quad_size_mm", [30])[0] or 30)
        _fcross = str(qs.get("flower_quad_cross", [""])[0] or "").strip().lower() not in ("0", "false", "no", "off", "")
        _fq_tpl = build_flower_quad(_fsize, _fmeta.get("aspect_h_over_w", 1.0), tex=_ftex, cross=_fcross)
    # ②' **头状花序 + quad：整个花序 = 一张卡**
    # `flower_quad_tex` 画的就是一整头花序（4 苞片 + 中心小花簇）。若逐朵小花各贴一张，
    # 会在 15mm 花托（capitulum_radius_mm=7.5）上叠 22 张 50mm 卡 ⇒ 渲染成"几十朵花环状堆叠"。
    # 头状花序的小花**无梗**：整个花序只有 1 根柄、1 张卡，卡中心对齐花托。
    if _flower_is_quad and str(getattr(ip, "inflorescence_type", "") or "").strip().lower() == "capitulum":
        _up = _unit_vec(_stan if _mode == "terminal" else
                        np.asarray(it.get("insertion_axis", (0.0, 1.0, 0.0)), np.float64))
        _h = np.cross(_up, np.array([1.0, 0.0, 0.0]))
        if float(np.linalg.norm(_h)) < 1e-6:
            _h = np.cross(_up, np.array([0.0, 0.0, 1.0]))
        _h = _h / max(float(np.linalg.norm(_h)), 1e-12)
        _ptip, _ptan = _stip, _up
        _r2 = 0.0
        if ped_len > 0.05:
            _it_p = {"host_attach_point": _stip, "insertion_axis": _up}
            _pp2, _ptip, _ptan, _r2 = _peduncle_mesh(_it_p, qs, sp,
                                                length_mm=ped_len, droop_deg=bend,
                                                parent_tangent=_stan, parent_radius=_srad)
            if _pp2 is not None:
                parts.append(_pp2)
                n_ped += 1
        _L = float(getattr(_fq_tpl, "flower_quad", {}).get("size_mm") or _fsize)
        _R = _leaf_frame(_h, _up)                       # 卡平躺，法线沿花序轴
        _t = np.asarray(_ptip, np.float64) - _h * (0.5 * _L)   # 卡中心对齐花托
        _q = clone_mesh(_fq_tpl)
        _rng_h = np.random.default_rng(
            __import__("engine.rng", fromlist=["derive_seed"]).derive_seed(
                int(seed), "flower.cluster.head"))
        _h_sc = 1.0 + float(_rng_h.normal(0.0, _sc_jit)) if _sc_jit > 0 else 1.0
        _h_roll = float(_rng_h.uniform(-_roll_jit, _roll_jit)) if _roll_jit > 0 else 0.0
        _R = _roll_local(_R, (0.0, 1.0, 0.0), _h_roll)
        _place_mesh(_q, _R, _t, scale * _h_sc)
        parts.append(_q)
        flower_pts.append(np.asarray(_q.positions, np.float64).reshape(-1, 3))
        if flower_anchors is not None:
            flower_anchors.append(np.asarray(_ptip, np.float64).reshape(3))
        _STATS.setdefault("n_pedicels", 0)
        _STATS["infl_cache_hits"] = _INFL_CACHE_HITS
        _STATS["n_pedicels"] += n_ped
        return 1
    # **多花花序：整簇模板克隆**（terminal/axillary 同路径；corymb/umbel/raceme/
    # spike/cyme 及降级类型）。序轴 + 各花位置/花梗由 `build_inflorescence` 按花序
    # 拓扑在局部坐标摆好；先长一段花序梗把簇托到着生点之外，再把整簇对齐梗尖
    # 切线克隆上去。局部 +Y = 序轴方向，对齐梗尖切线。
    if _multi:
        _up = _unit_vec(_stan)
        # **不再给整簇长一根外层花序梗**（2026-12-07）：花柄是一朵花一根，
        # 从序轴表面长到花托；簇本身直接落在茎尖/枝梢上，不再叠一层"总柄"。
        _ptip, _ptan = np.asarray(_stip, np.float64), _up
        _rtip = 0.0
        _R = _leaf_frame(_ptan, np.asarray(it.get("radial_ref", (0.0, 0.0, 1.0)), np.float64))
        # 序轴整穗姿态（axis_droop_deg，绝对俯仰，相对世界竖直）：
        #   0=直立朝上 +Y，90=水平朝外，180=垂直朝下；水平方位继承梗切线朝向。
        # 不做相对梗切线的 0–180° 刚体翻转——花梗已下垂时再绕局部轴翻正角，穗会反翘朝上。
        _droop = float(getattr(ip, "axis_droop_deg", 0.0) or 0.0)
        if abs(_droop) > 1e-12:
            _th = np.deg2rad(_droop)
            _horiz = np.array([float(_ptan[0]), 0.0, float(_ptan[2])])
            _nh = float(np.linalg.norm(_horiz))
            _horiz = _horiz / _nh if _nh > 1e-9 else np.array([1.0, 0.0, 0.0])
            _y2 = _horiz * np.sin(_th) + np.array([0.0, 1.0, 0.0]) * np.cos(_th)
            _ny = float(np.linalg.norm(_y2))
            _y2 = _y2 / _ny if _ny > 1e-9 else np.array([0.0, 1.0, 0.0])
            _z = _R[:, 2] - _y2 * float(np.dot(_R[:, 2], _y2))
            _nz = float(np.linalg.norm(_z))
            _z = _z / _nz if _nz > 1e-9 else np.array([0.0, 0.0, 1.0])
            _x = np.cross(_y2, _z)
            _nx = float(np.linalg.norm(_x))
            _x = _x / _nx if _nx > 1e-9 else np.array([1.0, 0.0, 0.0])
            _R = np.stack([_x, _y2, _z], axis=1)
        # **轴归茎**（docs/234 §2）：不延拓、不加长茎；花直接坐在主茎/花梗表面。
        _inf0, _nf = _build_inflorescence_template(qs, sp_override=sp)
        if _inf0 is not None and getattr(_inf0, "n_verts", 0):
            _rng_h = np.random.default_rng(
                __import__("engine.rng", fromlist=["derive_seed"]).derive_seed(
                    int(seed), "flower.cluster.infl"))
            _h_sc = 1.0 + float(_rng_h.normal(0.0, _sc_jit)) if _sc_jit > 0 else 1.0
            _h_roll = float(_rng_h.uniform(-_roll_jit, _roll_jit)) if _roll_jit > 0 else 0.0
            _R = _roll_local(_R, (0.0, 1.0, 0.0), _h_roll)
            _q = clone_mesh(_inf0)
            if not getattr(_q, "flower_quad", None):
                _q.kind = "flower"
            # **对齐点 = 花序基部（模板原点），不是包围盒最低点**（2026-12-07 修正）：
            # 引擎已按契约把模板局部化到 `zone_origin.position`（花序基部 = 茎尖中心），
            # 花梗根正好落在 y≈0。旧实现在这里再减一次 `_qy.min()`（最低花瓣尖），
            # 等于把整簇抬高「花瓣下垂深度」⇒ 梗根离开枝条、悬在花簇上方几毫米到十几毫米
            # （振东 2026-12-07 报「花梗起点悬浮、不是从茎枝上生出来」）。
            # 原点对齐到 `_ptip` 即可，梗根自然贴住着生点。
            _place_mesh(_q, _R, np.asarray(_ptip, np.float64), scale * _h_sc)
            parts.append(_q)
            flower_pts.append(np.asarray(_q.positions, np.float64).reshape(-1, 3))
            if flower_anchors is not None:
                flower_anchors.append(np.asarray(_ptip, np.float64).reshape(3))
            _STATS.setdefault("n_pedicels", 0)
            _STATS["infl_cache_hits"] = _INFL_CACHE_HITS
            _STATS["n_pedicels"] += n_ped
            return int(_nf)
    for d, _az, _lr in pts:
        _it_p = {"host_attach_point": _stip, "insertion_axis": d}
        if ped_len <= 0.05:
            # **茎就是花梗**：不另长花梗，花直接坐在着生点上
            _pp, _ptip, _ptan, _rtip = None, np.asarray(_stip, np.float64), _unit_vec(d), 0.0
        else:
            _pp, _ptip, _ptan, _rtip = _peduncle_mesh(_it_p, qs, sp, length_mm=ped_len,
                                               droop_deg=bend,
                                               parent_tangent=_stan, parent_radius=_srad)
            if _pp is not None:
                parts.append(_pp)
                n_ped += 1
        # T-16/O-07：花头相对柄端切线叠加俯仰下垂（head_droop=0 时原样）
        _ptan_eff = (apply_head_droop(_ptan, head_droop)
                     if abs(head_droop) > 1e-12 else _ptan)
        R = _leaf_frame(_ptan_eff, _roll_ref)
        # 逐朵随机：scale 倍率 + 绕花轴（局部 +Y）自转；种子按簇 seed + 朵序派生
        from engine.rng import derive_seed as _ds
        _frng = np.random.default_rng(_ds(int(seed), "flower.cluster.%d" % len(flower_pts)))
        _d_sc = 1.0 + float(_frng.normal(0.0, _sc_jit)) if _sc_jit > 0 else 1.0
        _d_roll = _roll_base + (float(_frng.uniform(-_roll_jit, _roll_jit)) if _roll_jit > 0 else 0.0)
        R = _roll_local(R, (0.0, 1.0, 0.0), _d_roll)
        q = clone_mesh(_fq_tpl if _flower_is_quad else _fl)
        if not _flower_is_quad:
            q.kind = "flower"          # 导出按材质分组：花 ≠ 茎（plant_export_quad）
        # 接缝嵌入：花托沿柄切线反向压入一个柄顶半径，盖住柄端接缝；
        # 只平移几何，不改任何顶点色/法线（颜色仍各部件原样）。
        _embed = float(_rtip)
        _t = np.asarray(_ptip, np.float64) - _ptan * _embed
        _place_mesh(q, R, _t, scale * _d_sc)
        parts.append(q)
        flower_pts.append(np.asarray(q.positions, np.float64).reshape(-1, 3))
        if flower_anchors is not None:
            flower_anchors.append(np.asarray(_ptip, np.float64).reshape(3))
    _STATS.setdefault("n_pedicels", 0)
    _STATS["infl_cache_hits"] = _INFL_CACHE_HITS
    _STATS["n_pedicels"] += n_ped
    return len(pts)


# 最终渲染用的茎网格（已过 LOD + 减面）。撒点必须落在这个面上 ——
# `stations` 是从**解析骨架**算的，减面后网格顶点已经挪过，两者不是同一个面。
_STEM_SURF = {"P": None, "F": None, "C": None, "COL": None}


def _set_stem_surface(mesh):
    """登记最终茎网格（供簇根吸附）。`mesh` 是已减面的 `stem_m`。"""
    try:
        P = np.asarray(mesh.positions, np.float64).reshape(-1, 3)
        F = np.asarray(mesh.faces, np.int32).reshape(-1, 3)
        if not len(P) or not len(F):
            return
        _STEM_SURF["P"] = P
        _STEM_SURF["F"] = F
        _STEM_SURF["C"] = P[F].mean(axis=1)
        # **树干真实顶点色**（2026-12-07 振东：花柄比树干浅）：
        # `sp.color.base_*` 只是基色，(22,0.45,0.32)→rgb(0.464,0.282,0.176)；
        # 但茎网格实际着色是 (0.292,0.140,0.052)（基色再乘材质/明暗系数）。
        # 花柄必须用后者，否则整株里细梗明显发白。
        try:
            _alb = np.asarray(mesh.albedo, np.float64).reshape(-1, mesh.albedo.shape[-1])
            if _alb.shape[-1] >= 3 and len(_alb):
                _STEM_SURF["COL"] = [float(v) for v in np.median(_alb[:, :3], axis=0)]
        except Exception:
            pass
    except Exception:
        _STEM_SURF["P"] = None


def _pt_tri_dist2(p, a, b, c):
    """点到三角形的平方距离 + 最近点（Ericson, Real-Time Collision Detection 5.1.5）。"""
    ab = b - a; ac = c - a; ap = p - a
    d1 = float(ab @ ap); d2 = float(ac @ ap)
    if d1 <= 0.0 and d2 <= 0.0:
        q = a
    else:
        bp = p - b
        d3 = float(ab @ bp); d4 = float(ac @ bp)
        if d3 >= 0.0 and d4 <= d3:
            q = b
        else:
            vc = d1 * d4 - d3 * d2
            if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
                v = d1 / (d1 - d3) if abs(d1 - d3) > 1e-12 else 0.0
                q = a + ab * v
            else:
                cp = p - c
                d5 = float(ab @ cp); d6 = float(ac @ cp)
                if d6 >= 0.0 and d5 <= d6:
                    q = c
                else:
                    vb = d5 * d2 - d1 * d6
                    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
                        w = d2 / (d2 - d6) if abs(d2 - d6) > 1e-12 else 0.0
                        q = a + ac * w
                    else:
                        va = d3 * d6 - d5 * d4
                        if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
                            den = (d4 - d3) + (d5 - d6)
                            w = (d4 - d3) / den if abs(den) > 1e-12 else 0.0
                            q = b + (c - b) * w
                        else:
                            den = va + vb + vc
                            if abs(den) < 1e-12:
                                q = a
                            else:
                                v = vb / den; w = vc / den
                                q = a + ab * v + ac * w
    d = p - q
    return float(d @ d), q


def _closest_pts_on_tris(p, A, B, C):
    """向量化「点到一批三角形」最近点（Ericson 5.1.5 的区域判定，逐分支布尔掩码）。"""
    ab = B - A; ac = C - A; ap = p - A
    d1 = np.einsum("ij,ij->i", ab, ap); d2 = np.einsum("ij,ij->i", ac, ap)
    bp = p - B; d3 = np.einsum("ij,ij->i", ab, bp); d4 = np.einsum("ij,ij->i", ac, bp)
    cp = p - C; d5 = np.einsum("ij,ij->i", ab, cp); d6 = np.einsum("ij,ij->i", ac, cp)
    va = d3 * d6 - d5 * d4; vb = d5 * d2 - d1 * d6; vc = d1 * d4 - d3 * d2
    denom = va + vb + vc
    safe = np.abs(denom) > 1e-12
    den = np.where(safe, denom, 1.0)
    v = np.where(safe, vb / den, 0.0); w = np.where(safe, vc / den, 0.0)
    Q = A + ab * v[:, None] + ac * w[:, None]
    # 区域优先级与标量版一致：A > B > AB边 > C > AC边 > BC边 > 内部
    m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    denb = (d4 - d3) + (d5 - d6); ok = np.abs(denb) > 1e-12
    wb = np.where(ok, (d4 - d3) / np.where(ok, denb, 1.0), 0.0)
    Q = np.where(m[:, None], B + (C - B) * wb[:, None], Q)
    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    dena = d2 - d6; ok = np.abs(dena) > 1e-12
    wa = np.where(ok, d2 / np.where(ok, dena, 1.0), 0.0)
    Q = np.where(m[:, None], A + ac * wa[:, None], Q)
    m = (d6 >= 0) & (d5 <= d6)
    Q = np.where(m[:, None], C, Q)
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    denab = d1 - d3; ok = np.abs(denab) > 1e-12
    vab = np.where(ok, d1 / np.where(ok, denab, 1.0), 0.0)
    Q = np.where(m[:, None], A + ab * vab[:, None], Q)
    m = (d3 >= 0) & (d4 <= d3)
    Q = np.where(m[:, None], B, Q)
    m = (d1 <= 0) & (d2 <= 0)
    Q = np.where(m[:, None], A, Q)
    d = p - Q
    return np.einsum("ij,ij->i", d, d), Q


def _snap_to_stem_surface(p, k=10):
    """把点吸附到**最终茎网格的三角面**上。返回 (最近点, 距离)。"""
    P = _STEM_SURF.get("P"); F = _STEM_SURF.get("F"); C = _STEM_SURF.get("C")
    if P is None or F is None or C is None:
        return None, None
    p = np.asarray(p, np.float64).reshape(3)
    diff = C - p
    dd = np.einsum("ij,ij->i", diff, diff)
    kk = min(int(k), len(dd))
    cand = np.argpartition(dd, kk - 1)[:kk] if kk < len(dd) else np.arange(len(dd))
    fi = F[cand]
    d2, Q = _closest_pts_on_tris(p, P[fi[:, 0]], P[fi[:, 1]], P[fi[:, 2]])
    j = int(np.argmin(d2))
    best_d2 = float(d2[j]); best_q = Q[j]
    # 大三角形（减面后边长可到十几 mm）会让「质心最近 k 个」漏掉真正的最近面
    # ⇒ 结果 >1mm 时补一轮全量搜索（只对少数点发生，向量化后仍然很快）。
    if best_d2 > 1.0 and len(C) <= 120000:
        d2a, Qa = _closest_pts_on_tris(p, P[F[:, 0]], P[F[:, 1]], P[F[:, 2]])
        ja = int(np.argmin(d2a))
        if float(d2a[ja]) < best_d2:
            best_d2 = float(d2a[ja]); best_q = Qa[ja]
    return best_q, float(np.sqrt(max(best_d2, 0.0)))

def _attach_to_stations(host, stations):
    """把点压到**枝条骨架折线的表面**（2026-12-07）。

    茎/枝网格就是这些站点（中心线 + 半径）扫出来的，所以「再往外的偏移」用
    『投影到最近线段 + 该处插值半径』就是解析真值，不需要 mesh。
    旧实现只用 `station_index` 那一个站点推方位（索引给错时偏差可达 14.8mm）。
    2026-12-22：多段折线投影改 numpy 向量化（每株整株调用 48 次，累计是冷启动
    最大头之一）；结果与逐段循环完全一致（取 err 最小，同值取首个）。
    """
    try:
        P = np.array([np.asarray(st["position"], np.float64).reshape(3)
                      for st in stations], dtype=np.float64)
        R = np.array([float(st.get("radius") or 1.5) for st in stations], dtype=np.float64)
    except Exception:
        return host
    if len(P) == 0:
        return host
    h = np.asarray(host, np.float64).reshape(3)
    if len(P) == 1:
        best_pnt = P[0]
    else:
        a = P[:-1]; b = P[1:]
        ab = b - a
        L2 = np.einsum("ij,ij->i", ab, ab)
        den = np.where(L2 > 1e-12, L2, 1.0)
        t = np.where(L2 > 1e-12, np.einsum("ij,ij->i", h - a, ab) / den, 0.0)
        t = np.clip(t, 0.0, 1.0)
        pnt = a + ab * t[:, None]
        r = R[:-1] * (1.0 - t) + R[1:] * t
        d = np.linalg.norm(h - pnt, axis=1)
        err = np.abs(d - r)
        best_pnt = pnt[int(np.argmin(err))]
    # **优先吸附到最终减面后的茎网格三角面**（2026-12-07 振东的诊断）：
    # `stations` 由解析骨架算出，而茎网格过了 LOD + `decimate_stem`，顶点已位移
    # ⇒ 折线点可能落在"已经不存在的茎"上，花就悬空。有最终网格时以网格为准。
    try:
        _q, _d = _snap_to_stem_surface(h)
        if _q is not None:
            return np.asarray(_q, np.float64).reshape(3)
    except Exception:
        pass
    # **落在枝条中心线，不是表面**（2026-12-07 振东定则）：
    # 枝管是实心载体，梗从轴心往外长、穿过枝身 ⇒ 视觉上「从枝里生出来」。
    # 落到表面（`pnt + 法向*r`）时，站点半径与实际扫掠网格一有偏差就整簇悬空
    # （实测 3/46 簇偏 8–15mm）；落到中心线则完全不依赖半径，任何半径都对。
    return best_pnt

def _unit_vec(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else np.array([0.0, 1.0, 0.0])


def _plan_axis_body(ipv, plan, spine, parts):
    """**中心体轴**（docs/136）：实体花序轴沿 plan zone 脊柱段 sweep 成网格。

    仅当档案给了独立轴体形态（``axis_shape != none``）且 ``axis_radius_mm > 0`` 时
    造；``continuum/none`` 细脊由主茎承载，不建独立网格。返回剖面半径表
    ``(ts, prof)`` 供花着生面插值；无实体轴返回 ``None``。

    轴体几何（形状/粗细/材质）与二级撒点正交：本函数只造"骨"，花位仍由 plan slots 定。
    """
    if ipv is None or plan is None or spine is None:
        return None
    shape = str(getattr(ipv, "axis_shape", "tube") or "tube")
    r0 = float(getattr(ipv, "axis_radius_mm", 0.0) or 0.0)
    body = str((plan.meta or {}).get("mech", {}).get("axis_body") or "").strip().lower()
    if shape == "none" or r0 <= 1e-6:
        return None
    # continuum + tube 是主茎延续的细脊，由主茎承载，不重复造独立网格；
    # 非 tube 形态（胶囊/锥/纺锤/球）或非 continuum 轴体才建实体中心体。
    if body == "continuum" and shape == "tube":
        return None
    L = float(plan.zone.consumes_mm) or float(getattr(ipv, "axis_length_mm", 0.0) or 0.0)
    if L <= 1e-9:
        return None
    from engine.flower.inflorescence import _axis_profile
    ys, prof = _axis_profile(shape, L, r0, n=16)
    prof = np.asarray(prof, np.float64)
    ts = np.linspace(0.0, 1.0, len(prof))
    # **轴不落网格**（2026-11-30 振东）：这里只把剖面半径表交回给花位/着生面，
    # 不再 `_axis_tube_radii` 造实体中心体 —— 否则整株里会多出一枚锥/囊/球，
    # 花盖不住时就露出一个"多余的大圆锥"（本轮实测被误认成花序本体）。
    return ts, prof


def _assemble_plan_slots(qs, sp, plan, parts, flower_pts, flower_anchors, seed=0,
                         ipv=None, spine=None):
    """**两级撒点 · C 层生长调度**（docs/234 §4.1/§4.3）。

    B 层 FloralPlan 的两级布局：
      一级撒点 = ``plan.nodes``（承花节点 / 花序原点；位置/切线/标架/半径全部来自
                 脊柱采样，不另起局部坐标系）；
      二级撒点 = ``node.slots``（单花方位角 / 梗长 / 倾角，按花序类型规则排布）。
    每个 slot 复用 docs/120 §4 子枝流程：花梗子枝 → 柄顶插花。
    **不克隆整簇花序模板**（不走旧刚体搬运路径）；head / fleshy / receptacle /
    spadix 等整盘单元由调用方保留模板路径，不进本函数。

    返回长出的花数。
    """
    import math as _m
    from dataclasses import asdict as _asdict
    from engine.flower.organs import clone_mesh

    wf = _plant_flower_workflow(qs)
    _FS = float((qs.get("flower_scale") or ["1"])[0] or 1.0)   # 花序缩放（全局倍率）
    # **花柄基准长**（2026-12-07）：整株「花柄长」= 基准；每根实际长度 = 基准 × 档位比例。
    # 键缺省时回落 `flower.coef.pedicel_pedicellate_mm`（= plan 的 pedicellate 档原值），
    # 保证没写这个键的 preset 外观不变。
    from engine.flower.inflorescence_plan import coef as _coef_ped
    _PED_REF = float(_coef_ped("flower.coef.pedicel_pedicellate_mm"))
    # **归一化基准 = 本簇最长那根 plan 花柄**：`flower_peduncle_mm` 的语义是
    # 「最长花柄的绝对长度」，其余按 plan 档位比例缩短（cyme 下长上短、spike 全 0）。
    # 这样单一滑杆对所有花序类型都直观：调 30 = 最长那根 30mm，短梗按比例跟着走。
    _ped_max = 0.0
    try:
        for _nd in (getattr(plan, "nodes", None) or []):
            for _sl0 in (getattr(_nd, "slots", None) or []):
                _pm0 = float(getattr(_sl0, "pedicel_mm", 0.0) or 0.0)
                if _pm0 > _ped_max:
                    _ped_max = _pm0
    except Exception:
        _ped_max = 0.0
    if _ped_max <= 1e-9:
        _ped_max = _PED_REF
    _pbq = qs.get("flower_peduncle_mm")
    _pbv = _pbq[0] if isinstance(_pbq, (list, tuple)) and _pbq else _pbq
    try:
        _ped_base = float(_pbv) if _pbv is not None else _ped_max
    except Exception:
        _ped_base = _ped_max
    # 单朵花模板：实体低模（独立减面）；quad 工作流建花卡模板
    flower_one = None
    fq_tpl = None
    if wf == "quad":
        from engine.leaf.quad import build_flower_quad, load_tex_meta
        _ftex = str(qs.get("flower_quad_tex", [""])[0] or "")
        _fmeta = load_tex_meta(_ftex) if _ftex else {}
        _fsize = float(qs.get("flower_quad_size_mm", [30])[0] or 30)
        _fcross = str(qs.get("flower_quad_cross", [""])[0] or "").strip().lower() not in (
            "0", "false", "no", "off", "")
        fq_tpl = build_flower_quad(_fsize, _fmeta.get("aspect_h_over_w", 1.0),
                                   tex=_ftex, cross=_fcross)
    else:
        flower_one = _single_flower_mesh(
            qs, stem_color=(float(sp.color.base_hue), float(sp.color.base_saturation),
                            float(sp.color.base_lightness)))
        flower_one = _organ_decimate(qs, "decimate_flower", flower_one)

    _sc_jit = float(qs.get("flower_scale_jitter",
                           [_d("flower.placement.scale_jitter")])[0])
    _roll_jit = float(qs.get("flower_roll_jitter_deg",
                             [_d("flower.placement.roll_jitter_deg")])[0])

    # 下垂角：显式 organ/花区键优先；缺省按柄长/花长自动解算（与簇装配同口径）。
    bend = None
    for bk in ("flower_peduncle_droop_deg", "pedicel_bend_deg",
               "organ.pedicel_bend_deg", "flower.pedicel_bend_deg"):
        if qs.get(bk) is not None:
            _bv = qs[bk]
            bend = float(_bv[0] if isinstance(_bv, (list, tuple)) and _bv else _bv)
            break
    if bend is None:
        _sa, _, _, _ = _chain_ctx(qs)
        bend = _auto_pedicel_droop(1.0, float(_sa.length_mm))

    # 实体中心体轴（胶囊/肉质轴等）；返回剖面半径表供花贴着生面。
    _axis_prof = _plan_axis_body(ipv, plan, spine, parts)
    zone_L = max(float(plan.zone.s_end_mm) - float(plan.zone.s_start_mm), 1e-9)

    n = 0

    def _ortho_frame(T):
        """由子轴切线构造正交标架 U/V（子轴节点 plan 未存 U/V）。"""
        ref = np.array([0.0, 0.0, 1.0]) if abs(T[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        U = np.cross(T, ref)
        un = float(np.linalg.norm(U))
        U = U / un if un > 1e-9 else np.array([1.0, 0.0, 0.0])
        V = np.cross(T, U)
        return U, V

    def _grow_slot(sl, pos, T, U, V, r):
        """长单个 slot 的花梗子枝 + 柄顶插花；nonlocal n 累计花数。"""
        nonlocal n
        ang = _m.radians(float(sl["angle_deg"]))
        radial = U * _m.cos(ang) + V * _m.sin(ang)
        rn = float(np.linalg.norm(radial))
        radial = radial / rn if rn > 1e-9 else np.array([1.0, 0.0, 0.0])
        tilt = _m.radians(float(sl["tilt_deg"]))
        axis = T * _m.cos(tilt) + radial * _m.sin(tilt)
        an = float(np.linalg.norm(axis))
        axis = axis / an if an > 1e-9 else np.array([0.0, 1.0, 0.0])
        # **这条路径必须用轴面点**：`_assemble_plan_slots` 的 `host` 是最终世界坐标、
        # 直接当梗根用（不再经装配平移），基准 `pos` 是轴心 ⇒ 不加半径，梗就长在茎里、
        # 花整体贴着茎、起点「陷进去」（2026-12-07 振东：单朵花起点脱离茎）。
        # 与模板路径不同：模板的 `base` 是对局部原点，装配时原点已被对到表面点，
        # 所以模板里**不能**再加半径（加了就悬空）。两条路径基准不同，不要一起改。
        host = pos + radial * r
        # **一朵花一根花柄**（2026-12-07 定则）：长度 = 基准 × 该朵的档位比例。
        # 比例来自 FloralPlan（sessile 0 / short 0.6 / pedicellate 1.0 / unequal 按 rank 递减），
        # 所以伞形还是伞形、穗状还是无柄；整株「花柄长」只做整体缩放。
        # 旧实现把 `flower_peduncle_mm` 当绝对值盖在每一朵上（30 ⇒ 14 朵各 30mm），
        # 且 `ped<=0` 时按 `max(3, 2r)` 兜底 ⇒ 0 比 20 还长（clivia 10 / hyacinth 28）。
        _ped_ratio = max(0.0, float(sl.get("pedicel_mm") or 0.0)) / max(_ped_max, 1e-9)
        ped = _ped_base * _ped_ratio
        scale = float(sl.get("scale") or 1.0)
        it = {"host_attach_point": host, "insertion_axis": axis, "host_radius": r}
        if ped <= 1e-9:
            pp, tip, tan, rtip = None, host, axis, 0.0
        else:
            pp, tip, tan, rtip = _peduncle_mesh(
                it, qs, sp, length_mm=ped, droop_deg=bend,
                parent_tangent=T, parent_radius=r)
            if pp is not None:
                parts.append(pp)
                # 口径修正（2026-12-07）：n_pedicels = **真的长出来的花柄根数**，
                # 不再等于花数（ped=0 时一根都没有，旧口径照样报 N）。
                _STATS["n_pedicels"] = int(_STATS.get("n_pedicels", 0)) + 1
        R = _leaf_frame(tan, radial)
        from engine.rng import derive_seed as _ds
        _rng = np.random.default_rng(_ds(int(seed), "flower.plan.%d" % n))
        d_sc = 1.0 + float(_rng.normal(0.0, _sc_jit)) if _sc_jit > 0 else 1.0
        d_roll = (float(_rng.uniform(-_roll_jit, _roll_jit))
                  if _roll_jit > 0 else 0.0)
        R = _roll_local(R, (0.0, 1.0, 0.0), d_roll)
        tpl = fq_tpl if wf == "quad" else flower_one
        if tpl is None or not getattr(tpl, "n_verts", 0):
            n += 1
            return
        q = clone_mesh(tpl)
        if wf != "quad":
            q.kind = "flower"
        embed = float(rtip)
        t = np.asarray(tip, np.float64) - tan * embed
        # ⚠ 2026-11-29：`flower_scale`（花序缩放滑杆）原来只在「无花序的 terminal/axillary」
        #   分支里生效；走 plan-slot 的花序装配（raceme/cyme/umbel…）从不读它 ⇒ 拉滑杆没反应。
        _place_mesh(q, R, t, scale * d_sc * _FS)
        parts.append(q)
        flower_pts.append(np.asarray(q.positions, np.float64).reshape(-1, 3))
        if flower_anchors is not None:
            flower_anchors.append(np.asarray(tip, np.float64).reshape(3))
        n += 1

    from engine.stem.stem import build_child_branch
    for node in plan.nodes:
        nd = node if isinstance(node, dict) else _asdict(node)
        pos = np.asarray(nd["position"], np.float64)
        T = _unit_vec(np.asarray(nd["tangent"], np.float64))
        U = np.asarray(nd.get("U", [1.0, 0.0, 0.0]), np.float64)
        V = np.asarray(nd.get("V", [0.0, 0.0, 1.0]), np.float64)
        r = max(float(nd.get("radius") or 1.5), 0.5)
        if _axis_prof is not None:
            _t = np.clip((float(nd.get("s_mm", 0.0)) - float(plan.zone.s_start_mm))
                         / zone_L, 0.0, 1.0)
            r = max(float(np.interp(_t, _axis_prof[0], _axis_prof[1])), 0.5)
        # **承花节点半径不许比真茎粗**（2026-12-01 振东报"花梗接到别的花上"）：
        #   plan 的 node.radius / 轴剖面半径可能来自**没落网格的虚拟轴**
        #   （如胶囊轴 5 mm），真茎那片只有 1–2 mm ⇒ 着生点被推到茎外 4–7 mm，
        #   梗根悬空，兜底层只能拿梗去补，补出来的针会从旁边那朵花身上穿过去。
        #   节点确实贴在主茎上时，用脊柱采样的**真实半径**封顶，梗根落回茎面。
        if spine:
            try:
                _Ppos = np.asarray(pos, np.float64).reshape(3)
                _best, _rb = 1e30, 0.0
                for _smp in spine:
                    _dp = np.asarray(_smp["position"], np.float64).reshape(3) - _Ppos
                    _d2 = float(_dp @ _dp)
                    if _d2 < _best:
                        _best, _rb = _d2, float(_smp.get("radius") or 0.0)
                _dist_n = float(np.sqrt(_best))
                if _rb > 0.0 and _dist_n <= max(3.0, 2.0 * _rb + 1.0):
                    r = min(r, _rb + 0.35)
            except Exception:
                pass
        for slot in nd["slots"]:
            sl = slot if isinstance(slot, dict) else _asdict(slot)
            ch = sl.get("children")
            if ch and ch.get("nodes"):
                # 复花序：owner slot 不挂花，先长一级侧枝，再在子轴节点上长花。
                direction = _unit_vec(np.asarray(ch["direction"], np.float64))
                c_len = float(ch["length_mm"])
                c_r0 = float(ch["radius_start_mm"])
                c_r1 = float(ch["radius_end_mm"])
                cmesh, _, _, _ = build_child_branch(
                    pos, T, r, c_len, direction, sp, kind="branch",
                    r0_mm=c_r0, r1_mm=c_r1, droop_deg=0.0, lock_frame=True)
                if cmesh is not None:
                    parts.append(cmesh)
                for cn in ch["nodes"]:
                    cpos = np.asarray(cn["position"], np.float64)
                    cT = _unit_vec(np.asarray(cn["tangent"], np.float64))
                    cU, cV = _ortho_frame(cT)
                    cr = max(float(cn.get("radius") or 0.5), 0.5)
                    for csl in cn["slots"]:
                        csl = csl if isinstance(csl, dict) else _asdict(csl)
                        _grow_slot(csl, cpos, cT, cU, cV, cr)
            else:
                _grow_slot(sl, pos, T, U, V, r)
    return n


def _autotune_flower(qs: dict, mode: str = "1"):
    """**自动调参**（2026-11-05）：搜索花瓣排列杠杆，找"形态美 + 少穿插"的组合。

    杠杆：张开角 opening_angle_deg / 自转角 self_rotation_deg /
          叠放 overlap_amount / 着生半径 insertion_radius / 轮间缩放 whorl_scale_step
    目标：轮廓光滑 + 重叠适中 + 穿插浅 + 左右对称（权重在数据层 autotune.weight.*）
    返回 (最优参数, 报告)
    """
    from engine.plant.autotune import tune_flower
    from engine.flower.full import build_full_flower

    def build_fn(q):
        fp = _apply_flower(q)
        op = _apply_organ(q)
        for k, v in (q.get("_values") or {}).items():
            if hasattr(fp, k):
                setattr(fp, k, float(v))
        s2 = _apply_petal_lwr(q, _apply(q, Sources(**PRESETS["violet"])))
        fm = build_full_flower(s2, fp, op)
        return fm, int(getattr(fp, "petal_count", 1)) * int(getattr(fp, "whorls", 1))

    return tune_flower(qs, build_fn, mode=mode,
                       seed=(qs.get("seed") or [0])[0])



def debug_part_palette(parts):
    """**部位 debug 配色 + 部位清单**（2026-11-05 振东建议）。

    每个部位（OrganMesh.kind）给一个**固定顶点色**，并产出清单：
        部位名 / 顶点数 / 包围盒 / 质心
    ⇒ 一张图 + 一份清单 ⇒ 立刻知道"那截深绿是什么部位"
    （此前只能逐个关器官试，效率极低）。

    返回 (colors[N,3], legend[dict])
    """
    import numpy as np
    def _col(kind):
        for k in (("debug.color.%s" % kind), "debug.color.default"):
            try:
                c = _d(k, None)
            except Exception:
                c = None
            if c:
                return c
        return (0.6, 0.6, 0.6)
    cols, legend, off = [], [], 0
    for prt in parts:
        kind = str(getattr(prt, "kind", "default") or "default")
        pos = np.asarray(prt.positions, np.float64)
        n = len(pos)
        rgb = tuple(float(x) for x in _col(kind))
        cols.append(np.tile(np.asarray(rgb, np.float32), (n, 1)))
        if n:
            bb0 = pos.min(axis=0); bb1 = pos.max(axis=0)
            legend.append({"kind": kind, "verts": n, "rgb": rgb,
                           "bbox_min": [round(float(x), 2) for x in bb0],
                           "bbox_max": [round(float(x), 2) for x in bb1],
                           "centroid": [round(float(x), 2) for x in pos.mean(axis=0)]})
        off += n
    return (np.concatenate(cols) if cols else np.zeros((0, 3), np.float32)), legend


def generate_plant_debug(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    """**部位 debug 版**：顶点按部位上色 + 附部位清单。

    用法：qs["debug_parts"] = ["1"]
    返回的 payload 里：
        colors        —— 部位配色（导出/渲染即得部位图）
        debug_legend  —— [{kind, verts, rgb, bbox_min/max, centroid}, ...]
    """
    import numpy as np
    payload = generate_plant(qs)
    cols, legend = debug_part_palette(_LAST_PARTS)
    payload["colors"] = np.asarray(cols, np.float32).reshape(-1).tolist()
    payload["debug_legend"] = legend
    _STATS["debug_parts"] = legend
    return payload


def generate_plant(qs: dict) -> dict:
    global _LAST_PARTS, _LAST_FLOWER_PARTS
    _want_inst = str((qs.get("plant_render") or ["full"])[0]).strip().lower() in (
        "instanced", "inst", "1", "true", "yes")
    if _want_inst:
        # 整株视口默认预览 LOD（与旧整株整株预览口径一致；导出/器官 tab 仍走各自全量）：
        # 不指定时 52k 片叶 × 1536 面 = 80M 三角，浏览器无法交互；10/0.3 = 64 面/叶。
        if "leaf_lod" not in qs:
            qs["leaf_lod"] = ["10"]
        if "decimate_leaf" not in qs:
            qs["decimate_leaf"] = ["0.3"]
    _set_decimate_from_qs(qs)
    _STATS.clear()
    """茎 + 叶（按叶序把叶装到枝上）—— DP-12 端到端。"""
    # **自动调参开关**要在 preset 重载**之前**捕获（preset 文件里没有这个键）
    _raw = qs.get("autotune")
    if _raw is None:
        _mode = "0"                     # **没给就是关**
    elif isinstance(_raw, (list, tuple)):
        _mode = str(_raw[0]) if len(_raw) else "0"
    else:
        _mode = str(_raw)
    _mode = _mode.strip().lower()
    _at = _mode if _mode in ("1", "random", "fixed") else ""
    qs = _load_preset(qs)
    # **随机总开关**（数据层 plant.seed_variation.enabled=false）：
    #   关闭时 seed 一律归零 ⇒ 同 preset 产物逐字节可复现（2026-11-25 振东：随机效果不好，先去掉）
    if _RND_ENABLED() is False:
        qs["seed"] = ["0"]
    # 整株禁止高模花：lowpoly 为默认与 mesh 回落；quad 只在显式配置且未开低模时使用。
    # **但不再覆盖显式请求**（docs/238 A-02）：旧版无条件写 `qs["flower_lowpoly"]`，
    # 用户在 URL 上写 `flower_lowpoly=0` 想单独看一朵高模花时会被悄悄改回 1
    # （表现：改了参数、模型不变）。现在只有「没显式给」时才跟随 preset 工作流。
    _plant_flower_wf = _plant_flower_workflow(qs)
    if "flower_lowpoly" not in (qs.get("__query_keys__") or set()):
        qs["flower_lowpoly"] = ["1" if _plant_flower_wf == "lowpoly" else "0"]
    _apply_lowpoly_qs(qs)
    qs["autotune"] = [_at]
    # **花序优先**：web 整株 tab 会同时发平铺 `flower_count`（植株层默认 1）与
    # `inflorescence.flower_count`（prest 的 14）⇒ 平铺键会把伞形花序压成 1 朵（实测"只有 1 朵花"）。
    # 有花序类型时一律以花序自己的 flower_count 为准。
    try:
        _isec = (qs.get("__sections__") or {}).get("inflorescence") or {}
        _itype = str(_isec.get("inflorescence_type", "") or "").lower()
        _icnt = int(_isec.get("flower_count", 0) or 0)
        _qkeys = qs.get("__query_keys__") or set()
        if _itype not in ("", "none") and _icnt > 0:
            _icnt_s = str(_icnt)
            # 花序层显式前缀键最高优先，不用 preset 分区值盖；平铺 flower_count
            # 是植株层占位，仍由花序 count 赢（防伞形被压成 1 朵的原保护）。
            if "inflorescence.flower_count" not in _qkeys:
                qs["flower_count"] = [_icnt_s]
                qs["inflorescence.flower_count"] = [_icnt_s]
            if ("inflorescence_type" not in _qkeys
                    and "inflorescence.inflorescence_type" not in _qkeys):
                qs["inflorescence.inflorescence_type"] = [_itype]
    except Exception:
        pass
    # ---------- **整株级缓存（前置命中）** ----------
    # 旧实现把缓存查询放在装配全部跑完之后：命中也省不掉骨架/叶/花装配，
    # 只省最后一步编码。这里在装配之前查：结构与参数完全一致 ⇒ 直接复用缓存
    # 网格，跳过整条装配链。条目里一并存部件清单（_LAST_PARTS / 花部件），
    # 供 GLB/Quad 导出器读取，避免命中后拿到上一株的旧部件。
    from engine.flower.cache import plant_cache
    from engine.flower.organs import clone_mesh as _clone_mesh
    _pkey = _qs_fingerprint(qs)
    _cancel_check()
    # 实例化整株走独立缓存：只存主体 + 叶模板 + 矩阵，命中时编码极快
    if _want_inst and "debug_parts" not in qs:
        _ihit = _inst_cache_get(_pkey)
        if _ihit is not None:
            _LAST_PARTS = list(_ihit.get("parts") or [])
            _LAST_FLOWER_PARTS = list(_ihit.get("fparts") or [])
            return _mesh_payload(_ihit["body"], dict(_ihit["extra"]), finalize=False,
                                 inst_leaf=_ihit["inst_leaf"])
    _hit = None if (_want_inst or "debug_parts" in qs) else plant_cache.get(_pkey)
    if _hit is not None:
        _x2 = _hit["extra"]
        _LAST_PARTS = list(_hit.get("parts") or [])
        _LAST_FLOWER_PARTS = list(_hit.get("fparts") or [])
        # 总合并网格不常驻缓存（避免与 parts 明细重复一份几何）：命中时由明细现拼。
        from engine.flower.organs import merge as _merge_hit
        _m2 = _merge_hit(_LAST_PARTS) if _LAST_PARTS else None
        return _mesh_payload(_clone_mesh(_m2) if _m2 is not None else None,
                             dict(_x2), finalize=False)
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.petiole import build_petiole, build_stipules
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams, build_branch_system
    from engine.flower.organs import merge
    # 叶 / 茎各取自己的分区（同名键不互相覆盖）
    _q_leaf = _section_qs(qs, "leaf")
    _q_stem = _section_qs(qs, "stem")
    _leaf_on = str((qs.get("leaves_mode") or ["on"])[0]).lower() not in ("off", "0", "false", "no")
    lp = _apply_leaf(_q_leaf)
    sp = _apply_stem(_q_stem)
    # **株高的个体差异**（seed 派生）：物种尺度 × 个体系数
    _hg = _height_gain(qs)
    if abs(_hg - 1.0) > 1e-9:
        from dataclasses import replace as _rp
        sp = _rp(sp, ref_length_mm=float(sp.ref_length_mm) * _hg)
    # 顶生花（terminal/both）：茎端开口，由花的基部自然收束，不封平盖（消除圆盘法兰）
    _fmode0 = str(qs.get("flower_mode", ["none"])[0])
    if _fmode0 in ("terminal", "both") and not bool(getattr(sp.assembly, "open_tip", False)):
        from dataclasses import replace as _rp_ot
        sp = _rp_ot(sp, assembly=_rp_ot(sp.assembly, open_tip=True))
    # T-13/O-06：花/株比联动。ratio=0（默认）保留独立标定，基线逐字节不变；
    # >0 且 preset/query 未显式给瓣长时，瓣长 = 株高 L × ratio。
    # 显式 length_mm 优先；flower_scale 是最终倍率，不经过这里。
    from engine.flower.ratio_link import derive_petal_length   # noqa: E402
    _f2p_raw = qs.get("flower_to_plant_ratio")
    _f2p = float((_f2p_raw if _f2p_raw is not None
                  else [_d("flower.placement.flower_to_plant_ratio", 0.0)])[0] or 0.0)
    _plant_L = float(sp.axis_length) * float(sp.ref_length_mm)
    _derived_len = derive_petal_length(qs, _plant_L, ratio=_f2p)
    if _derived_len is not None:
        qs["length_mm"] = [_derived_len]
        qs["flower.length_mm"] = [_derived_len]
        # 留档（A-02）：瓣长是反推来的，不是用户填的
        _STATS["petal_length_derived"] = {
            "ratio": round(float(_f2p), 4),
            "plant_L_mm": round(float(_plant_L), 3),
            "length_mm": round(float(_derived_len), 3)}
    from engine.mesh import lod as _mesh_lod
    # 分枝总数上限：古树需要几百枝（默认 180 会把冠截断）
    _maxbr = int(getattr(getattr(sp, "assembly", None), "max_branches", 180) or 180)
    # ── 器官级缓存：茎骨架 + 着生站（只依赖 stem 分区参数，与花/叶参数无关）──
    #   `sp` 已经吸收了高度系数与 open_tip，`repr(sp)` 就是几何的全部输入；
    #   减面开关另算进键里（否则改了 decimate_stem 会吃到旧网格）。
    _sk = _org_key("stem", sp, _maxbr, _DECIMATE_RATIO,
                   (qs.get("decimate_stem") or ["1"])[0],
                   (qs.get("decimate") or ["1"])[0],
                   (qs.get("lod") or [""])[0])
    _hit = _ORG_CACHE.get(_sk)
    if _hit is not None:
        stem_m, _sinfo, stations = _hit[0], _hit[1], copy.deepcopy(_hit[2])
    else:
        _cancel_check()
        with _ENGINE_PATCH_LOCK:
            stem_m, _sinfo = build_branch_system(sp, max_total=_maxbr, return_info=True)
        _cancel_check()
        stem_m = _mesh_lod.apply_to(stem_m)
        stem_m = _organ_decimate(qs, "decimate_stem", stem_m)   # 茎独立减面（不继承叶）
        # ⚠ 着生站**不能**按"去掉 twig_sides 的骨架键"单独缓存（2026-11-24 实测后撤回）：
        #   冠形反解量的是网格，截面边数一变，枝长反解结果跟着变（twig 5 vs 14 站位差
        #   0.005 mm，反解轮数不同时会更大）⇒ 复用旧站会让花离开枝面（浮空）。
        stations = host_stations(sp, _sinfo)
        # 站位已消费完枝段网格 ⇒ 剥掉逐枝 mesh 引用再进器官缓存，避免 N 份重复几何常驻。
        _strip_stem_info_mesh(_sinfo)
        _org_put(_sk, (stem_m, _sinfo, copy.deepcopy(stations)))
    # 登记**最终**（已 LOD + 减面）茎网格：簇根吸附的唯一真值面
    _set_stem_surface(stem_m)
    # **茎柔度兜底**（docs/238 A-04）：引擎在焊接/减面时要搬 flex 通道，LOD 与旧器官
    # 缓存可能把它丢成全 0 —— 全 0 的茎在风里就是一根石柱（叶子摆、主干不摆，最假）。
    # 这里只补「没有」的情况，有通道一律原样保留（不动引擎的层级继承结果）。
    try:
        _fl0 = getattr(stem_m, "flex", None)
        if _fl0 is None or not len(_fl0) or float(np.max(np.asarray(_fl0, np.float64))) <= 1e-6:
            from engine.plant.flex import flex_stem as _fs0
            _fs0(stem_m, 0)
            _STATS["stem_flex"] = "fallback_by_axis"
        else:
            _STATS["stem_flex"] = "engine"
    except Exception as _e:
        _STATS["stem_flex_error"] = "%s: %s" % (type(_e).__name__, _e)
    # ── 基生叶的着生站：**与茎长无关**（君子兰/风信子这类短缩茎，节点在 u≈0，
    #    `host_stations` 在极短轴上会返回 0 站 ⇒ 整株一片叶都装不上，实测 axis=0.05 时叶 0）。
    #    这里按叶序把叶站合成在基部一圈：排列方式决定方位角间隔。
    _arr0 = str(getattr(lp, "leaf_arrangement", ""))
    _need = int(getattr(getattr(lp, "assembly", None), "count", 0) or 0)
    if _arr0 in ("basal", "rosulate", "distichous", "decussate") and _need > 0:
        # 基生/二列：方位角从 **世界 +X** 起算，且起始角归零
        #（否则页面「起始方位角」把整个叶盘转走 ⇒ 花茎与叶盘中心看起来不在一根轴上）
        try:
            lp.assembly.radial_start_deg = 0.0
        except Exception:
            pass
    # ⚠ 2026-11-29：旧条件带 `len(stations) < _need` ⇒ 有分枝的植株基生叶永远合成不出来
    #   （枝站 ≥ count 时直接跳过），于是 basal 只会在**枝站**里挑一个当基部 ⇒ 叶全跑到枝上
    #   或直接 0 片（实测 fountain_umbel_01：9 枝 / 18 站 / basal ⇒ 0 叶）。
    #   基生叶的着生点本来就和枝无关：一律合成。
    if _arr0 in ("basal", "rosulate", "distichous", "decussate") and _need > 0:
        from engine.stem.hosts import station_frame as _stf
        _base_r = 0.5 * float(getattr(sp, "diameter_base", 0.03)) * float(sp.ref_length_mm)
        _t = np.array([0.0, 1.0, 0.0])
        # 世界稳定标架：+X = 第一列叶方向，+Z = 叶面横轴
        # （茎的随机标架会把叶盘整体转一个角度 ⇒ 花茎不在叶盘对称轴上）
        _u, _v = np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])
        _step = {"basal": 360.0 / max(_need, 1), "rosulate": 360.0 / max(_need, 1),
                 "distichous": 180.0, "decussate": 90.0}.get(_arr0, 360.0 / max(_need, 1))
        _nst = 1 if _arr0 in ("basal", "rosulate", "distichous", "decussate") else _need
        # ⚠ 只替换**基部那一圈**：旧写 `stations = []` 会把枝站全丢掉 ⇒
        #   轮生/对生叶（sparse_tree 用 whorled）产叶从 908 掉到 157。
        stations = [x for x in stations if int(x.get("order", 0) or 0) == 0]
        for _i in range(_nst):
            _a = np.radians(_step * _i)
            stations.append({
                "index": _i, "u": 0.0,
                "position": np.array([0.0, 0.0, 0.0]),
                "tangent": _t, "U": _u, "V": _v,
                "radius": _base_r, "order": 0, "node_index": 0,
                "azimuth_deg": float(np.degrees(_a)),
            })
    # **注入茎的真实顶端**：叶站最高只到最后一个节，不是茎尖。
    # 顶花必须接在茎尖上，否则（茎有弯曲时）花会偏出去、与茎脱开。
    _apex = _stem_apex_station(stem_m, sp)
    # 叶用 apex 站（既有行为不动）；**花盘**另走茎脊柱点位（docs/116 数据流）
    if _apex is not None:
        stations = stations + [_apex]
    # ══════════ P0-3/P0-4 跨器官相容（契约 A-08）══════════
    # 花头尺寸由**茎基径**派生并夹在生理区间（承载约束：头重必须配粗茎）；
    # 叶尺寸按**叶序周向弧长**与**节间距**夹取（避免自遮阴/穿插）。
    # **派生量留档**（docs/238 A-02）：头径夹取 / 自重垂角 / 叶尺度夹取这三个量
    # 一直在悄悄改用户的输入（capitulum_radius 被覆盖、bend_deg 被加、assembly.scale 被乘），
    # 但从不回报 —— 用户看到"花瓣比我填的长/叶比我填的小"无从判断是谁改的。
    # 现在把「原值 / 派生值 / 实际用值 / 依据」一起写进 stats.allometry。
    _ALLO = {}
    from engine.plant.allometry import (head_radius_mm, clamp_leaf_scale,
                                        check_cross_organ, stem_sag_deg)
    from engine.leaf.petiole import petiole_diameter_mm as _pd, leaf_body_length_mm as _lbl
    _d_stem = float(sp.ref_length_mm) * float(sp.diameter_base)
    _cap0 = float(qs.get("capitulum_radius_mm", ["0"])[0] or 0.0)
    from engine.plant.allometry import allometry_mode
    if _cap0 > 0:
        _cap1 = head_radius_mm(_d_stem, _cap0)
        # `derive` 模式：头径**完全**由茎径派生（忽略预设值）
        _derived = 0.5 * float(np.clip(2.0 * _cap1 / max(_d_stem, 1e-9),
                                       float(_d("plant.coef.head_stem_ratio_min")),
                                       float(_d("plant.coef.head_stem_ratio_max")))) * _d_stem
        _target = _derived if allometry_mode() == "derive" else _cap1
        _ALLO["head_radius_mm"] = {"in": round(_cap0, 4), "out": round(float(_target), 4),
                                   "stem_d_mm": round(_d_stem, 4),
                                   "mode": allometry_mode(),
                                   "clamped": bool(abs(_target - _cap0) > 1e-6)}
        if abs(_target - _cap0) > 1e-6:
            qs = dict(qs)
            qs["capitulum_radius_mm"] = [_target]
    # **自重静力学**（docs/117 P3-2）：花头重量把茎顶压弯 => 叠加到花茎段弯曲角
    _fs2 = getattr(sp, "flower_stem", None)
    if _fs2 is not None and getattr(_fs2, "enabled", False):
        _sag = stem_sag_deg(_d_stem, 2.0 * float(qs.get("capitulum_radius_mm", ["0"])[0] or 0.0),
                            float(sp.ref_length_mm))
        _ALLO["stem_sag_deg"] = {"bend_before": round(float(_fs2.bend_deg), 3),
                                 "sag": round(float(_sag), 3),
                                 "bend_after": round(float(_fs2.bend_deg) + float(_sag), 3)}
        _fs2.bend_deg = float(_fs2.bend_deg) + float(_sag)
    _r_mid = 0.5 * _d_stem
    # **莲座（basal）豁免弧长约束**：基生叶长在压缩的轴上，只有角度分配，
    # 周向弧长不适用（否则莲座叶会被缩成没有）。依据 docs/117 P0-3。
    # **派生量先重算**（petiole_ratio = 柄长÷叶身长）：不重算则 leaf_body_length_mm()
    # 返回的值与真实叶身长不符（向日葵 400 vs 200）⇒ A-08 把叶缩到 0.1 倍。
    from engine.leaf.params import finalize_leaf_params as _fin_leaf
    _fin_leaf(lp)
    # **周向弧长约束的豁免**：约束的��的是"同节叶互相遮阴"（docs/117 A-08-2）
    # ⇒ 只对**同节拥挤**的排列成立：轮生/莲座。
    # 互生/对生/轮生的叶按方位角在同节或相邻节铺开（各占一段节间/方位）⇒
    # 不受周向弧长约束；轮生与对生同为同节 count 叶、步长 360/count（phyllotaxy），
    # 弧长口径一致，一并豁免（否则轮生 4 叶按茎周长算弧长，叶被压到 0.1 倍）。
    # 实测向日葵：叶宽 240mm ≫ 茎周长 42mm，若不豁免叶身只剩 20mm。
    _arr = str(getattr(lp, "leaf_arrangement", ""))
    _arc_exempt = _arr in ("basal", "rosulate", "alternate", "opposite",
                           "whorled", "distichous", "decussate")
    _arc = (1e9 if _arc_exempt else
            2.0 * np.pi * _r_mid / max(int(getattr(lp.assembly, "count", 1) or 1), 1))
    _lw = float(lp.length_width_ratio) * _lbl(lp)
    _lt = _lbl(lp) + float(lp.petiole_length) * float(lp.ref_length_mm)
    # 基生/莲座（basal/rosulate）：叶柄从**根状茎**长出，不夹在节间里 ⇒
    # A-08 的「节间距/周向弧长」夹取不成立。否则荷叶（柄 760mm、节间 133mm）
    # 会被缩到 0.28 倍（实测株高 215mm 而不是 800mm）。
    if _arr in ("basal", "rosulate", "distichous", "decussate"):
        _k = 1.0
        _ALLO["leaf_scale"] = {"k": 1.0, "exempt": "basal/rosulate（叶柄从根状茎长出）"}
    else:
        _k = clamp_leaf_scale(_lw, _lt, _arc,
                              float(sp.internode_length) * float(sp.ref_length_mm),
                              0.5 * _pd(lp), _r_mid)
        _ALLO["leaf_scale"] = {"k": round(float(_k), 4),
                               "leaf_w_mm": round(_lw, 3), "leaf_l_mm": round(_lt, 3),
                               "arc_mm": round(float(_arc), 3),
                               "internode_mm": round(float(sp.internode_length)
                                                     * float(sp.ref_length_mm), 3),
                               "clamped": bool(_k < 0.999)}
    if _k < 0.999:
        lp.assembly.scale = float(lp.assembly.scale) * _k
    _STATS["allometry"] = _ALLO
    if not _leaf_on:
        placements = []          # 整株只长花（荷花花有独立花梗，不与叶混生）
    else:
        # 叶序缓存：只依赖「着生站（跟着 _sk 走）+ 叶参数」⇒ 换花参数时不必重算（0.35 s）
        _pk = _org_key("place", _sk, lp)
        _pj = _ORG_CACHE.get(_pk)
        if _pj is not None:
            # 只读共享：generate_plant 内不会原地改 placement dict（过滤都是新建列表）
            placements = list(_pj)
        else:
            placements = leaf_placements(lp, stations, cancel_check=_cancel_check)
            _org_put(_pk, placements)
    _n_place_all = len(placements)     # 撒点总数（净距剔除前），stats 口径要用
    # ── 叶：**只生成一次模板**，其余实例 clone + 变换 ──
    # 整株里每片叶的 LeafParams 完全相同，只有装配变换不同。
    # 原先在循环里逐叶调用 build_leaf_lamina（七阶段全跑）→ 单叶 8ms，
    # 261 片叶 = 2.1s 纯浪费。
    from engine.flower.organs import clone_mesh, merge
    _leaf_nu = int(max(8, min(96, float(qs.get("leaf_lod", ["24"])[0]))))
    from engine.mesh import lod as _mesh_lod
    _lm_now = str(getattr(lp, "leaf_mode", "mesh")).strip().lower()
    _is_quad = _lm_now == "quad"
    _is_disk = (_lm_now == "blade" and
                str(getattr(lp, "lowpoly_topology", "")).strip().lower() == "disk")
    _card_like = (_lm_now in ("quad", "blade")) and not _is_disk
    # 卡类：贴图自带叶柄 ⇒ 不叠 3D 叶柄/托叶；旧圆盘低模保留真实叶柄
    if _card_like:
        # 方片叶的贴图**自带叶柄**（贴图底边=叶柄末端）⇒ 不建 3D 叶柄/托叶，
        # 否则一条 3D 叶柄叠在贴图叶柄上（实测重影）。空网格 = 该部件不出现。
        from engine.flower.organs import OrganMesh as _OM
        pet0 = _OM(np.zeros((0, 3)), np.zeros((0, 3), np.int32),
                   np.zeros((0, 3)), np.zeros((0, 3)))
    else:
        pet0 = _mesh_lod.apply_to(build_petiole(lp))
    stp0 = (_OM(np.zeros((0, 3)), np.zeros((0, 3), np.int32),
                np.zeros((0, 3)), np.zeros((0, 3)))
            if _card_like else _mesh_lod.apply_to(build_stipules(lp)))
    if _is_quad:
        # **方片叶工作流（docs/159）**：一张 α-cutout 方片（可选十字）替代 3D 网格叶。
        # 叶长 = ref_length_mm；叶宽由贴图宽高比决定；UV 底边=叶柄附着点、顶边=叶尖。
        from engine.leaf.quad import build_leaf_quad_from_params
        lam0 = _mesh_lod.apply_to(build_leaf_quad_from_params(lp))
    else:
        if str(getattr(lp, "leaf_mode", "mesh")).strip().lower() == "blade":
            # 低模片状（docs/216）：整株走同一套装配，只换网格来源
            if _is_disk:
                # 旧圆盘拓扑（49v/80f）：复用花瓣低模极坐标扇面
                _apply_leaf_normal_qs(qs)
                from engine.leaf.lowpoly import build_leaf_lowpoly
                lam0 = _mesh_lod.apply_to(build_leaf_lowpoly(lp))
            else:
                from engine.leaf.blade import build_blade_leaf_mesh
                _is_blade = True
                lam0 = _mesh_lod.apply_to(build_blade_leaf_mesh(lp))
        elif _leaf_lowpoly_on(qs):
            # 低模叶：拓扑由 `lowpoly_topology` 决定（disk=80F 圆盘 / grid12·grid20=薄网格），
            # 整株**真的**用它，不退高模
            _apply_leaf_normal_qs(qs)
            _topo_l0 = str(getattr(lp, "lowpoly_topology", "")).strip().lower()
            if _topo_l0 in ("grid12", "grid20"):
                from engine.leaf.blade import build_blade_leaf_mesh
                lam0 = _mesh_lod.apply_to(build_blade_leaf_mesh(lp))
            else:
                from engine.leaf.lowpoly import build_leaf_lowpoly
                lam0 = _mesh_lod.apply_to(build_leaf_lowpoly(lp))
        else:
            lam0 = _mesh_lod.apply_to(build_leaf_lamina(lp, nu=_leaf_nu, nv=int(_leaf_nu * 4 / 3)))
    # 整株里的叶：独立减面（与茎/花互不继承）
    # 薄网格档（grid12=12 三角 / grid20=24 三角）已经是三角预算下限，再减面只剩废面 ⇒ 跳过
    _thin_grid = (str(getattr(lp, "lowpoly_topology", "")).strip().lower()
                  in ("grid12", "grid20")
                  and str(getattr(lp, "leaf_mode", "mesh")).strip().lower() != "blade"
                  and _leaf_lowpoly_on(qs))
    if (not str(getattr(lp, "leaf_mode", "mesh")).strip().lower() == "blade"
            and not _thin_grid):
        lam0 = _organ_decimate(qs, "decimate_leaf", lam0)
        stp0 = _organ_decimate(qs, "decimate_leaf", stp0)
    # 盾形叶（荷叶）：叶片垂直于叶柄（叶面法线 +Z → 叶柄轴 +Y），叶心接叶柄顶端
    from engine.leaf.params import resolve_leaf_outline as _rlo
    _is_pelt = (_rlo(str(lp.outline_shape)).get("base_override") == "peltate"
                or str(getattr(lp, "base", "")) == "peltate")
    if _is_pelt:
        _Rx = np.array([[1.0, 0.0, 0.0],
                        [0.0, 0.0, 1.0],
                        [0.0, -1.0, 0.0]])
        lam0.positions = lam0.positions @ _Rx.T
        if getattr(lam0, "normals", None) is not None and len(lam0.normals):
            lam0.normals = lam0.normals @ _Rx.T
    lbp = np.asarray(getattr(pet0, "leaf_base_point", np.zeros(3)), np.float64)
    parts = [stem_m]
    # **叶片单独收集**：花建好后要用「花包围盒」检测叶片是否插进花里
    # （用户 2026-11-03：「现在叶子插到花里了，需要做包围盒检测」）
    leaf_parts = []
    leaf_groups = []          # 每片叶 = 一组部件（叶柄/托叶/叶身）
    def _tint_part(mesh, tint):
        """per-leaf 色相/明度抖动（docs/164 颜色层）：柄/托叶/叶身同一套抖动。

        **向量化 + 空间修正**（docs/238 A-05）：
        1) 旧版逐顶点 `colorsys.rgb_to_hls`，一片叶 3 个部件各几千顶点 ⇒ 纯 Python 循环，
           整株档实测 0.2~0.6 s；
        2) 更要命的是它在 **线性 albedo** 上转 HLS —— HLS 的 L/S 是照度感知量，
           线性空间里 L=0.2 其实是 sRGB 的 ~0.5，拿它乘明度会**把暗部压死**（越暗的叶越黑）。
           这里先线性→sRGB，在显示空间调色相/明度，再转回线性。
        返回的是同一个矩阵形状，alpha 列（若存在）原样保留。
        """
        if tint is None:
            return
        if str(getattr(lp, "leaf_mode", "mesh")).lower() == "quad":
            return
        _alb = getattr(mesh, "albedo", None)
        if _alb is None:
            return
        _alb = np.asarray(_alb, np.float64)
        if _alb.ndim != 2 or _alb.shape[0] == 0:
            return
        _c = np.clip(_alb[:, :3], 0.0, 1.0)
        _v_mul, _h_shift = float(tint[0]), float(tint[1])
        # 线性 → sRGB（分段 OETF）
        _s = np.where(_c <= 0.0031308, _c * 12.92,
                      1.055 * np.power(np.maximum(_c, 0.0), 1.0 / 2.4) - 0.055)
        _mx = _s.max(axis=1)
        _mn = _s.min(axis=1)
        _l = (_mx + _mn) * 0.5
        _d = _mx - _mn
        # HLS 的 S 分母：L>0.5 用 2-max-min，否则 max+min
        _den = np.where(_l > 0.5, 2.0 - _mx - _mn, _mx + _mn)
        _sat = np.where(_d < 1e-12, 0.0, _d / np.maximum(_den, 1e-9))
        # 色相：按哪个通道是 max 分三种公式
        _r, _g, _b = _s[:, 0], _s[:, 1], _s[:, 2]
        _dd = np.maximum(_d, 1e-12)
        _h = np.where(_mx == _r, np.mod((_g - _b) / _dd, 6.0),
                      np.where(_mx == _g, (_b - _r) / _dd + 2.0,
                                                (_r - _g) / _dd + 4.0)) / 6.0
        _h = np.where(_d < 1e-12, 0.0, _h)
        # 改色相 / 明度
        _h = np.mod(_h + _h_shift, 1.0)
        _l = np.clip(_l * _v_mul, 0.0, 1.0)
        # HLS → RGB（标准 hue2rgb）
        _q = np.where(_l < 0.5, _l * (1.0 + _sat), _l + _sat - _l * _sat)
        _p = 2.0 * _l - _q

        def _h2r(t):
            t = np.mod(t, 1.0)
            return np.where(t < 1.0 / 6.0, _p + (_q - _p) * 6.0 * t,
                            np.where(t < 0.5, _q,
                                     np.where(t < 2.0 / 3.0,
                                              _p + (_q - _p) * (2.0 / 3.0 - t) * 6.0, _p)))

        _rgb = np.stack([_h2r(_h + 1.0 / 3.0), _h2r(_h), _h2r(_h - 1.0 / 3.0)], axis=1)
        # sRGB → 线性（EOTF）
        _lin = np.where(_rgb <= 0.04045, _rgb / 12.92,
                        np.power(np.maximum((_rgb + 0.055) / 1.055, 0.0), 2.4))
        _out = _alb.copy()
        _out[:, :3] = np.clip(_lin, 0.0, 1.0)
        mesh.albedo = _out.astype(np.float32)

    # ── 花序（DP-13 装配层）：顶生 / 腋生 / 两者 ──
    from engine.flower.placement import flower_placements
    f_mode = str(qs.get("flower_mode", ["none"])[0])
    n_infl = 0
    n_flowers = 0
    # **花数唯一口径**（docs/238 A-03）：旧版五条花路径各写各的 —— 有的 `n_flowers = x`
    # 覆盖、有的 `+=`、有的 `max(...)`，同一个模型在不同路径下报出 3 / 7 / 12 三个数。
    # 现在每个**投放动作**往 `_flower_units` 里记自己这簇实际几朵，末尾求和；
    # 谁再覆盖 n_flowers 也不影响对外的 `stats.n_flowers`。
    _flower_units = []
    _flower_path = "none"
    _flower_pts = []          # 花的所有顶点（算包围盒用）
    _flower_anchors = []      # 每朵花的着生点（花柄顶端 = 「长出花的地方」）
    # **花茎段路径**（docs/116）：茎上直接着生花盘，无花柄；
    # 花盘坐在花茎段**先端**，朝向由花茎段的**弯曲角**给出。
    from engine.stem.flowerstem import flower_stem_active
    _fs = getattr(sp, "flower_stem", None)
    _flower_on = str(f_mode).strip().lower() != "none"
    _use_fs = bool(flower_stem_active(sp)) and _flower_on
    _inf_tpl = None          # 花序模板（供腋生逐枝克隆复用）
    # **终端多花的逐 slot 装配准备**（2026-11-30 振东："花梗连接花序撒点和花的撒点"）：
    # 先量 FloralPlan（一级承花节点 + 二级单花 slot）；量得出来就走 `_assemble_plan_slots`，
    # 每个 slot 从节点表面长一根真花梗、梗顶插花。整簇模板克隆吃不下这个语义。
    _slot_plan = _slot_ipv = _slot_spine = None
    if not _use_fs and _flower_on:
        try:
            from engine.stem.hosts import spine_key_points as _skp0
            from engine.flower.inflorescence_plan import plan_inflorescence as _pinf0
            _slot_spine = _skp0(sp)
            _slot_ipv = _apply_infl(_section_qs(qs, "inflorescence"))
            _csq0 = qs.get("flower_cluster_spread_mm")
            if _csq0 is not None:
                try:
                    _csv0 = _csq0[0] if isinstance(_csq0, (list, tuple)) else _csq0
                    _slot_ipv.cluster_spread_mm = max(0.0, min(20.0, float(_csv0)))
                except Exception:
                    pass
            _slot_plan = _pinf0(_slot_ipv, sp=sp)
            _mu0 = str((_slot_plan.meta or {}).get("mech", {}).get("unit") or "flower")
            if _mu0 == "head" or not getattr(_slot_plan, "nodes", None):
                _slot_plan = None
            else:
                # **单承花节点必须落茎的真顶端**（2026-11-30）：plan 的脊柱只到营养段末
                # （H=418），花序轴那 30 mm 由主茎自己承载、茎尖在 443.7 —— 节点留在
                # s_end=418 就在茎里面，花梗整根贴着茎内部往上长、顶点还被焊掉法线。
                # 伞形/伞房只有一个承花节点 ⇒ 直接搬 apex 站（茎尖真实点/切线/半径）。
                try:
                    if (len(_slot_plan.nodes) == 1 and _apex is not None
                            and _apex.get("position") is not None):
                        _n0 = _slot_plan.nodes[0]
                        _ap = np.asarray(_apex["position"], np.float64)
                        _at = np.asarray(_apex["tangent"], np.float64)
                        _at = _at / max(float(np.linalg.norm(_at)), 1e-9)
                        # **轴归茎**（docs/234 §2）：主茎自己已经承载了 `axis_length_mm`
                        # 那一段，`apex` 就是它的真实顶端 ⇒ 承花节点直接落在 apex 上。
                        # 2026-12-01 修：早先写成 `apex + tangent*axis_length*0.985`，
                        # 等于把轴长**又加了一遍**。当 plan 的 s_end 本来就到茎梢时
                        # （one_lamp_01：s_end=737 = 茎长），节点被推到茎外 45 mm，
                        # 花梗整根悬空 —— 实测茎顶 y=729.8、承花点 y=775.1。
                        _n0.position = [float(v) for v in _ap]
                        _n0.tangent = [float(v) for v in _at]
                        _n0.radius = float(max(0.6, min(float(_apex.get("radius") or 1.0) * 0.45,
                                                        1.6)))
                except Exception:
                    pass
        except Exception:
            _slot_plan = None
    if _use_fs:
        _seed = int(qs.get("seed", ["0"])[0])
        from engine.stem.hosts import spine_key_points
        _spine = spine_key_points(sp)
        _ipv = _apply_infl(_section_qs(qs, "inflorescence"))
        # 规则层 plan：一级承花节点 + 二级单花 slot（docs/234 §4）。
        _plan = None
        try:
            from engine.flower.inflorescence_plan import plan_inflorescence as _plan_inf
            _plan = _plan_inf(_ipv, sp=sp)
        except Exception:
            _plan = None
        _mech = (_plan.meta or {}).get("mech", {}) or {} if _plan else {}
        _unit = str(_mech.get("unit") or "flower")
        _body = str(_mech.get("axis_body") or getattr(_ipv, "axis_body", "") or "").strip().lower()
        _head = (_unit == "head" or _body in ("fleshy", "receptacle", "spadix"))

        if not _head and _plan is not None:
            # **两级撒点 C 层**：plan.nodes 一级承花节点 → slots 二级单花方位；
            # 逐 slot 长花梗子枝、柄顶插花，不克隆整簇花序模板（docs/234 §4.3）。
            n_flowers = _assemble_plan_slots(
                qs, sp, _plan, parts, _flower_pts, _flower_anchors, seed=_seed,
                ipv=_ipv, spine=_spine)
            _flower_units.append(int(n_flowers or 0))
            _flower_path = "infl_plan_slots"
        else:
            try:
                inf0, _nf = _build_inflorescence_template(qs, sp_override=sp)
                _inf_tpl = inf0
            except Exception as _e:
                # 不许静默（A-03）：模板建不出来 ⇒ 后面全是"没花"，必须能看见原因
                inf0, _nf = None, 0
                _STATS["infl_template_error"] = "%s: %s" % (type(_e).__name__, _e)
            if inf0 is not None and getattr(inf0, "n_verts", 0):
                # **数据流装配**（docs/116）：
                #   关键点位（茎骨架站，含分枝）→ 过渡环（茎尖半径 → 花托半径）
                #   → 花盘挂在过渡环**端面**（同点同向同半径，按构造对齐）
                # 花盘半径取花序分区（preset 写在 inflorescence.capitulum_radius_mm）；
                # 旧写法只读**平铺**键 ⇒ 永远 0 ⇒ 花茎段半径 0 ⇒ 整段不生成（docs/116 实测为空）。
                _R_head = float((qs.get("capitulum_radius_mm")
                                 or qs.get("inflorescence.capitulum_radius_mm")
                                 or ["0"])[0] or 0.0)
                for stn in select_bearing_stations(_spine, _fs, _seed):
                    _seg, _tip, _tan = _flower_stem_segment(stn, sp, _fs, stem_m, _R_head)
                    if _seg is not None:
                        parts.append(_seg)
                    # **轴归茎**（docs/234 §2）：花序只占主茎顶部 `axis_length_mm` 那一段，
                    # 由主茎自己承载；不再从梢头额外延拓一根管子（那是"为花拉长茎"）。
                    _ax_l = float(getattr(_ipv, "axis_length_mm", 0.0) or 0.0)
                    _base_st = _station_at_s(_spine, max(0.0, _station_at_s(_spine, 1e9)["total_mm"]
                                                         - _ax_l))
                    q = clone_mesh(inf0)
                    q.kind = "flower"       # 头状花序整盘归花段（带花瓣顶点色），不并入茎段涂树皮色
                    # 模板已局部化到 zone 原点（p − origin，方向仍是世界系/含茎弯曲）。
                    # 摆放 = 刚体搬运：R_station @ R_originᵀ，平移 = 着生站位置。
                    # 平移必须用**模板自己带出来的原点**（减哪个点就加回哪个点）。
                    _zo_srv = getattr(inf0, "_zone_origin", None) or {}
                    _t_org = _zo_srv.get("position") or _base_st["position"]
                    _place_mesh(q, np.eye(3), np.asarray(_t_org, np.float64),
                                float((qs.get("flower_scale") or ["1"])[0] or 1.0))
                    parts.append(q)
                    _flower_pts.append(np.asarray(q.positions, np.float64).reshape(-1, 3))
                    _flower_anchors.append(np.asarray(_tip, np.float64).reshape(3))
                    n_infl += 1
                n_flowers = int(_nf) * n_infl
                _flower_units.append(int(_nf) * n_infl)
                _flower_path = "infl_template"
                # ⚠ 2026-11-29：腋生模式原来被这条模板路径吃掉——整株只长顶端那一簇
                #   （实测 flower_mode=axillary + density 14 仍是 7 朵 = 一个伞形）。
                #   这里把同一模板**克隆到每一根合格侧枝梢**（order≥1、u 在开花段内），
                #   每根枝顶一簇 ⇒ 花序模板 + 腋生同时成立。
                if f_mode in ("axillary", "both") and inf0 is not None and n_infl >= 1:
                    _sf = float(_d("flower.coef.axillary_start_frac"))
                    _mo = int(_d("flower.coef.axillary_min_order"))
                    _u_max = max(float(_st.get("u", 1.0)) or 1.0 for _st in stations) if stations else 1.0
                    _extra = 0
                    for _st in stations:
                        if int(_st.get("order", 0) or 0) < max(_mo, 1):
                            continue
                        if float(_st.get("u", 0.0)) / max(_u_max, 1e-9) < _sf:
                            continue
                        if _st is (_apex if _apex is not None else None):
                            continue
                        _q = clone_mesh(inf0)
                        _q.kind = "flower"
                        _T = np.asarray(_st.get("tangent", [0.0, 1.0, 0.0]), float)
                        _U = np.asarray(_st.get("U", [1.0, 0.0, 0.0]), float)
                        _R = _leaf_frame(_T, _U)
                        _pos = np.asarray(_st.get("position"), float)
                        _place_mesh(_q, _R, _pos,
                                    float((qs.get("flower_scale") or ["1"])[0] or 1.0))
                        parts.append(_q)
                        _flower_pts.append(np.asarray(_q.positions, np.float64).reshape(-1, 3))
                        _flower_anchors.append(_pos)
                        _extra += 1
                    n_flowers = int(_nf) * max(n_infl + _extra, 1)
                    _flower_units.append(int(_nf) * _extra)      # 顶端那簇上面已记过
                    n_infl = n_infl + _extra

    elif _slot_plan is not None and _flower_on:
        # 逐 slot：节点面 → 花梗 → 梗顶插花（花本身不带柄）
        _seed0 = int(qs.get("seed", ["0"])[0])
        n_flowers = _assemble_plan_slots(
            qs, sp, _slot_plan, parts, _flower_pts, _flower_anchors, seed=_seed0,
            ipv=_slot_ipv, spine=_slot_spine)
        n_infl = 1 if n_flowers else 0
        _flower_units.append(int(n_flowers or 0))
        _flower_path = "plan_slots"
        # **花序密度接入 plan 路径**（2026-12-02）：plan_slots 原先只在顶端建那一簇，
        # flower_density 被完全忽略（整株密度滑杆空转）。both/axillary 模式下复用撒点
        # 口径，按密度在合格侧枝梢补放腋生簇；terminal 不受密度影响。
        if f_mode in ("axillary", "both") and stations:
            try:
                _dens_p = float(qs.get("flower_density", ["2"])[0])
                _fpl_p = flower_placements(
                    mode=f_mode, stations=stations, leaf_placements=placements,
                    density_per_length=_dens_p,
                    ref_length_mm=float(sp.ref_length_mm),
                    tilt_deg=float(qs.get("flower_tilt_deg", ["20"])[0]),
                    tilt_jitter_deg=float(qs.get("flower_tilt_jitter_deg", ["8"])[0])
                                         * _jitter_gain(qs),
                    scale=float(qs.get("flower_scale", ["1"])[0]),
                    peduncle_length_mm=float(qs.get("flower_peduncle_mm", ["0"])[0]),
                    scale_jitter=float(qs.get("flower_scale_jitter",
                                       [_d("flower.placement.scale_jitter")])[0]),
                    roll_jitter_deg=float(qs.get("flower_roll_jitter_deg",
                                        [_d("flower.placement.roll_jitter_deg")])[0]),
                    seed=int(qs.get("seed", ["0"])[0]))
                _axy_p = [_it for _it in _fpl_p
                          if str(_it.get("mode", "")).lower() == "axillary"]
                if _axy_p:
                    _ip_p = _apply_infl(_section_qs(qs, "inflorescence"))
                    _f1_p = (None if _plant_flower_wf == "quad"
                             else _single_flower_mesh(
                                 qs, stem_color=(float(sp.color.base_hue),
                                                 float(sp.color.base_saturation),
                                                 float(sp.color.base_lightness))))
                    _f1_p = _organ_decimate(qs, "decimate_flower", _f1_p)
                    for _k_p, _it_p in enumerate(_axy_p):
                        # **簇根压到枝条表面**（2026-12-07 振东：花柄聚集点偏离茎枝）：
                        # 这条是 jin_shao 主路径（plan_slots+axillary），此前完全没做
                        # 着生点校正，撒点直接当簇根 ⇒ 偏出枝外十几毫米。
                        _it_p = dict(_it_p)
                        try:
                            _it_p["host_attach_point"] = _attach_to_stations(
                                np.asarray(_it_p["host_attach_point"], np.float64), stations)
                        except Exception:
                            pass
                        _nf_p = _assemble_flower_cluster(
                            qs, sp, _it_p, _ip_p, _f1_p, parts, _flower_pts,
                            seed=_k_p, flower_anchors=_flower_anchors)
                        n_flowers += _nf_p
                        _flower_units.append(int(_nf_p))
                        _flower_path = "plan_slots+axillary"
                    n_infl += len(_axy_p)
            except Exception as _e:
                _STATS["flower_axillary_error"] = "%s: %s" % (type(_e).__name__, _e)
    elif f_mode in ("terminal", "axillary", "both"):
        try:
            _dens = float(qs.get("flower_density", ["2"])[0])
            fpl = flower_placements(
                mode=f_mode, stations=stations, leaf_placements=placements,
                density_per_length=_dens,
                ref_length_mm=float(sp.ref_length_mm),
                tilt_deg=float(qs.get("flower_tilt_deg", ["20"])[0]),
                tilt_jitter_deg=float(qs.get("flower_tilt_jitter_deg", ["8"])[0])
                                     * _jitter_gain(qs),
                scale=float(qs.get("flower_scale", ["1"])[0]),
                peduncle_length_mm=float(qs.get("flower_peduncle_mm", ["0"])[0]),
                scale_jitter=float(qs.get("flower_scale_jitter",
                                   [_d("flower.placement.scale_jitter")])[0]),
                roll_jitter_deg=float(qs.get("flower_roll_jitter_deg",
                                      [_d("flower.placement.roll_jitter_deg")])[0]),
                seed=int(qs.get("seed", ["0"])[0]))
        except Exception as _e:
            fpl = []
            _STATS["flower_placement_error"] = "%s: %s" % (type(_e).__name__, _e)
        if fpl:
            # **自动调参**（autotune=1）：搜索花瓣排列杠杆，结果写回 qs
            if _at:
                try:
                    _best, _rep = _autotune_flower(qs, mode=("random" if _at == "random" else "1"))
                    for _k, _v in (_best or {}).items():
                        qs[_k] = [str(float(_v))]
                    _STATS["autotune"] = _rep
                except Exception as _e:
                    _STATS["autotune_error"] = str(_e)
            flower_one = (None if _plant_flower_wf == "quad" else _single_flower_mesh(
                qs, stem_color=(float(sp.color.base_hue),
                                float(sp.color.base_saturation),
                                float(sp.color.base_lightness))))
            # 整株里的花：花独立减面（与茎/叶互不继承）
            flower_one = _organ_decimate(qs, "decimate_flower", flower_one)
            if (_plant_flower_wf == "quad" or
                    (flower_one is not None and getattr(flower_one, "n_verts", 0))):
                _ip = _apply_infl(_section_qs(qs, "inflorescence"))
                # **簇去重**（2026-11-14）：同一着生点上若挂了多个簇，簇间避让
                #   管不到 ⇒ 两簇花叠在一处（实测花心最近 0.24 mm）。按着生点距离
                #   合并，簇内避让负责剩下的间距。
                _used = []
                _fpl_u = []
                for _it in fpl:
                    try:
                        _h = np.asarray(_it.get("host_attach_point"), np.float64)
                    except Exception:
                        _fpl_u.append(_it); continue
                    if any(float(np.linalg.norm(_h - _u)) < 2.5 for _u in _used):
                        continue
                    _used.append(_h); _fpl_u.append(_it)
                if len(_fpl_u) != len(fpl):
                    _STATS["cluster_dedup"] = [len(fpl), len(_fpl_u)]
                fpl = _fpl_u
                for _k, it in enumerate(fpl):
                    # **簇装配**：长短枝 → 撒点 → 每点长一根花柄 → 柄顶插一朵花
                    _r_host = 1.5
                    _stn_h = None
                    try:
                        _stn_h = stations[int(it.get("station_index", 0) or 0)]
                        _r_host = float(_stn_h.get("radius", 1.5))
                    except Exception:
                        pass
                    it = dict(it)
                    it["host_radius"] = _r_host
                    # **簇根必须落在枝条表面**（2026-12-07 振东：花柄聚集点偏离茎枝）：
                    # 单朵路径用 plan 节点的轴面点（`node.position + radial*r`，贴枝）；
                    # 簇路径的 `host_attach_point` 是 placement 撒点，与站点圆心/半径
                    # 不是同一套推导 ⇒ 有时落在枝外十几毫米。这里沿「站点圆心 → 撒点」
                    # 方向把它压回该站点的**真实半径**上，两种路径共用同一个物理面。
                    # 簇根压到枝条折线表面（解析真值，见 `_attach_to_stations`）
                    try:
                        it["host_attach_point"] = _attach_to_stations(
                            np.asarray(it["host_attach_point"], np.float64), stations)
                    except Exception:
                        pass
                    _nf_c = _assemble_flower_cluster(qs, sp, it, _ip, flower_one,
                                                     parts, _flower_pts, seed=_k,
                                                     flower_anchors=_flower_anchors)
                    n_flowers += _nf_c
                    _flower_units.append(int(_nf_c))
                    _flower_path = "single_cluster"
                n_infl = len(fpl)

    # ⚠ 2026-11-29：**腋生花序逐枝克隆**（统一收口）
    #   上面三条路（plan-slot / 头状模板 / 单花）都只保证"顶端那一簇"；
    #   flower_mode=axillary 的语义是"每根当年生枝梢一簇"。这里在花块结束后统一补：
    #   取花序模板（没有就现建一个），在每根 order≥1、u≥start_frac 的枝站上各克隆一簇。
    # 开关：默认关闭（保住既有 preset 的产叶/产花口径）；要"每根枝梢一簇"的造物
    # 在 overrides 里写 `flower_axillary_per_branch: true`。
    _per_branch = str((qs.get("flower_axillary_per_branch") or ["off"])[0]).lower() in ("1", "true", "yes", "on")
    if _per_branch and f_mode in ("axillary", "both") and stations:
        try:
            _tpl_axy = _inf_tpl
            if _tpl_axy is None:
                _tpl_axy, _ = _build_inflorescence_template(qs, sp_override=sp)
            if _tpl_axy is not None and getattr(_tpl_axy, "n_verts", 0):
                _sf2 = float(_d("flower.coef.axillary_start_frac"))
                _mo2 = int(_d("flower.coef.axillary_min_order"))
                _umax2 = max(float(x.get("u", 1.0)) or 1.0 for x in stations)
                _n_added = 0
                for _st2 in stations:
                    if int(_st2.get("order", 0) or 0) < max(_mo2, 1):
                        continue
                    if float(_st2.get("u", 0.0)) / max(_umax2, 1e-9) < _sf2:
                        continue
                    _q2 = clone_mesh(_tpl_axy)
                    _q2.kind = "flower"
                    _T2 = np.asarray(_st2.get("tangent", [0.0, 1.0, 0.0]), float)
                    _U2 = np.asarray(_st2.get("U", [1.0, 0.0, 0.0]), float)
                    _R2 = _leaf_frame(_T2, _U2)
                    _p2 = np.asarray(_st2.get("position"), float)
                    _place_mesh(_q2, _R2, _p2,
                                float((qs.get("flower_scale") or ["1"])[0] or 1.0))
                    parts.append(_q2)
                    _flower_pts.append(np.asarray(_q2.positions, np.float64).reshape(-1, 3))
                    _flower_anchors.append(_p2)
                    _n_added += 1
                n_infl += _n_added
                n_flowers = max(int(n_flowers), int(n_infl))
        except Exception:
            pass

    # ── 花周净距：**在撒点阶段直接排除叶点** ──
    # 用户 2026-11-18：「先撒花的点，然后撒叶子点，把花的点排除不就行了」。
    # 所以这里不碰网格：花点（花柄顶端 / 花序着生点）先确定，叶点按距离筛掉，
    # 被筛掉的叶**根本不会建网格**（省 clone + 减面 + 后面的包围盒检测）。
    # 净距 = `flower_leaf_clearance_mm`；0 ⇒ 自动 = coef × 节间（数据层
    # `plant.coef.flower_leaf_clear_ratio`），按物种枝长尺度自适应。
    n_leaf_clear = 0
    # **花周净距只对"花占住梢端"的物种成立**（头状花序/顶花）：花盘体积要占位，
    # 叶不能挤在花盘里。腋生花（桃/梅/樱）与叶**同节共存**（花在叶腋、叶在花侧），
    # 按净距剔除会把该节的叶全部删掉（实测桃 1612 站 → 51 片叶，正是这个规则）。
    _fm_clear = str(qs.get("flower_mode", ["none"])[0]).lower()
    _clear_on = _fm_clear in ("terminal", "both", "head", "capitulum")
    if _clear_on and _flower_anchors and placements:
        _C = np.stack(_flower_anchors)
        try:
            _ratio = float(_d("plant.coef.flower_leaf_clear_ratio"))
        except Exception:
            _ratio = 0.5
        _cm = float(qs.get("flower_leaf_clearance_mm", ["0"])[0] or 0.0)
        if _cm > 1e-6:
            _clear = _cm
        else:
            _clear = float(np.clip(_ratio * float(sp.internode_length) * float(sp.ref_length_mm),
                                   2.0, 80.0))
        _kept = []
        for _it in placements:
            _b = np.asarray(_it.get("petiole_base_point", _it.get("insertion_point")),
                            np.float64).reshape(3)
            if float(np.linalg.norm(_C - _b.reshape(1, 3), axis=1).min()) < _clear:
                n_leaf_clear += 1
            else:
                _kept.append(_it)
        placements = _kept
        _STATS["leaf_clear"] = {"clearance_mm": round(_clear, 3),
                                "flowers": int(len(_C)),
                                "removed": int(n_leaf_clear),
                                "kept": len(placements)}

    _cancel_check()
    # ── 叶：**按筛过的撒点结果建网格**（花点已先撒、花周净距内的点已剔除）──
    # 实例化口径（plant_render=instanced，整株预览用）：
    #   同一份正式叶模板（pet0/stp0/lam0 经同一 merge/weld/flex）只建一次，
    #   每片叶只记 4x4 矩阵 + tint；不再逐叶 clone/place/tint/merge/weld ⇒ 5 万片叶
    #   从数千次 numpy 小调用变成 1 次数组累积。几何/参数与旧路径逐位同源。
    _inst_tpl = None
    _inst_mats = np.zeros((0, 16), np.float32)
    _inst_tints = np.zeros((0, 2), np.float32)
    _inst_style = "mesh"
    _inst_count = 0
    n_leaf_removed = 0
    n_leaf_warn = 0
    _ratios_all = []
    if _want_inst:
        from engine.plant.flex import flex_leaf as _flex_leaf
        _tpl_parts = []
        if pet0.n_verts:
            _tpl_parts.append(clone_mesh(pet0))
        if stp0.n_verts:
            _tpl_parts.append(clone_mesh(stp0))
        if lam0.n_verts:
            _lam_t = clone_mesh(lam0)
            # 叶身基部接到叶柄接合点：模板里先平移 lbp，逐叶矩阵只做 R*sc + base
            _lam_t.positions = np.asarray(_lam_t.positions, np.float64) + lbp.reshape(1, 3)
            _tpl_parts.append(_lam_t)
        if _tpl_parts:
            _inst_tpl = merge(_tpl_parts) if len(_tpl_parts) > 1 else _tpl_parts[0]
            _inst_tpl.kind = "leaf"
            if getattr(_inst_tpl, "uvs", None) is not None:
                _inst_style = "card"
            else:
                try:
                    from engine.mesh.clean import weld_and_clean as _weld_t
                    _inst_tpl = _weld_t(_inst_tpl)
                    _inst_tpl.kind = "leaf"
                except Exception:
                    pass
            if getattr(_inst_tpl, "uvs", None) is not None and len(_inst_tpl.uvs) != _inst_tpl.n_verts:
                _inst_tpl.uvs = None
            _flex_leaf(_inst_tpl)
            _inst_tpl.kind = "leaf"

        # 顶生花"花盖叶"剔除：与旧路径同一判据（逐朵花 AABB + 比例阈值），
        # 但直接在模板叶身坐标上做，不建逐叶 OrganMesh。
        _boxes_inst = []
        _lam_local = None
        if _flower_pts and lam0.n_verts and f_mode == "terminal":
            for _fp in _flower_pts:
                _P0 = np.asarray(_fp, np.float64).reshape(-1, 3)
                if len(_P0):
                    _boxes_inst.append((_P0.min(axis=0), _P0.max(axis=0)))
            _STATS["flower_boxes"] = len(_boxes_inst)
            _lam_local = np.asarray(lam0.positions, np.float64).reshape(-1, 3) + lbp.reshape(1, 3)
        _rm = float(_d("plant.coef.flower_leaf_overlap_remove")) if _boxes_inst else 0.0
        _wn = float(_d("plant.coef.flower_leaf_overlap_warn")) if _boxes_inst else 0.0
        _N = len(placements)
        if _N:
            _cancel_check()
            # **向量化叶装配标架**（与 _leaf_frame + _roll_local 同一公式）：
            # 52k 片叶逐片调 numpy 要 1.5~2s，这里一次性矩阵运算 ~30ms。
            _Y = np.asarray([it["insertion_axis"] for it in placements], np.float64).reshape(_N, 3)
            _Z = np.asarray([it["leaf_axis"] for it in placements], np.float64).reshape(_N, 3)
            _ny = np.linalg.norm(_Y, axis=1, keepdims=True)
            _Y = np.where(_ny > 1e-12, _Y / np.maximum(_ny, 1e-12), np.array([0.0, 1.0, 0.0]))
            _Z = _Z - _Y * np.sum(_Z * _Y, axis=1, keepdims=True)
            _nz = np.linalg.norm(_Z, axis=1, keepdims=True)
            _Z = np.where(_nz > 1e-12, _Z / np.maximum(_nz, 1e-12), np.array([0.0, 0.0, 1.0]))
            _X = np.cross(_Y, _Z)
            _nx = np.linalg.norm(_X, axis=1, keepdims=True)
            _X = np.where(_nx > 1e-12, _X / np.maximum(_nx, 1e-12), np.array([1.0, 0.0, 0.0]))
            # R 列 = 局部轴在世界坐标的像（同 _leaf_frame return np.stack([x,y,z], axis=1)）
            _R = np.stack([_X, _Y, _Z], axis=2)
            _rolls = np.asarray([float(it.get("roll_deg", 0.0) or 0.0)
                                 for it in placements], np.float64)
            _has_roll = np.abs(_rolls) > 1e-9
            if np.any(_has_roll):
                _th = np.deg2rad(_rolls[_has_roll])
                _c = np.cos(_th)[:, None, None]; _sn = np.sin(_th)[:, None, None]
                _Rr = _R[_has_roll]
                _x0 = _Rr[:, :, 0:1]; _z0 = _Rr[:, :, 2:3]
                # R @ Rl，Rl 绕局部 +Y：col0 = c*X - s*Z，col2 = s*X + c*Z
                _R[_has_roll, :, 0:1] = _c * _x0 - _sn * _z0
                _R[_has_roll, :, 2:3] = _sn * _x0 + _c * _z0
            _base = np.asarray([it.get("petiole_base_point", it["insertion_point"])
                                for it in placements], np.float64).reshape(_N, 3)
            _sc = np.asarray([float(it.get("scale", 1.0) or 1.0)
                              for it in placements], np.float64).reshape(_N, 1, 1)
            _M4 = np.zeros((_N, 4, 4), np.float64)
            _M4[:, :3, :3] = _R * _sc
            _M4[:, :3, 3] = _base
            _M4[:, 3, 3] = 1.0
            _keep = np.ones(_N, bool)
            if _boxes_inst and _lam_local is not None:
                # 逐片算花盖叶比例；分块避免一次性堆 N×nlam 太大
                for _i0 in range(0, _N, 2048):
                    _cancel_check()
                    _i1 = min(_N, _i0 + 2048)
                    _M3t = _M4[_i0:_i1, :3, :3].transpose(0, 2, 1)   # (B,3,3)
                    _Pt = np.einsum("ij,njk->nik", _lam_local, _M3t) + _M4[_i0:_i1, None, :3, 3]
                    for _k_i in range(_i1 - _i0):
                        ratio = 0.0
                        P = _Pt[_k_i]
                        for lo, hi in _boxes_inst:
                            r = float(np.all((P >= lo) & (P <= hi), axis=1).mean())
                            if r > ratio:
                                ratio = r
                                if ratio >= 1.0:
                                    break
                        _ratios_all.append(round(ratio, 4))
                        if ratio >= _rm:
                            _keep[_i0 + _k_i] = False
                            n_leaf_removed += 1
                        elif ratio >= _wn:
                            n_leaf_warn += 1
            if not np.all(_keep):
                _M4 = _M4[_keep]
            _inst_mats = np.ascontiguousarray(_M4.transpose(0, 2, 1)).reshape(-1, 16).astype(np.float32)
            _t_rows = []
            for it in placements:
                _tint = it.get("albedo_tint")
                _t_rows.append((1.0, 0.0) if _tint is None
                               else (float(_tint[0]), float(_tint[1])))
            _inst_tints = np.asarray(_t_rows, dtype=np.float32).reshape(-1, 2)
            if len(_inst_mats) != len(_inst_tints):
                _inst_tints = _inst_tints[_keep]
        else:
            _inst_mats = np.zeros((0, 16), np.float32)
            _inst_tints = np.zeros((0, 2), np.float32)
        _inst_count = int(len(_inst_mats))
    else:
        for item in placements:
            _cancel_check()
            R = _leaf_frame(item["insertion_axis"], item["leaf_axis"])
            _roll = float(item.get("roll_deg", 0.0) or 0.0)
            if abs(_roll) > 1e-9:
                R = _roll_local(R, (0.0, 1.0, 0.0), _roll)
            base = np.asarray(item.get("petiole_base_point", item["insertion_point"]),
                              np.float64)
            sc = float(item.get("scale", 1.0) or 1.0)
            _tint = item.get("albedo_tint")
            _grp = []
            if pet0.n_verts:
                pet = clone_mesh(pet0)
                _place_mesh(pet, R, base, sc)
                _tint_part(pet, _tint)
                _grp.append(pet)
            if stp0.n_verts:
                stp = clone_mesh(stp0)
                _place_mesh(stp, R, base, sc)
                _tint_part(stp, _tint)
                _grp.append(stp)
            if lam0.n_verts:
                lam = clone_mesh(lam0)
                _tint_part(lam, _tint)
                # 叶身基部接在叶柄的**接合点**（leaf_base_point 经同一标架变换）
                _place_mesh(lam, R, base + R @ (lbp * sc), sc)
                _grp.append(lam)
            if _grp:
                # 叶柄 / 托叶 / 叶身合并为同一叶部件（同一叶材质、同一顶点色，
                # 接缝由叶基嵌入 C-12-4 遮挡；颜色逐顶点保留，不做跨部件平均）。
                leaf = merge(_grp) if len(_grp) > 1 else _grp[0]
                from engine.plant.flex import flex_leaf as _flex_leaf
                _flex_leaf(leaf)
                leaf.kind = "lamina"
                leaf_parts.append(leaf)
                leaf_groups.append([leaf])
        # ── 叶片 vs 花：**包围盒重叠剔除** ──
        # 判据：叶片顶点落在「花包围盒」内的**比例** p。
        #   p ≥ remove 阈值 ⇒ 该叶**插进花里** ⇒ 整片去掉
        #   warn ≤ p < remove ⇒ 保留，但计入 n_leaves_trimmed_warn
        # 阈值在数据层（plant.coef.flower_leaf_overlap_*），不写死在代码里。
        # **只在顶生花序时做"花盖叶"剔除**：腋生/两生时花与叶同处一腋
        # （叶+花簇在同一节），按包围盒互斥会误删大量叶片（实测删掉 30/36）。
        if _flower_pts and leaf_parts and f_mode == "terminal":
            # **逐朵花包围盒**（docs/238 A-01）：旧版把所有花点 concat 成一个 AABB。
            # 顶生花序少则 3 朵多则 20+ 朵，一朵在株顶、一朵在侧枝，合起来的盒子等于
            # 「整株上半截」—— 叶片只要落在这个大盒子里就被判"插进花里"删掉（实测删掉 30/36）。
            # 现在每朵花一个盒子，叶片只有**整片插进某一朵花的盒子**才算插花。
            _boxes = []
            for _fp in _flower_pts:
                _P0 = np.asarray(_fp, np.float64).reshape(-1, 3)
                if not len(_P0):
                    continue
                _boxes.append((_P0.min(axis=0), _P0.max(axis=0)))
            _STATS["flower_boxes"] = len(_boxes)
            _rm = float(_d("plant.coef.flower_leaf_overlap_remove"))
            _wn = float(_d("plant.coef.flower_leaf_overlap_warn"))
            kept = []
            # **按"叶片组"判定**（每片叶 = 叶柄+托叶+叶身 一组）。
            # 原实现按单个部件计数 => n_leaves = 叶片数 − 部件数 会变负（实测 −23）。
            for grp in (leaf_groups or [[p] for p in leaf_parts]):
                _cancel_check()
                lam = grp[-1] if grp else None
                P = np.asarray(lam.positions, np.float64).reshape(-1, 3) if lam is not None else None
                if P is None or not len(P) or not _boxes:
                    kept.extend(grp); continue
                ratio = 0.0
                for lo, hi in _boxes:
                    r = float(np.all((P >= lo) & (P <= hi), axis=1).mean())
                    if r > ratio:
                        ratio = r
                        if ratio >= 1.0:
                            break
                _ratios_all.append(round(ratio, 4))
                if ratio >= _rm:
                    n_leaf_removed += 1
                    continue
                if ratio >= _wn:
                    n_leaf_warn += 1
                kept.extend(grp)
            leaf_parts = kept
    # **叶片分组**：quad 方片叶要按“叶图”采样，茎/叶柄不能采样同一张图。
    # ⚠ **分组必须在焊点/减面之后量**（docs/207 §4.17）。旧实现用 parts 的前缀和算
    #   vstart/fstart，而 `_mesh_payload` → `_finalize_mesh` 会**焊重复顶点 + 按 ratio 减面**，
    #   一焊一减前缀和立刻失效：magnolia 实测 leaf.vstart=81754 落在一个只有 59607 顶点的
    #   网格外面 ⇒ 前端 addGroup 只画茎那一段，整株叶整片消失（quad 卡还会被塌边毁掉 UV，
    #   于是只剩一张白片）。
    # ⇒ 新口径：**茎+花**先焊/减面，**叶**单独焊点（quad 是 2 面 α 卡，禁止塌面），
    #    最后纯拼接（merge 只是 concat，不焊）⇒ 分组就是两段真实边界。
    # **quad 花卡单独成组**：它们是 2 面 α 卡（`kind="flower_quad"`），
    # 既不能跟茎一起减面（塌边毁 UV ⇒ 白片），也不能混进茎组（会被涂成树干色）。
    # **花体单独成段**（2026-11-18，振东：「整株里花的颜色和花朵 tab 不一样」）：
    #   网格花/低模花/花序克隆带的是**花瓣顶点色**，并进 stem 段就会被槽 0 的程序化树皮
    #   材质涂成一截褐色枝子（L2 用槽 1 顶点色材质 ⇒ 同一个模型两个颜色）。
    _FLW_KINDS = ("flower", "flower_cluster", "inflorescence",
                   "capitulum_base", "rachis", "ligule")
    # **花-茎兜底连接**（2026-12-01 振东）：必须在分类/合并之前跑，补出来的梗要跟着
    # 正常梗走同一套材质分组；跑完 parts 里会多出若干 kind="pedicel" 的小节。
    try:
        _fb_n = _flower_attach_fallback(parts, qs, sp)
        if _fb_n:
            _STATS["flower_connect_fallback"] = _fb_n
    except Exception as _e:
        _STATS["flower_connect_fallback_error"] = str(_e)
    _card_parts = [q for q in parts if str(getattr(q, "kind", "")) == "flower_quad"]
    _flw_parts = [q for q in parts if str(getattr(q, "kind", "")) in _FLW_KINDS]
    # 花被/雄蕊/雌蕊/花托/果/花卡：跟随所在枝梢，自身不摆 ⇒ flex 强制锚定 0，
    # 覆盖克隆/焊点过程中可能意外带入的叶段柔度值。
    from engine.plant.flex import flex_fixed as _flex_fixed
    for _q in _flw_parts + _card_parts:
        _flex_fixed(_q, 0.0)
    _body_parts = [q for q in parts
                   if str(getattr(q, "kind", "")) not in ("flower_quad",) + _FLW_KINDS]
    _sf = merge(_body_parts) if _body_parts else None
    _st_vn = _st_fn = 0
    if _sf is not None:
        _sf = _finalize_mesh(_sf)
        _st_vn, _st_fn = int(_sf.n_verts), int(_sf.n_faces)
    _flw_m = None
    _flw_vn = _flw_fn = 0
    # **每朵花在合并前的独立部件**（docs/216 §14 实例化口径）：导出器据此算
    #   «基线网格 + 每朵一个刚体矩阵»，GLB 里只存一朵 + EXT_mesh_gpu_instancing。
    #   必须在 merge 之前留引用：合并后顶点前缀和就找不回朵的边界了。
    _LAST_FLOWER_PARTS = list(_flw_parts)
    if _flw_parts:
        _flw_m = merge(_flw_parts) if len(_flw_parts) > 1 else _flw_parts[0]
        try:
            _flw_m = _finalize_mesh(_flw_m)
        except Exception:
            pass
        _flw_vn, _flw_fn = int(_flw_m.n_verts), int(_flw_m.n_faces)
    _fq_m = None
    _fq_vn = _fq_fn = 0
    if _card_parts:
        # **α 卡不焊点**（docs/207 §4.18）：焊点会把 4 顶点/卡的顺序打散，
        # uv 按代表点重映射后采样位置错位 ⇒ 采到贴图透明区，几何在、画面上看不见。
        # 卡本身没有重复顶点，焊它只会添乱。
        _fq_m = merge(_card_parts) if len(_card_parts) > 1 else _card_parts[0]
        _fq_vn, _fq_fn = int(_fq_m.n_verts), int(_fq_m.n_faces)
    _fq_v0, _fq_f0 = _st_vn, _st_fn
    _flw_v0, _flw_f0 = _st_vn + _fq_vn, _st_fn + _fq_fn
    _leaf_m = None
    _lf_vn = _lf_fn = 0
    if leaf_parts:
        _leaf_m = merge(leaf_parts) if len(leaf_parts) > 1 else leaf_parts[0]
        try:
            # quad α 卡（有 uvs）**整组不焊点**：焊点会打散 4 顶点/卡的顺序，
            # uv 重映射错位 ⇒ 采到透明区、整片叶子看不见。网格叶才需要焊点清理。
            if getattr(_leaf_m, "uvs", None) is not None:
                raise RuntimeError("quad card: skip weld")
            # 只焊点：leaf 网格叶不减面（器官级已按 decimate_leaf 走过）
            from engine.mesh.clean import weld_and_clean as _weld
            _pre_uv = getattr(_leaf_m, "uvs", None)
            _leaf_m = _weld(_leaf_m)
            if _pre_uv is not None and getattr(_leaf_m, "uvs", None) is None:
                _leaf_m.uvs = _pre_uv
            _drop_uv_if_mismatch(_leaf_m)
        except Exception:
            pass
        _lf_vn, _lf_fn = int(_leaf_m.n_verts), int(_leaf_m.n_faces)
    _lf_v0, _lf_f0 = _st_vn + _fq_vn + _flw_vn, _st_fn + _fq_fn + _flw_fn
    # 段装配好后打上规范 kind 标签（merge 会抹掉原始 kind），导出器按标签写材质组：
    # 缺了标签 ⇒ 叶/花面全落 stem 组、贴图不生效显棕色（2026-11-18 丁香复盘）。
    if _sf is not None:
        _sf.kind = "stem"
    if _fq_m is not None:
        _fq_m.kind = "flower_quad"
    if _flw_m is not None:
        _flw_m.kind = "flower"
    if _leaf_m is not None:
        _leaf_m.kind = "leaf"
        # blade color 口径：薄网格 + 顶点色 shader（UV 不贴卡片剪影，挂卡会被
        # alphaTest 裁面）；blade card 口径保留 leaf_quad 卡材质段；quad 方片卡不动。
        _blade_color = (str(getattr(lp, "leaf_mode", "mesh")).strip().lower() == "blade"
                         and str(getattr(lp, "lowpoly_blade_surface", "color")).strip().lower() != "card")
        if _blade_color:
            _mr = getattr(_leaf_m, "mat_ranges", None)
            if _mr:
                _leaf_m.mat_ranges = [(a, b, "leaf" if mn == "leaf_quad" else mn)
                                      for (a, b, mn) in _mr]
    _LAST_PARTS = ([_sf] if _sf is not None else []) + \
                  ([_fq_m] if _fq_m is not None else []) + \
                  ([_flw_m] if _flw_m is not None else []) + \
                  ([_leaf_m] if _leaf_m is not None else [])
    m = (merge(_LAST_PARTS) if len(_LAST_PARTS) > 1
         else (_LAST_PARTS[0] if _LAST_PARTS else _sf))
    _extra = {"n_leaves": (max(0, _n_place_all - n_leaf_removed - n_leaf_clear) if _leaf_on else 0),
              "n_branches": int((_sinfo or {}).get("n_branches",
                                                  len((_sinfo or {}).get("branches") or []))),
              "branch_keep_ratio": float((_sinfo or {}).get("branch_keep_ratio", 1.0)),
              "branch_levels": _branch_levels(_sinfo),
              "n_spurs": _n_spurs(_sinfo),
              "n_pedicels": int(_STATS.get("n_pedicels", 0)),
              # **花-茎兜底**：补了几根（0 = 全部本来就接上）、看了几根梗/几朵花
              "flower_connect_fallback": int(_STATS.get("flower_connect_fallback", 0)),
              "flower_connect_checked": _STATS.get("flower_connect_checked"),
              "flower_connect_why": _STATS.get("flower_connect_why"),
              "n_leaf_trimmed": n_leaf_removed,
              "n_leaf_trim_warn": n_leaf_warn,
              "n_leaf_clear": n_leaf_clear,
              "leaf_clear": _STATS.get("leaf_clear"),
              "leaf_overlap_ratios": sorted(_ratios_all, reverse=True)[:12],
              "n_inflorescences": n_infl,
              "spine_ext": _STATS.get("spine_ext"),
              "spine_ext_err": _STATS.get("spine_ext_err"),
              # **花数唯一口径**（A-03）：所有投放动作求和；n_flowers 只作为「声明值」留档
              "n_flowers": int(sum(_flower_units)) if _flower_units else int(n_flowers),
              "n_flowers_declared": int(n_flowers),
              # **派生量留档**（A-02）：三个"偷偷改输入"的环节，前端 inspector 直接展示
              "allometry": _STATS.get("allometry"),
              "stem_flex": _STATS.get("stem_flex"),
              "flower_boxes": _STATS.get("flower_boxes"),
              "flower_errors": {k: v for k, v in _STATS.items()
                                if k.endswith("_error") and v},
              "flower_path": _flower_path or _STATS.get("flower_path"),
              "n_flower_units": len(_flower_units),
              "flower_mode": f_mode,
              "flower_workflow": _plant_flower_wf,
              # **花序复用计数**：>0 ⇒ 整株克隆了花序 tab 已建好的
              # 那份网格（没有重新生成）
              "infl_cache_hits": _INFL_CACHE_HITS,
              "leaf_mode": str(getattr(lp, "leaf_mode", "mesh")),
              "groups": {"stem": {"vstart": 0, "vcount": _st_vn,
                                  "fstart": 0, "fcount": _st_fn},
                         # quad 花卡段（`flower_workflow=quad` 时才有）
                         "flower": {"vstart": _fq_v0, "vcount": _fq_vn,
                                    "fstart": _fq_f0, "fcount": _fq_fn},
                         # 网格花/低模花段（花瓣顶点色 ⇒ 页面给槽 1，不吃树皮材质）
                         "flower_mesh": {"vstart": _flw_v0, "vcount": _flw_vn,
                                         "fstart": _flw_f0, "fcount": _flw_fn},
                         "leaf": {"vstart": _lf_v0, "vcount": _lf_vn,
                                  "fstart": _lf_f0, "fcount": _lf_fn}},
              "ref_length_mm": lp.ref_length_mm}
    # ── 接地不变量（2026-12-01）──
    # 地面由**茎基**决定，不由包围盒最低点决定；地面以下的枝/叶/花走软化贴地，
    # 不穿透。规则见 engine/mesh/ground.py。渲染、导出、批量统计共用这一份坐标。
    try:
        from engine.mesh.ground import lock_to_ground
        _extra["ground"] = lock_to_ground(m, _extra.get("groups"))
    except Exception as _ge:
        _extra["ground"] = {"ok": False, "why": repr(_ge)[:160]}
    # ---------- **整株级缓存落盘**（命中判断已前置到装配之前）----------
    # debug 变体（要按部位上色）不走缓存 ⇒ 否则部位清单对不上。
    _pkey = _qs_fingerprint(qs)
    try:
        from engine.mesh import lod as _lod
        if _lod.get_ratio() < 0.999:
            m._lod_applied = True       # 茎/叶/花瓣都已在器官级减面 ⇒ 不二次减
    except Exception:
        pass
    _inst_leaf_arg = None
    if _want_inst:
        # 接地是刚体平移：主体已经平移，逐叶矩阵的平移列同步加 shift（列主序 index 13 = ty）
        try:
            _shift = float((_extra.get("ground") or {}).get("base_shift_mm", 0.0) or 0.0)
        except Exception:
            _shift = 0.0
        if abs(_shift) > 1e-9 and _inst_count > 0:
            _inst_mats = _inst_mats.copy()
            _inst_mats[:, 13] += float(_shift)
        # 整株包围盒（主体 + 实例化叶），前端取景/裁剪直接使用，免去扫描 5 万片叶
        try:
            _bp = np.asarray(m.positions, np.float64).reshape(-1, 3)
            _lo = _bp.min(axis=0); _hi = _bp.max(axis=0)
            if _inst_count > 0 and _inst_tpl is not None and _inst_tpl.n_verts:
                _tp = np.asarray(_inst_tpl.positions, np.float64).reshape(-1, 3)
                _tlo = _tp.min(axis=0); _thi = _tp.max(axis=0)
                _corners = np.array([[x, y, z] for x in (_tlo[0], _thi[0])
                                     for y in (_tlo[1], _thi[1])
                                     for z in (_tlo[2], _thi[2])], np.float64)
                _A = _inst_mats.reshape(-1, 4, 4)     # 列主序 → A[:,:,:] = M.T
                _W = _corners[None, :, :] @ _A[:, :3, :3] + _A[:, 3, :3][:, None, :]
                _lo = np.minimum(_lo, _W.min(axis=(0, 1)))
                _hi = np.maximum(_hi, _W.max(axis=(0, 1)))
            _extra["bbox"] = [round(float(x), 3) for x in
                              (_lo[0], _lo[1], _lo[2], _hi[0], _hi[1], _hi[2])]
            _extra["height_mm"] = round(float(_hi[1] - _lo[1]), 3)
            _extra["diameter_mm"] = round(float(max(_hi[0] - _lo[0], _hi[2] - _lo[2])), 3)
        except Exception as _be:
            _extra["bbox_error"] = repr(_be)[:160]
        if _inst_count > 0 and _inst_tpl is not None and _inst_tpl.n_verts:
            _inst_leaf_arg = {"mesh": _inst_tpl, "matrices": _inst_mats,
                              "tints": _inst_tints, "count": _inst_count,
                              "style": _inst_style}
    # `finalize=False`：茎/花/叶三段已各自焊好（叶不塌面），这里再焊一次会把
    # 上面刚量好的 groups 又打乱
    _payload = _mesh_payload(m, _extra, finalize=False, inst_leaf=_inst_leaf_arg)
    # 总合并网格 m 不进缓存：只留明细 parts / fparts（导出器分材质、逐朵实例化用），
    # 命中时现拼总网格 ⇒ 缓存里几何只存一份，避免大株双倍常驻把 RSS 顶爆。
    if "debug_parts" not in qs:
        if _want_inst:
            _inst_cache_put(_pkey, {"body": m, "extra": _extra,
                                    "inst_leaf": _inst_leaf_arg,
                                    "parts": _LAST_PARTS,
                                    "fparts": _LAST_FLOWER_PARTS})
        else:
            plant_cache.put(_pkey, {"extra": _extra,
                                    "parts": _LAST_PARTS,
                                    "fparts": _LAST_FLOWER_PARTS})
    return _payload


def _rot_from_z(d):
    """把 +Z 旋到 d 的旋转矩阵（列向量约定）。"""
    d = np.asarray(d, np.float64)
    n = np.linalg.norm(d)
    z = np.array([0.0, 0.0, 1.0])
    if n < 1e-12:
        return np.eye(3)
    d = d / n
    c = float(np.dot(z, d))
    if c > 0.999999:
        return np.eye(3)
    if c < -0.999999:
        return np.diag([1.0, -1.0, -1.0])
    ax = np.cross(z, d)
    ax = ax / np.linalg.norm(ax)
    ang = np.arccos(c)
    K = np.array([[0.0, -ax[2], ax[1]], [ax[2], 0.0, -ax[0]], [-ax[1], ax[0], 0.0]])
    return np.eye(3) + np.sin(ang) * K + (1.0 - np.cos(ang)) * (K @ K)



def _branch_levels(info):
    """按枝序聚合：根数 + 中位/最长长度。只喂面板组头与主控读数，不参与几何。"""
    by = {}
    for b in ((info or {}).get("branches") or []):
        o = int(b.get("order", 1) or 1)
        by.setdefault(o, []).append(float(b.get("length_mm", 0.0) or 0.0))
    out = []
    for o in sorted(by):
        L = sorted(by[o])
        n = len(L)
        med = L[n // 2] if n % 2 else 0.5 * (L[n // 2 - 1] + L[n // 2])
        out.append({"order": o, "n": n, "med_mm": round(med, 1), "max_mm": round(L[-1], 1)})
    return out


def _n_spurs(info):
    return sum(1 for b in ((info or {}).get("branch_meshes") or []) if b.get("spur"))


def _stem_components(mesh, limit=40):
    """连通块清单（调试用）：每块顶点数 / bbox / 半径范围，用来定位看不见的碎块。"""
    try:
        import numpy as _np
        P = _np.asarray(mesh.positions, _np.float64)
        F = _np.asarray(mesh.faces, _np.int64)
        n = len(P)
        par = list(range(n))
        def _f(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        for f in F:
            for a, b in ((f[0], f[1]), (f[1], f[2])):
                ra, rb = _f(a), _f(b)
                if ra != rb:
                    par[ra] = rb
        groups = {}
        for i in range(n):
            groups.setdefault(_f(i), []).append(i)
        out = []
        for k, v in groups.items():
            pts = P[_np.array(v)]
            r = _np.hypot(pts[:, 0], pts[:, 2])
            out.append({"verts": int(len(v)),
                        "y": [round(float(pts[:, 1].min()), 1), round(float(pts[:, 1].max()), 1)],
                        "r": [round(float(r.min()), 1), round(float(r.max()), 1)],
                        "center": [round(float(x), 1) for x in pts.mean(0)]})
        out.sort(key=lambda d: -d["verts"])
        return out[:limit]
    except Exception as e:
        return [{"error": str(e)}]

def generate_stem(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    qs = _load_preset(qs)          # ⚠ 之前漏了：茎 tab 一直用**默认值**而不是 preset
    # **与整株同一口径**（否则 L5 茎枝 和 L7 整株里的茎不是一根）：
    # `_apply_stem` 只认平铺键，而 web 下发的控制键都带 `stem.` 前缀 ⇒ 必须先过 _section_qs，
    # 否则页面上的茎参数一个都不生效（实测 L5 一直是 sp 默认值：199 mm / 22.8k 三角）。
    _q_stem = _section_qs(qs, "stem")
    sp = _apply_stem(_q_stem)
    # 株高个体系数（seed 派生）与顶生花开口，整株里有、这里也要有
    _hg = _height_gain(qs)
    if abs(_hg - 1.0) > 1e-9:
        from dataclasses import replace as _rp_st
        sp = _rp_st(sp, ref_length_mm=float(sp.ref_length_mm) * _hg)
    _fmode = str(qs.get("flower_mode", ["none"])[0])
    if _fmode in ("terminal", "both") and not bool(getattr(getattr(sp, "assembly", None), "open_tip", False)):
        from dataclasses import replace as _rp_ot2
        sp = _rp_ot2(sp, assembly=_rp_ot2(sp.assembly, open_tip=True))
    # 与整株同一口径：茎 tab 也要遵守 assembly.max_branches（否则两处枝数不一致，
    # 且高枝数下接缝会出现 1 条非流形边，docs/158 P-09）
    with _ENGINE_PATCH_LOCK:
        m, _sinfo = build_branch_system(sp, max_total=int(
            getattr(getattr(sp, "assembly", None), "max_branches", 180) or 180), return_info=True)
    try:
        from engine.mesh import lod as _lod
        m = _lod.apply_to(m)
    except Exception:
        pass
    m = _organ_decimate(qs, "decimate_stem", m)      # 茎独立减面
    _comps = _stem_components(m)                     # 调试：连通块清单（定位"树干里的一团"）
    return _mesh_payload(m, {
        "components": _comps,
        "stem_length": float(sp.axis_length) * float(sp.ref_length_mm),
        "n_branches": int((_sinfo or {}).get("n_branches", 0)),
        "branch_levels": _branch_levels(_sinfo),
        "n_spurs": _n_spurs(_sinfo),
        "branch_keep_ratio": float((_sinfo or {}).get("branch_keep_ratio", 1.0)),
        "branch_mode": sp.branching_pattern,
        "cross_section": sp.cross_section,
        "habit": sp.habit,
        "nodes": int(sp.internode_count),
        "branch_count": int(sp.assembly.count),
        "node_trace": sp.node_trace,
        "length_mm": float(sp.axis_length) * float(sp.ref_length_mm),
        "kappa": 0.0, "midrib_mm": 0.0,
    })


def generate_bud(qs: dict) -> dict:
    _set_decimate_from_qs(qs)
    qs = _load_preset(qs)
    s = _apply(qs, Sources(**PRESETS["violet"]))
    fp = _apply_flower(qs)
    op = _apply_organ(qs)
    # **自动调参**（autotune=1）：把 web 端的手工微调变成自动搜索
    if str(qs.get("autotune", ["0"])[0] if isinstance(qs.get("autotune"), list) else qs.get("autotune")).strip().lower() in ("1", "true", "on", "yes"):
        try:
            _best, _rep = _autotune_flower(qs)
            for _k, _v in (_best or {}).items():
                if hasattr(fp, _k):
                    setattr(fp, _k, float(_v))
            _STATS["autotune"] = _rep
        except Exception as _e:
            _STATS["autotune_error"] = str(_e)
    bp = _apply_bud(qs)

    s2, fp2, op2, derived = derive_bud(s, fp, op, bp)

    # 花苞视图：花瓣不用太多层，但要保证分辨率够看皱褶
    s2.nu, s2.nv = 40, 32
    m = build_full_flower(s2, fp2, op2)

    payload = _mesh_payload(m, {
        "petals": int(m.petal_mesh.petal_count),
        "length_mm": float(s2.length_mm),
        "kappa": float(getattr(m.petal_mesh, "fields", None).state.get("kappa_t_max", 0))
        if getattr(m.petal_mesh, "fields", None) else 0.0,
        "midrib_mm": 0.0,
        "stage": derived["stage"],
        "stage_name": derived["stage_name"],
        "opening_angle_deg": derived["opening_angle_deg"],
        "petal_scale": derived["petal_scale"],
        "sepal_opening_deg": derived["sepal_opening_deg"],
        "sepal_scale": derived["sepal_scale"],
        "crinkle": derived["crinkle"],
        "green_mix": derived["green_mix"],
        "shell_open": derived["shell_open"],
        "petal_width_scale": derived["petal_width_scale"],
        "ptri": "bud",
    })
    return payload



_FS_LABELS = {
    "enabled": "启用花茎段",
    "length_ratio": "花茎长 / 花盘半径",
    "bend_deg": "花茎下垂角 (°)",
    "bend_direction_deg": "下垂方向 (°)",
    "diameter_ratio_base": "基部直径比（对花盘）",
    "diameter_ratio_tip": "末端直径比（对基部）",
    "bear_capitulum": "花盘由花茎承托",
    "bearing_mode": "承托方式",
    "bearing_ratio": "承托位置比（0=茎端 1=盘心）",
}


def _flower_stem_group() -> list:
    """`flower_stem.*` 作为一个独立分组挂到花序层（docs/116 头状花序）。

    两侧（调试台 / 全流程工作台）都由这一份 schema 驱动 ⇒ 不再各自手写控件。
    键本身已带 `flower_stem.` 前缀 ⇒ 标记 `raw=True`，前端**不得**再拼分区前缀。
    """
    items = _flower_stem_meta()
    return [{
        "label": "花茎段（头状花序）",
        "raw": True,
        "params": [x for x in items if x.get("kind") == "num"],
        "enums": [x for x in items if x.get("kind") == "enum"],
        "bools": [x for x in items if x.get("kind") == "bool"],
    }]


def _flower_stem_meta() -> list:
    """`flower_stem.*`（docs/116 头状花序花茎段）的控件元信息。

    取值域/默认值**从 schema 读**（数据层单一事实源），不写魔法数字。
    """
    import json as _json
    try:
        sch = _json.loads((ROOT / "schemas" / "stem.schema.json").read_text(encoding="utf-8"))
        props = ((sch.get("properties") or {}).get("flower_stem") or {}).get("properties") or {}
        from engine.stem.stem import StemParams
        fs = StemParams().flower_stem
        out = []
        for k, v in props.items():
            # schema 的 type 常是 ["number","null"] 这样的**列表** ⇒ 取第一个非 null
            _ty = v.get("type")
            if isinstance(_ty, (list, tuple)):
                _ty = next((x for x in _ty if x != "null"), None)
            t = _ty
            dv = getattr(fs, k, None)
            if t == "boolean":
                out.append({"key": "flower_stem." + k, "kind": "bool",
                            "label": _FS_LABELS.get(k, k), "default": bool(dv)})
            elif t == "number":
                lo = float(v.get("minimum", 0.0) or 0.0)
                hi = float(v.get("maximum", 1.0) or 1.0)
                out.append({"key": "flower_stem." + k, "kind": "num",
                            "min": lo, "max": hi,
                            "step": (1.0 if hi > 3 else 0.005),
                            "label": _FS_LABELS.get(k, k), "default": float(dv or 0.0)})
            elif t == "string":
                out.append({"key": "flower_stem." + k, "kind": "enum",
                            "choices": list(FLOWER_BEARING_MODES) if k == "bearing_mode" else [],
                            "label": _FS_LABELS.get(k, k), "default": str(dv or "")})
        return out
    except Exception:
        return []

def _leaf_meta_default(mod: str, key: str):
    """叶参数默认值：参数**登记在哪个组**（module）与它**挂在对象哪一层**可以不一致。

    `hue_jitter` / `value_jitter` 登记在 color 组（用户要在「颜色」里找），
    但 LeafParams 上是扁平字段（`LeafParams.color` 里没有）⇒ 子对象没有就落回扁平。
    """
    lp = LeafParams()
    target = lp if mod == "geometry" else getattr(lp, mod, lp)
    return getattr(target, key) if hasattr(target, key) else getattr(lp, key)


def schema_flower() -> dict:
    from engine.flower.whorl_rules import derive_whorl_plan
    fp = FlowerParams()
    _params = [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                "default": getattr(fp, k)} for k, lo, hi, st, lb in FLOWER_PARAM_META]
    _by = {p["key"]: p for p in _params}
    # 花朵 tab 里也要能调「花瓣源参数」（卷曲等）：从 PARAM_META 兜底登记
    for _k, _lo, _hi, _st, _lb in PARAM_META:
        _by.setdefault(_k, {"key": _k, "min": _lo, "max": _hi, "step": _st,
                            "label": _lb, "default": getattr(Sources(), _k, 0.0)})
    _enums = {k: {"key": k, "label": lb, "choices": list(c),
                  "labels": {v: LABELS.get(v, v) for v in c},
                  "default": getattr(fp, k)}
              for k, lb, c in FLOWER_ENUM_META}
    _bools = [{"key": k, "label": lb, "default": bool(getattr(fp, k))}
              for k, lb in FLOWER_BOOL_META]
    _used = set()
    _groups = []
    for title, pkeys, ekeys, bkeys in FLOWER_GROUPS:
        g = {"title": title,
             "params": [_by[k] for k in pkeys if k in _by],
             "enums": [_enums[k] for k in ekeys if k in _enums],
             "bools": [b for b in _bools if b["key"] in bkeys]}
        _used |= set(pkeys) | set(ekeys) | set(bkeys)
        _groups.append(g)
    _rest_p = [_by[k] for k in _by if k not in _used]
    _rest_e = [_enums[k] for k in _enums if k not in _used]
    if _rest_p or _rest_e:
        _groups.append({"title": "⑥ 其它", "params": _rest_p, "enums": _rest_e,
                        "bools": [b for b in _bools if b["key"] not in _used]})
    return {
        "flower_groups": _groups,
        "aestivation_info": AESTIVATION_INFO,
        "plant_params": [{"key": k, "min": lo, "max": hi, "step": st,
                          "label": lb, "default": dft}
                         for k, lo, hi, st, dft, lb in PLANT_PARAM_META],
        "plant_enums": [{"key": k, "label": lb,
                         "choices": list(c),
                         "labels": {v: LABELS.get(v, v) for v in c},
                         "default": dft}
                        for k, lb, c, dft in PLANT_ENUM_META],
        "flower_bools": _bools,
        "whorl_plan": derive_whorl_plan(int(fp.petal_count), int(fp.whorls),
                                        float(fp.opening_angle_deg),
                                        str(getattr(fp, "whorl_z_mode", "dome"))),
        "params": _params,
        "enums": list(_enums.values()),
        "organ_params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                          "default": getattr(FlowerOrganParams(), k)}
                         for k, lo, hi, st, lb in ORGAN_PARAM_META],
        "organ_enums": [{"key": k, "label": lb, "choices": c,
                         "labels": {v: LABELS.get(v, v) for v in c},
                         "default": getattr(FlowerOrganParams(), k)}
                        for k, lb, c in ORGAN_ENUM_META],
        "organ_toggles": [{"key": k, "label": lb,
                           "default": getattr(FlowerOrganParams(), k)}
                          for k, lb in ORGAN_TOGGLES],
        "organ_groups": [
            {"label": gname,
             "params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                         "default": getattr(FlowerOrganParams(), k)}
                        for k, lo, hi, st, lb in ORGAN_PARAM_META if k in pkeys],
             "enums": [{"key": k, "label": lb, "choices": c,
                        "labels": {v: LABELS.get(v, v) for v in c},
                        "default": getattr(FlowerOrganParams(), k)}
                       for k, lb, c in ORGAN_ENUM_META if k in ekeys]}
            for gname, pkeys, ekeys in ORGAN_GROUPS],
        "flower_stem_params": _flower_stem_meta(),
        "infl_params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                         "default": getattr(InflorescenceParams(), k)}
                        for k, lo, hi, st, lb in INFL_PARAM_META],
        "infl_groups": [
            {"label": gname,
             "params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                         "default": getattr(InflorescenceParams(), k)}
                        for k, lo, hi, st, lb in INFL_PARAM_META if k in pkeys],
             "enums": [{"key": k, "label": lb, "choices": c,
                        "labels": {v: LABELS.get(v, v) for v in c},
                        "default": getattr(InflorescenceParams(), k)}
                       for k, lb, c in INFL_ENUM_META if k in ekeys],
             "bools": [{"key": k, "label": lb, "default": bool(getattr(InflorescenceParams(), k))}
                       for k, lb in INFL_BOOL_META if k in (g[3] if len(g) > 3 else [])]}
            for g in INFL_GROUPS
            for gname, pkeys, ekeys in [g[:3]]] + _flower_stem_group(),
        "infl_matrix": {k: {"types": sorted(types), "why": why}
                        for k, (types, why) in _INFL_MATRIX.items()},
        "stem_params": [{"key": k, "module": m, "min": lo, "max": hi, "step": st,
                         "label": lb,
                         "default": getattr(StemParams() if m == "geometry"
                                            else getattr(StemParams(), m), k)}
                        for m, k, lo, hi, st, lb in STEM_PARAM_META],
        "stem_enums": [{"key": k, "module": m, "label": lb, "choices": c,
                        "labels": {v: LABELS.get(v, v) for v in c},
                        "default": getattr(StemParams() if m == "geometry"
                                           else getattr(StemParams(), m), k)}
                       for m, k, lb, c in STEM_ENUM_META],
        "leaf_params": [{"key": k, "module": m, "min": lo, "max": hi, "step": st,
                         "label": lb,
                         "default": _leaf_meta_default(m, k)}
                        for m, k, lo, hi, st, lb in LEAF_PARAM_META],
        "leaf_enums": [{"key": k, "module": m, "label": lb, "choices": c,
                        "labels": dict(LEAF_ENUM_LABELS.get(k, {})),
                        "default": _leaf_meta_default(m, k)}
                       for m, k, lb, c in LEAF_ENUM_META],
        "leaf_bools": [{"key": k, "label": lb,
                        "default": bool(getattr(LeafParams(), k))}
                       for k, lb in LEAF_BOOL_META],
        "bud_params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                        "default": getattr(BudParams(), k)}
                       for k, lo, hi, st, lb in BUD_PARAM_META],
        "bud_enums": [{"key": k, "label": lb, "choices": c,
                       "labels": {v: LABELS.get(v, v) for v in c},
                       "default": getattr(BudParams(), k)}
                      for k, lb, c in BUD_ENUM_META],
        "infl_enums": [{"key": k, "label": lb, "choices": c,
                        "labels": {v: LABELS.get(v, v) for v in c},
                        "default": getattr(InflorescenceParams(), k)}
                       for k, lb, c in INFL_ENUM_META],
        # 前端花序适用矩阵按引擎规范名匹配（_INFL_MATRIX 的 types）；
        # 词表原值 panicle / spadix / verticillaster 等必须经 normalize_infl_type 归一，
        # 否则前端会拿 "panicle" 去比 {"raceme"} ⇒ 整组滑杆被误判不适用而隐藏。
        "infl_type_canonical": {
            str(_c): normalize_infl_type(_c)[0]
            for _k, _lb, _cs in INFL_ENUM_META if _k == "inflorescence_type"
            for _c in _cs},
    }


# ── 保存当前装配植株为 preset ──────────────────────────────────────
_SAVE_SECTIONS = ("stem", "leaf", "flower", "organ", "inflorescence")
_SAVE_SKIP = {"name", "preset", "export_tab", "decimate", "decimate_err",
              "flower_lowpoly"}


_NUMSTR_KEYS = None


def _numeric_string_keys() -> set:
    """契约里标了 `numeric_string` 的键集合。

    背景（2026-12-01 振东：web「存为变体」后生产在预检就报 179 项）：
    `schemas/_creature_param_contract.json` 把这些形态参数声明成 **string 型**、
    但内容是数字（`numeric_string: true`）；引擎读的时候 float() 转，所以老卡/默认值
    都没事。web 存盘把滑杆值写成 float ⇒ 预检逐键判「类型不符（float，期望 string）」。
    存盘时统一写成数字字符串（"0.09"），与契约一致，引擎不需要改。
    """
    global _NUMSTR_KEYS
    if _NUMSTR_KEYS is None:
        _NUMSTR_KEYS = set()
        try:
            _c = json.loads((ROOT / "schemas/_creature_param_contract.json").read_text(encoding="utf-8"))
            for _path, _e in (_c.get("params") or {}).items():
                if isinstance(_e, dict) and _e.get("numeric_string") and _e.get("key"):
                    _NUMSTR_KEYS.add(str(_e["key"]))
        except Exception:
            pass
    return _NUMSTR_KEYS


def _as_preset_value(key: str, v):
    """存盘前的值规整：契约要求数字字符串的键写成 "0.09" 这种形态。"""
    if isinstance(v, bool) or v is None:
        return v
    if key in _numeric_string_keys() and isinstance(v, (int, float)):
        f = float(v)
        return str(int(f)) if f.is_integer() else ("%g" % f)
    return v


def _coerce_scalar(s):
    """query 字符串 → bool / int / float / str（空串→None）。"""
    if s is None:
        return None
    s = str(s)
    if s == "":
        return None
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return s


def _preset_slug(name: str) -> str:
    slug = "".join(c if (c.isalnum() or c in "_-") else "_" for c in str(name))
    return slug.strip("_")


def save_preset(qs: dict) -> dict:
    """兼容层：调试台（index.html）用 query-string 存盘 ⇒ 一律转成 payload 交给
    `api_preset_save`（**唯一写 presets/ 的实现**，见 docs/220）。

    此前这里自带一套写盘逻辑（顶层平铺、丢 `_` 开头的键如 `_readme`），与 studio 的
    POST /api/preset-save 行为不一致：同一份滑杆值两边存出不同文件。已合并。
    """
    raw = (qs.get("name") or [""])[0]
    slug = _preset_slug(raw)
    if not slug:
        raise ValueError("名称非法：需含字母/数字/-/_")

    values, structural = {}, {}
    for k, vlist in qs.items():
        if k in _SAVE_SKIP or str(k).startswith("__") or not vlist:
            continue
        val = _coerce_scalar(vlist[0])
        if val is None:
            continue
        values[k] = val
    lp = (qs.get("flower_lowpoly") or [None])[0]
    if lp is not None:
        structural["flower_workflow"] = "lowpoly" if str(lp) in ("1", "true", "True") else "quad"

    existed = (ROOT / "presets" / (slug + ".json")).exists()
    r = api_preset_save({"base": str((qs.get("preset") or [""])[0] or ""),
                         "name": slug, "note": "", "mode": "save_as",
                         "overwrite": True, "values": values,
                         "structural": structural, "via": "web/index.html",
                         "allow_no_base": True})
    if r.get("error"):
        raise ValueError(r["error"])
    return {"ok": True, "name": r["name"], "overridden": existed, "path": r["path"]}


def preset_values(name: str) -> dict:
    """某个 preset 的**生效值**（给 web 端把滑杆摆到 preset 的位置）。

    为什么需要：此前 web 端**总是把自己的滑杆值发给服务端**，preset 的值会被
    滑杆默认值覆盖 ⇒ "在 web 里打开 preset 看不到 preset 的样子"（面板与渲染不一致）。
    这个端点让 web 端**先读 preset 的生效值**再摆滑杆 ⇒ web 与 preset 同一套参数。

    返回按**模块分组**（petal / flower / organ / stem / leaf / infl / bud），
    因为不同模块有同名键（如 base_hue 在花被/茎/叶里各有一份）。
    """
    qs = _load_preset({"preset": [name]})
    out = {"preset": name, "groups": {}, "colors": {}, "plant": {}}

    def _group(obj, meta_params, meta_enums, toggles=()):
        g = {"params": {}, "enums": {}, "toggles": {}}
        for m in meta_params:
            k = m[1] if len(m) >= 6 else m[0]
            mod = m[0] if len(m) >= 6 else None
            # **嵌套模块优先，其次顶层**（叶的 geometry 参数在 LeafParams 里是**扁平**的，
            # 而 margin/venation/color/material/assembly 是嵌套的 ⇒ 两处都试）
            v = None
            if mod:
                sub = getattr(obj, mod, None)
                if sub is not None and hasattr(sub, k):
                    v = getattr(sub, k)
            if v is None and hasattr(obj, k):
                v = getattr(obj, k)
            if v is None:
                continue
            if isinstance(v, bool):
                g["params"][k] = v
            elif isinstance(v, (int, float)):
                g["params"][k] = v
            else:
                try:
                    g["params"][k] = float(v)
                except Exception:
                    pass
        for e in meta_enums:
            k = e[1] if len(e) >= 4 else e[0]
            v = qs.get(k)          # 枚举取 preset 的**原始值**
            if isinstance(v, (list, tuple)) and v:
                v = v[0]
            if v is None and hasattr(obj, k):
                v = getattr(obj, k)
            if v is None:
                continue
            if not isinstance(v, (str, int, float, bool)):
                v = str(v)
            g["enums"][k] = v
        for k in toggles:
            if hasattr(obj, k):
                g["toggles"][k] = bool(getattr(obj, k))
        return g

    def _safe(fn, *a):
        try:
            return fn(*a)
        except Exception:
            return None

    s_obj = _safe(_apply, qs, Sources(**PRESETS["violet"]))
    if s_obj is not None:
        out["groups"]["petal"] = _group(s_obj, PARAM_META, ENUM_META)
        # 花瓣长宽比：`_apply` 只认 `growth_anisotropy`，真正建模时还有一层
        # `petal_length_width_ratio` → growth_anisotropy 的换算（`_chain_ctx`）。
        # 不在这里对齐，面板摆的数和渲染用的数就是两个值（2026-12-07 修）。
        _lwr = _safe(_petal_lwr_override, qs)
        if _lwr is not None:
            out["groups"]["petal"].setdefault("params", {})["growth_anisotropy"] = _lwr
    f_obj = _safe(_apply_flower, _organ_qs(qs, "flower"))
    if f_obj is not None:
        out["groups"]["flower"] = _group(f_obj, FLOWER_PARAM_META, FLOWER_ENUM_META)
    o_obj = _safe(_apply_organ, _organ_qs(qs, "organ"))
    if o_obj is not None:
        out["groups"]["organ"] = _group(o_obj, ORGAN_PARAM_META, ORGAN_ENUM_META,
                                        tuple(k for k, _ in ORGAN_TOGGLES))
    st_obj = _safe(_apply_stem, _organ_qs(qs, "stem"))
    if st_obj is not None:
        out["groups"]["stem"] = _group(st_obj, STEM_PARAM_META, STEM_ENUM_META)
    lf_obj = _safe(_apply_leaf, _organ_qs(qs, "leaf"))
    if lf_obj is not None:
        out["groups"]["leaf"] = _group(lf_obj, LEAF_PARAM_META, LEAF_ENUM_META,
                                       toggles=[k for k, _lb in LEAF_BOOL_META])
        # ⚠ 抖动增益去重（2026-11-07）：`_apply_leaf` 已把 jitter × gain(seed)，
        # 这个"生效值"回给 web 面板后，面板再发回来时 `_apply_leaf` 会再乘一次 gain
        # ⇒ 直接加载 preset 的 web 数字比引擎大（实测高 558 vs 506）。这里除回 gain，
        # 面板显示/回传的都是 **preset 原始值**（与引擎标定一致）。
        try:
            _jg = _jitter_gain(qs)
            if abs(_jg - 1.0) > 1e-9:
                _lp = out["groups"]["leaf"].get("params") or {}
                for _k in ("radial_jitter_deg", "tilt_jitter_deg"):
                    if _k in _lp:
                        _lp[_k] = float(_lp[_k]) / _jg
        except Exception:
            pass
    in_obj = _safe(_apply_infl, _organ_qs(qs, "inflorescence"))
    if in_obj is not None:
        out["groups"]["infl"] = _group(in_obj, INFL_PARAM_META, INFL_ENUM_META,
                                       toggles=[k for k, _lb in INFL_BOOL_META])
    bd_obj = _safe(_apply_bud, qs)
    if bd_obj is not None:
        out["groups"]["bud"] = _group(bd_obj, BUD_PARAM_META, BUD_ENUM_META)

    # ⚠ 颜色必须按**分区**取：flat qs 里 stem/leaf/flower 的 `base_color_hsl` 同名，
    #   `_load_preset` 用 setdefault 合并 ⇒ 叶色先到就把花色顶掉（2026-11-30 实测：
    #   bingdi 卡花写 350,0.90,0.78，web 端读到叶子 110,0.45,0.22 ⇒ 整株花发褐）。
    _sections = qs.get("__sections__") or {}
    _flower_sec = _sections.get("flower") or {}
    for k, _d, _lb in COLOR_META:
        v = _flower_sec.get(k)
        if v is None:
            v = qs.get(k)
        if v is None:
            continue
        try:
            if isinstance(v, (list, tuple)):
                v = v[0]
            parts = [float(x) for x in str(v).split(",")]
            if len(parts) == 3:
                out["colors"][k] = parts
        except Exception:
            pass
    for k in ("flower_mode", "flower_density", "flower_scale", "flower_tilt_deg",
              "flower_tilt_jitter_deg", "flower_peduncle_mm", "flower_count",
              "flower_maturity", "leaves_mode", "seed", "flower_workflow",
              "flower_lowpoly", "flower_leaf_clearance_mm", "flower_quad_size_mm"):
        v = qs.get(k)
        if v is None:
            continue
        try:
            out["plant"][k] = v[0] if isinstance(v, (list, tuple)) and v else v
        except Exception:
            out["plant"][k] = v
    return out


# 元表全部定义完之后再合并（LEAF/INFL/BUD 元表在本函数之后才定义）
_apply_enum_union()


def schema() -> dict:
    s = Sources(**PRESETS["violet"])
    return {
        "params": [{"key": k, "min": lo, "max": hi, "step": st, "label": lb,
                    "default": getattr(s, k)} for k, lo, hi, st, lb in PARAM_META],
        "enums": [{"key": k, "label": lb, "choices": c,
                   "labels": {v: LABELS.get(v, v) for v in c},
                   "default": getattr(s, k)} for k, lb, c in ENUM_META],
        "colors": [{"key": k, "default": list(d), "label": lb} for k, d, lb in COLOR_META],
    }


# 最近一次请求的参数（按端点）——便于"用户刚调了什么"这类排查
LAST_REQUEST: dict = {}


def _record(path: str, qs: dict) -> None:
    """记下最近一次请求的参数（只留最近 30 个端点槽位，不落盘、不外传）。"""
    LAST_REQUEST[path] = {
        "query": {k: (v[0] if len(v) == 1 else v) for k, v in qs.items()},
        "n": len(qs),
    }




# ---------------------------------------------------------------- 工作台只读接口
import re as _re

_SAFE_NAME = _re.compile(r"^[A-Za-z0-9_.\-]+$")

def _safe_rel(*parts):
    """把名称拼成仓库内路径，越界返回 None。"""
    for x in parts:
        if not x or not _SAFE_NAME.match(str(x)) or ".." in str(x):
            return None
    return ROOT.joinpath(*[str(x) for x in parts])


def _size_mb(p: Path):
    try:
        return round(p.stat().st_size / 1048576.0, 2)
    except Exception:
        return None


def _clone_tex_for_variant(cfg: dict, new_name: str) -> list:
    """另存变体时，把 base preset 引用的花/叶 quad 贴图复制到新 preset 自有路径。

    网页另存是纯参数拷贝：若不复制，新 preset 的 `flower_quad_tex` / `leaf.quad_tex`
    仍指向 base 的 assets 文件——改 base 贴图或删 base 都会连带毁掉变体。
    复制范围：rgba.png + 同名 .meta.json（meta 里 `source` 指向的 black 底图一并复制），
    并把 cfg 内路径与 meta 内字段改写为新路径。返回复制过的相对路径列表。
    """
    import shutil as _sh
    _copied: list[str] = []
    _tex_dir = ROOT / "assets" / "leaf_tex"
    _tex_dir.mkdir(parents=True, exist_ok=True)

    # (cfg 取值路径, 新文件名后缀)
    slots = [
        (("flower_quad_tex",), "_flower_rgba.png"),
        (("leaf", "quad_tex"), "_leaf_rgba.png"),
    ]

    def _remap_meta(src_png: Path, dst_png: Path, role: str) -> None:
        """复制 meta.json 并把里面的 file/source 路径改写为新路径；source black 一并复制。"""
        src_meta = src_png.with_suffix(".meta.json")
        if not src_meta.is_file():
            return
        meta = json.loads(src_meta.read_text(encoding="utf-8"))
        # source 指向 black 底图：先复制 black，再改写 meta.source（black 按角色固定命名）
        src_src = str(meta.get("source") or "").strip()
        if src_src:
            src_black = ROOT / src_src
            if src_black.is_file() and not src_black.name.startswith("._"):
                dst_black = _tex_dir / f"{new_name}_{role}_black.png"
                _sh.copy2(src_black, dst_black)
                meta["source"] = str(dst_black.relative_to(ROOT))
                _copied.append(meta["source"])
        meta["file"] = str(dst_png.relative_to(ROOT))
        dst_meta = dst_png.with_suffix(".meta.json")
        dst_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        _copied.append(str(dst_meta.relative_to(ROOT)))

    for (slot, suffix) in slots:
        role = suffix.split("_", 1)[1].replace("_rgba.png", "")  # flower / leaf
        # 取当前值（顶层键 或 leaf 段内键）
        node = cfg
        for i, sk in enumerate(slot[:-1]):
            node = node.get(sk) if isinstance(node, dict) else None
            if node is None:
                break
        key = slot[-1]
        if not isinstance(node, dict):
            continue
        rel = str(node.get(key) or "").strip()
        if not rel:
            continue
        src_png = ROOT / rel
        if not src_png.is_file() or src_png.name.startswith("._"):
            continue
        dst_png = _tex_dir / (new_name + suffix)
        _sh.copy2(src_png, dst_png)
        new_rel = str(dst_png.relative_to(ROOT))
        node[key] = new_rel
        _copied.append(new_rel)
        _remap_meta(src_png, dst_png, role)

    return _copied


def api_preset_save(payload: dict) -> dict:
    """**唯一会写 presets/ 的端点**：把网页当前参数存成变体，并可写手工备注。

    页面是纯参数驱动（不送 preset 名、也不回写文件），所以要落地只有两条路：
    `plant_chain.py` 命令行，或者这里。payload:

        {base, name, note, mode: "save_as"|"note_only", overwrite: bool,
         values: {"stem.ref_length_mm": 260, "petal.length_mm": 22, ...},
         structural: {leaf_lowpoly: 1, leaf_mode: "mesh", flower_workflow: "lowpoly"}}

    带分区前缀的键写进对应分区（`stem.* / leaf.* / flower.* / organ.* /
    inflorescence.*`），不带的写顶层（花瓣参数与整株参数在 preset 里本来就是顶层）。
    原文件里的 `_readme` / 调研出处一律原样保留。
    """
    import datetime as _dt
    import re as _re
    base = str(payload.get("base") or "").strip()
    name = str(payload.get("name") or "").strip()
    note = str(payload.get("note") or "")
    mode = str(payload.get("mode") or "save_as").strip().lower()
    overwrite = bool(payload.get("overwrite"))
    via = str(payload.get("via") or "web/plant-studio.html")
    allow_no_base = bool(payload.get("allow_no_base"))
    if not _re.match(r"^[A-Za-z0-9_\-]+$", name or ""):
        return {"error": "名称只允许字母、数字、下划线、中划线"}
    pth = ROOT / "presets" / (name + ".json")
    base_pth = ROOT / "presets" / (base + ".json")
    if mode == "note_only":
        if not pth.is_file():
            return {"error": "preset 不存在: %s" % name}
        cfg = json.loads(pth.read_text(encoding="utf-8"))
    else:
        src = base_pth if base_pth.is_file() else (pth if pth.is_file() else None)
        if src is None:
            if not allow_no_base:
                return {"error": "底本 preset 不存在: %s" % base}
            cfg = {"family": None, "seed": 1}
        if pth.exists() and not overwrite:
            return {"error": "同名 preset 已存在：%s（勾选覆盖再存）" % name,
                    "conflict": True}
        cfg = json.loads(src.read_text(encoding="utf-8"))

    if mode != "note_only":
        _secs = ("stem", "leaf", "flower", "organ", "inflorescence", "capitulum")
        for k, v in (payload.get("values") or {}).items():
            if v is None:
                continue
            if isinstance(k, str) and "." in k:
                head, key = k.split(".", 1)
                if head in _secs:
                    cfg.setdefault(head, {})[key] = _as_preset_value(key, v)
                    continue
                if head in ("petal", "plant", "color", "infl"):
                    cfg[key] = _as_preset_value(key, v)
                    continue
            cfg[k] = _as_preset_value(k, v)
        for k, v in (payload.get("structural") or {}).items():
            if v is None:
                continue
            cfg[k] = v
        # 贴图随变体复制到自有路径（不再共享 base 的 assets 文件）
        _tex_cloned = _clone_tex_for_variant(cfg, name)
    else:
        _tex_cloned = []

    _prev = cfg.get("_save") or {}
    cfg["_save"] = {"from": base or _prev.get("from", ""),
                    "note": note,
                    "saved_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "via": via}
    if not note and _prev.get("note"):
        cfg["_save"]["note"] = _prev["note"]
    pth.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # **存盘自愈**（2026-12-01）：网页面板比 preset 契约宽（`lowpoly_*`、`capitulum_*`、
    # 空枚举、角度/归一化单位不一致…）。整面板一起写进卡 ⇒ 预检 179 项阻塞、生产第一步就挂。
    # 这里按 `engine/qa/preset_schema_check` 的同一套判据把**不合法的键删掉**，写进
    # `_save.dropped` 留痕；合法键一个不动。最多三遍（删一层键后可能出现同名平铺冲突）。
    _dropped = []
    try:
        from engine.qa.preset_schema_check import check_preset_file as _chk
        for _ in range(3):
            _bad = _chk(str(pth))
            if not _bad:
                break
            for _sec, _key, _msg in _bad:
                if _sec == "<top>":
                    cfg.pop(_key, None)
                elif isinstance(cfg.get(_sec), dict):
                    cfg[_sec].pop(_key, None)
                _dropped.append({"key": ("%s.%s" % (_sec, _key)) if _sec != "<top>" else _key,
                                 "why": _msg})
            pth.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as _e:  # 校验器自身出错不该挡住存盘
        _dropped.append({"key": "-", "why": "自愈跳过：%s" % _e})
    if _dropped:
        cfg.setdefault("_save", {})["dropped"] = _dropped[:80]
        pth.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"name": name, "path": str(pth.relative_to(ROOT)),
            "bytes": int(pth.stat().st_size), "mode": mode,
            "note": cfg["_save"]["note"], "tex_cloned": _tex_cloned,
            "dropped": _dropped}


# ── 本地选图上传（quad 卡贴图）─────────────────────────────────────────
# 只落图到 assets/leaf_tex/ 并返回仓库相对路径；是否写回 preset 由前端走
# /api/preset-save 决定，本端点不碰 presets/。
_TEX_KINDS = {"flower", "leaf", "petal", "organ"}
_TEX_DIR = ROOT / "assets" / "leaf_tex"
_TEX_MAX_BYTES = 8 * 1024 * 1024
_TEX_MAX_DIM = 4096


def api_upload_tex(payload: dict) -> dict:
    """接收浏览器本地选中的 α 卡图片，校验后落盘到 leaf_tex。

    payload: {kind: flower|leaf|petal|organ, preset: slug,
              image: dataURL 或纯 base64, filename: 原始文件名}
    返回 {path, url, bytes, width, height, kind}；失败 {"error": 人话}。
    """
    import base64 as _b64
    import re as _re

    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in _TEX_KINDS:
        return {"error": "kind 必须是 flower/leaf/petal/organ 之一"}
    slug = _re.sub(r"[^A-Za-z0-9_\-]", "", str(payload.get("preset") or "").strip())[:40] or "upload"
    raw_img = str(payload.get("image") or "").strip()
    if not raw_img:
        return {"error": "缺少图片数据"}
    if raw_img.startswith("data:") and "," in raw_img:
        raw_img = raw_img.split(",", 1)[1]
    try:
        data = _b64.b64decode(raw_img, validate=False)
    except Exception as e:  # noqa: BLE001 - 回人话给前端
        return {"error": "图片 base64 解码失败：%s" % e}
    if not data:
        return {"error": "图片为空"}
    if len(data) > _TEX_MAX_BYTES:
        return {"error": "图片超过 8 MB 上限"}
    try:
        from PIL import Image as _PILImage
        im = _PILImage.open(io.BytesIO(data))
        im.load()
        if im.format not in ("PNG", "WEBP"):
            return {"error": "只接受 PNG / WebP 图片（当前 %s）" % (im.format or "未知")}
        w, h = im.size
        if max(w, h) > _TEX_MAX_DIM:
            return {"error": "图片边长超过 %d px" % _TEX_MAX_DIM}
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        _TEX_DIR.mkdir(parents=True, exist_ok=True)
        dst = _TEX_DIR / ("%s_%s_rgba.png" % (slug, kind))
        im.save(dst, format="PNG")
    except Exception as e:  # noqa: BLE001 - 回人话给前端
        return {"error": "图片解析失败：%s" % e}
    rel = str(dst.relative_to(ROOT))
    safe = _re.sub(r"[^A-Za-z0-9_/.-]", "", rel)
    return {"path": rel,
            "url": "/api/tex-file?path=" + safe,
            "bytes": dst.stat().st_size, "width": im.size[0],
            "height": im.size[1], "kind": kind}


def api_presets():
    """列出 presets/*.json 及其工作流归属与交付态。"""
    rows = []
    for f in sorted((ROOT / "presets").glob("*.json")):
        name = f.stem
        # 非 preset 文件（docs/220 §4-6）：
        #   `_anchors` 调研锚点 / `.diff` 差异快照 / `.bak` 备份（stem 里带 "."）/ `_save` 存盘元数据
        #   一律不当物种列出，否则工作台物种下拉里会混进 6 条假条目
        if (name.startswith("_") or "." in name
                or name.endswith("_anchors") or name.endswith("_save")):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        leaf_mode = (d.get("leaf") or {}).get("leaf_mode") or d.get("leaf_mode") or "mesh"
        flower_wf = (d.get("flower_workflow")
                     or (d.get("flower") or {}).get("flower_workflow")
                     or "lowpoly")
        variant = "quad_low" if name.endswith("_quad_low") else (
            "low" if name.endswith("_low") else "base")
        produce = ROOT / "exports" / name / "produce.json"
        _sv = d.get("_save") or {}
        rows.append({
            "name": name,
            "leaf_mode": leaf_mode,
            "flower_workflow": flower_wf,
            "note": str(_sv.get("note") or d.get("manual_note") or ""),
            "variant": variant,
            "mtime": int(f.stat().st_mtime),
            "has_produce": produce.exists(),
        })
    return {"count": len(rows), "presets": rows}


def api_artifacts(name: str):
    """某一 preset 的流程产物盘点（只读、不触发生成）。"""
    d = _safe_rel("presets", name + ".json")
    if d is None or not d.exists():
        return None
    facts = ROOT / "data" / "species_facts"
    research = []
    if facts.is_dir():
        research = sorted(x.name for x in facts.glob(name + "*.json"))
    out = {}
    produce = {}
    pp = ROOT / "exports" / name / "produce.json"
    if pp.exists():
        try:
            produce = json.loads(pp.read_text(encoding="utf-8"))
        except Exception:
            produce = {}
    exp = ROOT / "exports" / name
    files = []
    if exp.is_dir():
        for x in sorted(exp.iterdir()):
            if x.is_file():
                files.append({"name": x.name, "mb": _size_mb(x)})
    quad = ROOT / "exports" / (name + "_quad")
    quad_files = []
    if quad.is_dir():
        for x in sorted(quad.iterdir()):
            if x.is_file() and x.suffix.lower() in (".obj", ".mtl", ".glb", ".png", ".jpg"):
                quad_files.append({"name": x.name, "mb": _size_mb(x)})
    glb = [f["name"] for f in files if f["name"].endswith(".glb")] + \
          [f["name"] for f in quad_files if f["name"].endswith(".glb")]
    # **按档产物**（docs/217 §9.3）：`exports/<preset>_<tier>/` 不在旧扫描范围内
    tiers = []
    for _d in sorted((ROOT / "exports").glob("%s_*" % name)):
        if not _d.is_dir():
            continue
        _man = _d / (name + ".quad.json")
        _item = {"dir": _d.name, "glb": "", "mb": 0.0, "tier": "", "instances": 0}
        _glb = _d / (name + ".glb")
        if _glb.is_file():
            _item["glb"] = _glb.name
            _item["mb"] = _size_mb(_glb)
        if _man.is_file():
            try:
                _mj = json.loads(_man.read_text(encoding="utf-8"))
                _item["tier"] = str(_mj.get("tier") or _mj.get("organ_render_effective") or "")
                _ins = _mj.get("instancing") or {}
                _item["instances"] = int((_ins.get("flower") or 0) + (_ins.get("leaf") or 0))
            except Exception:
                pass
        if _item["glb"] or _item["tier"]:
            tiers.append(_item)
    report = ROOT / "reports" / (name + "-report")
    cards = ROOT / "assets" / "leaf_tex" / (name + "_card_prompts.json")
    out = {
        "preset": name,
        "research_cards": research,
        "export_dir": exp.is_dir(),
        "export_files": files,
        "quad_dir": quad.is_dir(),
        "quad_files": quad_files,
        "glb": glb,
        "tiers": tiers,
        "report": report.is_dir(),
        "card_prompts": cards.exists(),
        "produce": {
            "pass": produce.get("pass"),
            "checks": produce.get("checks"),
            "numbers": produce.get("numbers"),
            "files": produce.get("files"),
            "sec": produce.get("total_sec"),
        },
    }
    return out


def api_bark(name: str):
    """这个 preset 有没有 Blender 烘焙出来的树皮 albedo（assets/bark/<slug>/albedo.png）。

    `tools/bark_bake.py` 烘的是整张四方连续 albedo，落在 assets/bark/<asset>/ 下，
    文件名 `<asset>` 以物种/预设 slug 开头（如 prunus_mume_old_stump_s1）。
    """
    if not name:
        return None
    slug = name
    f0 = ROOT / "presets" / (name + ".json")
    if f0.is_file():
        try:
            d = json.loads(f0.read_text(encoding="utf-8"))
            hint = str(d.get("species_hint") or "").strip().lower().replace(" ", "_")
            if hint:
                slug = slug.split("_")[0] + "_" + hint.split("_")[0]
        except Exception:
            pass
    # ① Blender 烘焙产物：exports/<preset>_quad/<preset>_bark.png（quad 线这条最全）
    ex = ROOT / "exports"
    if ex.is_dir():
        for d in sorted(ex.glob(name + "*")):
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*bark*.png")):
                if f.name.startswith("._") or f.stat().st_size < 20_000:
                    continue
                mj = d / "meta.json"
                rep_v = 1.0
                return {"asset": d.name + "/" + f.name, "path": str(f.relative_to(ROOT)),
                        "bytes": int(f.stat().st_size), "url": "/api/bark?preset=" + name,
                        "repeat": rep_v, "source": "bake"}
    # ② 共享烘焙资产：assets/bark/<slug>/albedo.png
    root = ROOT / "assets" / "bark"
    if not root.is_dir():
        return None
    cands = []
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        if d.name.startswith(name) or d.name.startswith(slug):
            f = d / "albedo.png"
            if f.is_file() and not f.name.startswith("._") and f.stat().st_size > 20_000:
                cands.append((d.name, f))
    if not cands:
        return None
    asset, f = cands[0]
    meta = {}
    mj = f.parent / "meta.json"
    if mj.is_file():
        try:
            meta = json.loads(mj.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    return {"asset": asset, "path": str(f.relative_to(ROOT)), "bytes": int(f.stat().st_size),
            "url": "/api/bark?preset=" + name,
            "repeat": float((meta.get("params") or {}).get("repeat_v_default", 1.0) or 1.0),
            "source": "bake"}


def _tier_map_all() -> dict:
    """交付档映射（docs/217 §4.3）：default + species 覆盖。

    档位是**交付策略**，不写进 preset 当形态参数；CLI --tier / 导出 query 都能覆盖它。
    """
    f = ROOT / "schemas" / "_tier_map.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    return d


def tier_map_for(name: str) -> dict:
    d = _tier_map_all()
    out = dict(d.get("default") or {"closeup": "mesh", "whole": "pom_card", "sea": "pom_card"})
    out.update((d.get("species") or {}).get(name) or {})
    out["_default"] = dict(d.get("default") or {})
    out["_slots"] = dict(d.get("slots") or {})
    return out


def save_tier_map(name: str, vals: dict) -> dict:
    """把某物种的 3 个槽写回 schemas/_tier_map.json（不碰 preset）。"""
    f = ROOT / "schemas" / "_tier_map.json"
    d = _tier_map_all() or {"default": {}, "species": {}}
    d.setdefault("default", {"closeup": "mesh", "whole": "pom_card", "sea": "pom_card"})
    d.setdefault("species", {})
    ent = dict(d["species"].get(name) or {})
    for k in ("closeup", "whole", "sea"):
        v = str(vals.get(k) or "").strip()
        if v in ("mesh", "pom_card"):
            ent[k] = v
    d["species"][name] = ent
    f.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return tier_map_for(name)


def api_parts(name: str):
    """某一 preset 里哪些部位真实存在。工作台据此决定能否切到该层——preset 没有的部位不允许用默认值假装出来。"""
    f = _safe_rel("presets", name + ".json")
    if f is None or not f.is_file():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None

    flower = d.get("flower") or {}
    organ = d.get("organ") or {}
    infl = d.get("inflorescence") or {}
    stem = d.get("stem") or {}
    leaf = d.get("leaf") or {}

    fm = str(d.get("flower_mode") or "none").strip().lower()
    lmode = str(d.get("leaves_mode") or (leaf.get("leaves_mode") or "on")).strip().lower()
    lcount = leaf.get("count")
    fcount = infl.get("flower_count")
    with_flower = fm not in ("none", "off", "no", "") and bool(flower)

    parts = {}

    def put(pid, ok, detail, reason=""):
        parts[pid] = {"ok": bool(ok), "detail": detail, "reason": "" if ok else reason}

    put("petal", with_flower and bool(flower),
        "petal_count=%s" % flower.get("petal_count"),
        ("该 preset 无 flower 段" if not flower else "flower_mode=%s，该物种无花" % fm))
    put("flower", with_flower and bool(flower),
        "whorls=%s / arrangement=%s" % (flower.get("whorls"), flower.get("arrangement")),
        ("该 preset 无 flower 段" if not flower else "flower_mode=%s，该物种无花" % fm))
    put("flowerfull", with_flower and bool(organ),
        "stamen=%s / carpel=%s" % (organ.get("stamen_count"), organ.get("carpel_count")),
        ("该 preset 无 organ 段，雄蕊/雌蕊/花托无参数来源" if not organ else "flower_mode=%s，该物种无花" % fm))
    put("infl", bool(infl) and fcount not in (None, 0),
        "type=%s / flower_count=%s" % (infl.get("inflorescence_type"), fcount),
        ("该 preset 无 inflorescence 段" if not infl else "flower_count=0，该物种不成花序"))
    put("stem", bool(stem),
        "habit=%s / count=%s" % (stem.get("habit"), stem.get("count")),
        "该 preset 无 stem 段")
    # **叶产线**：mesh（3D 网格叶，参数可自定义）/ quad（方片叶，叶形由贴图决定 ⇒ 参数不可自定义）
    leaf_mode = str(leaf.get("leaf_mode") or d.get("leaf_mode") or "mesh").strip().lower()
    put("leaf", bool(leaf) and lmode != "off" and lcount not in (None, 0),
        "count=%s / %s / %s" % (lcount, leaf.get("outline_shape"), leaf_mode),
        ("leaves_mode=off，该 preset 不出叶" if lmode == "off" else "该 preset 无 leaf 段"))
    put("plant", True, "全器官装配", "")

    # 方片叶贴图：优先用 preset 自己写的 `leaf.quad_tex`（与花贴图同口径），
    # 找不到再退到导出目录里的 leaf.png / *leaf*.png
    tex = None
    _lq = str(leaf.get("quad_tex") or d.get("quad_tex") or "").strip()
    if _lq:
        _l2 = ROOT / _lq
        if _l2.is_file() and _l2.stat().st_size >= 20_000 and not _l2.name.startswith("._"):
            tex = {"path": _lq, "bytes": int(_l2.stat().st_size),
                   "url": "/api/leaf-texture?preset=" + name}
    if tex is None:
        cands = ["exports/%s_quad/leaf.png" % name, "exports/%s/leaf.png" % name,
                 "exports/%s_quad/%s_quad_leaf.png" % (name, name), "exports/%s/%s_leaf.png" % (name, name)]
        for d2 in sorted((ROOT / "exports").glob("%s*" % name)):
            cands.extend(str(x.relative_to(ROOT)) for x in sorted(d2.glob("*leaf*.png"))
                         if not x.name.startswith("._"))
        for cand in cands:
            f2 = ROOT / cand
            if f2.name.startswith("._") or not f2.is_file():
                continue
            if f2.stat().st_size < 20_000:      # 真贴图都 >100KB；<20KB 一定是坏文件
                continue
            tex = {"path": cand, "bytes": int(f2.stat().st_size),
                   "url": "/api/leaf-texture?preset=" + name}
            break

    # **花朵产线**（mesh / lowpoly / quad）：quad 时页面要按花图 α 裁形，
    # 贴图优先用 preset 自己写的 `flower_quad_tex`（就是引擎建卡用的那张），
    # 找不到再退到导出目录里的 *flower*.png
    flower_wf = str(d.get("flower_workflow") or "").strip().lower() or "lowpoly"
    ftex = None
    _fq = str(d.get("flower_quad_tex") or "").strip()
    if _fq:
        _f2 = ROOT / _fq
        if _f2.is_file() and _f2.stat().st_size >= 20_000 and not _f2.name.startswith("._"):
            ftex = {"path": _fq, "bytes": int(_f2.stat().st_size),
                    "url": "/api/flower-texture?preset=" + name}
    if ftex is None:
        fcands = []
        for d2 in sorted((ROOT / "exports").glob("%s*" % name)):
            fcands.extend(str(x.relative_to(ROOT)) for x in sorted(d2.glob("*flower*.png"))
                          if not x.name.startswith("._"))
        for cand in fcands:
            f2 = ROOT / cand
            if f2.is_file() and f2.stat().st_size >= 20_000:
                ftex = {"path": cand, "bytes": int(f2.stat().st_size),
                        "url": "/api/flower-texture?preset=" + name}
                break

    # **花瓣 α 卡**（blade 花瓣）：preset `flower.petal_quad_tex`
    ptex = None
    _pq = str((d.get("flower") or {}).get("petal_quad_tex") or "").strip()
    if _pq:
        _p2 = ROOT / _pq
        if _p2.is_file() and _p2.stat().st_size >= 20_000 and not _p2.name.startswith("._"):
            ptex = {"path": _pq, "bytes": int(_p2.stat().st_size),
                    "url": "/api/petal-texture?preset=" + name}
    # **花心卡 + 高度图**（pom_card 档）
    otex, ohgt = None, None
    _fd = d.get("flower") or {}
    _oq = str(_fd.get("organ_card_tex") or "").strip()
    if _oq:
        _o2 = ROOT / _oq
        if _o2.is_file() and _o2.stat().st_size >= 20_000 and not _o2.name.startswith("._"):
            otex = {"path": _oq, "bytes": int(_o2.stat().st_size),
                    "url": "/api/organ-texture?preset=" + name}
    _oh = str(_fd.get("organ_card_height_tex") or "").strip()
    if _oh:
        _o3 = ROOT / _oh
        if _o3.is_file() and not _o3.name.startswith("._"):
            ohgt = {"path": _oh, "bytes": int(_o3.stat().st_size),
                    "url": "/api/organ-height?preset=" + name}

    quad_cross = leaf.get("quad_cross")
    if quad_cross is None:
        quad_cross = d.get("quad_cross")

    # **低模叶开关**（`leaf_lowpoly` / `leaf.workflow=lowpoly`，preset 顶写或写在 leaf 段里都认）
    # 页面是纯参数驱动、**不送 preset 名**，所以这个结构键必须在这里回给页面，
    # 否则 preset 写了 leaf_lowpoly=1 页面上照样出高模叶（2026-11-18 振东：「叶片简模逻辑没有了?」）。
    _llp = None
    for _k in ("leaf_lowpoly", "leaf_workflow", "workflow"):
        _v = d.get(_k)
        if _v is None:
            _v = leaf.get(_k)
        if _v is None or _v == "":
            continue
        _llp = str(_v).strip().lower() in ("1", "true", "yes", "on", "lowpoly")
        break
    # **低模拓扑档**（`lowpoly_topology` = disk / grid12 / grid20）：低模叶的拓扑选择。
    # 取值优先级：preset 顶 / leaf 段平铺 / `leaf.geometry.lowpoly.topology`。
    # 缺省口径：`leaf_lowpoly=1` 的历史产物是 80F 圆盘 ⇒ 缺省 disk（不改既有 preset 的形状）；
    # blade 预设缺省跟随数据层 grid12（薄网格）。
    _lgeo = leaf.get("geometry") if isinstance(leaf.get("geometry"), dict) else {}
    _llpg = _lgeo.get("lowpoly") if isinstance(_lgeo.get("lowpoly"), dict) else {}
    _ltopo = str(leaf.get("lowpoly_topology") or d.get("lowpoly_topology")
                 or _llpg.get("topology") or "").strip().lower()
    if _ltopo not in ("disk", "grid12", "grid20"):
        # 非 blade 预设（网格叶 / leaf_lowpoly=1）的缺省是 disk：`低模叶` 的历史口径就是 80F 圆盘，
        # 显式选 grid12 / grid20 才切成薄网格；blade 预设缺省 grid12（薄网格就是它的本体）
        _ltopo = "grid12" if str(leaf.get("leaf_mode") or "").strip().lower() == "blade" else "disk"
    # **花简模口径**（docs/216）：花瓣产线的拓扑档 + 表面口径（color 顶点色 / card 真 α 卡）。
    # 花与叶共用 flat `lowpoly_topology` 会互相顶掉 ⇒ 这里按 flower 段/前缀读，页面按 `flower.lowpoly_*` 下发。
    _fgeo = flower.get("geometry") if isinstance(flower.get("geometry"), dict) else {}
    _flp = _fgeo.get("lowpoly") if isinstance(_fgeo.get("lowpoly"), dict) else {}
    _ftopo = str(flower.get("lowpoly_topology") or d.get("flower_lowpoly_topology")
                 or _flp.get("topology") or "").strip().lower()
    if _ftopo not in ("disk", "grid12", "grid20"):
        _ftopo = "grid12"
    _fsurf = str(flower.get("lowpoly_blade_surface") or _flp.get("blade_surface")
                 or "").strip().lower()
    if _fsurf not in ("color", "card"):
        _fsurf = "color"
    _lsurf = str(leaf.get("lowpoly_blade_surface") or _llpg.get("blade_surface")
                 or "").strip().lower()
    if _lsurf not in ("color", "card"):
        _lsurf = "color"
    # 花心档（docs/217）：mesh 实体花器官 / pom_card 卡 + 视差（6 三角/朵）
    _og = str(flower.get("organ_render") or d.get("organ_render") or "mesh").strip().lower()
    if _og not in ("mesh", "pom_card"):
        _og = "mesh"
    # 花 quad 卡插片：preset 顶层 `flower_quad_cross`（0/1）；缺省 None=跟随默认单片
    _fcross = d.get("flower_quad_cross")
    return {"preset": name, "source": "presets/%s.json" % name,
            "flower_mode": fm, "leaves_mode": lmode,
            "flower_workflow": flower_wf,
            "flower_texture": ftex,
            "petal_texture": ptex,
            "organ_texture": otex,
            "organ_height": ohgt,
            "flower_quad_cross": (None if _fcross is None else bool(_fcross)),
            "leaf_mode": leaf_mode, "leaf_lowpoly": bool(_llp),
            "leaf_topology": _ltopo,
            "leaf_blade_surface": _lsurf,
            "flower_topology": _ftopo,
            "flower_blade_surface": _fsurf,
            "organ_render": _og,
            "leaf_quad_cross": (None if quad_cross is None else bool(quad_cross)),
            "leaf_texture": tex,
            "bark": api_bark(name),
            "tier_map": tier_map_for(name),
            "parts": parts}


def api_param_audit():
    """参数三件套：有门禁 / 声明死参数 / 未覆盖。"""
    f = ROOT / "schemas" / "_param_gate_map.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {"map": {}, "declared_dead": {}, "uncovered": []}
    m = d.get("map") or {}
    dead = d.get("declared_dead") or {}
    base = d.get("baseline") or {}
    out = {}
    for k, v in m.items():
        out[k] = {"gates": v.get("gates") or [], "line": v.get("line"), "dead": dead.get(k)}
    for k, why in dead.items():
        out.setdefault(k, {"gates": [], "dead": why})
    return {"keys": out, "baseline_uncovered": base.get("uncovered") or [], "version": d.get("version")}



# ── 生产管线接入（工作台实时面板，docs/195 quad 线；2026-11-18）─────────────
# 页面点「开始生产」→ 后台线程按 ⓪预检→①规模→②导出→③渲染+GLB→④体检→⑤预览 顺序跑，
# 每步 stdout 实时进 log，页面 1s 轮询 /api/produce-status。产物经 /api/produce-file 只读暴露。
import tempfile
import threading as _th, subprocess as _sp, shlex as _shx, time as _tm
import tempfile as _tf
from urllib.parse import quote as _uq

_PY_BIN = "/opt/homebrew/bin/python3"
_BLENDER = "/Volumes/flash/Game Dev/tools/blender/blender.sh"
PRODUCE = {"running": False, "preset": None, "steps": [], "artifacts": [],
           "error": None, "preview": None}
_PROD_LOCK = _th.Lock()


def _prod_scan(preset):
    out = ROOT / "exports" / (preset + "_quad")
    arts = []
    if out.is_dir():
        for f in sorted(out.iterdir()):
            if f.name.startswith("._"):
                continue
            if f.suffix.lower() in (".png", ".glb", ".obj", ".mtl", ".json"):
                arts.append({"name": f.name, "size": f.stat().st_size,
                             "url": "/api/produce-file?f=" + _uq(str(f.relative_to(ROOT)))})
    return arts



# ============================ 导出链（docs/217 §9.3）============================
# 工作台导出不再依赖 Blender 装配：默认走 `plant_export_quad.py` 的**直写 GLB**
# （只存一朵/一片 + EXT_mesh_gpu_instancing + 生长点侧车）。Blender 只在直写失败
# 或产物不带实例扩展时兜底（并显式 --glb 到别的文件名，绝不覆盖直写产物）。
_EXPORTS = {}          # key -> {"fp","dir","glb","sidecar","ts"}
_EXPORT_TIMEOUT = 900   # 整株 mesh 叶导出实测 4–6 分钟（OBJ 322MB + GLB 装配），240s 会中途判失败

_TIER_TABS_WHOLE = ("plant", "infl", "inflorescence")


def _export_fingerprint(cfg: dict, tab: str, tier: str) -> str:
    import hashlib as _h
    payload = {"cfg": {k: v for k, v in cfg.items() if k != "__query__"},
               "q": cfg.get("__query__") or {}, "tab": tab, "tier": tier}
    return _h.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              default=str).encode("utf-8")).hexdigest()[:16]


def _glb_is_instanced(path) -> bool:
    import struct
    try:
        with open(path, "rb") as fh:
            head = fh.read(20)
            magic, _v, _l = struct.unpack("<III", head[:12])
            clen, ctype = struct.unpack("<II", head[12:20])
            if magic != 0x46546C67 or ctype != 0x4E4F534A:
                return False
            js = json.loads(fh.read(clen).decode("utf-8", "ignore"))
        return "EXT_mesh_gpu_instancing" in (js.get("extensionsUsed") or [])
    except Exception:
        return False


def _build_export_cfg(base_name: str, qs: dict) -> dict:
    """页面 query → 临时 preset 配置（与旧实现同口径：减面/LOD 键一律剔除）。"""
    base_cfg = {}
    _bp = ROOT / "presets" / (str(base_name) + ".json")
    if _bp.exists():
        base_cfg = json.loads(_bp.read_text(encoding="utf-8"))
    _NO_SIMPLIFY = {"leaf_lod", "decimate", "decimate_err", "decimate_leaf",
                    "decimate_stem", "decimate_flower", "decimate_petal"}
    cfg = json.loads(json.dumps(base_cfg))
    sec_map = {"stem": "stem", "leaf": "leaf", "flower": "flower",
               "organ": "organ", "inflorescence": "inflorescence"}
    for k, v in qs.items():
        if k in ("preset", "export_tab", "leaves_mode", "leaf_lowpoly", "leaf_mode",
                 "quad_cross", "flower_workflow", "flower_quad_cross", "tier") or k in _NO_SIMPLIFY:
            continue
        val = v[0] if isinstance(v, list) and v else v
        if "." in k:
            sec, sk = k.split(".", 1)
            if sec in sec_map:
                cfg.setdefault(sec_map[sec], {})[sk] = val
                continue
        cfg[k] = val
    cfg["__query__"] = {k: (v[0] if isinstance(v, list) and v else v)
                        for k, v in qs.items() if k not in _NO_SIMPLIFY}
    return cfg


_EXPORT_RUNNING: dict = {}   # "base|tab|tier" → 正在导出的请求键（防重复点击并发写同一目录）


def _export_once(base_name: str, tab: str, tier: str, qs: dict) -> dict:
    """生成（或复用）一次导出产物；返回 {dir, glb, sidecar, fp, cached}。

    同源保证：GLB 与 `_instances.json` 来自同一次导出 —— 5 分钟内的同指纹请求
    直接复用产物目录，不再重跑（否则两次导出参数漂移会让矩阵与几何对不上）。
    """
    cfg = _build_export_cfg(base_name, qs)
    tier = str(tier or "").strip().lower()
    if tier not in ("mesh", "pom_card"):
        tier = str(((cfg.get("flower") or {}).get("organ_render") or "mesh")).lower()
        if tier not in ("mesh", "pom_card"):
            tier = "mesh"
    fp = _export_fingerprint(cfg, tab, tier)
    key = "%s|%s|%s|%s" % (base_name, tab, tier, fp)
    hit = _EXPORTS.get(key)
    if hit and (_tm.time() - hit["ts"]) < 300 and Path(hit["glb"]).exists():
        hit["cached"] = True
        return hit

    out_rel = ("exports/%s_%s" % (base_name, tier) if tab in _TIER_TABS_WHOLE
               else "exports/%s_%s_%s" % (base_name, tab, tier))
    out_dir = ROOT / out_rel
    out_dir.mkdir(parents=True, exist_ok=True)
    # 同一个产物目录只允许一个导出进程：并发点击会把 OBJ/GLB 写到同一路径互相覆盖
    _run_key = "%s|%s|%s" % (base_name, tab, tier)
    if _EXPORT_RUNNING.get(_run_key):
        raise RuntimeError("同一产物正在导出中（%s），请等它结束再点。" % _run_key)
    _EXPORT_RUNNING[_run_key] = True

    try:
        tmp_dir = Path(_tf.mkdtemp(prefix="plant_glb_"))
        tmp_preset = tmp_dir / ("%s.json" % base_name)
        tmp_preset.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

        _single = {"leaf": "leaf", "flower": "flower",
                   "infl": "flower", "inflorescence": "flower"}.get(tab)
        cmd = [_PY_BIN, "tools/plant_export_quad.py", base_name,
               "--preset-json", str(tmp_preset), "--out", str(out_dir),
               "--tier", tier, "--organ-render", tier]
        if _single:
            cmd += ["--single", _single]
        er = _sp.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                     errors="replace", timeout=_EXPORT_TIMEOUT)
        if er.returncode != 0:
            raise RuntimeError("导出失败: " + (er.stderr or er.stdout)[-400:])

        objs = sorted(f for f in out_dir.glob("*.obj") if not f.name.startswith("._"))
        if not objs:
            raise RuntimeError("导出后无 OBJ")
        obj = objs[0]
        glb = obj.with_suffix(".glb")
        sidecar = out_dir / (obj.stem + "_instances.json")

        # 兜底：直写器没产出（或产物不带实例扩展）时才让 Blender 写一份，
        # 且**写到 tmp 再拷回**，避免 Blender 的半成品覆盖直写文件。
        if not glb.exists() or not _glb_is_instanced(glb):
            _tmp_glb = tmp_dir / "blender.glb"
            br = _sp.run(["bash", _BLENDER, "-b", "--factory-startup", "-P",
                          "tools/plant_render_quad.py", "--", "--obj", str(obj),
                          "--glb-only", "--glb", str(_tmp_glb)],
                         cwd=str(ROOT), capture_output=True, text=True,
                         errors="replace", timeout=_EXPORT_TIMEOUT)
            if br.returncode == 0 and _tmp_glb.exists():
                glb.write_bytes(_tmp_glb.read_bytes())

        if not glb.exists():
            raise RuntimeError("GLB 未生成（直写与 Blender 兜底都失败）")

        rec = {"fp": fp, "dir": str(out_dir), "glb": str(glb),
               "sidecar": str(sidecar) if sidecar.exists() else "",
               "obj": str(obj), "tier": tier, "tab": tab, "ts": _tm.time(), "cached": False}
        _EXPORTS[key] = rec
        return rec
    finally:
        _EXPORT_RUNNING.pop(_run_key, None)

def _prod_run(preset, tier="t3"):
    # **交付档**（docs/217 §9.3）：目录与导出参数都按档走；卡档几何本身不参与减面
    # （`lod.apply_to` 对 *_quad 属性网格豁免），减面只作用于茎与实体花/叶。
    # **产线分流**（docs/220 §5）：mesh / quad / blade 三选一，不再一律走 quad 导出 ——
    # 旧实现在 mesh 叶 preset 上也跑 plant_export_quad，等于把高模叶强塞进 α 卡产线。
    _lm = "mesh"
    _dec = "0.25"
    try:
        _pd0 = json.loads((ROOT / "presets" / (preset + ".json")).read_text(encoding="utf-8"))
        _lm = str(((_pd0.get("leaf") or {}).get("leaf_mode") or "mesh")).lower()
        if _lm not in ("mesh", "quad", "blade"):
            _lm = "mesh"
        from tools.plant_tiers import TIERS as _TIERS
        _dec = str(_TIERS.get(str(tier).lower(), _TIERS["t3"])["decimate"])
    except Exception:
        _lm, _dec = "mesh", "0.25"
    _tier = "mesh"
    try:
        _pd = json.loads((ROOT / "presets" / (preset + ".json")).read_text(encoding="utf-8"))
        _tier = str(((_pd.get("flower") or {}).get("organ_render") or "mesh")).lower()
        if _tier not in ("mesh", "pom_card"):
            _tier = "mesh"
    except Exception:
        pass
    out_rel = "exports/%s_%s" % (preset, _tier)
    plan = [
        ("precheck", "⓪ 静态预检", [_PY_BIN, "tools/plant_precheck.py", preset]),
        ("measure", "① 装配规模（闭式）", [_PY_BIN, "tools/plant_measure.py", preset, "--leaf-lod", "12"]),
        ("export", ("② %s 导出（低模+减面 %s）" % (_lm, _dec))
         if _lm != "mesh" else ("② mesh 生产（PLY + 渲染）"),
         ([_PY_BIN, "tools/plant_export_quad.py", preset, "--leaf-lod", "12",
           "--tier", _tier, "--organ-render", _tier,
           "--decimate", _dec, "--out", out_rel]
          + (["--leaf-mode", "blade"] if _lm == "blade" else []))
         if _lm != "mesh" else
         [_PY_BIN, "tools/plant_produce.py", preset, "--cinematic", "--samples", "96",
          "--manifest", "exports/%s/produce.json" % preset]),
        ("render", "③ Cycles 渲染 + GLB", None),
        ("budget", "④ 网格体检 R1–R7", [_PY_BIN, "engine/qa/mesh_budget_check.py", preset]),
        ("preview", "⑤ 局域网预览", None),
    ]
    for sid, name, cmd in plan:
        PRODUCE["steps"].append({"id": sid, "name": name, "status": "wait",
                                 "log": [], "rc": None, "dt": None,
                                 "cmd": " ".join(_shx.quote(c) for c in cmd) if cmd else ""})

    def run_step(st, cmd):
        st["status"] = "run"; st["cmd"] = " ".join(_shx.quote(c) for c in cmd)
        t0 = _tm.time()
        try:
            pr = _sp.Popen(cmd, cwd=str(ROOT), stdout=_sp.PIPE, stderr=_sp.STDOUT,
                           text=True, errors="replace")
            for line in pr.stdout:
                st["log"].append(line.rstrip())
                if len(st["log"]) > 500:
                    del st["log"][:200]
            pr.wait()
            st["rc"] = pr.returncode
            st["status"] = "pass" if pr.returncode == 0 else "fail"
        except Exception as e:
            st["log"].append("启动失败: %s" % e); st["status"] = "fail"; st["rc"] = -1
        st["dt"] = round(_tm.time() - t0, 1)
        PRODUCE["artifacts"] = _prod_scan(preset)
        return st["status"] == "pass"

    try:
        for st in PRODUCE["steps"]:
            cmd = dict((x[0], x[2]) for x in plan)[st["id"]]
            if st["id"] in ("render", "preview") and _lm == "mesh":
                st["status"] = "pass"
                st["log"].append("mesh 线：渲染与预览由 plant_produce 自带，跳过独立步骤")
                continue
            if st["id"] == "render":
                objs = sorted(f for f in (ROOT / out_rel).glob("*.obj") if not f.name.startswith("._"))
                if not objs:
                    st["status"] = "fail"; st["log"].append("导出目录没有 OBJ")
                    PRODUCE["error"] = "导出后无 OBJ"; break
                obj = objs[0]
                cmd = ["bash", _BLENDER, "-b", "--factory-startup", "-P",
                       "tools/plant_render_quad.py", "--",
                       "--obj", str(obj.relative_to(ROOT)), "--shot", "full",
                       "--out", str(obj.with_name("cinematic.png").relative_to(ROOT)),
                       "--res", "1600", "--samples", "96",
                       "--engine", "cycles", "--device", "metal"]
            elif st["id"] == "preview":
                glbs = sorted(f for f in (ROOT / out_rel).glob("*.glb") if not f.name.startswith("._"))
                if not glbs:
                    st["status"] = "fail"; st["log"].append("渲染目录没有 GLB")
                    PRODUCE["error"] = "渲染后无 GLB"; break
                _sp.run(["bash", "tools/glb_preview.sh", "start"], cwd=str(ROOT),
                        capture_output=True, text=True, timeout=30)
                cmd = ["bash", "tools/glb_preview.sh", "url", str(glbs[0].relative_to(ROOT))]
            _ok_step = run_step(st, cmd)
            if not _ok_step and st["id"] == "budget":
                # 网格体检只报告（同 plant_produce ④）：红项写进日志，不当失败
                st["status"] = "warn"
                st["log"].append("⚠ 网格体检有红项：按警告继续（不拦生产）")
                _ok_step = True
            if not _ok_step:
                PRODUCE["error"] = "%s 失败（rc=%s）" % (st["name"], st["rc"])
                break
            if st["id"] == "preview":
                for ln in st["log"]:
                    if "http://" in ln:
                        PRODUCE["preview"] = ln.strip()
                        break
    finally:
        PRODUCE["artifacts"] = _prod_scan(preset)
        PRODUCE["running"] = False


# ---- 整株生成：同一客户端只跑最新的一发（2025-11-24 / 2026-12-22 增强）----
# 背景：ThreadingHTTPServer 每请求一线程，Python 计算受 GIL 串行 ⇒ 多个整株请求
#   同时到达会排队。前端取消请求管不到已开始的 Python 计算。
# 现在：同一客户端的新请求会先 set 旧请求的取消事件；旧请求在循环检查点抛
#   _GenCancelled 尽早让出 _PLANT_GATE（不等 25s 旧计算跑完），前端同时 abort 旧 fetch。
_PLANT_GATE = threading.Lock()
_PLANT_TICKET_LOCK = threading.Lock()
_PLANT_TICKET = {}          # client ip -> 最新票号
_PLANT_CANCEL = {}          # client ip -> 当前请求的 threading.Event


class _GenCancelled(Exception):
    pass


_CANCEL_CTX = threading.local()


def _cancel_check():
    ev = getattr(_CANCEL_CTX, "event", None)
    if ev is not None and ev.is_set():
        raise _GenCancelled()


# 整株实例化缓存（只存非叶主体 + 叶模板 + 逐叶矩阵/色偏；不再存 5 万片叶 OrganMesh）
_INST_CACHE = OrderedDict()
_INST_CACHE_MAX = 6
_INST_CACHE_LOCK = threading.Lock()


def _inst_cache_get(key):
    with _INST_CACHE_LOCK:
        hit = _INST_CACHE.get(key)
        if hit is not None:
            _INST_CACHE.move_to_end(key)
        return hit


def _inst_cache_put(key, val):
    with _INST_CACHE_LOCK:
        _INST_CACHE[key] = val
        _INST_CACHE.move_to_end(key)
        while len(_INST_CACHE) > _INST_CACHE_MAX:
            _INST_CACHE.popitem(last=False)


def generate_plant_latest(qs: dict, client: str) -> dict:
    """/api/plant 专用入口：同一客户端的新请求直接顶掉旧请求。

    旧请求：① 被 set 取消事件，在 generate_plant 循环检查点抛 _GenCancelled 尽早让出闸；
            ② 前端同时 abort 旧 fetch；③ 被顶掉的请求返回 {"superseded":1}，前端静默丢弃。
    """
    with _PLANT_TICKET_LOCK:
        my = _PLANT_TICKET[client] = _PLANT_TICKET.get(client, 0) + 1
        _old_ev = _PLANT_CANCEL.get(client)
        if _old_ev is not None:
            _old_ev.set()
        _ev = threading.Event()
        _PLANT_CANCEL[client] = _ev
    _got = False
    try:
        while True:
            if _ev.is_set():
                return {"superseded": 1}
            if _PLANT_GATE.acquire(timeout=0.05):
                _got = True
                break
        with _PLANT_TICKET_LOCK:
            if _PLANT_CANCEL.get(client) is not _ev:
                return {"superseded": 1}
        _prev_ev = getattr(_CANCEL_CTX, "event", None)
        _CANCEL_CTX.event = _ev
        try:
            return generate_plant(qs)
        except _GenCancelled:
            return {"superseded": 1}
        finally:
            _CANCEL_CTX.event = _prev_ev
    finally:
        if _got:
            _PLANT_GATE.release()


# ---- 整株轻量预览：不占 _PLANT_GATE，不被完整装配堵死 ----
# 平台整株 tab 默认走 /api/plant-preview：低模枝干管 + α 插片叶，preview_only，
# 不跑逐叶 clone/merge/焊接，也不进正式导出。完整装配仍走 /api/plant（手动切换）。
_PLANT_PREVIEW_GATE = threading.Lock()
_PLANT_PREVIEW_TICKET_LOCK = threading.Lock()
_PLANT_PREVIEW_TICKET = {}


def generate_plant_preview(qs: dict) -> dict:
    """整株轻量预览网格（preview_only）：骨架低模管 + 叶 α 插片。"""
    from tools.plant_preview_mesh import build_light_preview_geometry
    t0 = time.perf_counter()
    mesh, extra = build_light_preview_geometry(qs)
    extra = dict(extra)
    extra["preview_encode_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return _mesh_payload(mesh, extra, finalize=False)


def generate_plant_preview_latest(qs: dict, client: str) -> dict:
    """轻量预览也按客户端只跑最新一发；但使用独立闸，不与完整装配互相排队。"""
    with _PLANT_PREVIEW_TICKET_LOCK:
        my = _PLANT_PREVIEW_TICKET[client] = _PLANT_PREVIEW_TICKET.get(client, 0) + 1
    with _PLANT_PREVIEW_GATE:
        with _PLANT_PREVIEW_TICKET_LOCK:
            stale = _PLANT_PREVIEW_TICKET.get(client, 0) != my
        if stale:
            return {"superseded": 1}
        return generate_plant_preview(qs)


_RANGE_OVERRIDE_CACHE = {"mtime": -1.0, "ranges": {}, "dead": set()}


def _range_overrides() -> tuple[dict, set]:
    """读 schemas/param_range_overrides.json —— tools/param_range_audit.py 实测生成的
    滑杆区间覆盖 + 死键名单。

    为什么要它：`lateral_growth_bias` 原本给 [-1,1]，实际 ±0.15 内花瓣就卷合了，
    剩下 85% 行程拖了看不出来。实测后只留「拖一下就看得见」的那段。
    """
    import os
    p = ROOT / "schemas" / "param_range_overrides.json"
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return {}, set()
    if mt == _RANGE_OVERRIDE_CACHE["mtime"]:
        return _RANGE_OVERRIDE_CACHE["ranges"], _RANGE_OVERRIDE_CACHE["dead"]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}, set()
    ranges = {}
    for _sec, items in (raw.get("sections") or {}).items():
        for k, v in items.items():
            try:
                lo, hi, st = float(v["min"]), float(v["max"]), float(v["step"])
            except Exception:
                continue
            if hi > lo:
                ranges[k] = (lo, hi, st)
    dead = {}
    for dk in raw.get("dead") or []:
        if isinstance(dk, dict):
            kk, kind = dk.get("key", ""), dk.get("kind", "wired")
        else:
            kk, kind = str(dk), "wired"
        if "." in kk:
            dead[kk.split(".", 1)[1]] = kind
    _RANGE_OVERRIDE_CACHE.update({"mtime": mt, "ranges": ranges, "dead": dead})
    return ranges, dead


def _apply_range_overrides(obj, _ctx=None):
    """把实测区间 / 死键标记写进 schema 里的每个 param 字典（递归）。"""
    if _ctx is None:
        _ctx = _range_overrides()
    ranges, dead = _ctx
    if isinstance(obj, list):
        for it in obj:
            _apply_range_overrides(it, _ctx)
        return obj
    if not isinstance(obj, dict):
        return obj
    k = obj.get("key")
    if isinstance(k, str) and "min" in obj:
        if k in ranges:
            obj["min"], obj["max"], obj["step"] = ranges[k]
            obj["range_tuned"] = True
        if k in dead:
            obj["dead"] = dead[k]
    for v in obj.values():
        if isinstance(v, (list, dict)):
            _apply_range_overrides(v, _ctx)
    return obj


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_mesh(self, data, sink=None):
        """网格载荷发送（docs/238 §7 拍板项：ArrayBuffer 直传）。

        容器：`"PMSH"` + jsonLen(u32) + padLen(u32) + JSON + pad + [chunk...]
        JSON 里大数组是 `{bin, off, len, n, k, dt}`，`off` 相对字节块起点；
        pad 让字节块起点 8 字节对齐，前端可以直接开 Float32Array 视图。
        没有二进制块（老口径 / superseded 早退）就发普通 JSON，前端两条路都认。
        """
        if not (sink is not None and sink.chunks) or data.get("superseded"):
            return self._send(200, json.dumps(data, separators=(",", ":")))
        jsonb = json.dumps(data, separators=(",", ":")).encode("utf-8")
        pad = (-(12 + len(jsonb))) % 8
        body = (b"PMSH" + struct.pack("<II", len(jsonb), pad) + jsonb
                + b"\x00" * pad + b"".join(sink.chunks))
        self._send(200, body, "application/x-plant-mesh")

    def do_POST(self):
        u = urlparse(self.path)
        try:
            _len = int(self.headers.get("Content-Length") or 0)
            _body = json.loads((self.rfile.read(_len) or b"{}").decode("utf-8"))
        except Exception as e:
            return self._send(400, json.dumps({"error": "请求体不是 JSON：%s" % e},
                                              ensure_ascii=False))
        if u.path == "/api/preset-save":
            try:
                r = api_preset_save(_body)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            code = 409 if r.get("conflict") else (200 if "error" not in r else 400)
            return self._send(code, json.dumps(r, ensure_ascii=False))
        if u.path == "/api/shot":
            # **页面内截图**：把 three.js canvas 的 toDataURL 传上来落盘。
            # 为什么不用系统截屏：会截到别的窗口/面板、比例随窗口变，纯属噪声。
            try:
                data = str(_body.get("dataUrl") or "")
                if "," not in data:
                    raise ValueError("dataUrl 不是 data:image/...;base64,...")
                import base64 as _b64
                raw = _b64.b64decode(data.split(",", 1)[1])
                outdir = ROOT / "exports" / "shots"
                outdir.mkdir(parents=True, exist_ok=True)
                name = re.sub(r"[^A-Za-z0-9_.-]", "_", str(_body.get("preset") or "shot"))
                layer = re.sub(r"[^A-Za-z0-9_.-]", "_", str(_body.get("layer") or "view"))
                import datetime as _dt
                ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                fp = outdir / ("%s_%s_%s.png" % (name, layer, ts))
                fp.write_bytes(raw)
                return self._send(200, json.dumps(
                    {"path": str(fp.relative_to(ROOT)), "bytes": len(raw)},
                    ensure_ascii=False))
            except Exception as e:
                import traceback; traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
        if u.path == "/api/upload-tex":
            try:
                r = api_upload_tex(_body)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            code = 200 if "error" not in r else 400
            return self._send(code, json.dumps(r, ensure_ascii=False))
        return self._send(404, json.dumps({"error": "no such POST"}, ensure_ascii=False))

    def do_GET(self):
        global _DECIMATE_RATIO
        u = urlparse(self.path)
        path = u.path
        try:
            _DECIMATE_RATIO = float(parse_qs(u.query).get("decimate", ["1"])[0])
        except Exception:
            _DECIMATE_RATIO = 1.0
        try:
            _DECIMATE_ERR = float(parse_qs(u.query).get("decimate_err", ["0"])[0])
        except Exception:
            _DECIMATE_ERR = 0.0
        # 随机变异总开关（请求级，docs/220 §4-5）：?seed_variation=0|1
        # 缺省/空 ⇒ None ⇒ 回落数据层 plant.seed_variation.enabled
        try:
            from engine.plant.seeded_defaults import set_enabled as _sv_set
            _sv = (parse_qs(u.query).get("seed_variation") or [None])[0]
            _sv_set(None if _sv in (None, "") else (_sv not in ("0", "false", "off", "False")))
        except Exception:
            pass

        if path in ("/", "/index.html"):
            p = WEB / "plant-studio.html"
            if not p.exists():
                return self._send(404, "plant-studio.html 缺失", "text/plain; charset=utf-8")
            # **不缓存**：前端每次改完都要立刻生效（否则 Safari 会拿旧 HTML）
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.end_headers()
            self.wfile.write(p.read_bytes())
            return

        if path == "/api/schema":
            return self._send(200, json.dumps(_apply_range_overrides(schema()), ensure_ascii=False))

        if path == "/api/preset-values":
            qs = parse_qs(u.query)
            name = (qs.get("preset") or [""])[0]
            if not name:
                return self._send(400, json.dumps({"error": "缺 preset"}, ensure_ascii=False))
            try:
                return self._send(200, json.dumps(preset_values(name), ensure_ascii=False))
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

        if path == "/api/schema-flower":
            return self._send(200, json.dumps(_apply_range_overrides(schema_flower()), ensure_ascii=False))

        if path == "/api/whorl-plan":
            # 轮间派生（docs/220 §4-2）：`total / rise_ratio / scale_min` 是**派生量**，不是可调参数；
            # 两侧页面都只做只读展示，参数本体仍是 petal_count / whorls / opening_angle_deg + 数据层系数。
            qs = parse_qs(u.query)
            try:
                from engine.flower.whorl_rules import derive_whorl_plan
                _n = int(float((qs.get("petal_count") or ["1"])[0]))
                _w = int(float((qs.get("whorls") or ["1"])[0]))
                _a = (qs.get("opening_angle_deg") or [None])[0]
                _z = (qs.get("z_mode") or [None])[0]
                plan = derive_whorl_plan(_n, _w, None if _a in (None, "") else float(_a),
                                        None if _z in (None, "") else str(_z))
            except Exception as e:
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send(200, json.dumps(plan, ensure_ascii=False))

        if path == "/api/seed-variation":
            # 随机变异开关读数（两页状态栏共用；写入口是请求参数 ?seed_variation=）
            try:
                import json as _jn
                from engine.plant.seeded_defaults import is_enabled
                _d = _jn.load(open(os.path.join(ROOT, "schemas", "_param_defaults.json"),
                                   encoding="utf-8")).get("plant.seed_variation.enabled", True) is not False
                return self._send(200, json.dumps({"enabled": is_enabled(), "default": _d},
                                                 ensure_ascii=False))
            except Exception as e:
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

        if path == "/api/mode":
            # 片状器官模态 + 面板可见性矩阵（docs/216 §5.2）
            qs = parse_qs(u.query)
            try:
                payload = _preset_mode_matrix((qs.get("preset") or [""])[0], qs)
            except Exception as e:
                return self._send(500, json.dumps({"error": str(e)},
                                                 ensure_ascii=False))
            return self._send(200, json.dumps(payload, ensure_ascii=False))

        if path == "/api/last":
            return self._send(200, json.dumps(LAST_REQUEST, ensure_ascii=False))

        if path == "/api/stem":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_stem(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/leaf":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_leaf(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/plant-preview":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_plant_preview_latest(qs, self.client_address[0])
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/plant":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_plant_latest(qs, self.client_address[0])
            except _GenCancelled:
                data = {"superseded": 1}
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/bud":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_bud(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/inflorescence":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                with _bin_buffer() as _sink:
                    data = generate_inflorescence(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send_mesh(data, _sink)

        if path == "/api/export-ply":
            # **导出当前所在视图的模型**（PLY，米，顶点色）
            qs = parse_qs(u.query)
            tab = (qs.get("export_tab") or ["plant"])[0]
            _builders = {"petal": generate, "flower": generate_full,
                         "bud": generate_bud, "stem": generate_stem,
                         "leaf": generate_leaf, "infl": generate_inflorescence,
                         "inflorescence": generate_inflorescence,
                         "plant": generate_plant}
            fn = _builders.get(tab)
            if fn is None:
                return self._send(400, json.dumps(
                    {"error": "未知视图: %s" % tab}, ensure_ascii=False))
            try:
                data = fn(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            try:
                from tools.plant_export import ply_bytes
                _pos = np.asarray(data["positions"], np.float64).reshape(-1, 3)
                _idx = np.asarray(data["indices"], np.int64).reshape(-1, 3)
                _craw = np.asarray(data["colors"], np.float64).reshape(-1)
                _nV = len(_pos)
                if _craw.size == _nV * 4:
                    _c4 = _craw.reshape(_nV, 4)
                    _col = _c4[:, :3]
                    _fl = np.asarray(_c4[:, 3], np.float32).reshape(-1)
                else:
                    _col = _craw.reshape(_nV, 3)
                    _flraw = data.get("flex")
                    if isinstance(_flraw, dict) and _flraw.get("runs"):
                        _fl = []
                        for _r in _flraw["runs"]:
                            _fl.extend([_r[1]] * int(_r[0]))
                        _fl = np.asarray(_fl, np.float32)
                    else:
                        _fl = np.asarray(_flraw, np.float32).reshape(-1) if _flraw is not None else None
                body = ply_bytes(_pos, _idx, _col, _fl)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            _name = (qs.get("preset") or [tab])[0]
            fname = "%s_%s.ply" % (_name, tab)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             'attachment; filename="%s"' % fname)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if path in ("/api/export-glb", "/api/export-instances"):
            # **工作台导出**（docs/217 §9.3）：GLB 走直写器（实例化 + 侧车），
            # 侧车按 `(preset, tab, tier, 参数指纹)` 与 GLB 同源；两者拆成两个端点，
            # 不打包 zip。
            qs = parse_qs(u.query)
            tab = (qs.get("export_tab") or ["plant"])[0]
            try:
                base_name = (qs.get("preset") or ["scene"])[0]
                tier = (qs.get("tier") or [""])[0]
                rec = _export_once(base_name, tab, tier, qs)
                if path == "/api/export-glb":
                    body = Path(rec["glb"]).read_bytes()
                    fname = "%s_%s.glb" % (base_name, rec["tier"])
                    self.send_response(200)
                    self.send_header("Content-Type", "model/gltf-binary")
                    self.send_header("Content-Disposition",
                                     'attachment; filename="%s"' % fname)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    if not rec["sidecar"]:
                        return self._send(404, json.dumps(
                            {"error": "该产物没有生长点侧车（无花/无实例）",
                             "glb": os.path.relpath(rec["glb"], ROOT)},
                            ensure_ascii=False))
                    body = Path(rec["sidecar"]).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Disposition",
                                     'attachment; filename="%s_%s_instances.json"'
                                     % (base_name, rec["tier"]))
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                return
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

        if path == "/api/flower-full":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                data = generate_full(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send(200, json.dumps(data, separators=(",", ":")))

        if path == "/api/flower":
            qs = parse_qs(u.query)
            _record(path, qs)
            try:
                data = generate_flower(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send(200, json.dumps(data, separators=(",", ":")))

        if path == "/api/petal":
            qs = parse_qs(u.query)
            try:
                data = generate(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send(200, json.dumps(data, separators=(",", ":")))

        if path == "/api/produce-start":
            qs = parse_qs(u.query)
            preset = (qs.get("preset") or [""])[0]
            with _PROD_LOCK:
                if PRODUCE["running"]:
                    return self._send(409, json.dumps({"error": "已有生产任务在跑"}, ensure_ascii=False))
                if not preset or not (ROOT / "presets" / (preset + ".json")).exists():
                    return self._send(400, json.dumps({"error": "preset 不存在: %s" % preset}, ensure_ascii=False))
                PRODUCE.update(running=True, preset=preset, steps=[], artifacts=[],
                               error=None, preview=None)
                _tier_req = str((qs.get("tier") or ["t3"])[0]).lower()
                if _tier_req not in ("t1", "t2", "t3"):
                    _tier_req = "t3"
                PRODUCE["tier"] = _tier_req
                _th.Thread(target=_prod_run, args=(preset, _tier_req), daemon=True).start()
            return self._send(200, json.dumps({"ok": True, "preset": preset}))

        if path == "/api/produce-status":
            return self._send(200, json.dumps(PRODUCE, ensure_ascii=False))

        if path == "/api/produce-file":
            qs = parse_qs(u.query)
            rel = (qs.get("f") or [""])[0]
            try:
                fp = (ROOT / rel).resolve()
                fp.relative_to((ROOT / "exports").resolve())
            except Exception:
                return self._send(404, json.dumps({"error": "not found"}))
            if not fp.is_file():
                return self._send(404, json.dumps({"error": "not found"}))
            ctype = {".png": "image/png", ".glb": "model/gltf-binary",
                     ".json": "application/json", ".obj": "text/plain",
                     ".mtl": "text/plain"}.get(fp.suffix.lower(), "application/octet-stream")
            body = fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/save-preset":
            qs = parse_qs(u.query)
            try:
                data = save_preset(qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return self._send(200, json.dumps(data, ensure_ascii=False))

        if path == "/api/save-tier-map":
            qs2 = parse_qs(u.query)
            nm = (qs2.get("preset") or [""])[0]
            if not nm:
                return self._send(400, json.dumps({"error": "缺 preset"}, ensure_ascii=False))
            vals = {k: (qs2.get(k) or [""])[0] for k in ("closeup", "whole", "sea")}
            return self._send(200, json.dumps({"ok": True, "tier_map": save_tier_map(nm, vals)},
                                              ensure_ascii=False))

        if path == "/api/presets":
            return self._send(200, json.dumps(api_presets(), ensure_ascii=False))

        # 「推荐观法」（presets/_views/<slug>.json）：灯光/曝光/泛光这组是页面设置，
        # 不写进 preset，但要跟 preset 一起分发 ⇒ 走一个只读接口。
        if path == "/api/view":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            fp = ROOT / "presets" / "_views" / ("%s.json" % name)
            if name and fp.is_file():
                return self._send(200, fp.read_text(encoding="utf-8"))
            return self._send(404, json.dumps({"error": "无推荐观法"}, ensure_ascii=False))

        if path == "/api/artifacts":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            data = api_artifacts(name)
            if data is None:
                return self._send(404, json.dumps({"error": "preset 不存在"}, ensure_ascii=False))
            return self._send(200, json.dumps(data, ensure_ascii=False))

        if path == "/api/preview-card.png":
            kind = (parse_qs(u.query).get("kind") or ["needle"])[0]
            try:
                from tools.plant_preview_mesh import preview_card_png
                return self._send(200, preview_card_png(kind), "image/png")
            except Exception as e:
                return self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

        if path == "/api/bark":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            info = api_bark(name)
            if not info:
                return self._send(404, json.dumps({"error": "该 preset 没有烘焙树皮"}, ensure_ascii=False))
            f = ROOT / info["path"]
            return self._send(200, f.read_bytes(), "image/png")

        if path == "/api/leaf-texture":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            # 与花贴图同口径：优先用 preset 声明的 `leaf.quad_tex`（api_parts 内部已带
            # exports 目录回退链）；旧实现只扫 exports 目录名 glob，导出目录改名或
            # 不在 exports/ 下时直接 404，叶卡贴图加载不出来。
            info = (api_parts(name) or {}).get("leaf_texture") or None
            if info:
                f2 = ROOT / info["path"]
                if (f2.is_file() and not f2.name.startswith("._")
                        and f2.stat().st_size >= 20_000):
                    return self._send(200, f2.read_bytes(), "image/png")
            return self._send(404, json.dumps({"error": "该 preset 没有方片叶贴图"}, ensure_ascii=False))

        if path == "/api/petal-texture":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            info = (api_parts(name) or {}).get("petal_texture") or None
            if info:
                f2 = ROOT / info["path"]
                if f2.is_file():
                    return self._send(200, f2.read_bytes(), "image/png")
            return self._send(404, json.dumps({"error": "该 preset 没有花瓣 α 卡"}, ensure_ascii=False))

        if path == "/api/organ-texture":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            info = (api_parts(name) or {}).get("organ_texture") or None
            if info:
                f2 = ROOT / info["path"]
                if f2.is_file():
                    return self._send(200, f2.read_bytes(), "image/png")
            return self._send(404, json.dumps({"error": "该 preset 没有花心卡贴图"}, ensure_ascii=False))

        if path == "/api/organ-height":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            info = (api_parts(name) or {}).get("organ_height") or None
            if info:
                f2 = ROOT / info["path"]
                if f2.is_file():
                    return self._send(200, f2.read_bytes(), "image/png")
            return self._send(404, json.dumps({"error": "该 preset 没有花心高度图"}, ensure_ascii=False))

        if path == "/api/flower-texture":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            info = (api_parts(name) or {}).get("flower_texture") or None
            if info:
                f2 = ROOT / info["path"]
                if f2.is_file():
                    return self._send(200, f2.read_bytes(), "image/png")
            return self._send(404, json.dumps({"error": "该 preset 没有花方片贴图"}, ensure_ascii=False))

        if path == "/api/tex-file":
            # 按仓库相对路径只读 leaf_tex 下已落盘的卡（上传预览用）；防目录穿越。
            import re as _re
            rel = (parse_qs(u.query).get("path") or [""])[0]
            rel = _re.sub(r"[^A-Za-z0-9_/.-]", "", rel)
            cand = (ROOT / rel).resolve()
            base = _TEX_DIR.resolve()
            in_dir = cand == base or str(cand).startswith(str(base) + os.sep)
            if not in_dir or not cand.is_file() or cand.name.startswith("._"):
                return self._send(404, json.dumps({"error": "贴图不存在"}, ensure_ascii=False))
            ctype = "image/webp" if cand.suffix.lower() == ".webp" else "image/png"
            return self._send(200, cand.read_bytes(), ctype)

        if path == "/api/parts":
            name = (parse_qs(u.query).get("preset") or [""])[0]
            data = api_parts(name)
            if data is None:
                return self._send(404, json.dumps({"error": "preset 不存在"}, ensure_ascii=False))
            return self._send(200, json.dumps(data, ensure_ascii=False))

        if path == "/api/param-audit":
            return self._send(200, json.dumps(api_param_audit(), ensure_ascii=False))

        # 静态文件
        rel = path.lstrip("/")
        if ".." in rel:
            return self._send(403, "forbidden", "text/plain")
        f = WEB / rel
        if f.is_file():
            ctype = {"js": "text/javascript; charset=utf-8",
                     "css": "text/css; charset=utf-8",
                     "html": "text/html; charset=utf-8",
                     "png": "image/png", "json": "application/json"}.get(
                         f.suffix.lstrip("."), "application/octet-stream")
            return self._send(200, f.read_bytes(), ctype)

        return self._send(404, "not found", "text/plain; charset=utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("程序化花瓣预览: http://%s:%d" % (a.host, a.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n停止")


if __name__ == "__main__":
    main()
