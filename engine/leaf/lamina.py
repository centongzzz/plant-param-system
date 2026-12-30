# -*- coding: utf-8 -*-
"""叶片（lamina）三维生成器 —— DP-12 批次 L2（Agent A）。

契约：docs/99-leaf-task.md（硬约束 C-12-1 ~ C-12-15）
语义：docs/20-leaf.md §3.1–§3.7（参数表）、§4.1（七阶段流程）
复用：engine/morph/ 生长场内核（Sources → build_fields → build_petal_mesh）
      engine/geom/   轮廓原语（width_envelope / apex_shape / base_shape）
      engine/flower/organs.py 的 OrganMesh 容器（顶点通道约定）

局部坐标系（docs/00 §2.1–§2.2、docs/20 §1.2）：
    叶基（叶柄接点）= 原点 (0,0,0)；+Y 指向叶尖；+Z 为叶正面（adaxial）。
    与 engine/stem/stem.py 约定一致（长度沿 +Y、基部在原点）。

七阶段（docs/20 §4.1，函数名一一对应）：
    ① _outline   叶轮廓骨架
    ② _margin    叶缘
    ③ _veins     叶脉场
    ④ _surface   叶面起伏
    ⑤ _color     色彩层
    ⑥ _micro     微观（毛层 / 微噪声法线）
    ⑦ _material  材质
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from engine.leaf.params import finalize_leaf_params

from ..flower.organs import OrganMesh, merge
from ..geom.algo_registry import registry
from ..geom.primitives import apex_shape, base_shape
from ..geom.primitives import width_envelope as prim_envelope
from ..morph.build import build_petal_mesh
from ..morph.build import _warp_u as _warp_u   # 复用生长场内核的加密网格（边缘/中脉加密）
from ..morph.build import _warp_v as _warp_v
from ..morph.sources import Sources
from ..rng import derive_seed, noise2d, sub_rng
from .params import LeafParams, resolve_leaf_outline
from .blend import (resolve_blend, blend_enum_params, can_blend,
                    topology_target)

__all__ = [
    "build_leaf_lamina",
    "UNUSED_LEAF_FIELDS", "L3_HANDOFF_FIELDS",
    "LEAF_OUTLINE_TO_PETAL", "LEAF_OUTLINE_VARIANTS",
    "LEAF_MARGIN_TO_PETAL", "LEAF_MARGIN_VARIANTS", "LEAF_VENATION_MODELS",
]

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = json.load(io.open(_ROOT / "schemas/_param_defaults.json", encoding="utf-8"))

# ---- 结构常数（网格分辨率 / 数值容差，不是观感参数）----
# 结构常数：横向顶点列数 / 长轴顶点行数。
# 2026-11-14：默认 96×128（24,128 三角）对低模交付太重（振东要求默认面数降 80%）。
# 42×56 = 4,704 三角（−80.5%），轮廓/叶尖/叶基靠生长的网格分布保住；
# 需要高精度的特写再用 nu/nv 覆盖（build_leaf_lamina(..., nu=, nv=)）。
_GRID_NU = 42          # 结构常数：横向顶点列数
_GRID_NV = 56          # 结构常数：长轴顶点行数
_FIELD_NU = 240        # 结构常数：生长场高分辨率横向采样
_FIELD_NV = 320        # 结构常数：生长场高分辨率长轴采样
_EPS = 1e-9            # 结构常数：数值容差
_POLAR_EDGE_DIV = 32   # 结构常数：盾形叶极坐标网格的目标边长 = R / 32（自适应密度用）
_Z_RUFFLE_GAIN = 1.0   # 结构常数：荷叶边"上/下起伏"幅度 / (depth·R)
_RUFFLE_RADIAL_FRAC = 0.45  # 结构常数：荷叶边"进/出"振幅占 depth·R 的比例（轮廓不锯齿的关键）

# ---- 宽度包络的曲率换算系数（结构常数：曲率→收口快慢的映射）----
_ENV_PEAK_WINDOW = 0.08   # 结构常数：最宽处平滑窗口的半宽（相对该侧长度）
_VEIN_GROOVE_RATIO = 1.0   # 结构常数：脉沟深度 / 叶片厚度
_BASE_RAMP = 0.22          # 结构常数：基部宽度的过渡区长度（相对叶长）
_ENV_STEEP_FADE = 1.0      # 结构常数：轮廓陡峭段的起伏收敛系数
_ENV_MAX_SLOPE = 0.6       # 结构常数：微观法线的最大坡度（tan）
_BASE_LOBE_EPS = 0.04      # 结构常数：基部宽度的光滑最大值过渡宽度（相对 half_max）
_CRASPE_ANGLE_OFFSET = 40.0   # 结构常数：直出脉相对羽状脉的出脉角增量（度）

# ============================================================
# 0 · 字段登记（铁律 3 / 契约 C-12-2：无死参数）
# ============================================================

# ---- 0.1 本模块**不消费**的字段（契约 §4.2 已知缺口，逐条登记原因）----
UNUSED_LEAF_FIELDS = {
    "assembly": "整个 assembly 模块（count / count_distribution / radial_* / tilt_* / scale / scale_jitter / phase / distribution）——装配层参数（docs/20 §3.8.2），叶片本体不消费；各子项见下方登记；归 DP-12 批次 L3。",
    "assembly.count": "节点上的叶数 —— 装配层参数（docs/20 §3.8.2），叶片本体不消费；归 DP-12 批次 L3（engine/leaf/phyllotaxy.py）。",
    "assembly.count_distribution": "数量分布 —— 同 assembly.count，装配层消费。",
    "assembly.radial_start_deg": "环状排列起始角 —— 装配层消费（叶到枝的排布算法）。",
    "assembly.radial_step_deg": "环状排列角步长 —— 装配层消费（A-01 校验 360/count 在装配层做）。",
    "assembly.radial_jitter_deg": "角度抖动 —— 装配层消费（个体变异）。",
    "assembly.tilt_deg": "相对父级轴的张开角 —— 装配层消费；叶自身的张开角是 geometry.leaf_angle_deg。",
    "assembly.tilt_jitter_deg": "张开角抖动 —— 装配层消费。",
    "assembly.scale": "相对茎的缩放 —— 装配层消费。",
    "assembly.scale_jitter": "缩放抖动 —— 装配层消费。",
    "assembly.phase": "相位偏移 —— 装配层消费。",
    "assembly.distribution": "散布分布（叶位）—— 装配层消费（docs/20 §4.3）。",
}

# ---- 0.2 本模块**读取但不在叶片几何上生效**的字段（透传给 L3 层）----
L3_HANDOFF_FIELDS = {
    "petiole_length": "叶柄长（相对 ref_length）——叶柄几何归 engine/leaf/petiole.py（DP-12 L3）；本模块读出写入 attachment 描述符。",
    "petiole_ratio": "叶柄长/叶长 —— 派生量（V-25），写入 attachment 描述符供叶柄层重算校验。",
    "petiole_diameter": "叶柄直径 —— 归叶柄层；写入 attachment 描述符。",
    "has_stipules": "有无托叶 —— 托叶几何归叶柄层；写入 attachment 描述符。",
    "stipule_length": "托叶长 —— 归叶柄层；写入 attachment 描述符。",
    "stipule_width": "托叶宽 —— 归叶柄层；写入 attachment 描述符。",
    "stipule_direction": "托叶方向角 —— 归叶柄层；写入 attachment 描述符。",
    "leaf_arrangement": "叶序 —— 装配层消费（docs/20 §3.1.5）；写入 attachment 描述符。",
    "phyllotaxy_angle_deg": "叶序螺旋角 —— 装配层消费；写入 attachment 描述符。",
    "internode_length": "节间长 —— 装配层消费；写入 attachment 描述符。",
    "leaf_angle_deg": "叶与茎的解剖夹角 —— 装配层消费；写入 attachment 描述符。",
}

# ============================================================
# 1 · 词表映射表（叶 → 花瓣/公共原语）
# ============================================================

# ---- 1.1 outline_shape：leaf_outline 词表（22 值）→ petal outline_shape 词表 ----
# 依据：docs/20 §0.3「叶是 petal 的超集」+ §3.1.1「每值对应一组基准样条控制点」。
# 14 个值与 petal outline_shape 同名同义（可直接取 schemas/enums/outline_shape.json 的
# algorithm 参数 widest_point / exponent / x_scale），其余 8 个是**叶新增变体**（见下表）。
LEAF_OUTLINE_TO_PETAL = {
    "ovate": "ovate",
    "obovate": "obovate",
    "elliptic": "elliptic",
    "lanceolate": "lanceolate",
    "oblanceolate": "oblanceolate",
    "oblong": "oblong",
    "orbicular": "orbicular",
    "spathulate": "spatulate",      # 叶词表拼写 ↔ petal 词表拼写
    "linear": "linear",
    "reniform": "reniform",
    "cordate": "cordate",
    "sagittate": "sagittate",
    "hastate": "hastate",
    "peltate": "peltate",
    # 兼容 leaf.schema.json geometry.outline_shape 的旧值域（20 值，与 leaf_outline 不同源）
    "triangular": "triangular",
    "rhombic": "rhombic",
    "obtriangular": "obtriangular",
    "flabellate": "flabellate",
    "semicircular": "semicircular",
    "ligulate": "ligulate",
    "oblique": "oblique",
}

# ---- 1.2 outline_shape 的 8 个**叶新增变体**（petal 无对应值）----
# 包络参数依据 docs/20 §3.1.1：裂类轮廓的基准控制点「自带裂口」，
# 因此这里给出「近似花瓣轮廓码 + 裂口族 + 包络参数」。
LEAF_OUTLINE_VARIANTS = {
    "pinnatifid": {"petal": "lanceolate", "lobes": "pinnate", "built_depth": 0.70,
                   "params": {"widest_point": 0.28, "exponent": 1.05, "x_scale": 1.00}},
    "palmatifid": {"petal": "cordate", "lobes": "palmate", "built_depth": 0.50,
                   "params": {"widest_point": 0.20, "exponent": 0.95, "x_scale": 1.03}},
    "palmatipartite": {"petal": "cordate", "lobes": "palmate", "built_depth": 0.82,
                       "params": {"widest_point": 0.12, "exponent": 1.20, "x_scale": 1.08}},
    "pinnatipartite": {"petal": "lanceolate", "lobes": "pinnate", "built_depth": 0.82,
                       "params": {"widest_point": 0.50, "exponent": 1.15, "x_scale": 0.86}},
    "dissected": {"petal": "lanceolate", "lobes": "pinnate", "built_depth": 0.88,
                  "params": {"widest_point": 0.30, "exponent": 1.55, "x_scale": 0.84}},
    "linear_lanceolate": {"petal": "lanceolate", "lobes": "none", "built_depth": 0.0,
                          "params": {"widest_point": 0.44, "exponent": 1.85, "x_scale": 0.58}},
    "trilobed": {"petal": "cordate", "lobes": "palmate", "built_depth": 0.60,
                 "params": {"widest_point": 0.30, "exponent": 0.58, "x_scale": 1.10}},
    "acuminate_lanceolate": {"petal": "lanceolate", "lobes": "none", "built_depth": 0.0,
                             "params": {"widest_point": 0.36, "exponent": 1.50, "x_scale": 0.76}},
}

# ---- 1.2b 轮廓词表**隐含的基部形态**（docs/20 §3.1.1：轮廓控制点自带基部特征）----
# 例：sagittate「基部两裂片下垂」、hastate「基部两裂片平伸」、cordate「基部凹入」。
# 只有当档案的 base 等于数据层缺省值时才用隐含值（显式指定的 base 优先）。
LEAF_OUTLINE_BASE = {
    "ovate": "cuneate",
    "obovate": "cuneate",
    "elliptic": "cuneate",
    "lanceolate": "cuneate",
    "oblanceolate": "attenuate",
    "oblong": "truncate",
    "orbicular": "rounded",
    "spathulate": "clawed",
    "linear": "attenuate",
    "reniform": "oblique",
    "cordate": "cordate",
    "sagittate": "sagittate",
    "hastate": "hastate",
    "peltate": "peltate",
    "pinnatifid": "cuneate",
    "palmatifid": "cuneate",
    "palmatipartite": "cuneate",
    "pinnatipartite": "cuneate",
    "dissected": "cuneate",
    "linear_lanceolate": "attenuate",
    "trilobed": "cuneate",
    "acuminate_lanceolate": "attenuate",
}

# ---- 1.2b' 轮廓词表**隐含的先端形态**（docs/20 §3.1.1：轮廓控制点自带先端特征）----
# 例：卵形/披针形渐尖、倒卵形/匙形/圆形先端钝圆、长圆形先端钝、箭形/戟形先端渐尖。
# 只有当档案的 apex 等于数据层缺省值时才用隐含值（显式指定的 apex 优先）。
LEAF_OUTLINE_APEX = {
    "ovate": "acuminate",
    "obovate": "acute",
    "elliptic": "acute",
    "lanceolate": "acuminate",
    "oblanceolate": "acute",
    "oblong": "obtuse",
    "orbicular": "rounded",
    "spathulate": "rounded",
    "linear": "acuminate",
    "reniform": "obtuse",
    "cordate": "acute",
    "sagittate": "acuminate",
    "hastate": "acuminate",
    "peltate": "rounded",
    "pinnatifid": "acuminate",
    "palmatifid": "acute",
    "palmatipartite": "acute",
    "pinnatipartite": "acuminate",
    "dissected": "acuminate",
    "linear_lanceolate": "acuminate",
    "trilobed": "acute",
    "acuminate_lanceolate": "acuminate",
}

# ---- 1.2c 基部形态的实际宽度（占最大半宽的比例）----
# 依据 docs/20 §3.1.1 的基部形态定义与 NYBG 植物学词汇表：
#   楔形/渐狭/爪状 → 基部收窄到叶柄（0）；圆钝/平截/盾形 → 基部钝圆；
#   心形/箭形/戟形 → 基部两裂片（心形深凹、箭形下指、戟形平伸）。
# 基部**裂片**造成的额外宽度（相对 half_max）。只对「真的有裂片/平截」的叶基非零：
#   圆钝/楔形（rounded / cuneate / attenuate / acuminate / oblique）的圆角
#   由下方 `_BASE_CAP` 的**椭圆帽**处理（用局部宽度，不会把基座撑成球）。
LEAF_BASE_LOBES = {
    "cuneate": 0.0,
    "attenuate": 0.0,
    "acuminate": 0.0,
    "clawed": 0.0,
    "oblique": 0.0,
    "rounded": 0.0,      # ← 由椭圆帽处理：0.42 会把 oblong/linear 的基座撑成球
    "truncate": 0.78,
    "peltate": 0.88,
    "cucullate": 0.0,
    "cordate": 0.52,
    "sagittate": 0.46,
    "hastate": 0.62,
    "auriculate": 0.40,
}

# 基部**椭圆帽**：把尖基收圆，帽高取该处的**局部包络宽度**（随叶形自适应，
# 不会像固定倍率那样在高 m 形状上把基座撑成球 → 消除「腰部」）
_BASE_CAP = 1.0    # 结构常数：帽的作用长度（相对 _BASE_RAMP）

# ---- 1.1a 毛型（trichome_type 的 style）→ 毛层几何特征 ----
#   amp     : 毛对法线的扰动强度倍率
#   freq    : 毛层图案的空间频率倍率（越高越细密）
#   tilt    : 毛的倾倒程度（0 = 直立，1 = 伏倒）
# 依据 docs/20 §3.4：硬毛直立、毡毛伏倒、星状毛放射、腺毛呈点状、鳞片扁平。
TRICHOME_STYLE = {
    "simple":     {"amp": 1.0, "freq": 1.0, "tilt": 0.2},
    "long_soft":  {"amp": 0.8, "freq": 0.8, "tilt": 0.6},
    "matted":     {"amp": 0.5, "freq": 1.6, "tilt": 0.9},
    "glandular":  {"amp": 0.6, "freq": 1.4, "tilt": 0.1},
    "stiff":      {"amp": 1.4, "freq": 0.9, "tilt": 0.0},
    "stellate":   {"amp": 1.2, "freq": 1.2, "tilt": 0.3},
    "scale":      {"amp": 0.4, "freq": 0.5, "tilt": 0.8},
    "none":       {"amp": 0.0, "freq": 1.0, "tilt": 0.0},
}

# ---- 1.1a' leaf_surface 的毛被类型 → 毛型（trichome_type 未指定时生效）----
#   docs/20 §3.4：叶面形态里的 pubescent / villous / hispid 描述的是毛被，
#   具体的毛型由 trichome_type 给出；两者都没指定时才用这里的缺省毛型。
LEAF_SURFACE_HAIR_STYLE = {
    "pubescent": "simple",
    "villous": "long_soft",
    "hispid": "stiff",
}

# ---- 1.1a'' 叶面形态声明的毛被 → 密度/长度倍率 ----
#   取自 schemas/enums/trichome_type.json 中同毛型的 density_scale / length_scale
#   （trichome_type 未指定毛型时用这一组）。
LEAF_SURFACE_HAIR_SCALE = {
    "pubescent": (1.0, 0.6),
    "villous": (1.2, 1.5),
    "hispid": (1.2, 0.9),
}

# ---- 1.1b 表皮细胞同义词映射（词表外值 → 词表内值）----
#   'papillose'（乳突状）与 'conical'（锥形）同义 —— 数据层缺省值 papillose
#   不在 schemas/enums/epidermal_cell.json 的四个值内，按同义词归并（不回退到缺省）。
EPIDERMAL_CELL_ALIAS = {
    "papillose": "conical",
}

# ---- 1.2d 轮廓专属的基部附加特征 ----
#   notch    : 额外的基部凹口深度（相对叶长）；肾形叶的浅凹口
#   centered : 叶柄着生于叶片**中心**（盾形叶，docs/20 §3.9）→ 原点落在叶心
LEAF_OUTLINE_BASE_EXTRA = {
    # reniform 不再额外加凹口：它的特征叶基就是 cordate（notch_depth 0.18），
    # 再叠加 0.14 会让基部多下垂 9.6mm，把 bbox 的 L 从 30 拉到 39.6 → L/W 失准。
    "peltate": {"centered": True},
    # 匙形叶 = 倒卵形 + 狭长的基部爪（叶柄插入叶片窄段）
    "spathulate": {"stalk": 0.35},
}

# ---- 1.2e 轮廓专属的基部狭长段长度（相对叶长）----
#   匙形叶的叶柄插入叶片下部的狭长段；无此特征的轮廓为 0。
LEAF_OUTLINE_STALK = {
    "spathulate": 0.30,
}

# ---- 1.2f lobe_type（5 值）→ 裂口生成族 ----
# 依据 docs/20 §3.1.3：掌状族 = 裂口自基部放射；羽状族 = 裂口沿主脉两侧排列。
LOBE_TYPE_FAMILY = {
    "palmate": "palmate",
    "pinnate": "pinnate",
    "palmatifid": "palmate",
    "pinnatifid": "pinnate",
    "pinnatisect": "pinnate",
}

# ---- 1.3 margin_type：leaf_margin 词表（16 值）→ petal margin_type 词表 ----
# 11 个值同名同义（可直接取 schemas/enums/margin_type.json 的 family / amplitude），
# 5 个是叶独有值（见下表）。
LEAF_MARGIN_TO_PETAL = {
    "entire": "entire",
    "serrate": "serrate",
    "serrulate": "serrulate",
    "crenate": "crenate",
    "crenulate": "crenulate",
    "dentate": "dentate",
    "undulate": "undulate",
    "crisped": "crisped",
    "lobed": "lobed",
    "revolute": "revolute",
    "involute": "involute",
}

# ---- 1.4 margin_type 的 5 个叶独有值（波形族 + 相对振幅）----
LEAF_MARGIN_VARIANTS = {
    "doubly_serrate": {"family": "double_tri", "amplitude": 1.0},
    # 深波状：圆滑、深而宽的波状起伏（sinus 圆滑）
    "sinuate": {"family": "smooth_deep", "amplitude": 1.6},
    # 深裂：尖锐、狭窄、不规则的切口（incision 锐利）
    "incised": {"family": "incision", "amplitude": 2.4},
    "ciliate": {"family": "high_sine", "amplitude": 0.5},
    "spinose": {"family": "spike", "amplitude": 1.0},
    # 2026-11-07 补：叶独有、原先没有波形族的 4 个词表值（荷叶边/皱边/撕裂/缘毛）
    "sinuolate": {"family": "smooth_deep", "amplitude": 1.0},   # 细波状
    "ruffled":   {"family": "mid_sine",   "amplitude": 1.4},   # 皱波状（荷叶边）
    "lacerate":  {"family": "incision",   "amplitude": 2.0},   # 撕裂
    "fimbriate": {"family": "high_sine",  "amplitude": 0.9},   # 流苏状
}

# ---- 1.5 venation：leaf_venation 词表（9 值）→ 脉序生成模型 ----
LEAF_VENATION_MODELS = {
    "pinnate": "pinnate",
    "palmate": "palmate",
    "parallel": "parallel",
    "arcuate": "arcuate",
    "brochidodromous": "brochidodromous",
    "craspedodromous": "craspedodromous",
    "campylodromous": "campylodromous",
    "dichotomous": "dichotomous",
    "invisible": "invisible",
    "triplinerved": "triplinerved",
    # ── 2026-11-07 补：**放射脉族**（盾形叶 / 荷叶 / 莲花掌）
    #    原来的表只覆盖 10/23 个词表值，其余全部静默回落 pinnate
    #    ⇒ 荷叶设 `actinodromous` 也只会画出一条中脉 + 侧脉（不是从叶心放射）。
    "radiate": "radiate",
    "actinodromous": "radiate",
    "palinactinodromous": "radiate",
    "acrodromous": "radiate",
    # 其余近缘值按形态归到已有模型（消除"沉默回落"）
    "eucamptodromous": "arcuate",
    "camptodromous": "brochidodromous",
    "cladodromous": "pinnate",
    "semicraspedodromous": "craspedodromous",
    "reticulodromous": "pinnate",
    "reticulate": "pinnate",
    "hyphodromous": "invisible",
    "longitudinal": "parallel",
    "parallelodromous": "parallel",
    "pinnatifid": "pinnate",
    "palmatifid": "palmate",
}


# ============================================================
# 2 · 通用小工具
# ============================================================

def _data_default(key: str, fallback=None):
    """数据层缺省值（docs/00 §4.3 回退链第一级）。"""
    return _DEFAULTS.get(key, fallback)


def _enum_params(enum_id: str, value: str, fallback_value: str) -> dict:
    """取枚举值的 algorithm 参数；词表缺该值时回退到同词表的缺省值。

    docs/00 §4.3 回退链：词表层缺值 → 取该词表的可信缺省值（并在本文件登记为已知缺口）。
    """
    reg = registry()
    try:
        return reg.params(enum_id, value)
    except Exception:
        return reg.params(enum_id, fallback_value)


def _smoothstep(x: np.ndarray) -> np.ndarray:
    """smoothstep（0..1 → 0..1），用于边缘带过渡。"""
    x = np.clip(np.asarray(x, dtype=np.float64), 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _smooth_envelope(t: np.ndarray, wp: float, base_curv: float,
                      apex_curv: float, exponent: float,
                      exp_base: float = None, exp_tip: float = None) -> np.ndarray:
    """C1 连续的宽度包络：两侧幂函数基准 + **最宽处的 Hermite 平滑窗口**。

    为什么不用分段幂函数（engine/geom/primitives.width_envelope）直接拼：
    幂函数在**最宽处**左右两侧导数不同 → 硬折点，轮廓渲染成菱形/风筝形。
    这里保留两侧基准的全部形态特征，只把最宽处邻域
    `t ∈ [wp-Δ, wp+Δ]` 换成一条**三次 Hermite**（端点值与斜率取自两侧基准）
    → 最宽处斜率连续（C1），轮廓光滑，两侧的形态语义（widest_point /
    exponent / 端部收口曲率）完全保留。

    端部曲率取自数据层（schemas/enums/base.json、apex.json 的 curvature），
    饱满度取自 outline_shape 的 exponent。纯 numpy 实现（不依赖 scipy）。
    """
    # 与 engine/geom/primitives.width_envelope 同式的两侧基准
    base_exp = float(np.clip(1.0 + (max(float(exponent), 0.35) - 0.7) * 2.0, 0.35, 4.0))
    bf = float(max(float(base_curv), 0.15)) ** 0.9
    af = float(max(float(apex_curv), 0.15)) ** 0.9
    p = float(np.clip(base_exp * bf, 0.06, 8.0))
    q = float(np.clip(base_exp * af, 0.06, 8.0))
    # 逐侧收敛率（词表 leaf_outline 的 exp_base / exp_tip）：
    # 语义是**相对倍率**（1.0 = 与原公式一致，<1 = 该侧收得更快/更纤细）。
    # 必须与端部曲率因子 bf/af **相乘**而不是覆盖 —— 否则改 apex/base 形态
    # 就不再影响轮廓（实测过：15 个 apex 值全部同形）。
    if exp_base is not None:
        p = float(np.clip(p * float(exp_base), 0.06, 8.0))
    if exp_tip is not None:
        q = float(np.clip(q * float(exp_tip), 0.06, 8.0))
    tt = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)

    wp = float(np.clip(wp, 0.08, 0.92))
    d = float(np.clip(_ENV_PEAK_WINDOW * min(wp, 1.0 - wp), 0.01, 0.30))
    t1, t2 = wp - d, wp + d

    left = np.power(np.clip(tt / max(wp, 1e-9), 0.0, 1.0), p)
    right = np.power(np.clip((1.0 - tt) / max(1.0 - wp, 1e-9), 0.0, 1.0), q)

    # 窗口端点的值与斜率（取自两侧基准）
    v1 = float(np.power(t1 / max(wp, 1e-9), p))
    v2 = float(np.power((1.0 - t2) / max(1.0 - wp, 1e-9), q))
    s1 = p / max(wp, 1e-9) * (t1 / max(wp, 1e-9)) ** (p - 1.0)
    s2 = -q / max(1.0 - wp, 1e-9) * ((1.0 - t2) / max(1.0 - wp, 1e-9)) ** (q - 1.0)

    h = t2 - t1
    u = np.clip((tt - t1) / h, 0.0, 1.0)
    h00 = 2.0 * u ** 3 - 3.0 * u ** 2 + 1.0
    h10 = u ** 3 - 2.0 * u ** 2 + u
    h01 = -2.0 * u ** 3 + 3.0 * u ** 2
    h11 = u ** 3 - u ** 2
    herm = h00 * v1 + h10 * h * s1 + h01 * v2 + h11 * h * s2

    w = np.where(tt < t1, left, np.where(tt > t2, right, herm))
    w = np.clip(w, 0.0, None)
    peak = float(w.max())
    return w / peak if peak > 1e-9 else w



def _beta_envelope(t: np.ndarray, wp: float, m: float, n: float) -> np.ndarray:
    """**Beta 型**轮廓剖面（叶形基础形状的正确参数化）。

    w(g) = g^m · (1−g)^n / peak,   g = t^γ,   γ = ln(m/(m+n)) / ln(wp)

    为什么不用两侧幂函数分段（原实现）：`(t/wp)^p` 与 `((1−t)/(1−wp))^q`
    在最宽处**两侧斜率不等 → 硬角**（椭圆被渲染成菱形），且 t=0 / t=1 都精确归零
    （任何叶形都变成两头尖的"柳叶"，卵形失去圆钝基部）。

    Beta 剖面的性质（LAWG 1999 形态描述要求的）：
      · 峰值处导数为 0 → **最宽处光滑**，无折角
      · m 控制**基部**尖锐度：m<1 圆钝 / m=1 楔形 45° / m>1 狭颈
      · n 控制**先端**尖锐度：n<1 尖锐 / n=1 急尖 / n>1 圆钝
      · γ 把峰值精确移到 wp（widest_point），与 m/n 解耦 → 三个参数互相独立
    """
    tt = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    wp = float(np.clip(wp, 0.05, 0.95))
    m = float(np.clip(m, 0.08, 12.0))
    n = float(np.clip(n, 0.08, 12.0))
    u_star = m / (m + n)                       # Beta 峰值位置
    if abs(wp - u_star) < 1e-9 or wp <= 1e-9 or wp >= 1.0:
        g = tt
    else:
        gamma = float(np.log(u_star) / np.log(wp))
        gamma = float(np.clip(gamma, 0.10, 10.0))
        g = np.power(np.clip(tt, 1e-12, 1.0), gamma)
    g = np.clip(g, 1e-12, 1.0 - 1e-12)
    w = np.power(g, m) * np.power(1.0 - g, n)
    peak = (u_star ** m) * ((1.0 - u_star) ** n)
    if peak < 1e-15:
        return np.zeros_like(tt)
    return w / peak



def _super_envelope(t: np.ndarray, wp: float, kb: float, kt: float) -> np.ndarray:
    """**超椭圆**轮廓剖面（叶形基础形状的正确参数化，v2）。

    w(d) = (1 − |d|^k)^(1/k) ,  d = (t−wp)/wp（基部侧）或 (t−wp)/(1−wp)（先端侧）

    为什么最终选它（对比前两版）：
      · 两侧幂函数分段：最宽处硬角 + 两端强制归零 → 所有叶形是"两头尖菱形" ✗
      · Beta 剖面 t^m(1−t)^n：峰值光滑、端部可控，但**给不出平行边** ——
        m 再大，t→0 时宽度仍按 t^m 掉到 0（实测 oblong m=5 时基部只有 0.9mm）✗
      · **超椭圆**：k 大 → 圆角矩形（平行边 + 钝端）✓  k=2 → 精确椭圆 ✓
        两侧 k 独立 → 基部钝 / 先端尖可分开控制 ✓

    k 的语义（端部切线的陡度）：
      k=1   → 45° 楔形端
      k=2   → 椭圆端（钝、圆）
      k>2   → 更钝，中间趋近平行（oblong k≈4 / linear k≈6）
      k<1   → 针状尖（lanceolate 先端 0.6~0.8）
    """
    tt = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    wp = float(np.clip(wp, 0.05, 0.95))
    kb = float(np.clip(kb, 0.25, 12.0))
    kt = float(np.clip(kt, 0.25, 12.0))
    out = np.zeros_like(tt)
    mb = tt <= wp
    if np.any(mb):
        d = np.abs((tt[mb] - wp) / max(wp, 1e-9))
        out[mb] = np.power(np.clip(1.0 - np.power(d, kb), 0.0, None), 1.0 / kb)
    mt = ~mb
    if np.any(mt):
        d = np.abs((tt[mt] - wp) / max(1.0 - wp, 1e-9))
        out[mt] = np.power(np.clip(1.0 - np.power(d, kt), 0.0, None), 1.0 / kt)
    return out


def _smooth_max(a: np.ndarray, b: np.ndarray, eps: float) -> np.ndarray:
    """光滑最大值（避免 max() 在交点产生硬折角）。"""
    diff = a - b
    return 0.5 * (a + b + np.sqrt(diff * diff + eps * eps))


def _band(u: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """边缘带权重：|u| 从 lo 过渡到 hi 时的 0..1 权重。"""
    return _smoothstep((np.abs(u) - lo) / max(hi - lo, _EPS))


# ============================================================
# 3 · 阶段容器
# ============================================================

@dataclass
class _Outline:
    """阶段 1 产物：叶轮廓骨架。"""
    length_mm: float
    half_max_mm: float
    t: np.ndarray            # (nv,) 长轴参数 0=基 1=尖
    u: np.ndarray            # (nu,) 横向参数 -1..1
    X: np.ndarray            # (nv,nu) 横向坐标 mm
    Y: np.ndarray            # (nv,nu) 长轴坐标 mm
    half_l: np.ndarray       # (nv,) 左半宽 mm
    half_r: np.ndarray       # (nv,) 右半宽 mm
    z_mid: np.ndarray        # (nv,nu) 生长场中面（复用 morph 内核）
    thickness: np.ndarray    # (nv,nu) 生长场厚度 mm
    faces: np.ndarray        # (m,3) 面（复用 morph 内核的网格拓扑）
    uvs: np.ndarray          # (n,2)
    notch_y: float           # 基部凹口深度（相对叶长）
    sources: Sources
    peltate: bool = False     # 盾形叶：叶柄着生于叶心（荷叶/莲叶）
    polar: bool = False       # 极坐标拓扑（径向环 × 环向扇区；盾形叶自适应用）


@dataclass
class _MarginOut:
    """阶段 2 产物：叶缘。"""
    edge_dx: np.ndarray      # (nv,nu) 边缘横向位移 mm
    dx_curl: np.ndarray      # (nv,nu) 卷曲引起的横向位移 mm
    z_curl: np.ndarray       # (nv,nu) 叶缘卷曲位移 mm
    dy_curl: np.ndarray | None = None   # (nv,nu) 盾形叶「环形卷边」的纵向位移 mm
    dy_edge: np.ndarray | None = None   # (nv,nu) 盾形叶「环向皱波边」的纵向位移 mm


@dataclass
class _VeinOut:
    """阶段 3 产物：叶脉场。"""
    intensity: np.ndarray    # (nv,nu) 脉线强度 0..1
    z_bump: np.ndarray       # (nv,nu) 脉纹起伏 mm（叶脉下凹 → 负值）
    areole: np.ndarray       # (nv,nu) 网眼（小室）强度 0..1


@dataclass
class _SurfaceOut:
    """阶段 4 产物：叶面起伏。"""
    z_off: np.ndarray        # (nv,nu) 宏观起伏 mm
    bloom: np.ndarray        # (nv,nu) 白粉层强度 0..1
    puncta: np.ndarray       # (nv,nu) 腺点强度 0..1


@dataclass
class _ColorOut:
    """阶段 5 产物：色彩层。"""
    albedo: np.ndarray       # (nv,nu,3) 线性 RGB


@dataclass
class _MicroOut:
    """阶段 6 产物：微观层。"""
    z_off: np.ndarray        # (nv,nu) 几何微起伏 mm（表皮细胞等真实凸起）
    height: np.ndarray       # (nv,nu) 微观高度场 mm（→ 法线，docs/20 §5.2）
    hair: np.ndarray         # (nv,nu) 毛层强度 0..1
    rough_add: np.ndarray    # (nv,nu) 粗糙度增量
    normal_scale: float      # 法线扰动倍率
    hair_tilt: float         # 毛的倾倒程度 0..1（毛型特征）


@dataclass
class _MaterialOut:
    """阶段 7 产物：材质标量。"""
    roughness: float
    spec: float
    trans: float
    sheen: float
    sss: float



# ============================================================
# 3b · 盾形叶（peltate）辅助：叶缘多边形 / 每点径向边界半径
# ============================================================

def _boundary_poly(o: _Outline) -> np.ndarray:
    """叶缘多边形。

    矩形拓扑：按参数网格的 4 条边界拼（右/基/左/尖）。
    极坐标拓扑（盾形叶）：叶缘就是**最外环**（t=1），直接取该行即可 ——
    若仍按矩形 4 条边拼，会拿"接缝列 + 叶心点"当边界 ⇒ 环向卷边/放射脉半径全错
    （实测叶片下方折出一个三角翻边）。
    """
    if bool(getattr(o, "polar", False)):
        P = np.stack([o.X[-1, :], o.Y[-1, :]], -1)
        P = P[:-1]                     # 去掉重复的接缝末点
        return P
    pts = []
    pts.append(np.stack([o.X[:, -1], o.Y[:, -1]], -1)[::-1])       # 右侧（尖→基）
    pts.append(np.stack([o.X[0, :], o.Y[0, :]], -1)[::-1])          # 基部（右→左）
    pts.append(np.stack([o.X[:, 0], o.Y[:, 0]], -1))                # 左侧（基→尖）
    pts.append(np.stack([o.X[-1, :], o.Y[-1, :]], -1))              # 先端（左→右）
    P = np.concatenate(pts, 0)
    keep = np.ones(len(P), bool)
    keep[1:] = np.linalg.norm(P[1:] - P[:-1], axis=1) > 1e-9
    return P[keep]


def _rim_radius(o: _Outline) -> np.ndarray:
    """每个顶点的**径向叶缘半径** R_e(θ)：沿「从叶心出发的射线」求与叶缘的交点。

    盾形叶（荷叶）是辐射对称圆盘 ⇒ 卷边必须按**角度**算，而不是按参数网格的 u/v。
    """
    P = _boundary_poly(o)
    X, Y = o.X, o.Y
    ang = np.arctan2(Y, X)
    Re = np.zeros_like(X)
    # 边界点极坐标查表（按角度排序后插值）
    b_ang = np.arctan2(P[:, 1], P[:, 0])
    b_r = np.hypot(P[:, 0], P[:, 1])
    order = np.argsort(b_ang)
    b_ang, b_r = b_ang[order], b_r[order]
    # 环绕插值（角度 → 该方向叶缘半径）
    a_unwrapped = np.unwrap(b_ang)
    aq = np.unwrap(ang.ravel())
    Re = np.interp(aq, a_unwrapped, b_r, period=2.0 * np.pi).reshape(X.shape)
    return np.maximum(Re, 1e-6)


# ============================================================
# 4 · 阶段 ① · 叶轮廓骨架（docs/20 §4.1 阶段 1）
# ============================================================

def _outline(p: LeafParams, seed: int,
             nu: int | None = None, nv: int | None = None) -> _Outline:
    """① 叶轮廓骨架：轮廓词表 → 宽度包络 → 端部形态 → 叶裂 → 复叶判定。

    生长场复用：构造 engine/morph.Sources 后走 build_petal_mesh（内含 build_fields），
    取得中面 z、厚度场与网格拓扑；叶专属的宽度包络 / 叶裂 / 叶柄接口在叶层叠加。
    """
    L = float(p.ref_length_mm)
    _lod_explicit = (nu is not None) or (nv is not None)   # 整株 LOD 会显式传 nu/nv
    nu = int(nu) if nu else _GRID_NU
    nv = int(nv) if nv else _GRID_NV

    t = _warp_v(nv)                       # 长轴：两端密
    u = _warp_u(nu)                       # 横向：边缘与中脉密

    reg = registry()
    code = str(p.outline_shape)

    # 连续过渡规格（DP-12 §2.5）：{dim: {"to":..., "t":...}}
    _BLEND_SPEC = resolve_blend(getattr(p, "blend", None))

    # ══ 轮廓路径：按叶形词表的**性状轴**分派（DP-12 §2.4）══
    # 植物学依据（LAWG 1999 / docs/20 §3.1）：叶片形态是若干独立性状轴的积，
    # 「心形 / 箭形 / 戟形 / 盾形」本质是**叶基**，「羽状深裂 / 掌状全裂 / 全裂」
    # 本质是**裂深里程碑**。把它们当成独立叶形会让两套性状在同一根轴上打架
    # （实测：卵形 + 心形基 → 菱形/风筝形）。
    prof = resolve_leaf_outline(code)
    variant = None
    if prof["known"]:
        env_p = dict(prof["envelope"])
        char_apex = prof["character_apex"]
        char_base = prof["character_base"]
        base_override = prof["base_override"]
        lobe_spec = prof["lobe"]
    else:
        # 回退：schema 遗留的花瓣值域（不在 leaf_outline 词表内）
        petal_code = LEAF_OUTLINE_TO_PETAL.get(code)
        if petal_code is not None and reg.has("outline_shape", petal_code):
            env_p = reg.params("outline_shape", petal_code)
        else:
            variant = LEAF_OUTLINE_VARIANTS.get(code)
            if variant is None:
                raise ValueError("未知 outline_shape: %r（不在 leaf_outline 词表内）" % code)
            env_p = dict(variant["params"])
        char_apex = LEAF_OUTLINE_APEX.get(code)
        char_base = LEAF_OUTLINE_BASE.get(code)
        base_override = None
        lobe_spec = None

    # 最宽处：档案显式优先（与数据层缺省不同才覆盖），否则用叶形基准
    wp_env = float(env_p.get("widest_point", 0.5))
    wp_def = float(_data_default("leaf.geometry.widest_point", 0.5))
    wp = wp_env if abs(float(p.widest_point) - wp_def) < 1e-9 else float(p.widest_point)
    wp = float(np.clip(wp, 0.08, 0.92))
    # 长宽比：同一规则（docs/20 §3.2：length_width_ratio 是派生量，由叶形重算）
    lwr_env = float(env_p.get("lw_ratio", 2.0))
    _lwr_raw = _data_default("leaf.geometry.length_width_ratio")
    lwr_def = float(_lwr_raw) if _lwr_raw is not None else lwr_env
    lwr = (lwr_env if abs(float(p.length_width_ratio) - lwr_def) < 1e-9
           else float(p.length_width_ratio))
    lwr = float(np.clip(lwr, 0.05, 20.0))
    x_scale = 1.0
    exp_base = env_p.get("exp_base")
    exp_tip = env_p.get("exp_tip")
    claw_env = float(env_p.get("claw_ratio", 0.0) or 0.0)

    # 端部形态（数据层：schemas/enums/apex.json / base.json 的 algorithm 参数）
    # 先端：档案显式指定优先；等于数据层缺省时用「该叶形的特征先端」
    apex_code = str(p.apex)
    apex_def = str(_data_default("leaf.geometry.apex", "acuminate"))
    if apex_code == apex_def and char_apex:
        apex_code = char_apex
    # 连续过渡（DP-12 §2.5）：apex 可在参数空间 lerp
    _bl = _BLEND_SPEC if _BLEND_SPEC is not None else {}
    _apex_topo = topology_target("apex", _bl.get("apex"))
    if _apex_topo:
        apex_code = _apex_topo
    ap = blend_enum_params("apex", apex_code,
                           None if _apex_topo else _bl.get("apex"), "acuminate")
    # 基部：**轴=base 的值强制生效**（心形/箭形/戟形/盾形），
    #       其次档案显式优先，最后用「该叶形的特征基部」
    base_code = str(p.base)
    base_def = str(_data_default("leaf.geometry.base", "cuneate"))
    if base_override:
        base_code = base_override
    elif base_code == base_def and char_base:
        base_code = char_base
    _base_topo = topology_target("base", _bl.get("base"))
    if _base_topo:
        base_code = _base_topo          # peltate：整体切到叶心着生
    bp = blend_enum_params("base", base_code,
                           None if _base_topo else _bl.get("base"), "cuneate")

    env_params = dict(env_p)
    env_params["widest_point"] = wp
    env_params["apex_curve"] = ap.get("curvature", 1.0)
    env_params["base_curve"] = bp.get("curvature", 1.0)
    env_params["flat_top"] = bool(ap.get("flat_top"))

    half_max = 0.5 * (L / lwr) * x_scale
    # 宽度包络：C∞ 光滑曲线（最宽处斜率连续，端部无尖角）
    # 超椭圆包络：exp_base / exp_tip 是两侧的超椭圆指数 (kb, kt)
    #   k=1 45°楔形 / k=2 椭圆端 / k>2 钝+平行 / k<1 针状尖
    _kb = float(exp_base) if exp_base is not None else 2.0
    _kt = float(exp_tip) if exp_tip is not None else 2.0
    # 端部曲率（apex/base 的 curvature）作为**额外调制**：曲率大 → 更钝（k 增大）
    _kb = _kb * max(float(bp.get("curvature", 1.0)), 0.25) ** 0.35
    _kt = _kt * max(float(ap.get("curvature", 1.0)), 0.25) ** 0.35
    env = _super_envelope(t, wp, _kb, _kt)
    half = half_max * env

    # ---- 基部椭圆帽：把尖基收圆（用局部宽度，不撑球）----
    _k_cap = max(int(np.searchsorted(t, _BASE_RAMP * _BASE_CAP)), 1)
    _h_cap = float(half[min(_k_cap, len(half) - 1)])
    if _h_cap > 1e-9:
        _u = np.clip(t / (_BASE_RAMP * _BASE_CAP), 0.0, 1.0)
        _cap = _h_cap * np.sqrt(np.maximum(1.0 - (1.0 - _u) ** 2, 0.0))
        # ⚠ 帽只能在基部范围内生效：超出后 `_u` 被 clip 到 1，`_cap` 变成常数 `_h_cap`，
        #   若不限制范围，`np.maximum(half, _cap)` 会把整片叶钳成等宽（平顶桶形）。
        half = np.where(t < _BASE_RAMP * _BASE_CAP, np.maximum(half, _cap), half)

    # ---- 基部实际宽度（圆钝 / 心形 / 箭形 等基部的两裂片或钝圆端）----
    # 基部裂片宽度：**从词表参数读**（base.json 的 algorithm.params.lobe_width），
    # 这样才能被连续过渡插值（早先它是代码里的硬编码表，lerp 到 t=1 时差了 4.34mm）。
    lobe_w = float(bp.get("lobe_width", LEAF_BASE_LOBES.get(base_code, 0.0)))
    if lobe_w > 0.0:
        # 基部裂片/钝圆的加宽项必须是**高斯平滑衰减**：
        #   原实现用线性斜坡 `smoothstep((RAMP-t)/RAMP)` 在 t=RAMP 处**断崖归零**，
        #   而 Beta 剖面在那里还很小 → 宽度先降后升 → 基部出现「腰部」凹进
        #   （实测 oblong 一阶差分 −0.31 → +0.20 反转）。
        w = np.exp(-np.square(t / _BASE_RAMP))
        # eps 随 w 收缩：`_smooth_max(a,b,eps)` 在 a=b=0 时返回 eps/2，
        #   常数 eps 会把叶尖抬成钝头（实测 cordate 叶尖 0.17mm 宽）。
        half = _smooth_max(half, lobe_w * half_max * w, _BASE_LOBE_EPS * half_max * w)

    # ---- 基部狭长段（匙形叶：叶柄插入叶片下部的窄段）----
    stalk = claw_env if claw_env > 0.0 else float(LEAF_OUTLINE_STALK.get(code, 0.0))
    if stalk > 0.0:
        # 匙形爪：同样用平滑衰减，避免断崖（参见上方基部裂片的说明）
        sw = np.exp(-np.square(np.clip((t - stalk) / _BASE_RAMP, 0.0, None)))
        half = _smooth_max(half, lobe_w * half_max * sw, _BASE_LOBE_EPS * half_max * sw)

    # 端部局部形态（apex_shape / base_shape 原语，输入是 (t, x) 二维场）
    V, U = np.meshgrid(t, u, indexing="ij")
    X0 = U * half[:, None]
    shape_k = apex_shape(V, X0, half[:, None], ap) * base_shape(V, X0, half[:, None], bp)

    # 宽度包络的最终半宽：取该行**边缘处**的形状因子（局部端部特征在边缘上的取值）
    k_edge = np.clip(shape_k[:, -1], 0.0, 1.5)
    half_l = half * k_edge
    half_r = half * k_edge

    # ---- 叶裂（docs/20 §3.1.3）----
    # 裂片族：① 轮廓词表自带裂口的变体用自身族（docs/20 §3.1.1）；
    #         ② 档案显式指定 lobe_type（≠ 数据层缺省）→ 用档案的族；
    #         ③ 其余：lobe_depth > 0 时按 lobe_type 的族生成，否则无裂。
    lt = str(p.lobe_type)
    lt_def = str(_data_default("leaf.geometry.lobe_type", "palmate"))
    fam_from_type = LOBE_TYPE_FAMILY.get(lt, "pinnate")
    variant_fam = str(variant.get("lobes", "none")) if variant is not None else "none"
    built_depth = float(variant.get("built_depth", 0.0)) if variant is not None else 0.0
    depth = float(np.clip(p.lobe_depth, 0.0, 1.0))
    # 轴 = division（羽状深裂 / 掌状全裂 / 全裂 / 三裂 …）：这些是**裂深里程碑**，
    # 直接给出 lobe_type + lobe_depth（LAWG 1999 的 entire→lobed→cleft→parted→divided）
    if lobe_spec is not None:
        lobes = str(lobe_spec.get("type") or "pinnate")
        depth = max(depth, float(lobe_spec.get("depth", 0.0)))
        if int(lobe_spec.get("count", 0) or 0) > 0:
            p_lobe_count_override = int(lobe_spec["count"])
        else:
            p_lobe_count_override = 0
        if variant_fam == fam_from_type:
            depth = max(built_depth, depth)
    elif variant_fam != "none":
        lobes = variant_fam
        depth = max(built_depth, depth)
    elif depth > 0.0:
        lobes = fam_from_type
    else:
        lobes = "none"
    count = int(p.lobe_count)
    if lobe_spec is not None and p_lobe_count_override > 0:
        count = p_lobe_count_override
    if lobes != "none" and count > 0 and depth > 0.0:
        lobe_order = int(lobe_spec.get("order", 1)) if lobe_spec is not None else 1
        half_l = _lobe_cut(half_l, t, count, depth, lobes, str(p.lobe_pattern), -1,
                           order=lobe_order)
        half_r = _lobe_cut(half_r, t, count, depth, lobes, str(p.lobe_pattern), +1,
                           order=lobe_order)

    # ---- 平截基部（base: truncate，base_shape 的 flat_bottom）：基部保持宽度 ----
    if bool(bp.get("flat_bottom")):
        k = int(np.searchsorted(t, 0.04))  # 结构常数：平截基部的取样高度
        if 0 < k < len(t):
            flat = half[k]
            w = _smoothstep((t - 0.005) / 0.05)   # 结构常数：平截基部的过渡区
            half = half * (1.0 - w) + flat * w

    # ---- 对称性（docs/20 §3.1.1 symmetry / asymmetry_amount）----
    sym = str(p.symmetry)
    asym = float(np.clip(p.asymmetry_amount, 0.0, 1.0))
    shift = np.zeros_like(t)
    if sym == "asymmetric" and asym > 0.0:
        half_l = half_l * (1.0 - 0.5 * asym)
        half_r = half_r * (1.0 + 0.5 * asym)
        shift = shift + asym * L * 0.25 * np.sin(np.pi * t)  # 算法系数：不对称中线的弯曲幅度
    elif sym == "oblique_base" and asym > 0.0:
        shift = shift + asym * L * (1.0 - np.clip(t / 0.45, 0.0, 1.0))

    # ---- 基部凹口（心形/箭形：叶柄接点在凹口底）----
    extra = LEAF_OUTLINE_BASE_EXTRA.get(code, {})
    notch = float(bp.get("notch_depth", 0.0)) + float(extra.get("notch", 0.0))
    zone = 0.30                       # 结构常数：基部凹口作用的高度范围
    fade = np.clip(1.0 - t / zone, 0.0, 1.0)
    # 基部凹口：中线接点（叶柄接点）保持在原点，两侧基角向后（-Y）伸出
    y_off = notch * L * (1.0 - np.abs(U)) * fade[:, None]
    Y = L * V + y_off - notch * L * fade[:, None]
    # 盾形叶：叶柄着生于叶片**中心** → 原点落在叶心，叶片上下双向展开
    # （由叶基性状轴 base_code == peltate 推出，不再查轮廓表）
    _is_peltate = bool(base_code == "peltate" or extra.get("centered", False))
    if _is_peltate:
        Y = Y - 0.5 * L

    X = np.where(U >= 0.0, U * half_r[:, None], U * half_l[:, None]) + shift[:, None]

    # 荷叶（盾形 + orbicular）必须是**正圆盘**，而且**拓扑要换成极坐标**：
    # 「矩形网格压进圆里」在 v=0/1 两端把整行顶点挤到一个点（扇面+接缝），
    # 密度沿弦长分布（圆心极稀、两端极密）——线框一看就穿（2026-11-07 振东要求）。
    # 极坐标拓扑：t = 半径参数(0=叶心→1=叶缘)，u = 环向参数(−1..1 → −π..π)。
    # 密度按**目标边长**自适应：扇区数 ≈ 周长/ℓ，环数 ≈ 半径/ℓ（ℓ = R/32，结构常数）。
    if _is_peltate and str(code) == "orbicular":
        _R = float(half_max)
        _edge = _R / _POLAR_EDGE_DIV          # 结构常数：目标网格边长 = R / 32
        _n_sec = int(np.clip(round(2.0 * np.pi * _R / max(_edge, 1e-6)), 24, 192))
        _n_ring = int(np.clip(round(_R / max(_edge, 1e-6)), 8, 96))
        if not _lod_explicit:
            # 用自适应分辨率重建参数轴（显式传入的 LOD 优先）
            t = np.linspace(0.0, 1.0, _n_ring + 1)
            u = np.linspace(-1.0, 1.0, _n_sec + 1)
            V, U = np.meshgrid(t, u, indexing="ij")
            nv, nu = len(t), len(u)
            X0 = None    # 标记：下方 X/Y 由极坐标直接生成
        else:
            _n_sec, _n_ring = nu - 1, nv - 1
        _th = np.pi * U                     # −1..1 → −π..π
        _r = _R * np.maximum(V, 0.0)
        X = _r * np.cos(_th)
        Y = _r * np.sin(_th)
        # 环向接缝：最后一列与第一列重合（θ 差 2π）⇒ 顶点焊到同一位置，
        # 零宽面在装配阶段按面积剔除 ⇒ 视觉上无缝、拓扑仍是环带
        X[:, -1] = X[:, 0]
        Y[:, -1] = Y[:, 0]
        # 极坐标下"半宽"语义换成**该环的半径**（供仍按行取半宽的旧分支使用）
        half_l = np.maximum(np.abs(X).max(axis=1), 1e-9)
        half_r = half_l

    # ---- 生长场内核复用（Sources → build_petal_mesh）----
    # 连续过渡时，生长场的端部形态按**实际生效的 t** 取源或目标（端点仍精确）
    _t_ap = float(ap.get("_blend_realized_t", 0.0) or 0.0)
    _t_bp = float(bp.get("_blend_realized_t", 0.0) or 0.0)
    _ap_eff = (_bl.get("apex") or {}).get("to", apex_code) if _t_ap >= 0.5 else apex_code
    _bp_eff = (_bl.get("base") or {}).get("to", base_code) if _t_bp >= 0.5 else base_code
    src = _make_sources(p, L, wp, lwr, ap, bp,
                        apex_code=_ap_eff, base_code=_bp_eff,
                        nu=nu, nv=nv)
    pm = build_petal_mesh(src, single_sided=True,
                           field_nu=_FIELD_NU, field_nv=_FIELD_NV)
    z_mid = pm.positions[:, 2].reshape(nv, nu).astype(np.float64)

    # ── 盾形叶（荷叶）：**径向展平** ────────────────────────────────
    # 花瓣/长叶的生长场是沿「长轴」下垂的（arch）；盾形叶是**辐射圆盘**，叶柄在叶心，
    # 那片"沿 Y 下垂"的场会把叶片做成半碗（实测 300mm 叶缘比叶心低 37mm）。
    # ⇒ 按**半径分箱**去掉径向趋势（保留局部起伏），叶片的宏观形状交给「环形卷边」。
    if bool(base_code == "peltate" or extra.get("centered", False)):
        _r = np.hypot(X, Y)
        _bins = np.linspace(0.0, float(_r.max()) + 1e-9, 13)   # 结构常数：径向展平的分箱数
        _idx = np.clip(np.digitize(_r, _bins) - 1, 0, len(_bins) - 2)
        _flat = np.empty_like(z_mid)
        for _b in range(len(_bins) - 1):
            _m = _idx == _b
            if _m.any():
                _flat[_m] = z_mid[_m] - float(np.median(z_mid[_m]))
            else:
                _flat[_m] = z_mid[_m]
        z_mid = _flat
    thick = pm.thickness.reshape(nv, nu).astype(np.float64)
    faces = pm.faces
    uvs = pm.uvs
    if _is_peltate and str(code) == "orbicular":
        # 极坐标 UV：u=环向 θ/2π（0..1），v=径向 ρ=r/R。
        # 沿用矩形生长场的 UV 会在圆盘上拉出一条斜向带（俯视图上的"高亮"来源之一）。
        _th01 = (np.arctan2(Y, X) + np.pi) / (2.0 * np.pi)
        _rho01 = np.hypot(X, Y) / max(float(half_max), _EPS)
        uvs = np.stack([_th01.ravel(), _rho01.ravel()], -1)

    return _Outline(length_mm=L, half_max_mm=half_max, t=t, u=u,
                     X=X, Y=Y, half_l=half_l, half_r=half_r,
                     z_mid=z_mid, thickness=thick, faces=faces, uvs=uvs,
                     notch_y=notch * L, sources=src,
                     peltate=_is_peltate,
                     polar=bool(_is_peltate and str(code) == "orbicular"))


def _make_sources(p: LeafParams, L: float, wp: float, lwr: float,
                   ap: dict, bp: dict, apex_code: str = None,
                   base_code: str = None,
                   nu: int | None = None, nv: int | None = None) -> Sources:
    """`apex_code` / `base_code`：**生效的**端部形态（含连续过渡后的结果）。

    必须由调用方传入，不能再用 `str(p.apex)` —— 否则连续过渡时
    生长场的端部收口形态会停在源值上（实测 t=1 时差 1.2~2.1mm）。
    """
    """把叶参数翻译成花瓣生长场的源参数（engine/morph/sources.py）。

    映射依据：docs/20 §0.3（叶的 geometry 与 petal 同构、字段名一致）
              docs/20 §5.3（叶**无** deformation 阶段 → 中面保持平展）
    """
    s = Sources()
    s.identity = "leaf"
    s.length_mm = L
    s.nu = int(nu) if nu else _GRID_NU
    s.nv = int(nv) if nv else _GRID_NV
    s.auxin_peak_pos = float(np.clip(wp, 0.05, 0.95))
    s.growth_anisotropy = float(np.clip(lwr, 1.0, 6.0))
    s.apex_arrest_shape = str(apex_code if apex_code else p.apex)
    s.base_arrest_shape = str(base_code if base_code else p.base)
    # 叶的厚度：leaf_thickness 归一化（相对 ref_length）→ mm
    s.thickness_center_mm = float(np.clip(p.leaf_thickness * L, 0.05, 2.0))
    s.thickness_tip_ratio = 0.5
    # 叶没有「上/下表皮分化」驱动的杯状（docs/20 §5.3：叶的起伏由叶面形态承担）
    s.polarity_ad_ab = 0.0
    s.longitudinal_growth_bias = 0.0
    s.lateral_growth_bias = 0.0
    s.margin_activity = 0.0
    s.twist_gradient = 0.0
    # 叶脉由叶层阶段 3 生成（脉序是叶片专有维度，petal 的放射扇不适用）
    s.vein_groove_ratio = 0.0
    s.vein_color_delta = 0.0
    s.vein_density = 0.0
    s.vein_branch_orders = 0
    # 中脉纵沟：生长场内核要求该系数 > 0（否则 f.z 会退化成 object 数组）；
    # 取极小值 —— 叶的脉纹起伏由阶段 3 承担，这里只保留中脉的浅沟。
    s.midrib_groove_ratio = 0.05
    s.pigment_class = "chlorophyll"
    s.pigment_pattern = "uniform"
    s.base_color_hsl = (float(p.color.base_hue), float(p.color.base_saturation),
                        float(p.color.base_lightness))
    s.throat_color_hsl = (float(p.color.apex_hue), float(p.color.apex_saturation),
                          float(p.color.apex_lightness))
    s.sheen_distribution = "uniform"
    s.midrib_pigment = "none"
    s.midrib_pigment_strength = 0.0
    return s


def _lobe_cut(half: np.ndarray, t: np.ndarray, count: int, depth: float,
              family: str, pattern: str, side: int,
              order: int = 1) -> np.ndarray:
    """叶裂：沿长轴的裂口把半宽压下去（docs/20 §3.1.3）。

    family  : 'pinnate'（羽状：裂口沿主轴两侧排列）/ 'palmate'（掌状：裂口自基部放射）
    pattern : opposite（左右对称）/ alternate（左右错开）/ decurrent（裂口向下延伸）
    """
    if count <= 0 or depth <= 0.0:
        return half
    t_lo, t_hi = (0.12, 0.92) if family == "pinnate" else (0.06, 0.58)  # 结构常数：裂口沿长轴的分布区间（羽状 / 掌状）
    ts = np.linspace(t_lo, t_hi, count + 2)[1:-1]
    if pattern == "alternate" and side > 0:
        step = (t_hi - t_lo) / max(count + 1, 1)
        ts = ts + 0.5 * step
    sigma = 0.030 if family == "pinnate" else 0.045     # 结构常数：裂口角宽
    cut = np.zeros_like(t)
    for tk in ts:
        cut = np.maximum(cut, np.exp(-((t - tk) / sigma) ** 2))
    if pattern == "decurrent":
        cut = np.maximum(cut, 0.6 * np.exp(-((t - t_hi) / 0.12) ** 2))
    if family == "palmate":
        # 掌状裂：越靠基部越深（自基部放射）
        cut = cut * np.clip(1.0 - (t - t_lo) / max(t_hi - t_lo, _EPS), 0.25, 1.0)
    if order >= 2:
        # 多回分裂：在相邻裂口之间再切一刀更细的次级裂口（裂片再裂）。
        # LAWG 1999 的「dissected / 全裂」是「裂成细条」，不是「裂得更深」。
        ts2 = np.linspace(t_lo, t_hi, count + 1)[:-1] + 0.5 * (t_hi - t_lo) / max(count, 1)
        sig2 = sigma * 0.55                 # 结构常数：次级裂口更窄
        cut2 = np.zeros_like(t)
        for tk in ts2:
            cut2 = np.maximum(cut2, np.exp(-((t - tk) / sig2) ** 2))
        cut = np.maximum(cut, 0.72 * cut2)  # 结构常数：次级裂口略浅于主裂口
    return half * (1.0 - depth * cut)


# ============================================================
# 5 · 阶段 ② · 叶缘（docs/20 §4.1 阶段 2）
# ============================================================

def _margin(p: LeafParams, seed: int, o: _Outline) -> _MarginOut:
    """② 叶缘：margin_type → 边缘位移函数；margin_depth / frequency / irregularity → 振幅与周期；
    margin_curl_angle_deg → 3D 卷曲（叶缘内卷/反卷）。

    强度语义（docs/00 §3.5）：margin_depth = 0 且 margin_type = entire → 确认无边缘变化；
    非 entire 类型时按 docs/20 §3.2「与 margin_type 联动」取该类型的基准幅度
    （与 engine/tex/mask.py 的既有做法一致）。
    """
    m = p.margin
    mtype = str(m.margin_type)
    reg = registry()

    # 波形族 + 基准幅度（数据层优先）
    if mtype in LEAF_MARGIN_TO_PETAL:
        algo = reg.params("margin_type", LEAF_MARGIN_TO_PETAL[mtype])
        family = str(algo.get("family", "sine"))
        amp = float(algo.get("amplitude", 0.0))
    elif mtype in LEAF_MARGIN_VARIANTS:
        spec = LEAF_MARGIN_VARIANTS[mtype]
        family = str(spec["family"])
        amp = float(spec["amplitude"])
    else:
        raise ValueError("未知 margin_type: %r" % mtype)

    depth = float(m.margin_depth)
    if depth <= 0.0 and family not in ("none",):
        depth = min(0.12, amp * 0.08)      # 结构常数：类型基准幅度 → 归一化深度（沿用 mask.py）
    freq = max(1.0, float(m.margin_frequency))
    irr = float(np.clip(m.margin_irregularity, 0.0, 1.0))

    # 逐齿随机扰动（margin_irregularity：0 = 规则重复）
    rng = sub_rng(seed, "leaf.margin.irregularity")
    phase = o.t * freq * 2.0 * np.pi
    jitter = 1.0 + irr * float(rng.uniform(-0.5, 0.5))

    if family == "none":
        wave = np.zeros_like(o.t)
    elif family == "triangle":
        # 锯齿：三角波（尖端朝先端）
        ph = (phase / (2.0 * np.pi)) % 1.0
        wave = 2.0 * np.abs(ph - 0.5) - 0.5
    elif family == "double_tri":
        # 重锯齿：大齿上叠小齿
        ph = (phase / (2.0 * np.pi)) % 1.0
        big = 2.0 * np.abs(ph - 0.5) - 0.5
        ph2 = (phase / (2.0 * np.pi) * 2.0) % 1.0
        small = 2.0 * np.abs(ph2 - 0.5) - 0.5
        wave = big + 0.45 * small  # 算法系数：重锯齿的小齿叠加权重
    elif family == "sine":
        wave = np.sin(phase)
    elif family == "low_sine":
        wave = np.sin(phase * 0.35)         # 结构系数：低频（波状）
    elif family == "mid_sine":
        wave = np.sin(phase * 0.5)          # 结构系数：中频（浅裂）
    elif family == "high_sine":
        wave = np.sin(phase * 3.0) * 0.8    # 结构系数：高频（缘毛）
    elif family == "smooth_deep":
        # 深波状（sinuate）：圆滑、深而宽的起伏（低频正弦）
        wave = np.sin(phase * 0.35) * 1.2   # 结构系数：深波状的频率与幅度
    elif family == "incision":
        # 深裂（incised）：尖锐、狭窄、不规则的切口（位置由种子决定）
        k = max(1, int(freq))
        pos = np.sort(rng.uniform(0.0, 1.0, k))
        wave = np.zeros_like(o.t)
        for tk in pos:
            wave = wave + np.exp(-((o.t - tk) / 0.012) ** 2)   # 结构系数：切口的宽度与锐度
        wave = -np.clip(wave, 0.0, 1.0)      # 切口向内（负位移）
    elif family == "spike":
        # 具刺：稀疏硬凸起（位置由种子决定）
        k = max(1, int(freq))
        pos = np.sort(rng.uniform(0.0, 1.0, k))
        wave = np.zeros_like(o.t)
        for tk in pos:
            wave = wave + np.exp(-((o.t - tk) / 0.02) ** 2)
        wave = np.clip(wave, 0.0, 1.0)
    else:
        wave = np.sin(phase)

    # 边缘带位移：只在叶缘带起作用（内部不动）
    dy_edge = None
    z_ruffle = np.zeros_like(o.X)
    if bool(getattr(o, "polar", False)):
        # ── 盾形叶（荷叶）：**环向皱波边** ─────────────────────────────
        # 极坐标下"叶缘带"是**最外环**，波浪必须沿 θ 走：r 随 θ 起伏（进/出）+
        # z 随 θ 起伏（上/下）⇒ 荷叶边。旧做法按 u 的 |u|>0.6 取带，极坐标下 u 是
        # 角度、只有接缝附近落进带里 ⇒ 实测叶缘半径极差 1.2mm，根本调不出波浪。
        _th = np.arctan2(o.Y, o.X)
        _u01 = (_th + np.pi) / (2.0 * np.pi)      # 环向参数 0..1（一圈）
        # 有机感：相位轻微扭曲 + 逐波振幅调制（否则等幅等距 ⇒ 齿轮状，实测很假）
        # 相位/调制相位都由 seed 决定（确定性、不引入魔法数字）
        _pa = float(rng.uniform(0.0, 2.0 * np.pi))
        _pb = float(rng.uniform(0.0, 2.0 * np.pi))
        _pc = float(rng.uniform(0.0, 2.0 * np.pi))
        # 结构常数：荷叶边相位扭曲幅度 0.06、扭曲频率 2.3 周/圈
        _warp = irr * 0.06 * np.sin(2.0 * np.pi * 2.3 * _u01 + _pa)   # 结构常数：相位扭曲幅度 0.06 / 频率 2.3 周每圈
        _phase = 2.0 * np.pi * freq * (_u01 + _warp)                  # 环向周期数 = margin_frequency
        # 结构常数：逐波振幅调制的两个分量（权重 0.6/0.4，频率 1.7/4.3 周/圈）
        _amp_mod = 1.0 + irr * (0.6 * np.sin(2.0 * np.pi * 1.7 * _u01 + _pb)   # 结构常数：振幅调制权重 0.6 / 频率 1.7
                                + 0.4 * np.sin(2.0 * np.pi * 4.3 * _u01 + _pc))  # 结构常数：权重 0.4 / 频率 4.3
        if family == "none":
            _w = np.zeros_like(_u01)
        elif family in ("triangle", "double_tri"):
            _ph = (_phase / (2.0 * np.pi)) % 1.0
            _w = 2.0 * np.abs(_ph - 0.5) - 0.5
            if family == "double_tri":
                _w = _w + 0.45 * (2.0 * np.abs((_ph * 2.0) % 1.0 - 0.5) - 0.5)  # 结构常数：重锯齿小齿叠加权重
        elif family in ("incision", "spike"):
            k = max(1, int(freq))
            pos = np.sort(rng.uniform(0.0, 1.0, k))
            _ph = _u01 % 1.0
            _w = np.zeros_like(_ph)
            for tk in pos:
                _d = np.abs((_ph - tk + 0.5) % 1.0 - 0.5)
                _w = _w + np.exp(-(_d / 0.02) ** 2)       # 结构系数：环向切口宽度
            _w = np.clip(_w, 0.0, 1.0) if family == "spike" else -np.clip(_w, 0.0, 1.0)
        elif family == "low_sine":
            _w = np.sin(_phase * 0.35)      # 结构常数：低频波系数（与长轴域同口径）
        elif family == "mid_sine":
            _w = np.sin(_phase * 0.5)       # 结构常数：中频波系数
        elif family == "high_sine":
            _w = np.sin(_phase * 3.0) * 0.8  # 结构常数：高频系数与幅度
        elif family == "smooth_deep":
            _w = np.sin(_phase * 0.35)      # 结构常数：低频波系数（与长轴域同口径） * 1.2
        else:                                     # sine / 缺省
            _w = np.sin(_phase)             # 结构常数：缺省正弦
        _R = float(np.max(np.hypot(o.X, o.Y))) if o.X.size else 1.0
        _rho = np.hypot(o.X, o.Y) / max(_R, _EPS)
        _band_r = _smoothstep((_rho - 0.45) / 0.55)        # 结构常数：皱波带从 0.45R 开始
        # 荷叶边的"波浪感"主要在**上/下**起伏（z），径向只做小幅进出；
        # 且 z 与径向**相位错开 90°** ⇒ 边缘是"起伏的裙边"，不是锯齿齿轮
        # （实测同相且 z 增益 0.8 时轮廓像 cog：21 个尖齿）。
        # 真实荷叶边的"折"是**同相位**：外凸段向下、内凹段向上（错相 90° 会变成锯齿裙边）
        _w_z = _w
        _dr = depth * _R * _RUFFLE_RADIAL_FRAC * _w * _amp_mod * jitter * _band_r
        _ct, _st = np.cos(_th), np.sin(_th)
        edge_dx = _dr * _ct
        dy_edge = _dr * _st
        z_ruffle = depth * _R * _Z_RUFFLE_GAIN * _w_z * _amp_mod * jitter * _band_r  # 上/下起伏
    else:
        band = _band(o.u, 0.60, 1.0)  # 结构常数：叶缘位移的作用带
        side = np.where(o.u[None, :] >= 0.0, o.half_r[:, None], o.half_l[:, None])
        edge_dx = band[None, :] * side * (depth * wave[:, None] * jitter)

    # ---- 叶缘卷曲（revolute / involute 由类型给出基准方向，角度由参数微调）----
    base_curl = 0.0
    if mtype == "revolute":
        base_curl = -45.0      # 结构常数：反卷（边缘下卷，朝背面）
    elif mtype == "involute":
        base_curl = 45.0       # 结构常数：内卷（边缘上卷，朝正面）
    ang = float(m.margin_curl_angle_deg) + base_curl
    z_curl = np.zeros_like(o.X)
    dx_curl = np.zeros_like(o.X)
    dy_curl = None
    if abs(ang) > 1e-6 and getattr(o, "peltate", False):
        # ── 盾形叶（荷叶）：**环形卷边** ──────────────────────────────
        # 荷叶是辐射对称圆盘、叶柄在叶心 ⇒ 卷边不是"横向(u)卷"，而是沿**径向**：
        # 半径 ρ>0.72·R_e 的环带绕「0.72·R_e 的环向轴」上卷（同一个 margin_curl 角）。
        # 与花瓣/叶缘卷曲**同一语义**（角越大卷得越多），只是把轴从 u 改成 θ。
        Re = _rim_radius(o)
        rr = np.hypot(o.X, o.Y)
        _axis_rho = 0.72                     # 结构常数：卷曲轴距叶缘的比例（与 u 向卷曲一致）
        axis_r = _axis_rho * Re
        rho = rr / np.maximum(Re, _EPS)
        band = _smoothstep((rho - _axis_rho) / max(1.0 - _axis_rho, _EPS))
        phi = np.radians(ang) * band
        # r0 = 该点的**卷曲轴半径**：环带外才向外扩展；环带内 r0 = r（保持不动，
        # 否则内圈会被整体推到 0.72·R 处 ⇒ 叶片中心出现大洞，实测半径 129mm 空心）
        r0 = np.minimum(rr, axis_r)
        u_r = np.maximum(rr - axis_r, 0.0)
        r_new = r0 + u_r * np.cos(phi)
        th = np.arctan2(o.Y, o.X)
        dx_curl = (r_new - rr) * np.cos(th)
        dy_curl = (r_new - rr) * np.sin(th)
        z_curl = u_r * np.sin(phi)
    elif abs(ang) > 1e-6:
        # 卷曲 = 叶缘带绕「距边缘 0.72 处的轴」旋转（docs/20 §3.2：卷曲角）
        axis = np.sign(o.u)[None, :] * np.minimum(np.abs(o.u), 0.72)[None, :] * side  # 结构常数：卷曲轴距叶缘的比例
        r = o.X - axis
        phi = -np.radians(ang) * np.sign(o.u)[None, :]
        dx_curl = r * (np.cos(phi) - 1.0)
        z_curl = -r * np.sin(phi)

    z_curl = z_curl + z_ruffle
    return _MarginOut(edge_dx=edge_dx, dx_curl=dx_curl, z_curl=z_curl,
                      dy_curl=dy_curl, dy_edge=dy_edge)


# ============================================================
# 6 · 阶段 ③ · 叶脉场（docs/20 §4.1 阶段 3）
# ============================================================

def _veins(p: LeafParams, seed: int, o: _Outline) -> _VeinOut:
    """③ 叶脉场：venation → 脉线生成器；midrib_count / secondary_vein_count / angle →
    主脉与侧脉；reticulation_density → 细网脉；areoles_present → 网眼。

    叶脉**通常下凹**（docs/20 §3.3 注 1）：vein_bump_strength 表示脉纹的显著度，
    位移取负值（凹入叶面）；取 0 → 确认无脉纹起伏（脉只留在颜色层）。
    """
    v = p.venation
    model = LEAF_VENATION_MODELS.get(str(v.venation), "pinnate")
    L = o.length_mm
    ymid = _midline(o)

    n_mid = max(1, int(v.midrib_count))
    n_sec = max(0, int(v.secondary_vein_count))
    ang = np.radians(float(np.clip(v.secondary_vein_angle_deg, 1.0, 89.0)))

    segs: list[tuple[float, float, float, float]] = []

    if model == "radiate":
        # ══ 放射脉（actinodromous / radiate）—— 盾形叶（荷叶）的关键形态 ══
        # 植物学：叶柄着生于叶心，**主脉从着生点向叶缘放射**（不是一条中脉 + 侧脉）。
        # 数据驱动：放射条数 = 2×secondary_vein_count（≥6）；横向弧脉条数 = midrib_count + 1；
        # 出脉点 = 叶心（盾形）/ 中线着生点（非盾形）。
        i_att = int(np.argmin(np.abs(ymid)))
        cx = 0.0
        cy = float(ymid[i_att])
        P = _boundary_poly(o)
        n_prim = int(max(6, 2 * max(1, n_sec)))
        b_ang = np.arctan2(P[:, 1] - cy, P[:, 0] - cx)
        b_r = np.hypot(P[:, 0] - cx, P[:, 1] - cy)
        order = np.argsort(b_ang)
        b_ang, b_r = b_ang[order], b_r[order]
        a_unw = np.unwrap(b_ang)
        ph = float(_data_default("leaf.venation.radiate_phase_deg", 0.0) or 0.0)
        rays = []
        for k in range(n_prim):
            th = ph + 360.0 * k / n_prim
            a = np.radians(th)
            # 该方向的叶缘半径（环绕插值）
            Re = float(np.interp(np.unwrap(np.array([a]))[0], a_unw, b_r, period=2.0 * np.pi))
            r0 = 0.06 * Re                     # 结构常数：脉起点离叶心的最小距离（避免全挤在一点）
            rays.append((cx + r0 * np.cos(a), cy + r0 * np.sin(a),
                         cx + Re * np.cos(a), cy + Re * np.sin(a)))
        segs.extend(rays)
        # 横向弧脉：连接相邻放射脉（同心多边形，近似 arc）
        n_ring = int(max(1, n_mid + 1))
        for ri in range(1, n_ring + 1):
            f = ri / (n_ring + 1.0)
            ring = []
            for k in range(n_prim):
                x0, y0, x1, y1 = rays[k]
                ring.append((cx + f * (x1 - cx), cy + f * (y1 - cy)))
            for k in range(n_prim):
                xa, ya = ring[k]
                xb, yb = ring[(k + 1) % n_prim]
                segs.append((xa, ya, xb, yb))
    elif model != "invisible":
        # ---- 中脉（叶的运输骨架，docs/20 §3.3 注 2）----
        # 主脉从**着生点**（局部原点）起 —— 盾形叶的着生点在叶心
        i_att = int(np.argmin(np.abs(ymid)))
        t_att = float(o.t[i_att])
        segs.append((0.0, float(ymid[i_att]), 0.0, float(ymid[-1])))

        if model in ("pinnate", "craspedodromous", "arcuate",
                     "campylodromous", "brochidodromous", "triplinerved"):
            tips = []
            for side in (+1, -1):
                hs = o.half_r if side > 0 else o.half_l
                for i in range(n_sec):
                    t0 = t_att + (0.92 - t_att) * (i + 1) / (n_sec + 1)  # 结构常数：侧脉起点沿中脉的分布区间
                    y0 = float(np.interp(t0, o.t, ymid))
                    # 出脉角：侧脉与中脉的夹角 = secondary_vein_angle_deg → 求达缘点
                    # 直出脉（craspedodromous）：侧脉近**垂直**于中脉并直达叶缘
                    ang_i = ang
                    if model == "craspedodromous":
                        ang_i = float(np.clip(ang + np.radians(_CRASPE_ANGLE_OFFSET),
                                              np.radians(10.0), np.radians(88.0)))
                    t_end = t0
                    x_end = 0.0
                    for _ in range(3):
                        x_end = float(np.interp(t_end, o.t, hs))
                        t_end = min(0.985, t0 + (x_end / max(np.tan(ang_i), _EPS)) / L)
                    x_end = float(np.interp(t_end, o.t, hs))
                    y_end = y0 + (x_end / max(np.tan(ang_i), _EPS))
                    if model in ("arcuate", "campylodromous", "brochidodromous"):
                        bend = (0.45 if model == "campylodromous" else 0.22) * L * (1.0 - t0)  # 算法系数：弧形脉的前弯幅度
                        ctrl = (0.55 * x_end * side, y0 + 0.55 * (y_end - y0) + bend)  # 算法系数：弧形脉贝塞尔控制点
                        for a, b in zip(np.linspace(0.0, 1.0, 9),
                                        np.linspace(0.0, 1.0, 9)[1:]):
                            p0 = _bezier(ctrl, (0.0, y0), (x_end * side, y_end), a)
                            p1 = _bezier(ctrl, (0.0, y0), (x_end * side, y_end), b)
                            segs.append((p0[0], p0[1], p1[0], p1[1]))
                    else:
                        segs.append((0.0, y0, x_end * side, y_end))
                    tips.append((side, x_end, y_end))
            if model == "brochidodromous":
                # 侧脉末端相接成网（网状脉）
                for side in (+1, -1):
                    tt = [tp for tp in tips if tp[0] == side]
                    tt.sort(key=lambda z: z[2])
                    for a, b in zip(tt[:-1], tt[1:]):
                        segs.append((a[1], a[2], b[1], b[2]))
            if model == "triplinerved":
                for side in (+1, -1):
                    x_end = float(np.interp(0.55, o.t, o.half_r if side > 0 else o.half_l))  # 结构常数：三出脉侧脉的达缘高度
                    segs.append((0.0, float(ymid[0]),
                                 x_end * side * 0.85,  # 结构常数：三出脉侧脉的横向端点比例
                                 float(ymid[0]) + 0.75 * L * 0.55))  # 结构常数：三出脉侧脉的达缘高度

        elif model == "palmate":
            spread = np.radians(70.0)     # 结构常数：掌状脉的展开角
            # 掌状脉至少 3 条主脉自基部放射（植物学下限，否则退化成单中脉）
            n_main = max(n_mid, 3)
            for i in range(n_main):
                frac = 0.0 if n_main == 1 else (i / (n_main - 1.0)) * 2.0 - 1.0
                phi = frac * spread
                if abs(phi) < 1e-6:
                    segs.append((0.0, float(ymid[0]), 0.0, float(ymid[-1])))
                    continue
                t_end = 0.30 + 0.55 * (1.0 - abs(frac))  # 结构常数：掌状主脉的达缘高度分布
                x_end = float(np.interp(t_end, o.t, o.half_r))
                y_end = float(np.interp(t_end, o.t, ymid))
                segs.append((0.0, float(ymid[0]), x_end * np.sign(phi), y_end))

        elif model == "parallel":
            # 平行脉至少 2 条（植物学下限，否则退化成单中脉）
            n_main = max(n_mid, 2)
            for i in range(n_main):
                frac = 0.0 if n_main == 1 else (i / (n_main - 1.0)) * 2.0 - 1.0
                x0 = frac * o.half_max_mm * 0.85  # 结构常数：平行脉的横向分布范围
                for a, b in zip(np.linspace(0.0, 1.0, 9), np.linspace(0.0, 1.0, 9)[1:]):
                    xa = x0 * (1.0 - 0.30 * a)  # 结构常数：平行脉向先端的收敛
                    xb = x0 * (1.0 - 0.30 * b)  # 结构常数：平行脉向先端的收敛
                    ya = float(np.interp(a, o.t, ymid))
                    yb = float(np.interp(b, o.t, ymid))
                    segs.append((xa, ya, xb, yb))

        elif model == "dichotomous":
            def branch(x0, y0, phi, length, depth):
                x1 = x0 + np.sin(phi) * length
                y1 = y0 + np.cos(phi) * length
                segs.append((x0, y0, x1, y1))
                if depth <= 0:
                    return
                for d in (+1, -1):
                    branch(x1, y1, phi + d * np.radians(22.0), length * 0.6, depth - 1)
            for side in (+1, -1):
                branch(0.0, float(ymid[0]), side * np.radians(28.0), 0.42 * L, 2)

    # ---- 脉强度场（线段距离场 → 连续曲线）----
    w_mm = max(float(v.vein_width) * L, 1e-4)
    px = o.X.ravel()
    py = o.Y.ravel()
    if segs:
        d = _seg_dist(px, py, np.asarray(segs, dtype=np.float64))
        intensity = np.clip(1.0 - (d - 0.5 * w_mm) / max(0.5 * w_mm, _EPS), 0.0, 1.0)
    else:
        intensity = np.zeros_like(px)

    # ---- 细网脉（reticulation_density）----
    retic = float(np.clip(v.reticulation_density, 0.0, 1.0))
    if retic > 0.0 and segs:
        rng = sub_rng(seed, "leaf.venation.reticulation")
        extra = []
        n_extra = int(retic * 60)          # 结构常数：网脉段数上限系数
        for _ in range(n_extra):
            ta = float(rng.uniform(0.05, 0.95))
            tb = float(np.clip(ta + rng.uniform(-0.12, 0.12), 0.02, 0.98))
            xa = float(rng.uniform(-1.0, 1.0)) * float(np.interp(ta, o.t, o.half_r))
            xb = float(rng.uniform(-1.0, 1.0)) * float(np.interp(tb, o.t, o.half_r))
            extra.append((xa, float(np.interp(ta, o.t, ymid)),
                          xb, float(np.interp(tb, o.t, ymid))))
        d2 = _seg_dist(px, py, np.asarray(extra, dtype=np.float64))
        net = np.clip(1.0 - (d2 - 0.5 * w_mm) / max(0.5 * w_mm, _EPS), 0.0, 1.0)
        intensity = np.maximum(intensity, net * retic * 0.6)  # 算法系数：细网脉混入主脉的强度

    # ---- 网眼（小室）：脉交点处的小孔（areoles_present）----
    areole = np.zeros_like(px)
    if bool(v.areoles_present) and segs:
        arr = np.asarray(segs, dtype=np.float64).reshape(-1, 2, 2)
        mids = 0.5 * (arr[:, 0, :] + arr[:, 1, :])
        dm = _seg_dist(px, py, np.concatenate([mids, mids], axis=1))
        areole = np.clip(1.0 - dm / max(w_mm * 1.5, _EPS), 0.0, 1.0)

    # ---- 脉纹起伏（叶脉下凹 → 负位移）----
    bump = float(np.clip(v.vein_bump_strength, 0.0, 1.0))
    # 脉沟深度 ∝ 叶片局部厚度（docs/20 §3.3；与生长场的 vein_groove_ratio 同理）
    thick_mm = float(p.leaf_thickness) * L
    z_bump = -bump * thick_mm * _VEIN_GROOVE_RATIO * intensity

    return _VeinOut(intensity=intensity.reshape(o.X.shape),
                    z_bump=z_bump.reshape(o.X.shape),
                    areole=areole.reshape(o.X.shape))


def _midline(o: _Outline) -> np.ndarray:
    """中线（u=0）的 y 坐标序列 —— 脉线起点都挂在中线上。"""
    i0 = int(np.searchsorted(o.u, 0.0)) - 1
    i1 = min(i0 + 1, len(o.u) - 1)
    return 0.5 * (o.Y[:, i0] + o.Y[:, i1])


def _bezier(ctrl, p0, p1, t: float):
    """二次贝塞尔（弧形脉用）。"""
    a = 1.0 - t
    return (a * a * p0[0] + 2 * a * t * ctrl[0] + t * t * p1[0],
            a * a * p0[1] + 2 * a * t * ctrl[1] + t * t * p1[1])


def _seg_dist(px: np.ndarray, py: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """点到线段集合的最小距离（线段距离场 → 连续、无断裂）。

    segs 形状 (n,4)：每行 [x0, y0, x1, y1]。
    """
    if len(segs) == 0:
        return np.full(len(px), np.inf)
    segs = np.asarray(segs, dtype=np.float64).reshape(-1, 2, 2)
    ax = segs[:, 0, 0][:, None]
    ay = segs[:, 0, 1][:, None]
    bx = segs[:, 1, 0][:, None]
    by = segs[:, 1, 1][:, None]
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    tt = np.clip(((px[None, :] - ax) * vx + (py[None, :] - ay) * vy)
                 / np.maximum(l2, _EPS), 0.0, 1.0)
    cx = ax + tt * vx
    cy = ay + tt * vy
    d = np.hypot(px[None, :] - cx, py[None, :] - cy)
    return d.min(axis=0)


# ============================================================
# 7 · 阶段 ④ · 叶面起伏（docs/20 §4.1 阶段 4）
# ============================================================

def _surface(p: LeafParams, seed: int, o: _Outline, vn: _VeinOut) -> _SurfaceOut:
    """④ 叶面起伏：leaf_surface（rugose 皱缩 / plicate 折叠 / glaucous 白粉 / punctate 腺点）
    + surface_quality（wrinkled 皱质）→ 宏观起伏场 + 白粉层 + 腺点。

    宏观起伏的幅度与频率取自 surface.micro_noise_*（docs/20 §3.4：皱褶由
    micro_noise_amplitude / frequency 表达）。
    """
    s = p.surface
    amp = float(np.clip(s.micro_noise_amplitude, 0.0, 1.0))
    freq = max(1.0, float(s.micro_noise_frequency))
    kind = str(s.leaf_surface)
    qual = str(s.surface_quality)

    z_off = np.zeros_like(o.X)
    bloom = np.zeros_like(o.X)
    puncta = np.zeros_like(o.X)

    if amp > 0.0:
        if kind == "rugose" or qual == "wrinkled":
            # 皱缩：叶肉在脉间隆起（低频起伏）
            n = noise2d(o.X.shape, min(freq * 0.25, max(o.X.shape) / 4.0),  # 结构常数：宏观起伏频率 = 微观频率 × ¼，且不超过网格可分辨上限
                        derive_seed(seed, "leaf.surface.rugose"))
            z_off = z_off + (n.astype(np.float64) - 0.5) * 2.0 * amp * o.length_mm * 0.01  # 算法系数：宏观起伏幅度 / 叶长
        if kind == "plicate":
            # 折叠状褶：沿长轴的规则褶
            n_pleat = float(np.clip(p.venation.secondary_vein_count, 2, 12))
            prof = np.cos(np.pi * n_pleat * o.u)[None, :] * np.clip(1.0 - o.t[:, None], 0.0, 1.0)
            z_off = z_off + prof * amp * o.length_mm * 0.01  # 算法系数：折叠褶幅度 / 叶长

    # 宏观起伏的收敛：
    #   ① 叶基 / 叶尖两端（着生点与尖端 → 起伏消失）
    #   ② 轮廓陡峭处（基部裂片的下垂段）：那里叶面近乎垂直，起伏会造成法线翻面
    if amp > 0.0:
        rel = np.abs(np.gradient(o.half_r)) / max(o.half_max_mm, _EPS)
        fade = 1.0 / (1.0 + (rel / _ENV_STEEP_FADE) ** 2)   # 结构常数：陡峭段的起伏收敛系数
        z_off = z_off * (np.sin(np.pi * o.t)[:, None] * fade[:, None])

    if kind == "glaucous":
        # 白粉层：成片的白粉（低频斑块）
        n = noise2d(o.X.shape, 6.0, derive_seed(seed, "leaf.surface.glaucous"))  # 结构常数：白粉斑块的空间频率
        bloom = _smoothstep((n.astype(np.float64) - 0.35) / 0.4)  # 算法系数：白粉层的阈值与过渡带

    if kind == "punctate":
        # 透明腺点：散布的小圆点
        rng = sub_rng(seed, "leaf.surface.punctate")
        for _ in range(int(24)):       # 结构常数：腺点数量上限
            ta = float(rng.uniform(0.05, 0.95))
            tb = float(rng.uniform(-1.0, 1.0))
            x0 = tb * float(np.interp(ta, o.t, o.half_r))
            r = float(rng.uniform(0.01, 0.03)) * o.length_mm
            d = np.hypot(o.X - x0, o.Y - float(np.interp(ta, o.t, _midline(o))))
            puncta = np.maximum(puncta, np.clip(1.0 - d / max(r, _EPS), 0.0, 1.0))

    return _SurfaceOut(z_off=z_off, bloom=bloom, puncta=puncta)


# ============================================================
# 8 · 阶段 ⑤ · 色彩层（docs/20 §4.1 阶段 5）
# ============================================================

def _color(p: LeafParams, seed: int, o: _Outline, vn: _VeinOut,
           sf: _SurfaceOut, mc: _MicroOut) -> _ColorOut:
    """⑤ 色彩层：base_* / apex_* + gradient_strength → 长轴梯度；
    base_blotch_strength → 叶基色晕；variation_noise_strength → 色斑驳；
    venation.vein_color_delta / vein_opacity → 脉色层；
    leaf_surface（glaucous / punctate）→ 白粉与腺点。
    """
    from ..morph.pigment import hsl_to_rgb, srgb_to_linear

    c = p.color
    g = float(np.clip(c.gradient_strength, 0.0, 1.0))
    t = o.t[:, None]
    tt = np.broadcast_to(t, o.X.shape)

    # ---- 沿长轴的 HSL 梯度（基部 → 先端）----
    h0, h1 = float(c.base_hue), float(c.apex_hue)
    dh = (h1 - h0 + 180.0) % 360.0 - 180.0  # 数学常数：色相走最短弧
    hue = (h0 + dh * g * tt) % 360.0
    sat = c.base_saturation + (c.apex_saturation - c.base_saturation) * g * tt
    lit = c.base_lightness + (c.apex_lightness - c.base_lightness) * g * tt

    # ---- 脉色：同色系、明度偏移 vein_color_delta ----
    vdelta = float(np.clip(p.venation.vein_color_delta, 0.0, 1.0))
    lit_vein = np.clip(lit + vdelta, 0.0, 1.0)
    base_lin = srgb_to_linear(hsl_to_rgb(hue, sat, lit))
    vein_lin = srgb_to_linear(hsl_to_rgb(hue, sat, lit_vein))

    a = vn.intensity * float(np.clip(p.venation.vein_opacity, 0.0, 1.0))
    col = base_lin * (1.0 - a[..., None]) + vein_lin * a[..., None]

    # ---- 叶基色晕（base_blotch_strength）----
    blot = float(np.clip(c.base_blotch_strength, 0.0, 1.0))
    if blot > 0.0:
        n = noise2d(o.X.shape, 5.0, derive_seed(seed, "leaf.color.base_blotch"))  # 结构常数：色晕斑块的空间频率
        zone = np.clip(1.0 - tt / 0.35, 0.0, 1.0)
        col = col * (1.0 - blot * zone * (n.astype(np.float64)))[..., None]

    # ---- 色斑驳（variation_noise_strength）----
    var = float(np.clip(c.variation_noise_strength, 0.0, 1.0))
    if var > 0.0:
        n = noise2d(o.X.shape, 3.0, derive_seed(seed, "leaf.color.variation"))
        col = col * (1.0 + var * (n.astype(np.float64) - 0.5) * 2.0)[..., None]

    # ---- 白粉层（glaucous）----
    if sf.bloom.size:
        col = col * (1.0 - 0.35 * sf.bloom)[..., None] + 0.35 * sf.bloom[..., None]  # 算法系数：白粉层与叶面的混合权重（LeafParams 无对应字段）

    # ---- 腺点（punctate）----
    if sf.puncta.size and float(sf.puncta.max()) > 0.0:
        col = col * (1.0 - 0.25 * sf.puncta)[..., None]  # 算法系数：腺点的压暗权重（LeafParams 无对应字段）

    # ---- 毛被：被毛叶面略提亮（毛端散射）----
    if mc.hair.size and float(mc.hair.max()) > 0.0:
        col = col * (1.0 + 0.12 * mc.hair)[..., None]  # 算法系数：毛端散射的提亮权重（LeafParams 无对应字段）

    return _ColorOut(albedo=np.clip(col, 0.0, 1.0))


# ============================================================
# 9 · 阶段 ⑥ · 微观（docs/20 §4.1 阶段 6）
# ============================================================

def _micro(p: LeafParams, seed: int, o: _Outline, vn: _VeinOut,
           sf: _SurfaceOut) -> _MicroOut:
    """⑥ 微观：毛层（pubescence_density = 0 → 确认无毛，整个毛层跳过）+ 微噪声法线
    + 表皮细胞形态（epidermal_cell）。

    毛的形态系数（密度/长度倍率、style）取自 schemas/enums/trichome_type.json 的
    algorithm 参数；表皮细胞取自 schemas/enums/epidermal_cell.json。
    """
    s = p.surface
    dens = float(np.clip(s.pubescence_density, 0.0, 1.0))
    length = float(np.clip(s.pubescence_length, 0.0, 1.0))
    tri = _enum_params("trichome_type", str(s.trichome_type), "none")
    style = str(tri.get("style", "none"))
    if style == "none":
        # trichome_type 未指定毛型时，用叶面形态声明的毛被类型（叶面的毛被描述）
        style = LEAF_SURFACE_HAIR_STYLE.get(str(s.leaf_surface), "none")

    hair = np.zeros_like(o.X)
    z_off = np.zeros_like(o.X)
    height = np.zeros_like(o.X)
    rough_add = np.zeros_like(o.X)
    normal_scale = 0.0
    hair_tilt = 0.0

    # ---- 毛层（强度语义：密度 0 或 type=none/glabrous → 无毛）----
    if dens > 0.0 and style != "none":
        dscale = float(tri.get("density_scale", 1.0))
        lscale = float(tri.get("length_scale", 1.0))
        if str(tri.get("style", "none")) == "none":
            # 毛型来自叶面形态 → 密度/长度倍率也取该毛型的
            sc = LEAF_SURFACE_HAIR_SCALE.get(str(s.leaf_surface))
            if sc is not None:
                dscale, lscale = float(sc[0]), float(sc[1])
        st = TRICHOME_STYLE.get(style, TRICHOME_STYLE["simple"])
        rng = sub_rng(seed, "leaf.micro.trichome")
        r = rng.random(o.X.shape)
        # 覆盖率 = 密度 × 类型密度倍率；星状/毡毛更密
        cover = float(np.clip(dens * dscale, 0.0, 1.0))
        hair = (r < cover).astype(np.float64)
        # 毛长影响法线扰动与粗糙度；毛型（style）给出各自的特征倍率
        rough_add = rough_add + hair * length * lscale * 0.35  # 算法系数：毛层对粗糙度的增量权重
        normal_scale = max(normal_scale, length * lscale * float(st["amp"]))
        hair_tilt = float(st["tilt"])

    # ---- 微噪声（微观凹凸 + 法线）----
    amp = float(np.clip(s.micro_noise_amplitude, 0.0, 1.0))
    freq = max(1.0, float(s.micro_noise_frequency))
    if amp > 0.0:
        res = min(freq, max(o.X.shape) / 4.0)     # 结构常数：网格可分辨的频率上限
        n = noise2d(o.X.shape, res, derive_seed(seed, "leaf.micro.noise"))
        # 微噪声落在法线层（docs/20 §5.2：微观凹凸 → Normal），不做几何位移
        height = height + (n.astype(np.float64) - 0.5) * 2.0 * amp * o.length_mm * 0.002  # 算法系数：微起伏幅度 / 叶长
        normal_scale = max(normal_scale, amp)

    # ---- 表皮细胞形态（epidermal_cell）----
    # 词表 schemas/enums/epidermal_cell.json 只有 conical / flat_striated / smooth /
    # trichome 四个值；数据层缺省写的 'papillose'（乳突状）按同义词映射到 conical，
    # 不走「回退到缺省值」那条路（docs/00 §4.3）。
    cell_code = EPIDERMAL_CELL_ALIAS.get(str(s.epidermal_cell), str(s.epidermal_cell))
    cell = _enum_params("epidermal_cell", cell_code, "smooth")
    cell_kind = str(cell.get("cell", "smooth"))
    amp_scale = float(cell.get("amp_scale", 0.0))
    freq_scale = float(cell.get("freq_scale", 0.0))
    if cell_kind != "smooth" and amp_scale > 0.0:
        res = min(max(8.0, freq * freq_scale), max(o.X.shape) / 4.0)  # 结构常数：表皮细胞噪声频率下限 / 网格可分辨上限
        n = noise2d(o.X.shape, res, derive_seed(seed, "leaf.micro.epidermal"))
        if cell_kind == "conical":
            # 锥形表皮细胞：点阵状小凸起
            uu = o.u[None, :] * max(o.X.shape[1] / 8.0, 1.0)  # 结构常数：锥形表皮细胞的点阵密度
            vv = o.t[:, None] * max(o.X.shape[0] / 8.0, 1.0)  # 结构常数：锥形表皮细胞的点阵密度
            dots = np.cos(np.pi * uu) * np.cos(np.pi * vv)
            z_off = z_off + dots * amp_scale * o.length_mm * 0.001  # 算法系数：表皮细胞起伏幅度 / 叶长
            height = height + dots * amp_scale * o.length_mm * 0.001  # 算法系数：表皮细胞起伏幅度 / 叶长
        else:
            z_off = z_off + (n.astype(np.float64) - 0.5) * 2.0 * amp_scale * o.length_mm * 0.001  # 算法系数：表皮细胞起伏幅度 / 叶长
            height = height + (n.astype(np.float64) - 0.5) * 2.0 * amp_scale * o.length_mm * 0.001  # 算法系数：表皮细胞起伏幅度 / 叶长
        normal_scale = max(normal_scale, amp_scale)

    return _MicroOut(z_off=z_off, height=height, hair=hair, rough_add=rough_add,
                     normal_scale=normal_scale, hair_tilt=hair_tilt)


# ============================================================
# 10 · 阶段 ⑦ · 材质（docs/20 §4.1 阶段 7）
# ============================================================

def _material(p: LeafParams, o: _Outline, vn: _VeinOut,
              mc: _MicroOut) -> _MaterialOut:
    """⑦ 材质：roughness / gloss_strength / clearcoat / sss_strength / translucency /
    normal_strength / velvet_sheen / anisotropy → 顶点材质通道。

    surface_quality 的材质预设（schemas/enums/surface_quality.json 的
    material_preset 参数）与档案值取均值，二者都有效。
    """
    m = p.material
    preset = _enum_params("surface_quality", str(p.surface.surface_quality), "smooth")
    pre_rough = float(preset.get("roughness", 0.5))
    pre_coat = float(preset.get("clearcoat", 0.0))
    pre_sss = float(preset.get("sss", 0.0))
    pre_sheen = float(preset.get("sheen", 0.0))
    rough = float(np.clip(0.5 * (float(m.roughness) + pre_rough), 0.02, 1.0))

    # 预设的角质层/体散射/绒光与档案值合成（surface_quality 是**材质阶段**参数，
    # 它的差异落在材质通道上 —— 几何不变是设计如此，docs/20 §3.4/§3.7）
    spec = float(np.clip(float(m.gloss_strength) + 0.5 * (float(m.clearcoat) + pre_coat), 0.0, 1.0))
    trans = float(np.clip(0.5 * float(m.translucency)
                          + 0.5 * (float(m.sss_strength) + pre_sss), 0.0, 1.0))
    sheen = float(np.clip(float(m.velvet_sheen) + pre_sheen, 0.0, 1.0))
    sss = float(np.clip(float(m.sss_strength) + pre_sss, 0.0, 1.0))
    return _MaterialOut(roughness=rough, spec=spec, trans=trans, sheen=sheen, sss=sss)


# ============================================================
# 11 · 组装：七阶段 → OrganMesh
# ============================================================

def _assemble(p: LeafParams, seed: int,
              nu: int | None = None, nv: int | None = None) -> OrganMesh:
    """把七阶段产物装成一个 OrganMesh（顶点通道齐全：C-12-14）。"""
    o = _outline(p, seed, nu=nu, nv=nv)
    mg = _margin(p, seed, o)
    vn = _veins(p, seed, o)
    sf = _surface(p, seed, o, vn)
    mc = _micro(p, seed, o, vn, sf)
    mt = _material(p, o, vn, mc)
    cl = _color(p, seed, o, vn, sf, mc)

    # ---- 位置 ----
    X = o.X + mg.edge_dx + mg.dx_curl
    Y = o.Y
    if mg.dy_curl is not None:
        Y = Y + mg.dy_curl
    if mg.dy_edge is not None:
        Y = Y + mg.dy_edge
    Z = o.z_mid + vn.z_bump + sf.z_off + mc.z_off + mg.z_curl
    nv, nu = o.X.shape
    pos = np.stack([X, Y, Z], -1).reshape(-1, 3)

    # ---- 法线（由最终位置求，+Z 为叶正面）----
    P = pos.reshape(nv, nu, 3)
    if bool(getattr(o, "polar", False)):
        # 极坐标拓扑的环向接缝：末列与首列是同一位置（θ=±π），但 np.gradient 在边界
        # 只做单侧差分 ⇒ 末列法线与首列差最大 0.42、相邻列夹角到 56° ⇒ 俯视图上
        # 沿接缝（一条半径）出现**高亮条纹**。这里把网格按环向 wrap 扩两列再差分。
        _Pw = np.concatenate([P[:, -2:], P, P[:, :2]], axis=1)
        _du = np.gradient(_Pw, axis=1)[:, 2:-2]
        _dv = np.gradient(_Pw, axis=0)[:, 2:-2]
        dPdu, dPdv = _du, _dv
    else:
        dPdu = np.gradient(P, axis=1)
        dPdv = np.gradient(P, axis=0)
    nrm = np.cross(dPdu, dPdv)
    nl = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = nrm / np.maximum(nl, 1e-12)
    # 全局定向：叶正面（+Z）朝上。
    # 用**整体均值**判断而不是逐点翻转 —— 叶尖是锥面（法线近乎水平），
    # 逐点按 n_z<0 翻转会破坏锥面法线的正确指向。
    if float(nrm[..., 2].mean()) < 0.0:
        nrm = -nrm
    # 叶尖 / 叶基收口处整行顶点重合 → 梯度法线退化，改用邻行法线
    nrm[0] = nrm[1]
    nrm[-1] = nrm[-2]
    if bool(getattr(o, "polar", False)):
        # 环向接缝：同一位置的顶点必须法线一致（否则着色在接缝上出现折线）
        nrm[:, -1] = nrm[:, 0]
        # 接缝两侧列（首列/次末列）法线做一次环向平滑，消除单侧差分残留
        nrm[:, 0] = 0.5 * (nrm[:, 0] + nrm[:, 1])
        nrm[:, -1] = nrm[:, 0]
        nrm[:, -2] = 0.5 * (nrm[:, -2] + nrm[:, -3])

    # ---- 微观法线（总控 = material.normal_strength，docs/20 §3.7）----
    ns = float(np.clip(p.material.normal_strength, 0.0, 2.0))
    if ns > 0.0:
        # 高度场的梯度 → 切向偏转
        tu = dPdu / np.maximum(np.linalg.norm(dPdu, axis=-1, keepdims=True), 1e-12)
        tv = dPdv / np.maximum(np.linalg.norm(dPdv, axis=-1, keepdims=True), 1e-12)
        du = np.linalg.norm(dPdu, axis=-1)
        dv = np.linalg.norm(dPdv, axis=-1)
        dhdu = np.gradient(mc.height, axis=1) / np.maximum(du, 1e-9)
        dhdv = np.gradient(mc.height, axis=0) / np.maximum(dv, 1e-9)
        # 叶尖 / 叶基收口行的切向量退化 → 该处不做法线扰动
        ok = ((du > 1e-6) & (dv > 1e-6))[..., None]
        # 坡度限幅：法线偏转不超过 _ENV_MAX_SLOPE（结构常数），
        # 否则叶基陡峭段会因高差梯度过大而翻面
        gtu = np.clip(dhdu, -_ENV_MAX_SLOPE, _ENV_MAX_SLOPE)
        gtv = np.clip(dhdv, -_ENV_MAX_SLOPE, _ENV_MAX_SLOPE)
        nrm = nrm - ns * np.where(ok, gtu[..., None] * tu + gtv[..., None] * tv, 0.0)
        # 毛层：细小的切向偏转
        if float(mc.hair.max()) > 0.0:
            rng = sub_rng(seed, "leaf.micro.hair_normal")
            jitter = rng.normal(0.0, 1.0, (nv, nu, 3))
            jitter -= nrm * np.sum(jitter * nrm, axis=-1, keepdims=True)   # 投影到切平面
            # 毛型特征：直立的毛（tilt 小）偏转更强，伏倒的毛（tilt 大）更贴伏叶面
            amp = mc.hair * mc.normal_scale * ns * 0.25 * (1.0 - 0.6 * mc.hair_tilt)  # 算法系数：毛层法线扰动权重
            nrm = nrm + jitter * amp[..., None]
        nl = np.linalg.norm(nrm, axis=-1, keepdims=True)
        nrm = nrm / np.maximum(nl, 1e-12)

    # ---- 粗糙度：材质基值 + 微观增量 + 各向异性（沿脉走向）----
    rough = np.full(nv * nu, mt.roughness, dtype=np.float64)
    rough = rough + mc.rough_add.reshape(-1)
    aniso = float(np.clip(p.material.anisotropy, 0.0, 1.0))
    if aniso > 0.0:
        rough = rough * (1.0 - aniso * 0.4 * vn.intensity.reshape(-1))  # 算法系数：各向异性对粗糙度的调制
    rough = np.clip(rough, 0.02, 1.0)

    # ---- 透光 / 绒光 / 高光 ----
    # 透光与色素量相关：叶色越深（色素越多）→ 透光越弱（docs/20 §3.7）
    pig = 0.5 + 0.5 * float(np.clip(p.color.base_lightness, 0.0, 1.0))
    trans = np.full(nv * nu, mt.trans * pig, dtype=np.float64)
    sheen = np.full(nv * nu, mt.sheen + 0.5 * float(mc.hair.max()), dtype=np.float64)
    spec = np.full(nv * nu, mt.spec, dtype=np.float64)

    tint = cl.albedo.reshape(-1, 3)
    thickness = o.thickness.reshape(-1)

    # ---- 剔除退化面（叶尖 / 叶基收口处顶点重合 → 零面积三角形）----
    faces = o.faces
    tri = pos[faces]
    area = 0.5 * np.linalg.norm(
        np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    good = area > 1e-9
    faces = faces[good]

    mesh = OrganMesh(pos, faces, nrm.reshape(-1, 3), cl.albedo.reshape(-1, 3),
                     rough=rough.astype(np.float32),
                     trans=trans.astype(np.float32),
                     sheen=sheen.astype(np.float32),
                     spec=spec.astype(np.float32),
                     tint=tint.astype(np.float32),
                     thickness=thickness.astype(np.float32),
                     kind="lamina")
    mesh.n_verts = len(pos)
    mesh.n_faces = len(faces)
    mesh.is_peltate = bool(getattr(o, "peltate", False))   # 供装配阶段选「径向/长轴」拱垂
    return mesh


# ============================================================
# 12 · 复叶（lamina_type）与公开入口
# ============================================================


def _cup_radial(mesh, total_deg: float):
    """盾形叶的**径向**拱垂：以叶心为轴，沿半径把叶片弯成漏斗/伞面。

    与 `_arch_lamina` 同一语义（正角 = 叶缘相对叶心向上翘），只是把弯曲轴
    从「横向 X 轴、沿 +Y」改为「环向轴、沿半径 r」（荷叶/莲叶的伞面形态）。

    几何：曲率 κ = θ_total / R_max；半径 r 处转角 φ = κ·r，
    径向坐标 ρ = sin φ / κ（弧长守恒），高度 z = ±(1 − cos φ)/κ。
    """
    th = float(total_deg)
    if abs(th) < 1e-9:
        return mesh
    P = np.asarray(mesh.positions, np.float64).reshape(-1, 3).copy()
    r = np.hypot(P[:, 0], P[:, 1])
    rmax = float(r.max()) if r.size else 0.0
    if rmax < 1e-9:
        return mesh
    kappa = abs(np.radians(th)) / rmax
    phi = kappa * r
    rho = np.sin(phi) / kappa
    z = (1.0 - np.cos(phi)) / kappa * (1.0 if th >= 0.0 else -1.0)
    scale = np.where(r > 1e-12, rho / np.maximum(r, 1e-12), 1.0)
    P[:, 0] *= scale
    P[:, 1] *= scale
    P[:, 2] += z
    mesh.positions = P.astype(mesh.positions.dtype)
    return mesh


def _rot_z(deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _rot_x(deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _arch_lamina(mesh, total_deg, exp=None):
    """沿叶长方向做**整体拱垂**（下垂）。0 = 平直。

    为什么需要（2026-11-03 做肾蕨时暴露）：
        叶片之前永远是平直的一块 —— 而蕨叶/棕榈叶/禾草叶的核心形态就是**拱垂**，
        尖端下垂。没有这个参数，蕨类只能做成一堆平板。

    做法：把叶片当作沿 +Y 的梁，按累计转角 φ(t)=A·t^exp 弯成圆弧，
    再用弧长把每个顶点（含法线）搬到弯曲后的局部标架里。
    """
    A = float(total_deg)
    if abs(A) < 1e-6 or mesh.n_verts == 0:
        return mesh
    if exp is None:
        exp = float(_data_default("leaf.coef.curvature_exp"))
    P = np.asarray(mesh.positions, np.float64)
    N = np.asarray(mesh.normals, np.float64)
    y = P[:, 1]
    L = float(y.max())
    if L <= 1e-9:
        return mesh
    t = np.clip(y / L, 0.0, 1.0)
    # 中心线数值积分（Y-Z 平面）
    n_tab = 257
    ts = np.linspace(0.0, 1.0, n_tab)
    ph = np.deg2rad(A) * np.power(ts, exp)
    seg = L / (n_tab - 1)
    cy = np.r_[0.0, np.cumsum(np.cos(ph[:-1]) * seg)]
    cz = np.r_[0.0, np.cumsum(np.sin(ph[:-1]) * seg)]
    # 采样
    s = t * (n_tab - 1)
    i0 = np.clip(s.astype(np.int64), 0, n_tab - 2)
    fr = s - i0
    CY = cy[i0] + (cy[i0 + 1] - cy[i0]) * fr
    CZ = cz[i0] + (cz[i0 + 1] - cz[i0]) * fr
    PH = ph[i0] + (ph[i0 + 1] - ph[i0]) * fr
    cph, sph = np.cos(PH), np.sin(PH)
    x = P[:, 0]; z = P[:, 2]
    newP = np.stack([x,
                     CY - z * sph,
                     CZ + z * cph], axis=1)
    # 法线绕 X 轴转同一角度
    newN = np.stack([N[:, 0],
                     N[:, 1] * cph - N[:, 2] * sph,
                     N[:, 1] * sph + N[:, 2] * cph], axis=1)
    mesh.positions = newP
    mesh.normals = newN.astype(np.float32)
    return mesh



def _curl_tip(mesh, p: LeafParams):
    """叶尖**卷尺式卷曲**（复用花瓣 curl 能力，2026-11-07）。

    参数（`leaf.assembly`，数据层）：
      curl_radius_ratio  卷曲半径 / 叶长（0=关）
      curl_turns         圈数（符号=卷向：正=向正面 +Z 卷，负=向背面 −Z 翻）
      curl_start_ratio   起卷位置（叶长占比）
      curl_gap_ratio     圈间净间隙 / 叶厚（防止紧卷自穿）
    做法与 `_arch_lamina` 一致（中心线数值积分 + 逐顶点局部标架），
    只把「拱垂角沿全长增长」换成「从 start 起卷到固定半径的圆弧」。
    """
    asm = getattr(p, "assembly", None)
    if asm is None:
        return mesh
    if bool(getattr(mesh, "is_peltate", False)) or str(getattr(p, "base", "")) == "peltate":
        return mesh   # 盾形叶是圆盘：叶尖方向不成立（环向卷边另走 margin_curl）
    ratio = float(getattr(asm, "curl_radius_ratio", 0.0) or 0.0)
    turns = float(getattr(asm, "curl_turns", 0.0) or 0.0)
    if abs(turns) < 1e-6 or ratio <= 1e-9 or mesh.n_verts == 0:
        return mesh
    P = np.asarray(mesh.positions, np.float64)
    N = np.asarray(mesh.normals, np.float64)
    y = P[:, 1]
    L = float(y.max() - y.min())
    if L <= 1e-9:
        return mesh
    start = float(np.clip(getattr(asm, "curl_start_ratio", 0.35), 0.0, 0.9))
    gap = float(np.clip(getattr(asm, "curl_gap_ratio", 0.3), 0.0, 1.0))
    t_mm = max(float(p.leaf_thickness) * float(p.ref_length_mm), 1e-4)
    # 卷曲半径：档案值；紧卷时用「叶厚×(1+gap)」抬到不自穿的下限（同花瓣螺距思想）
    R = max(ratio * L, 1.5 * t_mm * (1.0 + gap))   # 结构常数：紧卷半径下限（1.5×叶厚）
    # 可用弧长 → 圈数上限；起卷过渡在数据层系数里
    avail = max(L * (1.0 - start), 1e-6)
    entry_k = float(_data_default("leaf.coef.curl_entry_ratio"))
    cap = float(_data_default("leaf.coef.curl_capacity"))
    n_eff = min(abs(turns), max(avail * cap / (2.0 * np.pi * R), 0.0))
    if n_eff < 1e-4:
        return mesh
    total = np.deg2rad(360.0) * n_eff          # 总转角
    sign = 1.0 if turns >= 0.0 else -1.0
    # 沿 t 的累计转角：start 之前 0；之后 smoothstep 过渡到 total
    n_tab = 257
    ts = np.linspace(0.0, 1.0, n_tab)
    u = np.clip((ts - start) / max(1.0 - start, 1e-9), 0.0, 1.0)
    ramp = u * u * (3.0 - 2.0 * u)            # smoothstep：起卷处无折角
    _entry = np.clip(u / max(entry_k, 1e-6), 0.0, 1.0)
    _entry = _entry * _entry * (3.0 - 2.0 * _entry)
    ph = sign * total * ramp * _entry
    seg = L / (n_tab - 1)
    cy = np.r_[0.0, np.cumsum(np.cos(ph[:-1]) * seg)]
    cz = np.r_[0.0, np.cumsum(np.sin(ph[:-1]) * seg)]
    t = np.clip((y - y.min()) / L, 0.0, 1.0)
    s = t * (n_tab - 1)
    i0 = np.clip(s.astype(np.int64), 0, n_tab - 2)
    fr = s - i0
    CY = cy[i0] + (cy[i0 + 1] - cy[i0]) * fr
    CZ = cz[i0] + (cz[i0 + 1] - cz[i0]) * fr
    PH = ph[i0] + (ph[i0 + 1] - ph[i0]) * fr
    cph, sph = np.cos(PH), np.sin(PH)
    x = P[:, 0]; z = P[:, 2]
    newP = np.stack([x, CY - z * sph, CZ + z * cph], axis=1)
    newN = np.stack([N[:, 0],
                     N[:, 1] * cph - N[:, 2] * sph,
                     N[:, 1] * sph + N[:, 2] * cph], axis=1)
    mesh.positions = newP
    mesh.normals = newN.astype(np.float32)
    mesh.curl = {"radius_mm": float(R), "turns": float(sign * n_eff),
                 "start_ratio": start, "entry_ratio": entry_k}
    return mesh


def _rachis_tube(p: LeafParams, rachis_len: float, nu=None, nv=None) -> OrganMesh:
    """复叶的**叶轴（rachis）实体**：沿 +Y 的一根细管，把小叶连起来。

    没有它，复叶的各小叶就是悬空的（2026-11-03 用户指出「叶子没有长在叶柄上」）。
    半径 = 叶柄直径 × `rachis_radius_ratio`（数据层），保证比叶柄细。
    """
    from ..flower.organs import OrganMesh
    if rachis_len <= 1e-9:
        return None
    L = float(p.ref_length_mm)
    r_mm = float(p.petiole_diameter) * L * float(_data_default("leaf.coef.rachis_radius_ratio"))
    if r_mm <= 1e-9:
        return None
    n_seg = 12 if nu is None else int(max(6, min(24, nu)))
    n_th = 8 if nv is None else int(max(6, min(16, nv // 3)))
    ys = np.linspace(0.0, rachis_len, n_seg)
    th = np.linspace(0.0, 2.0 * np.pi, n_th, endpoint=False)
    pos, nrm, faces = [], [], []
    for y in ys:
        for t in th:
            pos.append((r_mm * np.cos(t), y, r_mm * np.sin(t)))
            nrm.append((np.cos(t), 0.0, np.sin(t)))
    for i in range(n_seg - 1):
        for j in range(n_th):
            j2 = (j + 1) % n_th
            a = i * n_th + j; b = i * n_th + j2
            c = (i + 1) * n_th + j; d = (i + 1) * n_th + j2
            faces.append((a, c, d)); faces.append((a, d, b))
    pos = np.asarray(pos, np.float64); nrm = np.asarray(nrm, np.float32)
    # 叶轴颜色 = 叶基色（比叶面略暗，符合真实叶轴的木质化外观）
    from ..morph.pigment import hsl_to_rgb, srgb_to_linear
    c = p.color
    base_rgb = np.asarray(srgb_to_linear(hsl_to_rgb(
        float(c.base_hue), float(c.base_saturation),
        max(0.05, float(c.base_lightness) * float(_data_default("leaf.coef.rachis_darken"))))),
        np.float32)
    alb = np.tile(base_rgb.reshape(1, 3), (len(pos), 1))
    return OrganMesh(pos, np.asarray(faces, np.int32), nrm, alb, kind="rachis")



def _leaflet_meshes(p: LeafParams, seed: int, nu=None, nv=None) -> list[OrganMesh]:
    """复叶：按 lamina_type 生成各小叶（羽状 / 掌状 / 三出）。

    小叶长度与排布角度为形态学常数（结构常数），小叶自身的形状仍由全部轮廓/叶缘/叶脉参数决定。
    """
    L = float(p.ref_length_mm)
    n = max(1, int(p.leaflet_count))
    kind = str(p.lamina_type)
    out = []

    # 小叶长度
    if kind in ("palmately_compound", "trifoliate"):
        l_len = L * 0.55                       # 结构常数：掌状复叶小叶长 ≈ 全叶长 55%
    elif kind in ("pinnately_compound", "compound"):
        # 小叶长 = 叶轴长 × `leaflet_size`（数据层参数）。
        # ⚠ 原先是硬编码 轴长×0.9 —— 那是棕榈/苏铁的量级，蕨类小羽片只有 ~0.15，
        #   用 0.9 会得到比整片叶还长的"小叶"（实测 600mm 蕨叶的羽片长 475mm）。
        size = float(p.leaflet_size)
        if bool(p.has_rachis) and float(p.rachis_length) > 0.0:
            l_len = float(p.rachis_length) * L * size
        else:
            l_len = L * size
    else:
        l_len = L

    sub = replace(p, lamina_type="simple", leaflet_count=0,
                  has_rachis=False, rachis_length=0.0,
                  ref_length_mm=l_len)
    if bool(p.is_pinnate_venation):
        sub = replace(sub, venation=replace(sub.venation, venation="pinnate"))

    if kind in ("palmately_compound", "trifoliate"):
        n_leaf = 3 if kind == "trifoliate" else n
        spread = 70.0                          # 结构常数：掌状小叶展开角 ±70°
        for i in range(n_leaf):
            frac = 0.0 if n_leaf == 1 else (i / (n_leaf - 1.0)) * 2.0 - 1.0
            m = _assemble(sub, derive_seed(seed, "leaf.lamina.leaflet.%d" % i),
                         nu=nu, nv=nv)
            M = _rot_z(frac * spread) @ _rot_x(-8.0)   # 结构常数：小叶微外倾 8°
            m.positions = m.positions @ M.T
            m.normals = m.normals @ M.T
            out.append(m)
        return out

    # 羽状：沿叶柄轴两侧排列
    rachis_len = float(p.rachis_length) * L if bool(p.has_rachis) else L
    # ── 叶轴（rachis）**实体** ──
    # 复叶的小叶必须**长在叶轴上**。原实现只把小叶沿一条看不见的轴线摆开，
    # 没有叶轴几何 → 小叶悬空（用户 2026-11-03 指出「叶子没有长在叶柄上」）。
    rachis_mesh = _rachis_tube(p, rachis_len, nu=nu, nv=nv)
    per_side = int(np.ceil(n / 2.0))
    for i in range(n):
        side = +1 if (i % 2 == 0) else -1
        k = i // 2
        y = rachis_len * (k + 1) / (per_side + 1.0)
        m = _assemble(sub, derive_seed(seed, "leaf.lamina.leaflet.%d" % i),
                     nu=nu, nv=nv)
        # 小叶与叶轴夹角 58°；离面偏转必须**按侧镜像**，否则两侧不对称、
        # 看起来像交错单列（蕨类羽片应为对生）。
        _la = float(_data_default("leaf.coef.leaflet_angle_deg"))
        _lt = float(_data_default("leaf.coef.leaflet_tilt_deg"))
        M = _rot_z(side * _la) @ _rot_x(-_lt * side)
        m.positions = m.positions @ M.T + np.array([0.0, y, 0.0])
        m.normals = m.normals @ M.T
        out.append(m)
    if rachis_mesh is not None and getattr(rachis_mesh, "n_verts", 0) > 0:
        out.insert(0, rachis_mesh)
    return out


def build_leaf_lamina(p: LeafParams, seed: int | None = None,
                      nu: int | None = None, nv: int | None = None) -> OrganMesh:
    """叶片网格。

    `nu` / `nv`：网格分辨率覆盖（LOD）。整株视图里一片叶占屏很小，
    用 96×128 的满分辨率会让一棵竹子的顶点数爆到千万级
    （实测 774 片叶 = 9.75M 顶点）。整株用 ~24×32 即可。
    """
    finalize_leaf_params(p)
    """叶片（lamina）三维网格。

    Args:
        p: 叶参数（engine/leaf/params.py）。
        seed: 随机种子；None → 用 p.global_seed（确定性，docs/00 §10.4）。

    Returns:
        OrganMesh：位置/法线/顶点色/粗糙度/厚度/透光 齐全（顶点通道约定同花瓣）。

    坐标：叶基在原点 (0,0,0)，+Y 指向叶尖，+Z 为叶正面（adaxial）。
    """
    gseed = int(p.global_seed) if seed is None else int(seed)

    if str(p.lamina_type) == "simple":
        mesh = _assemble(p, gseed, nu=nu, nv=nv)
    else:
        parts = _leaflet_meshes(p, gseed, nu=nu, nv=nv)
        mesh = merge(parts) if len(parts) > 1 else parts[0]
        mesh.kind = "lamina_compound"

    # **整体拱垂**（蕨叶/棕榈叶/禾草叶的核心形态；0 = 平直）
    # `curvature_deg` 挂在 assembly 组下（LeafParams.assembly），不是顶层字段。
    # ⚠ 先前误读 `p.curvature_deg` → getattr 兜底 0 → 拱垂永远不生效（实测中心线全程平坦）。
    # **重力拱垂**（docs/118）：叶片自重使叶面沿长度方向下垂 ——
    # 落到 `_arch_lamina` 的拱垂角（曲率），不是把叶柄整体转角度。
    from .petiole import gravity_droop_deg
    _curv = float(getattr(getattr(p, "assembly", None), "curvature_deg", 0.0) or 0.0)
    # 注意：_arch_lamina 的**正角是向上翘**（实测 +40 叶尖升高、-40 降低），
    # 重力下垂必须取**负**。
    # ── 盾形叶（荷叶）：拱垂是**沿长轴**的（+Y 方向）；盾形叶片是辐射圆盘、
    #    叶柄在叶心 ⇒ 沿 Y 拱垂只会把圆盘压成半碗（实测 300mm 叶缘比叶心低 37mm）。
    #    这里把同一根"拱垂角"改作用到**径向**（整个圆盘成为漏斗/伞面），不再沿 Y 弯。
    if bool(getattr(mesh, "is_peltate", False)) or str(getattr(p, "base", "")) == "peltate":
        # 盾形叶：叶柄在叶心 ⇒ 「重力沿长轴下垂」的力矩不成立（叶片是圆盘）
        # ⇒ 只保留档案的拱垂角，并把它作用到**径向**（正角 = 叶缘上翘 = 伞面/漏斗）。
        mesh = _cup_radial(mesh, _curv)
    else:
        mesh = _arch_lamina(mesh, _curv - float(gravity_droop_deg(p)))

    # **叶尖卷曲**（复用花瓣「卷尺式」能力，2026-11-07；默认 0=关）
    mesh = _curl_tip(mesh, p)

    # ---- 顶点通道别名（docs/99 C-12-14 的通道名；其余沿用 OrganMesh 约定）----
    mesh.colors = mesh.albedo          # 顶点色（= albedo）

    # ---- 装配层交接信息（L3：叶柄 / 托叶 / 叶序）----
    mesh.attachment = {
        "petiole_length_mm": float(p.petiole_length) * float(p.ref_length_mm),
        "petiole_ratio": float(p.petiole_ratio),
        "petiole_diameter_mm": float(p.petiole_diameter) * float(p.ref_length_mm),
        "has_stipules": bool(p.has_stipules),
        "stipule_length_mm": float(p.stipule_length) * float(p.ref_length_mm),
        "stipule_width_mm": float(p.stipule_width) * float(p.ref_length_mm),
        "stipule_direction_deg": float(p.stipule_direction),
        "leaf_arrangement": str(p.leaf_arrangement),
        "phyllotaxy_angle_deg": float(p.phyllotaxy_angle_deg),
        "internode_length": float(p.internode_length),
        "leaf_angle_deg": float(p.leaf_angle_deg),
    }
    return mesh
