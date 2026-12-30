# -*- coding: utf-8 -*-
"""叶 / Leaf 参数结构 —— DP-12 契约的唯一参数定义。

契约：docs/99-leaf-task.md（硬约束 C-12-1~C-12-15）
语义：docs/20-leaf.md §3（逐模块参数表）
字段：schemas/leaf.schema.json（权威集合）

**默认值全部在数据层** `schemas/_param_defaults.json`（AGENTS.md 铁律 3 规则 4），
本模块只读取，不写死。

模块划分与 schema 一致：
    geometry / margin / venation / surface / color / pattern / material
    + attachment / assembly（装配接口）
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

__all__ = [
    "LeafParams", "LeafAssemblyParams", "LeafSurfaceParams", "LeafColorParams",
    "LeafMaterialParams", "LeafMarginParams", "LeafVenationParams",
    "LEAF_OUTLINES", "LEAF_MARGINS", "LEAF_VENATIONS", "LEAF_ARRANGEMENTS",
    "LEAF_LAMINA_TYPES", "LOBE_TYPES", "LEAF_LOBES", "APEX_SHAPES",
    "BASE_SHAPES", "leaf_enum_values",
    "enum_entries", "enum_entry", "enum_family", "outline_axis",
    "resolve_leaf_outline", "OUTLINE_AXES",
]

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = json.load(io.open(_ROOT / "schemas/_param_defaults.json",
                              encoding="utf-8"))


def _d(key: str, fallback=None):
    """读取数据层默认值（docs/00 §4.3 回退链第一级）。"""
    return _DEFAULTS.get(key, fallback)


def _enum(name: str):
    """从 `schemas/enums/<name>.json` 读取权威枚举值集合（P2 单一词表源）。"""
    p = _ROOT / "schemas/enums" / (name + ".json")
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return ()
    vals = d.get("values") or d.get("enum") or []
    out = []
    for v in vals:
        if isinstance(v, dict):
            out.append(v.get("value"))
        else:
            out.append(v)
    return tuple(x for x in out if x)


# ---- 枚举（唯一词表源：schemas/enums/）----
LEAF_OUTLINES = _enum("leaf_outline")
LEAF_MARGINS = _enum("leaf_margin")
LEAF_VENATIONS = _enum("leaf_venation")
def applicable_leaf_params(p) -> dict:
    """叶参数的**适用条件** —— 单一事实源（供检查器区分"断链"与"不适用"）。

    · `phyllotaxy_angle_deg` —— 只有**沿茎排列**的叶序才有螺旋角；
      基生/莲座（basal/rosulate）全部集中在最基部一节 ⇒ 螺旋角无对象
    · `margin_depth` 等 —— 叶缘为全缘（entire）时没有边缘起伏
    · `petiole_*` —— 叶柄长度为 0 时不建叶柄
    """
    arr = str(getattr(p, "leaf_arrangement", ""))
    margin = str(getattr(p, "margin_type", ""))
    pet_len = float(getattr(p, "petiole_length", 0.0) or 0.0)
    along = arr not in ("basal", "rosulate")
    toothed = margin not in ("entire", "")
    out = {
        "phyllotaxy_angle_deg": (along,
                                "需 leaf_arrangement 不是 basal/rosulate（基生/莲座不按螺旋排布）"),
        "margin_depth": (toothed, "需 margin_type 不是 entire（全缘叶没有边缘起伏）"),
        # 叶柄直径只喂**复叶的叶轴实体**（lamina._rachis_tube）⇒ 单叶没有对象
        "petiole_diameter": (str(getattr(p, "lamina_type", "simple")) != "simple",
                             "需 lamina_type=compound（只有复叶的叶轴实体用叶柄直径）"),
        "petiole_length": (True, ""),
    }
    return out


LEAF_ARRANGEMENTS = _enum("leaf_arrangement")
LEAF_LAMINA_TYPES = _enum("leaf_lamina")
LEAF_LOBES = _enum("lobe_type")
LOBE_TYPES = LEAF_LOBES
APEX_SHAPES = _enum("apex")
BASE_SHAPES = _enum("base")


def leaf_enum_values():
    """返回叶用到的全部枚举 {名称: 值集合}（供门禁比对 schema）。"""
    return {
        "leaf_outline": LEAF_OUTLINES,
        "leaf_margin": LEAF_MARGINS,
        "leaf_venation": LEAF_VENATIONS,
        "leaf_arrangement": LEAF_ARRANGEMENTS,
        "leaf_lamina": LEAF_LAMINA_TYPES,
        "lobe_type": LEAF_LOBES,
    }


# ============================================================
# 模块参数（镜像 schema 的六个模块 + 装配）
# ============================================================

@dataclass
class LeafMarginParams:
    """镜像 `schemas/leaf.schema.json#properties/margin`（模块 B）。"""
    margin_type: str = _d("leaf.margin.margin_type")
    margin_depth: float = _d("leaf.margin.margin_depth")
    margin_frequency: float = _d("leaf.margin.margin_frequency")
    margin_irregularity: float = _d("leaf.margin.margin_irregularity")
    margin_curl_angle_deg: float = _d("leaf.margin.margin_curl_angle_deg")


@dataclass
class LeafVenationParams:
    """镜像 `schemas/leaf.schema.json#properties/venation`（模块 C）。"""
    venation: str = _d("leaf.venation.venation")
    midrib_count: int = _d("leaf.venation.midrib_count")
    secondary_vein_count: int = _d("leaf.venation.secondary_vein_count")
    secondary_vein_angle_deg: float = _d("leaf.venation.secondary_vein_angle_deg")
    reticulation_density: float = _d("leaf.venation.reticulation_density")
    areoles_present: bool = _d("leaf.venation.areoles_present")
    vein_width: float = _d("leaf.venation.vein_width")
    vein_opacity: float = _d("leaf.venation.vein_opacity")
    vein_bump_strength: float = _d("leaf.venation.vein_bump_strength")
    vein_color_delta: float = _d("leaf.venation.vein_color_delta")


@dataclass
class LeafSurfaceParams:
    """镜像 `schemas/leaf.schema.json#properties/surface`（模块 D）。"""
    leaf_surface: str = _d("leaf.surface.leaf_surface")
    surface_quality: str = _d("leaf.surface.surface_quality")
    pubescence_density: float = _d("leaf.surface.pubescence_density")
    pubescence_length: float = _d("leaf.surface.pubescence_length")
    trichome_type: str = _d("leaf.surface.trichome_type")
    micro_noise_frequency: float = _d("leaf.surface.micro_noise_frequency")
    micro_noise_amplitude: float = _d("leaf.surface.micro_noise_amplitude")
    epidermal_cell: str = _d("leaf.surface.epidermal_cell")


@dataclass
class LeafColorParams:
    """镜像 `schemas/leaf.schema.json#properties/color`（模块 E）。"""
    base_hue: float = _d("leaf.color.base_hue")
    base_saturation: float = _d("leaf.color.base_saturation")
    base_lightness: float = _d("leaf.color.base_lightness")
    apex_hue: float = _d("leaf.color.apex_hue")
    apex_saturation: float = _d("leaf.color.apex_saturation")
    apex_lightness: float = _d("leaf.color.apex_lightness")
    gradient_strength: float = _d("leaf.color.gradient_strength")
    base_blotch_strength: float = _d("leaf.color.base_blotch_strength")
    variation_noise_strength: float = _d("leaf.color.variation_noise_strength")


@dataclass
class LeafMaterialParams:
    """镜像 `schemas/leaf.schema.json#properties/material`（模块 H）。"""
    roughness: float = _d("leaf.material.roughness")
    gloss_strength: float = _d("leaf.material.gloss_strength")
    clearcoat: float = _d("leaf.material.clearcoat")
    sss_strength: float = _d("leaf.material.sss_strength")
    translucency: float = _d("leaf.material.translucency")
    normal_strength: float = _d("leaf.material.normal_strength")
    velvet_sheen: float = _d("leaf.material.velvet_sheen")
    anisotropy: float = _d("leaf.material.anisotropy")


@dataclass
class LeafAssemblyParams:
    """镜像 `schemas/leaf.schema.json#properties/assembly`（docs/01 §5.1 六类接口）。"""
    count: int = _d("leaf.assembly.count")
    count_distribution: dict = field(default_factory=lambda: _d("leaf.assembly.count_distribution", {}))
    radial_start_deg: float = _d("leaf.assembly.radial_start_deg")
    radial_step_deg: float = _d("leaf.assembly.radial_step_deg")
    radial_jitter_deg: float = _d("leaf.assembly.radial_jitter_deg")
    tilt_deg: float = _d("leaf.assembly.tilt_deg")
    curvature_deg: float = _d("leaf.assembly.curvature_deg")
    tilt_jitter_deg: float = _d("leaf.assembly.tilt_jitter_deg")
    scale: float = _d("leaf.assembly.scale")
    scale_jitter: float = _d("leaf.assembly.scale_jitter")
    roll_jitter_deg: float = _d("leaf.assembly.roll_jitter_deg")
    phase: float = _d("leaf.assembly.phase")
    # ---- 叶尖卷曲（复用花瓣的「卷尺式」能力，2026-11-07）----
    curl_radius_ratio: float = _d("leaf.assembly.curl_radius_ratio")
    curl_turns: float = _d("leaf.assembly.curl_turns")
    curl_start_ratio: float = _d("leaf.assembly.curl_start_ratio")
    curl_gap_ratio: float = _d("leaf.assembly.curl_gap_ratio")
    distribution: dict = field(default_factory=lambda: _d("leaf.assembly.distribution", {}))


@dataclass
class LeafParams:
    """叶的完整参数。字段名严格对齐 `schemas/leaf.schema.json`。

    归一化（docs/00 §2.3）：长度类字段均为**相对 `ref_length`** 的无量纲量。
    """
    # ---- 标尺（schema 缺；docs/99 §4.1 白名单登记）----
    ref_length_mm: float = _d("leaf.ref_length_mm")
    # ---- geometry（模块 A）----
    length_width_ratio: float = _d("leaf.geometry.length_width_ratio")
    outline_shape: str = _d("leaf.geometry.outline_shape")
    widest_point: float = _d("leaf.geometry.widest_point")
    apex: str = _d("leaf.geometry.apex")
    base: str = _d("leaf.geometry.base")
    symmetry: str = _d("leaf.geometry.symmetry")
    asymmetry_amount: float = _d("leaf.geometry.asymmetry_amount")
    lamina_type: str = _d("leaf.geometry.lamina_type")
    leaflet_count: int = _d("leaf.geometry.leaflet_count")
    # ---- 可选叶工作流（方片 + α cutout；默认 mesh = 现有 3D 网格，零影响）----
    leaf_mode: str = _d("leaf.geometry.leaf_mode")
    quad_tex: str = _d("leaf.geometry.quad_tex")
    quad_cross: bool = _d("leaf.geometry.quad_cross")
    quad_planes: int = _d("leaf.geometry.quad_planes")
    # ---- 低模片状模态（blade，docs/216）----
    # 锯齿/叶裂/脉纹/斑点为贴图项，这里只有低频形变四参数 + 拓扑档
    lowpoly_topology: str = _d("leaf.geometry.lowpoly.topology")
    lowpoly_nu: int = _d("leaf.geometry.lowpoly.nu")
    lowpoly_nv: int = _d("leaf.geometry.lowpoly.nv")
    lowpoly_fold_deg: float = _d("leaf.geometry.lowpoly.fold_deg")
    lowpoly_curl_ratio: float = _d("leaf.geometry.lowpoly.curl_ratio")
    lowpoly_cup_ratio: float = _d("leaf.geometry.lowpoly.cup_ratio")
    lowpoly_twist_deg: float = _d("leaf.geometry.lowpoly.twist_deg")
    lowpoly_derive: bool = _d("leaf.geometry.lowpoly.derive")
    lowpoly_single_sided: bool = _d("leaf.geometry.lowpoly.single_sided")
    lowpoly_blade_surface: str = _d("leaf.geometry.lowpoly.blade_surface")
    # 短枝（机制 A）：每节叶数恒为 1（>1 就退回机制 B，验收判据会拒）
    spur_leaf_per_node: int = _d("leaf.geometry.spur_leaf_per_node")
    # ---- 短枝簇抖动（docs/164 四层；只在 spur 站生效 ⇒ spur_level=0 时几何不变）----
    spur_jitter_enable: bool = _d("leaf.geometry.spur_jitter_enable")
    spur_scale_jitter: float = _d("leaf.geometry.spur_scale_jitter")
    spur_scale_gradient: float = _d("leaf.geometry.spur_scale_gradient")
    spur_twist_jitter_deg: float = _d("leaf.geometry.spur_twist_jitter_deg")
    spur_pitch_jitter_deg: float = _d("leaf.geometry.spur_pitch_jitter_deg")
    spur_anchor_jitter_mm: float = _d("leaf.geometry.spur_anchor_jitter_mm")
    spur_anchor_radial_mm: float = _d("leaf.geometry.spur_anchor_radial_mm")
    spur_divergence_jitter_deg: float = _d("leaf.geometry.spur_divergence_jitter_deg")
    spur_internode_jitter_mm: float = _d("leaf.geometry.spur_internode_jitter_mm")
    hue_jitter: float = _d("leaf.geometry.hue_jitter")
    value_jitter: float = _d("leaf.geometry.value_jitter")
    petiole_length: float = _d("leaf.geometry.petiole_length")
    petiole_ratio: float = _d("leaf.geometry.petiole_ratio")
    petiole_diameter: float = _d("leaf.geometry.petiole_diameter")
    has_stipules: bool = _d("leaf.geometry.has_stipules")
    leaf_arrangement: str = _d("leaf.geometry.leaf_arrangement")
    phyllotaxy_angle_deg: float = _d("leaf.geometry.phyllotaxy_angle_deg")
    internode_length: float = _d("leaf.geometry.internode_length")
    leaf_angle_deg: float = _d("leaf.geometry.leaf_angle_deg")
    is_pinnate_venation: bool = _d("leaf.geometry.is_pinnate_venation")
    lobe_depth: float = _d("leaf.geometry.lobe_depth")
    lobe_pattern: str = _d("leaf.geometry.lobe_pattern")
    lobe_count: int = _d("leaf.geometry.lobe_count")
    lobe_type: str = _d("leaf.geometry.lobe_type")
    has_rachis: bool = _d("leaf.geometry.has_rachis")
    rachis_length: float = _d("leaf.geometry.rachis_length")
    leaflet_size: float = _d("leaf.geometry.leaflet_size")
    stipule_length: float = _d("leaf.geometry.stipule_length")
    stipule_width: float = _d("leaf.geometry.stipule_width")
    stipule_direction: float = _d("leaf.geometry.stipule_direction")
    leaf_thickness: float = _d("leaf.geometry.leaf_thickness")
    # ---- 其余模块 ----
    margin: LeafMarginParams = field(default_factory=LeafMarginParams)
    venation: LeafVenationParams = field(default_factory=LeafVenationParams)
    surface: LeafSurfaceParams = field(default_factory=LeafSurfaceParams)
    color: LeafColorParams = field(default_factory=LeafColorParams)
    material: LeafMaterialParams = field(default_factory=LeafMaterialParams)
    assembly: LeafAssemblyParams = field(default_factory=LeafAssemblyParams)
    # ---- 连续过渡（DP-12 §2.5）----
    # {"base": {"to": "cordate", "t": 0.6}, "apex": {...}, "margin": {...}, "venation": {...}}
    # 语义：该维度从**当前叶形/档案的特征值**，沿连续参数空间滑向 `to` 指定的枚举值。
    # t=0 必须逐位等于当前值；t=1 必须逐位等于 `to` 的值（C-12-20 端点精确复现）。
    blend: dict = field(default_factory=dict)
    # ---- 确定性（docs/00 §10.4）----
    global_seed: int = _d("leaf.meta.global_seed")


# ============================================================
# 词表访问器（DP-12 §2.4：叶形按**性状轴**归位）
# ============================================================
# 依据 docs/20 §3.1 + LAWG 1999《Manual of Leaf Architecture》：
# 叶片形态是**若干独立性状轴的笛卡尔积**，不是单一枚举。
#   axis = envelope  包络（真正的叶形：最宽处 + 两侧收敛率 + 长宽比）
#   axis = base      叶基性状（cordate/sagittate/hastate/peltate 本是叶基）
#   axis = division  裂深里程碑（pinnatifid/… 是 lobe_depth 的刻度，不是形状）
OUTLINE_AXES = ("envelope", "base", "division")

# 各维度词表 id（唯一词表源：schemas/enums/）
_ENUM_OF = {
    "apex": "apex",
    "base": "base",
    "margin": "leaf_margin",
    "venation": "leaf_venation",
    "surface": "leaf_surface",
    "outline": "leaf_outline",
}


@lru_cache(maxsize=64)
def enum_entries(enum_id: str) -> dict:
    """读词表全部条目 `{value: entry}`（含 `algorithm` 与性状轴标签）。

    唯一词表源 = `schemas/enums/<enum_id>.json`（P2）。代码里不再维护副本表。
    """
    p = _ROOT / "schemas" / "enums" / (enum_id + ".json")
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for v in d.get("values") or []:
        if isinstance(v, dict) and v.get("value"):
            out[v["value"]] = v
    return out


def enum_entry(enum_id: str, value: str):
    """取单个词表条目；不存在返回 None。"""
    return enum_entries(enum_id).get(value)


def enum_family(enum_id: str, value: str):
    """枚举值所属的**连续族**（只有同族才能 lerp）。"""
    e = enum_entry(enum_id, value)
    if not e:
        return None
    return (e.get("algorithm") or {}).get("family")


def enum_param(enum_id: str, value: str, key: str, fallback=None):
    """取词表条目的某个 algorithm 参数。"""
    e = enum_entry(enum_id, value)
    if not e:
        return fallback
    return (e.get("algorithm") or {}).get("params", {}).get(key, fallback)


def outline_axis(value: str):
    """叶形值的性状轴：envelope / base / division（未知返回 None）。"""
    e = enum_entry("leaf_outline", value)
    return e.get("axis") if e else None


def resolve_leaf_outline(value: str) -> dict:
    """按词表的 `axis` 解析出**生效的轮廓档案**（DP-12 §2.4 核心分派）。

    - `axis=envelope`：用该值自己的包络
    - `axis=base`    ：用 `envelope_default` 的包络，并**把叶基强制成 `base_value`**
                       —— 这才是「心形」的真实含义：它是一种**叶基**，不是另一种叶形
    - `axis=division`：用 `envelope_default` 的包络，并给出 `lobe_type/lobe_depth`
                       —— 「羽状深裂」是 lobe_depth 的刻度，不是另一种叶形

    返回：
      {
        "axis": str | None,
        "envelope": {"widest_point","lw_ratio","exp_base","exp_tip","claw_ratio"},
        "character_apex": str | None,     # 该叶形的特征叶尖
        "character_base": str | None,     # 该叶形的特征叶基
        "base_override": str | None,      # axis=base 时强制生效的叶基值
        "lobe": {"type","depth","count"} | None,
        "known": bool,                    # 是否在 leaf_outline 词表内
      }
    """
    e = enum_entry("leaf_outline", value)
    if not e:
        # 不在叶词表内（如 schema 遗留的 petal 值域）→ 交给调用方回退
        return {"axis": None, "envelope": None, "character_apex": None,
                "character_base": None, "base_override": None, "lobe": None,
                "known": False}

    ax = e.get("axis")
    algo = e.get("algorithm") or {}

    def _env_from(vname):
        ee = enum_entry("leaf_outline", vname) or {}
        pr = ((ee.get("algorithm") or {}).get("params")) or {}
        ea = ee.get("algorithm") or {}
        return {
            "widest_point": float(pr.get("widest_point", 0.5)),
            "lw_ratio": float(pr.get("lw_ratio", 2.0)),
            "exp_base": float(pr.get("exp_base", 1.0)),
            "exp_tip": float(pr.get("exp_tip", 1.0)),
            "claw_ratio": float(pr.get("claw_ratio", 0.0)),
            # 轴值必须**继承** envelope_default 的特征叶尖/叶基 ——
            # 否则「盾形」会用全局默认的渐尖（实测：盾形叶尖成了渐尖而非圆钝）
            "_character_apex": ea.get("character_apex"),
            "_character_base": ea.get("character_base"),
        }

    if ax == "envelope":
        return {"axis": ax, "envelope": _env_from(value),
                "character_apex": algo.get("character_apex"),
                "character_base": algo.get("character_base"),
                "base_override": None, "lobe": None, "known": True}
    if ax == "base":
        env = _env_from(algo.get("envelope_default") or "ovate")
        return {"axis": ax, "envelope": env,
                "character_apex": env.get("_character_apex"),
                "character_base": algo.get("base_value"),
                "base_override": algo.get("base_value"), "lobe": None, "known": True}
    if ax == "division":
        env = _env_from(algo.get("envelope_default") or "ovate")
        return {"axis": ax, "envelope": env,
                "character_apex": env.get("_character_apex"),
                "character_base": env.get("_character_base"),
                "base_override": None,
                "lobe": {"type": algo.get("lobe_type"),
                         "depth": float(algo.get("lobe_depth", 0.0)),
                         "count": int(algo.get("lobe_count", 0) or 0),
                         "order": int(algo.get("lobe_order", 1) or 1)},
                "known": True}
    # 词表里有该值但没标轴 → 当作包络处理，但仍报出来（门禁会抓）
    return {"axis": None, "envelope": _env_from(value),
            "character_apex": algo.get("character_apex"),
            "character_base": algo.get("character_base"),
            "base_override": None, "lobe": None, "known": True}

def finalize_leaf_params(p: LeafParams) -> LeafParams:
    """把**派生量**按档案重算（docs/20 §3.1.4 / docs/117 A-08）。

    `petiole_ratio` = 柄长 ÷ 叶身长（**派生量**，生成时由 `petiole_length`
    与实际叶身长重算）。叶身长 = `ref_length_mm`（见 engine/leaf/lamina.py::_outline
    的 `L = p.ref_length_mm`）。

    **缺陷（2026-11-05 实测）**：该量从未被重算，一直停在 schema 默认 0.45
    ⇒ `leaf_body_length_mm()` 返回的值与真实叶身长不符（向日葵：返回 400mm，
    实际叶身 200mm）⇒ A-08 夹取把整片叶缩到 0.1 倍（叶身只剩 20mm）。

    重算：`petiole_ratio = petiole_length_mm / ref_length_mm`（= petiole_length）。
    """
    L = float(getattr(p, "ref_length_mm", 0.0) or 0.0)
    if L > 1e-9:
        p.petiole_ratio = float(float(getattr(p, "petiole_length", 0.0) or 0.0))
    return p
