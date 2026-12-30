# -*- coding: utf-8 -*-
"""茎 / 枝 stem / branch。

契约来源（DP-11）：
    docs/98-stem-task.md          硬约束 C-11-1~C-11-14
    docs/30-stem-branch.md        §3 参数表 + §4.1 七阶段流程 + §4.3 装配流程
    schemas/stem.schema.json      字段权威集合（141 字段）

**默认值全部在数据层** `schemas/_param_defaults.json`（铁律 3 规则 4），
本模块只读取，不写死。

七阶段（docs/30 §4.1）：
    ① 截面轮廓   _cross_profile
    ② 轴线       _axis_curve
    ③ 径向分布   _radius_profile
    ④ 扫掠       _sweep
    ⑤ 附加结构   build_branch_system（assembly 装配）
    ⑥ 表面       _surface_displace
    ⑦ 色彩材质   _vertex_channels
"""
from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..flower.organs import OrganMesh, merge, _hsl_lin
from .flowerstem import FlowerStemParams
from ..rng import sub_rng, derive_seed

# 结构常数：数值容差（不是观感参数）
_ROT_EPS = 1.0 - 1e-6      # 结构常数：旋转判定容差
_ORTHO_EPS = 1.0 - 0.05    # 结构常数：正交判定容差

__all__ = [
    "StemParams", "AssemblyParams", "SurfaceParams", "ColorParams", "StemCalibrationError",
    "MaterialParams", "CROSS_SECTIONS", "HABITS", "BRANCHING_PATTERNS",
    "BUD_SHAPES", "BUD_ARRANGEMENTS", "SPINE_POSITIONS", "NODE_TRACES",
    "build_stem", "build_branch_system", "build_child_branch",
    "build_spine_extension",
]

# ---- 枚举（严格取自 schemas/stem.schema.json）----
CROSS_SECTIONS = ("terete", "trigonous", "quadrangular", "angular", "grooved")
HABITS = ("erect", "ascending", "prostrate", "creeping", "climbing", "twining")
BRANCHING_PATTERNS = ("none", "monopodial", "sympodial", "dichotomous",
                      "whorled", "fastigiate")
BUD_SHAPES = ("ovoid", "ellipsoid", "acute_ovoid", "globose", "fusiform")
BUD_ARRANGEMENTS = ("alternate", "opposite", "decussate", "whorled",
                    "basal", "distichous", "rosulate")
# 树冠形态（docs/176 T1；词表 schemas/enums/crown_form.json）
CROWN_FORMS = ("none", "conical", "columnar", "ovoid", "rounded", "vase", "weeping")
SPINE_POSITIONS = ("node", "internode", "scattered")
NODE_TRACES = ("collar", "ridge", "scar", "annular")

# ---- 数据层默认值 ----
_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = json.load(io.open(_ROOT / "schemas/_param_defaults.json",
                              encoding="utf-8"))


def _d(key: str, fallback=None):
    """读取数据层默认值（docs/00 §4.3 回退链的第一级：数据层）。"""
    return _DEFAULTS.get(key, fallback)


# ============================================================
# 参数结构（镜像 schema 的四个模块）
# ============================================================

@dataclass
class AssemblyParams:
    """镜像 `schemas/stem.schema.json#properties/assembly`。"""
    count: int = _d("stem.assembly.count")
    radial_start_deg: float = _d("stem.assembly.radial_start_deg")
    radial_step_deg: float = _d("stem.assembly.radial_step_deg")
    radial_jitter_deg: float = _d("stem.assembly.radial_jitter_deg")
    tilt_deg: float = _d("stem.assembly.tilt_deg")
    tilt_jitter_deg: float = _d("stem.assembly.tilt_jitter_deg")
    scale: float = _d("stem.assembly.scale")
    scale_jitter: float = _d("stem.assembly.scale_jitter")
    phase: float = _d("stem.assembly.phase")
    # **树冠形态（2026-11-08 银杏）**：
    #   start_ratio  —— 分枝起始高度比例（0=从基部就出枝；0.35=下部 35% 为裸干）
    #   length_taper —— 侧枝长沿主轴递减（0=等长；0.45=顶端枝长仅底部的 55%，做圆锥冠）
    start_ratio: float = _d("stem.assembly.start_ratio")
    length_taper: float = _d("stem.assembly.length_taper")
    #   tilt_taper  —— 分枝仰角沿高度渐变（>0：下部更平展、上部更上翘 ⇒ 伞形冠）
    #   max_branches—— 分枝总数上限（古树需要几百枝；数据层默认 2000，见 _param_defaults.json）
    tilt_taper: float = _d("stem.assembly.tilt_taper")
    max_branches: int = _d("stem.assembly.max_branches")
    #   branch_keep_ratio —— 分枝保留率（0.05–1.0；1 = 全留，旧行为逐字节不变）。
    #   只对**一级枝**按 hash 均匀稀疏（各级都乘一遍会让手感变成 keep^order）；
    #   留下的枝按 keep**(-gain) 加长、外倾同步增加，抵消冠幅缩小（docs/231）。
    branch_keep_ratio: float = _d("stem.assembly.branch_keep_ratio")
    #   leaf_max_stations —— 单枝叶站上限（默认 24；古树/大树需要 40–80 才能长出"繁茂"）
    leaf_max_stations: int = _d("stem.assembly.leaf_max_stations")
    #   branch_diameter_order_taper —— 分枝直径的**逐级衰减**（默认 1.0 = 各级同比例，行为不变）
    #   古树：主枝粗、末级枝细（0.45 ⇒ 1 级 0.55、2 级 0.25、3 级 0.11），否则末级枝像圆木
    branch_diameter_order_taper: float = _d("stem.assembly.branch_diameter_order_taper")
    # ---- 短枝（spur / dwarf shoot，机制 A；docs/162）----
    #   spur_level=0 ⇒ 关闭（默认，旧行为逐字节不变）
    #   短枝 = **节间极度缩短的有节枝**：spur_nodes 个节、节间距 spur_internode_mm、
    #          每节 1 叶、方位按黄金角累加。与「同节多叶」(leaf.assembly.count) 本质不同。
    spur_level: int = _d("stem.assembly.spur_level")
    spur_nodes: int = _d("stem.assembly.spur_nodes")
    spur_internode_mm: float = _d("stem.assembly.spur_internode_mm")
    spur_diameter_ratio: float = _d("stem.assembly.spur_diameter_ratio")
    spur_angle_deg: float = _d("stem.assembly.spur_angle_deg")
    spur_spacing_mm: float = _d("stem.assembly.spur_spacing_mm")
    spur_noise_mm: float = _d("stem.assembly.spur_noise_mm")
    collar_child_scale: float = _d("stem.assembly.collar_child_scale")
    collar_proud: float = _d("stem.assembly.collar_proud")
    # 深级分枝密度：>0 时沿父枝每隔该距离生一根子枝（真实树木的二/三级枝）
    #   0 = 旧行为（每根父枝只在**中点**生 1 根子枝，导致大树只有"刷子"没有细枝）
    branch_spacing_mm: float = _d("stem.assembly.branch_spacing_mm")
    # 短枝是否生成网格：0 = **无网格短枝**（只出骨架线，4 mm 细枝看不见；省掉每根 ~126 顶点）
    spur_stem_mesh: float = _d("stem.assembly.spur_stem_mesh")
    sub_branch_length_ratio: float = _d("stem.assembly.sub_branch_length_ratio")     # 0 ⇒ 用 coef（旧行为）
    # 侧枝**基础长度比**覆盖（0 ⇒ 用 stem.coef.branch_length_ratio，旧行为逐字节一致）
    # 冠形反解（docs/176 T1）会把它当自由量迭代；preset 也可直接写来做物种展开度
    branch_length_ratio: float = _d("stem.assembly.branch_length_ratio")
    twig_sides: float = _d("stem.assembly.twig_sides")                  # 0 ⇒ 用主轴边数（旧行为）
    min_branch_diameter_mm: float = _d("stem.assembly.min_branch_diameter_mm")  # 0 ⇒ 不夹（旧行为）；>0 子枝直径下限（mm）
    # 极细枝下限的比例口径（docs/30 §2.2b）：直径 = ratio × ref_length_mm，随整株尺度缩放；
    # 与 min_branch_diameter_mm 同时给时取较大者（绝对下限兜底，比例下限保证不随尺度失衡）
    min_branch_diameter_ratio: float = _d("stem.assembly.min_branch_diameter_ratio")
    ribbon_diameter_mm: float = _d("stem.assembly.ribbon_diameter_mm")        # 0 ⇒ 关闭；>0 直径≤该值的枝用长条面代替圆管
    axial_spacing_mm: float = _d("stem.assembly.axial_spacing_mm")            # 0 ⇒ 旧行为；>0 每根枝按 长度/该间距 算环数（短枝少环）
    ribbon_axial_spacing_mm: float = _d("stem.assembly.ribbon_axial_spacing_mm")  # 条带专用轴向间距（0=沿用 axial_spacing；>0 仅条带加密，不影响圆管/树干）
    trunk_axial_spacing_mm: float = _d("stem.assembly.trunk_axial_spacing_mm")  # 主干专用轴向间距mm（0=沿用 axial_spacing；>0 只疏主干，不影响枝）
    # 顶端延长枝（顶芽优势）：>0 时每根非末级长枝末端沿切线再长一根细长延长枝
    leader_ratio: float = _d("stem.assembly.leader_ratio")                # 0 ⇒ 关闭（旧行为）；延长枝长度/父枝长度
    leader_droop_deg: float = _d("stem.assembly.leader_droop_deg")            # 延长枝重力总弯角（向下，拱形）
    # 普通侧枝的世界系重力下垂角（向下拱形，0=旧行为且逐字节不变）。
    # 垂柳/垂枝樱/垂丝海棠的"枝条挂下来"就是它；与 leader_droop_deg 分开，
    # 免得把"延长枝下垂"和"整棵垂枝"混成一个旋钮。
    limb_droop_deg: float = _d("stem.assembly.limb_droop_deg")
    # 侧枝最长的着生高度（0=底部最长⇒圆锥/柱形；0.5=中部最长⇒圆球/卵形冠）。
    # 只在 crown_profile=True 时由冠形档案驱动，默认 0 ⇒ 旧行为不变。
    length_peak_u: float = _d("stem.assembly.length_peak_u")
    # 每个短枝点额外长出一根细长下垂枝（whip）：>0 时 whip 长/父枝长；与末端 leader 同走重力弯折
    whip_ratio: float = _d("stem.assembly.whip_ratio")
    # whip 上叶/花的密排间距（mm）：0 ⇒ 沿用普通侧枝间距；>0 仅作用于 whip，让细长枝密生叶花
    whip_leaf_spacing_mm: float = _d("stem.assembly.whip_leaf_spacing_mm")
    no_side_branches: bool = _d("stem.assembly.no_side_branches")           # True ⇒ 长枝只在末端延长，不生侧面短粗子枝（银杏长枝型）
    # 叶站密度（站/米）：>0 时直接由密度反推叶间距（spacing = 1000 / 该值），
    # 0 ⇒ 沿用 leaf_spacing_mm / 节间派生（旧行为）。与花密度同一口径（每米站数）。
    leaf_density_per_length: float = _d("stem.assembly.leaf_density_per_length")
    # 主干是否出叶（1=出；0=主干裸，叶只挂侧枝；旧的"长枝密排/每节一叶"会把整根主干挂满叶）
    leaf_trunk_keep: float = _d("stem.assembly.leaf_trunk_keep")
    leaf_spacing_mm: float = _d("stem.assembly.leaf_spacing_mm")             # 0 ⇒ 旧行为；>0 长枝上相邻叶的轴向间距（银杏长枝15–40mm）
    leaf_end_frac: float = _d("stem.assembly.leaf_end_frac")               # 0 ⇒ 用coef旧行为；>0 叶站铺到该 u（可接近顶芽，消除顶端长裸段）
    terminal_bud: bool = _d("stem.assembly.terminal_bud")               # True ⇒ 每根骨架枝末端补一个闭合的小顶芽（芽鳞尖），替代光杆
    bud_length_mm: float = _d("stem.assembly.bud_length_mm")               # 0 ⇒ 按末端半径自动；>0 顶芽长度mm
    open_tip: bool = _d("stem.assembly.open_tip")               # True ⇒ 末端不封平盖（开口），由顶芽/顶生花自然收束，消除平截面/法兰
    tapered_tip: bool = _d("stem.assembly.tapered_tip")           # True ⇒ 末端在同一管内收成闭合锥形顶芽（替代平截面），水密、无焊接依赖
    # 树枝朝向：上偏置（0=贴母轴，1=强向上）；-1 = 沿用 coef（旧行为）
    up_bias: float = _d("stem.assembly.up_bias")
    up_bias_jitter: float = _d("stem.assembly.up_bias_jitter")              # 每根枝的 up_bias 随机 ±σ（0=旧行为）
    # True ⇒ 骨架沿初始方向直伸、关闭有偏 tropism（避免噪声触发重力屈曲、整冠同向偏斜）
    stable_skeleton: bool = _d("stem.assembly.stable_skeleton")
    # ---- 骨架结构型开关（2026-11-21 桃：q13 的植物学特征参数化）----
    #   scaffold_band —— 主枝带：一级枝只在 [start_ratio, start_ratio+band] 内出生
    #   apex_damp_scale —— 顶端优势衰减倍率（-1=用 coef；0=关闭 ⇒ 宽顶而非尖锥冠）
    #   leaf_min_order —— 叶站最低枝序（内膛裸枝，叶花果只挂末梢）
    scaffold_band: float = _d("stem.assembly.scaffold_band")
    apex_damp_scale: float = _d("stem.assembly.apex_damp_scale")
    leaf_min_order: int = _d("stem.assembly.leaf_min_order")
    apex_clearance_scale: float = _d("stem.assembly.apex_clearance_scale")
    limb_len_ratio: float = _d("stem.assembly.limb_len_ratio")


@dataclass
class SurfaceParams:
    """镜像 `schemas/stem.schema.json#properties/surface`。"""
    stem_surface: str = _d("stem.surface.stem_surface")
    bark_texture: str = _d("stem.surface.bark_texture")
    pubescence_density: float = _d("stem.surface.pubescence_density")
    pubescence_length: float = _d("stem.surface.pubescence_length")
    trichome_type: str = _d("stem.surface.trichome_type")
    has_lenticels: bool = _d("stem.surface.has_lenticels")
    gland_dot_count: int = _d("stem.surface.gland_dot_count")
    spine_count: int = _d("stem.surface.spine_count")
    spine_length: float = _d("stem.surface.spine_length")
    micro_noise_frequency: float = _d("stem.surface.micro_noise_frequency")
    micro_noise_amplitude: float = _d("stem.surface.micro_noise_amplitude")
    surface_quality: str = _d("stem.surface.surface_quality")
    lignified: bool = _d("stem.surface.lignified")


@dataclass
class ColorParams:
    """镜像 `schemas/stem.schema.json#properties/color`（扁平内部载体）。"""
    base_hue: float = _d("stem.color.base_hue")
    base_saturation: float = _d("stem.color.base_saturation")
    base_lightness: float = _d("stem.color.base_lightness")
    apex_hue: float = _d("stem.color.apex_hue")
    apex_saturation: float = _d("stem.color.apex_saturation")
    apex_lightness: float = _d("stem.color.apex_lightness")
    gradient_strength: float = _d("stem.color.gradient_strength")
    base_blotch_strength: float = _d("stem.color.base_blotch_strength")
    variation_noise_strength: float = _d("stem.color.variation_noise_strength")


@dataclass
class MaterialParams:
    """镜像 `schemas/stem.schema.json#properties/material`。"""
    roughness: float = _d("stem.material.roughness")
    gloss_strength: float = _d("stem.material.gloss_strength")
    clearcoat: float = _d("stem.material.clearcoat")
    sss_strength: float = _d("stem.material.sss_strength")
    translucency: float = _d("stem.material.translucency")
    normal_strength: float = _d("stem.material.normal_strength")
    velvet_sheen: float = _d("stem.material.velvet_sheen")
    # 可选树皮 albedo 贴图通道（docs/30 §3.4.2）：默认关，旧行为逐字节不变。
    #   bark_uv_map     —— sweep 是否生成轴向连续 UV（U=周向 θ/2π，V=轴向 u）
    #   bark_albedo_tex —— 贴图仓库相对路径；引擎不出图，由导出/装配层消费
    # 贴图重复倍率不在引擎 UV 烘入，由 Blender 材质 Mapping 节点 Scale 控制。
    bark_uv_map: bool = _d("stem.material.bark_uv_map", False)
    bark_albedo_tex: str = _d("stem.material.bark_albedo_tex", "")


def applicable_stem_params(p) -> dict:
    """茎参数的**适用条件** —— 单一事实源（检查器区分"断链"与"不适用"）。

    · `internode_count` —— 与 `internode_length` 互斥：**长度优先**（docs/30 §3.1.3）
    · `culm` —— 只对禾本科的竹竿有意义
    · `lignified` —— 只有木本（woodiness ≠ herbaceous）才有木质化度
    · `branch_order` —— 需要真的分枝（branching_pattern ≠ none）
    · `bud_count` / `has_thorns` —— **已知未接线**（docs/109 死开关白名单）
    """
    ilen = float(getattr(p, "internode_length", 0.0) or 0.0)
    wood = str(getattr(p, "woodiness", "herbaceous"))
    branch = str(getattr(p, "branching_pattern", "none"))
    return {
        "internode_count": (ilen <= 1e-9,
                            "需 internode_length 未给（两者都给时长度优先，docs/30 §3.1.3）"),
        "culm": (False, "需禾本科（竹/禾草）；culm 只对竹竿有意义"),
        "lignified": (wood != "herbaceous",
                      "需 woodiness ≠ herbaceous（草本没有木质化度）"),
        "branch_order": (branch != "none" and int(getattr(p, "branch_order", 0)) > 0,
                         "需 branching_pattern ≠ none 且 branch_order > 0"),
        "bud_count": (False, "🔧 未接线：芽实体未实现（docs/109 已知死开关）"),
        # 分枝排布：要真的分枝才有对象（branch_order > 0）
        "branching_pattern": (branch != "none" and int(getattr(p, "branch_order", 0)) > 0,
                               "需 branching_pattern ≠ none 且 branch_order > 0"),
        # 木质性 / 表面：只进 **2D 贴图/材质层**（树皮），不进 3D 网格
        "woodiness": (False, "🔧 只进 2D 材质层（树皮），不进 3D 网格"),
        "stem_surface": (False, "🔧 只进 2D 材质层，不进 3D 网格"),
        "has_thorns": (False, "🔧 未接线：刺未实现（docs/109 已知死开关）"),
    }


@dataclass
class StemParams:
    """字段名/取值域严格对齐 `schemas/stem.schema.json#geometry`。

    归一化（docs/00 §2.3）：长度类字段均为**相对 `ref_length`** 的无量纲量。
    """
    # 标尺（schema 缺；docs/98 §3 白名单登记）
    ref_length_mm: float = _d("stem.absolute.ref_length_mm")
    # ---- geometry ----
    cross_section: str = _d("stem.geometry.cross_section")
    rib_count: int = _d("stem.geometry.rib_count")
    rib_depth_ratio: float = _d("stem.geometry.rib_depth_ratio")
    wing_width: float = _d("stem.geometry.wing_width")
    is_pith_solid: bool = _d("stem.geometry.is_pith_solid")
    habit: str = _d("stem.geometry.habit")
    axis_length: float = _d("stem.geometry.axis_length")
    curvature: float = _d("stem.geometry.curvature")
    curvature_direction_deg: float = _d("stem.geometry.curvature_direction_deg")
    # ---- 非直线性（2026-12-01）：植物学依据见 docs 注释 ----
    # 回旋转头运动（circumnutation, Darwin 1880）在成熟茎上的形态残留：基部不动、
    # 梢部放开的中轴蛇形；不是弯曲（curvature 是单方向整体挠度），是沿轴的低频摆动。
    meander_amp_ratio: float = _d("stem.geometry.meander_amp_ratio")
    meander_waves: float = _d("stem.geometry.meander_waves")
    meander_phase_deg: float = _d("stem.geometry.meander_phase_deg")
    # 螺旋纹理/轴向扭转（spiral grain）：截面与着生站标架同步绕切线旋转。
    # 只转几何不转着生站 ⇒ 叶/花仍停在旧方位，扭转等于没做（2026-12-01）。
    twist_deg_per_m: float = _d("stem.geometry.twist_deg_per_m")
    # 节间微摆（micronutation）：近景手作感，幅度极低
    nutation_jitter_ratio: float = _d("stem.geometry.nutation_jitter_ratio")
    diameter_base: float = _d("stem.geometry.diameter_base")
    diameter_tip: float = _d("stem.geometry.diameter_tip")
    internode_count: int = _d("stem.geometry.internode_count")
    internode_length: float = _d("stem.geometry.internode_length")
    stem_diameter_profile: float = _d("stem.geometry.stem_diameter_profile")
    has_nodes: bool = _d("stem.geometry.has_nodes")
    node_ring_count: int = _d("stem.geometry.node_ring_count")
    node_trace: str = _d("stem.geometry.node_trace")
    culm: bool = _d("stem.geometry.culm")
    woodiness: str = _d("stem.geometry.woodiness")
    branching_pattern: str = _d("stem.geometry.branching_pattern")
    # 冠形（docs/176 T1）：none=不约束（旧行为）；其余按数据层表给目标冠/高与冠形梯度
    crown_form: str = _d("stem.geometry.crown_form")
    crown_height_ratio: float = _d("stem.geometry.crown_height_ratio")
    # 树冠生成开关（docs/210 §8）：legacy=旧局部分枝（默认，行为不变）；envelope=包络驱动
    crown_mode: str = _d("stem.geometry.crown_mode")
    # 冠形档案（docs/176 T1 补充）：True ⇒ 按 crown_form 从数据层取整套冠形梯度
    # （tilt/length_taper/limb_len_ratio/apex_damp/droop），并让 sympodial 也吃 taper。
    # 默认 False ⇒ 旧行为逐字节不变（桃 preset 不打开，形态不动）。
    crown_profile: bool = _d("stem.geometry.crown_profile")
    branch_angle_deg: float = _d("stem.geometry.branch_angle_deg")
    branch_order: int = _d("stem.geometry.branch_order")
    branch_diameter_ratio: float = _d("stem.geometry.branch_diameter_ratio")
    has_thorns: bool = _d("stem.geometry.has_thorns")
    spine_position: str = _d("stem.geometry.spine_position")
    spine_lignified: bool = _d("stem.geometry.spine_lignified")
    tendril_count: int = _d("stem.geometry.tendril_count")
    ring_count: int = _d("stem.geometry.ring_count")
    ring_width_ratio: float = _d("stem.geometry.ring_width_ratio")
    bud_count: int = _d("stem.geometry.bud_count")
    bud_scale_count: int = _d("stem.geometry.bud_scale_count")
    bud_shape: str = _d("stem.geometry.bud_shape")
    bud_arrangement: str = _d("stem.geometry.bud_arrangement")
    bud_length: float = _d("stem.geometry.bud_length")
    bud_width: float = _d("stem.geometry.bud_width")
    # ---- 装配 / 表面 / 色彩 / 材质 ----
    assembly: AssemblyParams = field(default_factory=AssemblyParams)
    # **花茎段**（docs/116）：茎上着生花盘的那一段（弯曲 / 膨大成花托 / 是否着生）
    flower_stem: FlowerStemParams = field(default_factory=FlowerStemParams)
    surface: SurfaceParams = field(default_factory=SurfaceParams)
    color: ColorParams = field(default_factory=ColorParams)
    material: MaterialParams = field(default_factory=MaterialParams)
    # ---- 随机种子（docs/00 §10.4 确定性）----
    global_seed: int = _d("stem.meta.global_seed")
    # 顶端延长枝专用：>0 覆盖 tropism 的重力总弯角（向下拱形），0=不覆盖（旧行为）
    droop_override_deg: float = _d("stem.tropism.droop_override_deg")
    # True ⇒ 关闭有偏的 tropism 方向积分（避免噪声触发重力屈曲失稳、整冠同向偏斜）；
    # 骨架沿初始方向直伸，自然不规则与下垂由各向同性的世界空间处理承担
    disable_tropism: bool = _d("stem.tropism.disable_tropism")


# ============================================================
# ① 截面轮廓
# ============================================================

def _rounded_polygon(theta, n):
    """正 n 边形的径向函数（顶点外凸），归一化到 ∈ [cos(π/n), 1]。

    a = 到最近顶点的夹角 ∈ [0, π/n]；r = ρ/cos(π/n − a)，
    顶点处最大、边中最小 → 再除以外接圆半径归一化。
    """
    n = max(2, int(n))
    half = np.pi / n
    a = np.abs(np.mod(theta + half, 2.0 * half) - half)
    return np.cos(half) / np.cos(half - a)


def _cross_profile(theta, p: StemParams):
    """半径倍率（相对局部半径）。schema.geometry.cross_section 五值。

    **每个截面值必须有可见效果**（docs/30 §3.1.2「茎的最强一级辨识特征」）：
    trigonous / quadrangular 是**自定形**截面，其最小深度来自数据层系数；
    angular / grooved 的深度由 `rib_depth_ratio` 给出（schema：0 → 退化为 terete）。
    """
    cs = p.cross_section
    rib = float(np.clip(p.rib_depth_ratio, 0.0, 0.5))
    if cs == "terete":
        return np.ones_like(theta)
    if cs == "grooved":
        # schema：槽数 = rib_count；rib_count=0 时退化为 terete
        n = int(p.rib_count)
        if n <= 1:
            return np.ones_like(theta)
        return 1.0 - rib * (0.5 - 0.5 * np.cos(n * theta))
    if cs == "trigonous":
        n, floor = 3, float(_d("stem.coef.section_depth_trigonous"))
    elif cs == "quadrangular":
        n, floor = 4, float(_d("stem.coef.section_depth_quadrangular"))
    else:                                   # angular
        n = int(p.rib_count)
        if n <= 1:
            # schema：rib_count=0 合法，rib_depth_ratio=0 退化为 terete
            return np.ones_like(theta)
        floor = 0.0
    depth = rib * (1.0 - floor) + floor
    # schema §3.1.2：棱顶相对圆弧外接圆的凸出量 ÷ 局部半径 = rib_depth_ratio
    # → 棱顶半径 = 1 + depth；多边形内切于该外接圆
    poly = _rounded_polygon(theta, n)                 # ∈ [cos(π/n), 1]
    base = (1.0 + depth) * poly
    # 圆角：与余弦瓣混合，削平棱顶的尖角（docs/30 §3.1.2「圆角」）
    w = float(_d("stem.coef.section_corner_round"))
    base = (1.0 - w) * base + w * (1.0 + depth) * np.cos(n * theta)
    if p.wing_width > 0.0:
        ww = float(np.clip(p.wing_width, 0.0, 1.0))
        vdir = np.clip(np.cos(n * theta), 0.0, 1.0) ** 6
        base = base + ww * 0.5 * vdir
    return base


# ============================================================
# ② 轴线
# ============================================================

def _data_coef(key: str, fallback: float) -> float:
    """网格密度系数（数据层 schemas/_param_defaults.json::stem.mesh.*）。"""
    import io as _io
    import json as _json
    from pathlib import Path as _Path
    _root = _Path(__file__).resolve().parent.parent.parent
    try:
        _d = _json.load(_io.open(_root / "schemas/_param_defaults.json", encoding="utf-8"))
        return float(_d[key])
    except Exception:
        return float(fallback)


def _auto_n_theta(p: StemParams, radii=None) -> int:
    """环向段数：由**弦高误差**决定（默认 ≤1% 直径），而不是写死 36。

    直管周长 πD，n 边形弦高 = D/2·(1−cos(π/n))；要 ≤ e·D ⇒ n ≥ π/√(2e)。
    e=1% ⇒ n≈23；细茎最少 12 段，上限 36（数据层）。
    """
    import numpy as _np
    e = max(_data_coef("stem.mesh.max_chord_error_ratio", 0.01), 1e-4)  # 结构常数：弦高误差兜底 1%
    n = int(_np.ceil(_np.pi / _np.sqrt(2.0 * e)))
    n_min = 12
    n_max = int(_data_coef("stem.mesh.max_circum_segments", 36.0))  # 结构常数：环向段数上限兜底
    return int(_np.clip(n, n_min, n_max))


def _auto_n_seg(p: StemParams) -> int:
    """轴向段数：由**轴线转角**决定（每段 ≤3°）。直杆 6 段就够，弯秆自动加密。

    原来写死 72 段 ⇒ 1.8m 直管腔 72 圈 × 36 段 = 5,184 面/分支，且三角形 14:1 长条（sliver）。
    """
    import numpy as _np
    n_probe = 128
    uu = _np.linspace(0.0, 1.0, n_probe)
    try:
        _pts, tang = _axis_curve(p, n_probe, uu)
    except Exception:
        return int(_data_coef("stem.mesh.min_axial_segments", 6.0))  # 结构常数：轴向段数下限兜底
    t = _np.asarray(tang, _np.float64)
    t = t / _np.maximum(_np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    dots = _np.clip(_np.sum(t[1:] * t[:-1], axis=1), -1.0, 1.0)
    turn_deg = float(_np.degrees(_np.arccos(dots)).sum())
    step = max(_data_coef("stem.mesh.max_axial_turn_deg", 3.0), 0.5)
    n = int(_np.ceil(turn_deg / step))
    n_min = int(_data_coef("stem.mesh.min_axial_segments", 6.0))  # 结构常数：轴向段数下限兜底
    n_max = 72
    return int(_np.clip(n + n_min, n_min, n_max))


# ============================================================
# 自适应密度（docs/193 §2.11）：哨兵 -1 ⇒ 每根枝按「投影误差 ≤ 容差像素」反算
# ============================================================

def _auto_on(v) -> bool:
    """四个密度键的哨兵：`<0` 自动；`0` 关闭（旧行为）；`>0` 显式值（优先级最高）。"""
    return float(v or 0.0) < 0.0


def _px_per_mm(p: StemParams) -> float:
    """整株取景的画布比例（px/mm）= 参考画幅高度 ÷ 主轴长度。"""
    H = max(float(p.axis_length), 1.0) * float(p.ref_length_mm)   # 茎短于参考株高时按整株参考长度取景（docs/193 §2.11）
    return float(_d("stem.auto.ref_px")) / H


def _half_angle(x):
    """arccos(1 − x)，用 asin 形式保证 x→0 时的精度（arccos 在 1 附近导数发散）。"""
    return 2.0 * np.arcsin(np.sqrt(np.clip(0.5 * np.asarray(x, np.float64), 0.0, 1.0)))


def _auto_sides(r_mm, px) -> int:
    """分枝截面边数：弦高 r·(1−cos π/n) 投到画面 ≤ sag_px，按枝基部半径反算。

    硬约束：分枝边数 ≤ 主干边数（`_auto_trunk_sides`），不能比主干多边；
    最细的枝在画面里不足 1 px 宽，由条带（2 顶点）接管，不走圆管。
    法线由杠杆 3 写理想圆管法线，边数只决定轮廓。
    """
    r_mm = max(float(r_mm), 1e-9)
    x = float(_d("stem.auto.sag_px")) / max(r_mm * max(float(px), 1e-12), 1e-12)
    n = 2 if x >= 2.0 else int(np.ceil(np.pi / max(float(_half_angle(x)), 1e-12)))
    return int(np.clip(n, int(_d("stem.auto.min_sides")), _auto_trunk_sides()))


def _auto_trunk_sides() -> int:
    """主干截面：固定五边形（stem.auto.sides）。主干粗、在整株取景下轮廓占比小，
    法线补偿兜着色，不再按半径反算多边；分枝仍走 _auto_sides 反算。"""
    return int(np.clip(int(_d("stem.auto.sides")),
                       int(_d("stem.auto.min_sides")),
                       int(_d("stem.mesh.max_circum_segments"))))


def _adaptive_arc(pts, px, s_nodes=None):
    """把密折线按**实测弦偏差**重采样成环位（弧长坐标）；返回 s 数组或 None（不可用）。

    贪心放环（docs/193 §2.11）：从当前环往后逐点扩展，只要区间内密折线每点到弦的距离
    ≤ axis_px ÷ 画布比例，且区间总转角 ≤ max_turn_deg、弧长 ≤ max_seg_frac·枝长，就继续；
    第一次超差时在上一处落环。⇒ 弯处密、直处疏，**容差是硬保证**。
    （早先按圆弧矢高 R·(1−cos θ/2) 算预算：枝的弯曲集中在基部呈 V 形，同样转角下顶点离弦
    是圆弧的 2 倍，实测弦偏差 0.94 px > 容差 0.5。）
    `s_nodes`：必须落环的弧长位置（主干节点），并入后着生站仍落在节上。
    """
    P = np.asarray(pts, np.float64)
    n = len(P)
    if n < 3:
        return None
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    L = float(seg.sum())
    if L <= 1e-9:
        return None
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    T = np.diff(P, axis=0) / np.maximum(seg[:, None], 1e-12)
    th = np.arccos(np.clip(np.sum(T[1:] * T[:-1], axis=1), -1.0, 1.0))
    cth = np.concatenate([[0.0, 0.0], np.cumsum(th)])     # 顶点 j 的累计转角（错开一位）
    cth = cth[:n]
    e = float(_d("stem.auto.axis_px")) / max(float(px), 1e-12)          # 容差（mm）
    dmax = float(_d("stem.auto.max_seg_frac")) * L
    thmax = np.radians(float(_d("stem.auto.max_turn_deg")))
    n_min = int(_d("stem.auto.min_rings"))
    n_max = int(_d("stem.auto.max_rings"))

    def _dev(i, j):
        """区间 [i, j] 内密折线各点到弦 P_iP_j 的最大距离。"""
        d = P[i:j + 1] - P[i]
        ab = P[j] - P[i]
        t = np.clip(d @ ab / max(float(ab @ ab), 1e-18), 0.0, 1.0)
        return float(np.sqrt(((d - t[:, None] * ab) ** 2).sum(axis=1)).max())

    pick = [0]
    i = 0
    while i < n - 1:
        best = i + 1
        j = i + 1
        while j < n and arc[j] - arc[i] <= dmax and cth[j] - cth[i] <= thmax:
            if _dev(i, j) > e:
                break
            best = j
            j += 1
        pick.append(best)
        i = best
    # 最少环数：在弧长最长的区间中点附近的密顶点处加环
    while len(pick) < n_min:
        k = int(np.argmax(np.diff(arc[pick])))
        lo, hi = pick[k], pick[k + 1]
        cand = [v for v in range(lo + 1, hi) if v not in pick]
        if not cand:
            break
        mid = 0.5 * (arc[lo] + arc[hi])
        pick.insert(k + 1, min(cand, key=lambda v: abs(arc[v] - mid)))
    pick = sorted(set(pick))
    if len(pick) > n_max:                    # 极端扭曲枝：等间隔抽稀（此时容差不再保证）
        keep = np.unique(np.round(np.linspace(0, len(pick) - 1, n_max)).astype(int))
        pick = [pick[k] for k in keep]
    s = arc[np.asarray(pick, np.int64)]
    if s_nodes is not None and len(s_nodes):
        s = np.unique(np.concatenate([s, np.asarray(s_nodes, np.float64)]))
    return s


def _resample_arc(pts, tang, radii, uu, s):
    """按弧长坐标 s 线性重采样（点 / 切线 / 半径 / 轴参数），端点保持不变。"""
    pts = np.asarray(pts, np.float64)
    tang = np.asarray(tang, np.float64)
    radii = np.asarray(radii, np.float64)
    uu = np.asarray(uu, np.float64)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-12])
    if not keep.all():
        pts, tang, radii, uu = pts[keep], tang[keep], radii[keep], uu[keep]
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])

    def _ip(a):
        return np.stack([np.interp(s, cum, a[:, i]) for i in range(a.shape[1])], 1)

    t = _ip(tang)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    return _ip(pts), t, np.interp(s, cum, radii), np.interp(s, cum, uu)


def _trunk_node_arc(p: StemParams, pts, uu):
    """主干节点的弧长位置；无节点（或仅 1 个）返回 None。"""
    if not bool(getattr(p, "has_nodes", True)):
        return None
    npos = np.asarray(_node_positions(p), np.float64)
    if len(npos) < 2:
        return None
    uu = np.asarray(uu, np.float64)
    seg = np.linalg.norm(np.diff(np.asarray(pts, np.float64), axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    return np.interp(np.clip(npos, 0.0, 1.0), uu, arc)


def _sample_u(p: StemParams, n_seg=72):
    """轴向采样位置：**必须包含每个节点位置**。

    否则节点处没有顶点环，节环/叶痕会被插值抹掉（实测 u=0.12 与步长 1/72 不对齐）。
    """
    # `has_nodes=False`（子枝就是这种）必须走均匀采样。
    # ⚠ 早先只判断 `len(npos) < 2`，而 `_node_positions` 不看 `has_nodes`，
    #   于是子枝仍按**父秆的节数**采样：竹子 30 节 → 每根枝 181 圈（6588 顶点），
    #   174 根枝 = 整株 99.5% 的顶点全是枝（实测 115 万顶点里 114.6 万是枝）。
    if not bool(getattr(p, "has_nodes", True)):
        return np.linspace(0.0, 1.0, n_seg)
    npos = _node_positions(p)
    if len(npos) < 2:
        return np.linspace(0.0, 1.0, n_seg)
    # 防御：节位置若没覆盖到轴顶（internode_length × count < axis_length），
    # 采样只到 u=1/3 ⇒ 整根茎被**静默截短**（实测 900mm 花梗只长 300mm）。
    # 这里补一个轴顶节，保证采样覆盖整根轴（顶节 = 最后一节到顶端）。
    npos = np.asarray(npos, np.float64)
    if npos[-1] < 1.0 - 1e-9:
        npos = np.concatenate([npos, [1.0]])
    segs = []
    for i in range(len(npos) - 1):
        a, b = float(npos[i]), float(npos[i + 1])
        # 每节间**至少 6 圈**：节环的 σ 是节间长的 ~10%，只有 2 圈时节点峰
        # 会被相邻环插值掉（实测竹子 31 节时秆径剖面完全平，看不出节）。
        k = max(6, int(round((b - a) * n_seg)))
        segs.append(np.linspace(a, b, k, endpoint=False))
    segs.append(np.array([float(npos[-1])]))
    uu = np.concatenate(segs)
    return np.unique(np.clip(uu, 0.0, 1.0))


# 数学常数：一整圈的角度（180° 的 2 倍；用于角度→弧度换算，非观感参数）
_DEG = 180.0   # 数学常数：半圈角度（角度→弧度换算用）


_AXIS_CURVE_CACHE = {}
_AXIS_CURVE_HITS = [0]


def _axis_key(p: StemParams, uu):
    """轴线只依赖这几个量（与截面边数/环距无关）⇒ 同参数的枝可复用。

    实测整株 5,756 根枝里大量枝的 (长, 曲率, 下垂, 种) 完全一致（同比例子枝），
    每根都从头积分一遍 = 白算。键取到 1e-6 精度，够区分生物学差异、又能命中复用。
    """
    key = (round(float(p.axis_length), 6), round(float(p.ref_length_mm), 6),
           round(float(p.curvature), 6), round(float(p.curvature_direction_deg), 3),
           round(float(getattr(p, "droop_override_deg", 0.0) or 0.0), 3),
           str(p.habit), str(p.branching_pattern), int(p.internode_count),
           int(getattr(p, "global_seed", 0) or 0),
           bool(getattr(p, "disable_tropism", False)),
           None if uu is None else (len(uu), round(float(uu[0]), 6), round(float(uu[-1]), 6)))
    return key


def _axis_curve(p: StemParams, n=72, uu=None):
    """habit + curvature + curvature_direction_deg → 三维轴线。

    带**结果缓存**（2026-11-24）：参数相同的枝只积分一次（键见 `_axis_key`）。
    返回副本，调用方可安全原地改（`_apply_top_bend` 等）。
    """
    _k = _axis_key(p, uu)
    _hit = _AXIS_CURVE_CACHE.get(_k)
    if _hit is not None:
        _AXIS_CURVE_HITS[0] += 1
        return _hit[0].copy(), _hit[1].copy()
    _ret = _axis_curve_impl(p, n=n, uu=uu)
    if len(_AXIS_CURVE_CACHE) > 4096:
        _AXIS_CURVE_CACHE.clear()
    _AXIS_CURVE_CACHE[_k] = _ret
    return _ret[0].copy(), _ret[1].copy()


def _axis_curve_impl(p: StemParams, n=72, uu=None):
    """`_axis_curve` 的实现体（无缓存）。"""
    L = float(p.axis_length) * float(p.ref_length_mm)
    cd = float(np.deg2rad(p.curvature_direction_deg))
    bend = np.array([np.sin(cd), 0.0, np.cos(cd)])
    bend -= np.array([0.0, 1.0, 0.0]) * bend[1]
    if np.linalg.norm(bend) < 1e-9:
        bend = np.array([0.0, 0.0, 1.0])
    bend /= np.linalg.norm(bend)

    if uu is None:
        uu = np.linspace(0.0, 1.0, n)
    if p.habit == "erect":
        d0 = np.array([0.0, 1.0, 0.0])
    elif p.habit == "ascending":
        d0 = np.array([float(_d("stem.coef.habit_ascending_xy")),
                       float(_d("stem.coef.habit_ascending_y")), 0.0])
    elif p.habit == "prostrate":
        d0 = np.array([float(_d("stem.coef.habit_prostrate_xy")),
                       float(_d("stem.coef.habit_prostrate_y")), 0.0])
    elif p.habit == "creeping":
        d0 = np.array([float(_d("stem.coef.habit_creeping_xy")),
                       float(_d("stem.coef.habit_creeping_y")), 0.0])
    elif p.habit == "climbing":
        d0 = np.array([float(_d("stem.coef.habit_climbing_xy")),
                       float(_d("stem.coef.habit_climbing_y")), 0.0])
    else:                                   # twining
        helix_r = float(_d("stem.coef.twine_radius_frac")) * L
        turns = 2.0
        t = uu
        ang = 2.0 * np.pi * turns * t
        pts = np.stack([helix_r * np.cos(ang), L * t, helix_r * np.sin(ang)], -1)
        tang = np.gradient(pts, axis=0)
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
        return pts, tang

    if p.branching_pattern == "sympodial":
        # 合轴分枝：主轴由侧枝接替 → 轴呈曲折（每段交替倾斜）
        nseg = max(2, int(p.internode_count))
        seg = L / nseg
        zig = float(np.deg2rad(float(_d("stem.coef.sympodial_zigzag_deg"))))
        pts_l = [np.zeros(3)]
        cur = np.array([0.0, 1.0, 0.0])
        cur_p = np.zeros(3)
        steps = 8
        for i in range(nseg):
            a = zig * (1.0 if i % 2 == 0 else -1.0)
            ca, sa = np.cos(a), np.sin(a)
            cur = np.array([cur[0] * ca + cur[2] * sa, cur[1],
                             -cur[0] * sa + cur[2] * ca])
            cur = cur / max(np.linalg.norm(cur), 1e-12)
            for k in range(1, steps + 1):
                pts_l.append(cur_p + cur * seg * k / steps)
            cur_p = cur_p + cur * seg
        dense = np.asarray(pts_l)
        # 按归一化弧长重采样到 uu
        dd = np.linalg.norm(np.diff(dense, axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(dd)])
        arc /= max(arc[-1], 1e-12)
        pts = np.stack([np.interp(uu, arc, dense[:, k]) for k in range(3)], -1)
        tang = np.gradient(pts, axis=0)
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
        return pts, tang

    d0 /= np.linalg.norm(d0)
    theta = float(np.clip(p.curvature, 0.0, 1.0)) * np.pi
    u = uu
    # ══ 植物学弯曲模型（向性 + 自然噪声）══
    # 参考文献做法：茎的形态 = **向重力性（gravitropism）** + **向光性（phototropism）**
    # + **自然不直（circumnutation / 微环境噪声）** 的沿轴累积曲率（Prusinkiewicz 的
    # tropism-based 生长模型、L-system 里 direction = normalize(d + κ·ds)）。
    # 每一步把"曲率向量"投影到当前切线的法平面，再归一化 ⇒ 不会把轴拉长/翻折。
    _g0 = float(_d("stem.tropism.gravity_total_deg"))    # 总弯（度/整段）
    if float(getattr(p, "droop_override_deg", 0.0) or 0.0) > 0.0:
        _g0 = float(p.droop_override_deg)                # 顶端延长枝：重力下垂覆盖
    _l0 = float(_d("stem.tropism.light_total_deg"))
    _n0 = float(_d("stem.tropism.noise_deg"))
    _wl = max(float(_d("stem.tropism.noise_wavelength")), 0.05)
    _oct = max(1, int(_d("stem.tropism.noise_octaves")))
    _turn_max = np.deg2rad(float(_d("stem.tropism.max_total_turn_deg")))
    if bool(getattr(p, "disable_tropism", False)):
        # 关闭有偏方向积分：重力/光/噪声不参与，避免噪声触发重力屈曲导致整冠同向偏
        _g0 = _l0 = _n0 = 0.0
    _use_tropism = (abs(_g0) + abs(_l0) + abs(_n0)) > 1e-6

    if (not _use_tropism) or theta > 1e-6:
        # 有自然弯曲（curvature>0）时仍先走解析圆弧（保持旧口径），再叠向性/噪声
        if theta < 1e-6:
            pts = d0[None, :] * (L * u)[:, None]
        else:
            R = L / theta
            pts = (R * (np.sin(u * theta)[:, None] * d0[None, :]
                        + (1.0 - np.cos(u * theta))[:, None] * bend[None, :]))
        tang = np.gradient(pts, axis=0)
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)

    if _use_tropism:
        from ..rng import sub_rng, derive_seed
        # 种子决定的噪声相位（同一 seed 完全确定；换 seed 换形态，但幅度受 _n0 夹住）
        _rng = sub_rng(int(getattr(p, "global_seed", 0) or 0), "stem.tropism")
        _ph = _rng.uniform(0.0, 2.0 * np.pi, size=(_oct, 2))
        _amp = 1.0 / (1.0 + np.arange(_oct))            # 1/f 谱（低频为主，符合植物自然弯曲）
        _amp = _amp / _amp.sum()
        # 积分：从同一方向 d0 出发，按 s 步进
        # ⚠ **标量版**（2026-11-24 性能）：这段原来是每步 4~6 次 numpy 调用
        #   （dot / cross / norm / 加法），实测 5,756 根枝 × ~11 步 = **24.9 万次
        #   np.cross**，占整株生成 18.8 s 里的 9.3 s。方向更新本身是**串行**的
        #   （dvec 依赖上一步），无法整段向量化；但可以把三元向量拆成 float 标量，
        #   用 math.sqrt/sin 算 ⇒ 同一算法、逐位等价（同 seed 结果不变），只是去掉
        #   numpy 的 per-call 开销。
        import math as _m
        nsteps = max(8, len(uu) - 1)
        ds = L / nsteps
        _dn = math.sqrt(sum(float(x) * float(x) for x in d0))
        dx, dy, dz = (float(x) / _dn for x in d0)
        px = py = pz = 0.0
        P_list = [[0.0, 0.0, 0.0]]
        S_list = [0.0]
        bx, by, bz = (float(x) for x in bend)
        # base_dir = cross(bend, d0)（不足阈值时退 x 轴）
        cdx, cdy, cdz = (by * dz - bz * dy, bz * dx - bx * dz, bx * dy - by * dx)
        cn = math.sqrt(cdx * cdx + cdy * cdy + cdz * cdz)
        if cn < 1e-9:
            cdx, cdy, cdz, cn = 1.0, 0.0, 0.0, 1.0
        cdx, cdy, cdz = cdx / cn, cdy / cn, cdz / cn
        _ph0 = [float(x) for x in _ph[:, 0]]
        _ph1 = [float(x) for x in _ph[:, 1]]
        _amp_l = [float(x) for x in _amp]
        _lam_l = [float(_wl / (2 ** o)) for o in range(_oct)]
        # 常数外提：角度→弧度 / 每单位长度
        _K = (np.pi / _DEG) / L
        for i in range(nsteps):
            sfrac = (i + 0.5) / nsteps
            kx = ky = kz = 0.0
            if abs(_g0) > 1e-9:
                # grav = (0,-1,0)：gp = grav - (grav·d) d，grav·d = -dy
                # grav·d = -dy ⇒ gp = grav - (grav·d) d = (dy·dx, -1+dy², dy·dz)
                gpx, gpy, gpz = dy * dx, -1.0 + dy * dy, dy * dz
                gn = math.sqrt(gpx * gpx + gpy * gpy + gpz * gpz)
                if gn > 1e-9:
                    _c = (_g0 * _K) / gn
                    kx += _c * gpx; ky += _c * gpy; kz += _c * gpz
            if abs(_l0) > 1e-9:
                # up = (0,1,0)：up·d = dy
                lpx, lpy, lpz = -dy * dx, 1.0 - dy * dy, -dy * dz
                ln = math.sqrt(lpx * lpx + lpy * lpy + lpz * lpz)
                if ln > 1e-9:
                    _c = (_l0 * _K) / ln
                    kx += _c * lpx; ky += _c * lpy; kz += _c * lpz
            if theta > 1e-6:
                _kb = theta / max(L, 1e-9)
                _bn_dot = bx * dx + by * dy + bz * dz
                bpx, bpy, bpz = bx - _bn_dot * dx, by - _bn_dot * dy, bz - _bn_dot * dz
                _bn = math.sqrt(bpx * bpx + bpy * bpy + bpz * bpz)
                if _bn > 1e-9:
                    kx += _kb * bpx / _bn; ky += _kb * bpy / _bn; kz += _kb * bpz / _bn
            if abs(_n0) > 1e-9:
                nz = 0.0
                nz2 = 0.0
                for o in range(_oct):
                    _lam = _lam_l[o]
                    _a = _amp_l[o]
                    _t = 2.0 * np.pi * sfrac / max(_lam, 1e-3)
                    nz += _a * _m.sin(_t + _ph0[o])
                    nz2 += _a * _m.sin(_t + _ph1[o])
                # cross(dvec, base_dir)
                qx = dy * cdz - dz * cdy
                qy = dz * cdx - dx * cdz
                qz = dx * cdy - dy * cdx
                _c = _n0 * _K
                kx += _c * (nz * cdx + nz2 * qx)
                ky += _c * (nz * cdy + nz2 * qy)
                kz += _c * (nz * cdz + nz2 * qz)
            dx += kx * ds; dy += ky * ds; dz += kz * ds
            _n = math.sqrt(dx * dx + dy * dy + dz * dz)
            if _n > 1e-12:
                dx /= _n; dy /= _n; dz /= _n
            px += dx * ds; py += dy * ds; pz += dz * ds
            P_list.append([px, py, pz])
            S_list.append((i + 1) / nsteps)
        P_arr = np.asarray(P_list)
        S_arr = np.asarray(S_list)
        pts = np.stack([np.interp(uu, S_arr, P_arr[:, j]) for j in range(3)], -1)
        tang = np.gradient(pts, axis=0)
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
    # 花茎段弯曲进茎自身脊柱（docs/116）
    pts, tang = _apply_top_bend(pts, tang, p, L, uu, bend)
    return pts, tang


# ============================================================
# ③ 径向分布
# ============================================================


def _apply_top_bend(pts, tang, p, L, uu, bend_dir):
    """花茎段弯曲叠到轴线末端一段（docs/116）：u >= 1-length_ratio 沿圆弧重积分。

    弯的是**茎自己的轴线** => 关键点位(u=1)自带弯后切向，花盘挂在点位上不错位。
    """
    fs = getattr(p, "flower_stem", None)
    if fs is None or not fs.enabled:
        return pts, tang
    beta = float(np.deg2rad(fs.bend_deg))
    if abs(beta) < 1e-9:
        return pts, tang
    uu = np.asarray(uu, np.float64)
    u0 = 1.0 - float(np.clip(fs.length_ratio, 0.0, 1.0))
    i0 = max(1, min(int(np.searchsorted(uu, u0)), len(uu) - 1))
    base = np.asarray(pts[i0 - 1], np.float64)
    t0 = np.asarray(tang[i0 - 1], np.float64)
    t0 = t0 / max(float(np.linalg.norm(t0)), 1e-12)
    d1 = np.asarray(bend_dir, np.float64) - t0 * float(np.dot(bend_dir, t0))
    if float(np.linalg.norm(d1)) < 1e-9:
        d1 = np.cross(t0, np.array([0.0, 0.0, 1.0]))
        if float(np.linalg.norm(d1)) < 1e-9:
            d1 = np.cross(t0, np.array([1.0, 0.0, 0.0]))
    d1 = d1 / max(float(np.linalg.norm(d1)), 1e-12)
    P = np.asarray(pts, np.float64)
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    seg_arc = max(float(arc[-1] - arc[i0 - 1]), 1e-6)
    R_arc = seg_arc / abs(beta)
    out_p = np.array(P, np.float64, copy=True)
    out_t = np.array(tang, np.float64, copy=True)
    denom = max(float(uu[-1]) - float(uu[i0 - 1]), 1e-12)
    for i in range(i0, len(uu)):
        sfrac = (float(uu[i]) - float(uu[i0 - 1])) / denom
        a = beta * sfrac
        out_p[i] = base + R_arc * (np.sin(a) * t0 + (1.0 - np.cos(a)) * d1)
        tv = np.cos(a) * t0 + np.sin(a) * d1
        out_t[i] = tv / max(float(np.linalg.norm(tv)), 1e-12)
    return out_p, out_t


def _node_positions(p: StemParams):
    """节点在轴上的归一化位置。

    schema §3.1.3：`internode_length` = 相邻节点的轴向距离（相对 ref_length），
    `internode_count` = 该段上的节间数。两者都给时，**internode_length 优先**，
    节间数由它决定（否则 `internode_length/diameter_base` 这个鉴别点会失效）。
    """
    nseg = max(0, int(p.internode_count))
    ilen = float(p.internode_length)
    total = float(p.axis_length)
    if ilen > 1e-9 and nseg > 0:
        k = int(min(nseg, max(1, math.floor(total / ilen + 1e-9))))
        # ⚠ 2026-11-09：internode_count 被 internode_length 反推后截断曾**完全静默**。
        #   现在显式提示一次（每进程仅一次），避免"写了 count 却不生效"查不出来。
        if k < nseg and not globals().get("_WARNED_NODE_TRUNC", False):
            globals()["_WARNED_NODE_TRUNC"] = True
            import sys as _sys
            print("[stem] ⚠ internode_count=%d 与 internode_length=%.4f 冲突，"
                  "实际按 %d 节（count 被反推截断）" % (nseg, ilen, k), file=_sys.stderr)
        pos = np.array([j * ilen / total for j in range(k + 1)])
    elif nseg > 0:
        pos = np.linspace(0.0, 1.0, nseg + 1)
    else:
        pos = np.array([0.0, 1.0])
    return pos


def _tip_merge_scale(p: StemParams):
    """末梢末环残留半径系数 k ∈ [tip_merge_min_ratio, tip_merge_max_ratio]。

    不新增顶点、不封极点：末环自身顶点向环心按 k 收缩，k 由该枝子种子派生，
    同 seed 可复现；区间默认 1/5 ~ 1/2（docs/30 §2.2b 末环啮合口径）。
    """
    lo = float(_d("stem.coef.tip_merge_min_ratio"))
    hi = float(_d("stem.coef.tip_merge_max_ratio"))
    rng = sub_rng(int(getattr(p, "global_seed", 0) or 0), "stem.tip.merge_scale")
    return float(np.clip(rng.uniform(lo, hi), lo, hi))


def _radius_profile(p: StemParams, u):
    """diameter_base → diameter_tip，含量化锥度（stem_diameter_profile）。"""
    ref = float(p.ref_length_mm)
    r0 = 0.5 * float(p.diameter_base) * ref
    r1 = 0.5 * float(p.diameter_tip) * ref
    u = np.asarray(u, np.float64)
    prof = float(np.clip(p.stem_diameter_profile, -1.0, 1.0))
    e = float(np.exp(-prof * 1.2))
    # **单调收细**：r(u) = r1 + (r0 − r1)·(1−u)^e
    #   旧式 r0·(1−u)^e + r1·u 在 e>1 时会**中间细、顶端又鼓回来**（纺锤），
    #   顶端那一段外翻 ⇒ 花与茎之间像多了一截"绿锥"（2026-11-05 振东用部位配色 debug 查出）。
    r = r1 + (r0 - r1) * np.power(np.clip(1.0 - u, 0.0, 1.0), e)
    return np.maximum(r, max(r1 * 0.2, 1e-4))  # 结构常数：半径下限（相对父环 20%）


def _node_offset(u, theta, p: StemParams):
    """节点处的半径修正量（相对半径的比例）。

    **节 = 环状隆起**，不是凹坑（植物学：节点处周径最大，带环纹/叶痕）。
    node_trace 四型：
        collar  环状膨大
        ridge   纵脊在节点处加强
        scar    叶痕（单侧凹陷）
        annular 环痕（窄环唇 + 环内略凹）
    """
    out = np.zeros_like(u)
    if not p.has_nodes or int(p.internode_count) <= 0:
        return out
    npos = _node_positions(p)
    nseg = max(1, len(npos) - 1)
    depth = float(_d("stem.coef.node_ring_depth"))
    wfrac = float(_d("stem.coef.node_ring_width_frac"))
    w = wfrac / nseg
    # node_ring_count = 0 ⇒ **不要节环**（老树干应平滑，只有纵裂；默认 1 ⇒ 其它物种不变）
    nring = max(0, int(p.node_ring_count))
    for nd in ([] if nring == 0 else npos[1:-1]):
        for j in range(nring):
            c = nd + (j - (nring - 1) / 2.0) * (w * float(_d("stem.coef.node_ring_offset_frac")))
            bump = np.exp(-((u - c) / w) ** 2)
            if p.node_trace == "collar":
                out = out + depth * bump
            elif p.node_trace == "ridge":
                # 纵脊：节处环状隆起 + 沿单一方位的纵脊（不依赖截面棱数）
                lat = np.clip(np.cos(theta), 0.0, 1.0) ** 6
                out = out + depth * bump * (0.5 + 0.5 * lat)
            elif p.node_trace == "scar":
                # 居中角差（[-π,π)），叶痕位于 θ=0 方位
                dth = np.mod(theta + np.pi, 2 * np.pi) - np.pi
                g = np.exp(-(dth / float(_d("stem.coef.node_scar_width"))) ** 2)
                out = out - depth * float(_d("stem.coef.node_scar_depth_frac")) * bump * g
            else:                                  # annular
                ring = np.exp(-((u - c) / (w * 0.35)) ** 2)
                out = out + depth * float(_d("stem.coef.node_annular_lip_frac")) * bump \
                           - depth * float(_d("stem.coef.node_annular_dip_frac")) * ring
    return out


# ============================================================
# ④ 扫掠
# ============================================================

def _cross3(ax, ay, az, bx, by, bz):
    """三元标量叉积 → ndarray(3)。

    与 `np.cross` 是同一组表达式（ay·bz − az·by, az·bx − ax·bz, ax·by − ay·bx）⇒ 逐位一致；
    省掉的是 numpy 每次调用的参数调度开销（实测整株 9 万次调用里单次开销远大于计算本身）。
    只给**逐环/逐枝的热循环**用；整段 (n,3) 数组的叉积仍用 `np.cross`。
    """
    return np.array([ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx])


def stem_twist_deg(p, u):
    """沿轴累积扭转角（°），u 为归一化轴向位置（接受标量或数组）。

    植物学依据（spiral grain，Kubler 1991 / Ponderosa pine 30–50° 纹角）：
    木质部纤维绕轴斜行，成熟茎上表现为**截面缓慢旋转**；转多少度由
    `twist_deg_per_m × 轴长(m)` 给出。螺旋角在幼木（基部附近）偏大，故取线性累积
    作为一阶近似 —— 再高阶的分布对 200 mm 级观感无分辨力，不引入额外自由度。
    """
    tau = float(getattr(p, "twist_deg_per_m", 0.0) or 0.0)
    arr = np.asarray(u, np.float64)
    if abs(tau) < 1e-12:
        return np.zeros_like(arr)
    L_mm = float(getattr(p, "axis_length", 1.0)) * float(getattr(p, "ref_length_mm", 1.0))
    return tau * (L_mm / 1000.0) * arr


def _apply_meander(pts, tang, p: StemParams):
    """中轴蛇形扰动（circumnutation 的形态残留）。

    与 `curvature` 的分工：curvature 是**单方向整体挠度**（茎朝一侧拱），蛇形是
    **沿轴低频摆动**（先偏一侧、过中线、再偏另一侧）。真实茎两者都有：Darwin 1880
    记录生长中的茎尖"依次弯向罗盘各向、顶端画椭圆"，成熟后在茎上留下缓慢的波动。

    包络取 (s/L)^0.7 —— 基部木质化固定、越到梢部摆幅越大；u=0 处位移恒为 0，
    所以基部接缝（`base_ring_pos`）与焊接关系不被动到。

    二阶分量 0.35 倍、1.7 倍频：纯粹为了打破"整株共面"，否则从一个角度看是 S 形、
    转 90° 就成了一条直线。
    """
    amp = float(getattr(p, "meander_amp_ratio", 0.0) or 0.0)
    jit = float(getattr(p, "nutation_jitter_ratio", 0.0) or 0.0)
    n = len(pts)
    if (amp <= 1e-9 and jit <= 1e-9) or n < 3:
        return pts, tang

    L = max(float(p.axis_length) * float(p.ref_length_mm), 1e-6)
    uu = np.linspace(0.0, 1.0, n)
    t0 = np.asarray(tang[0], np.float64)
    t0 = t0 / max(float(np.linalg.norm(t0)), 1e-12)
    ref = np.array([0.0, 1.0, 0.0])
    if abs(float(np.dot(t0, ref))) > _ORTHO_EPS:
        ref = np.array([1.0, 0.0, 0.0])
    e1 = np.cross(t0, ref)
    e1 /= max(float(np.linalg.norm(e1)), 1e-12)
    e2 = np.cross(t0, e1)

    env = np.power(uu, 0.7)
    d = np.zeros((n, 3), np.float64)
    if amp > 1e-9:
        ph = np.deg2rad(float(getattr(p, "meander_phase_deg", 0.0) or 0.0))
        ang = 2.0 * np.pi * float(getattr(p, "meander_waves", 0.0) or 0.0) * uu + ph
        # 主轴分量：cos → 两端同侧、中间过中线（S 形）；相位决定先偏哪边
        d += (amp * L) * env[:, None] * np.cos(ang)[:, None] * e1[None, :]
        d += (amp * L * 0.35) * env[:, None] * np.sin(ang * 1.7)[:, None] * e2[None, :]
    if jit > 1e-9:
        # 逐节微摆：三个不可通约频率叠加 = 平滑确定性噪声（无 RNG 状态，重跑逐位一致）
        _s = int(getattr(p, "global_seed", 0) or 0)
        acc = np.zeros(n, np.float64)
        for _k, (_f, _ph) in enumerate(((3.1, 0.7), (5.7, 2.1), (9.3, 4.4))):
            acc += np.sin(2.0 * np.pi * _f * uu + _ph + 0.37 * ((_s + _k) % 17))
        acc /= 3.0
        d += (jit * L) * env[:, None] * acc[:, None] * e2[None, :]

    pts = np.asarray(pts, np.float64) + d
    # 切线按位移后的折线重算（中心差分）—— 否则环截面仍朝旧方向，蛇形处出现斜切台阶
    t = np.empty_like(pts)
    t[1:-1] = pts[2:] - pts[:-2]
    t[0] = pts[1] - pts[0]
    t[-1] = pts[-1] - pts[-2]
    tn = np.linalg.norm(t, axis=1)
    tn[tn < 1e-12] = 1.0
    return pts, t / tn[:, None]



def _sweep(pts, tang, radii, p: StemParams, n_theta=36, uu=None,
           base_ring_pos=None):
    """平行移动标架（RMF）扫掠，避免扭转退化。

    `base_ring_pos`：若给出，第 0 环的**位置**直接取父枝那一圈（完全重合），
    合并时由 `weld_meshes` 把两圈顶点合并为同一圈 → 真正连续的骨架，
    不是「两根管子插在一起」（樱花树 2026-10-31 失败经验 1）。
    """
    n = len(pts)
    if uu is None:
        uu = np.linspace(0.0, 1.0, n)
    a = np.abs(tang[0]); ref = np.zeros(3); ref[int(np.argmin(a))] = 1.0
    U = np.zeros((n, 3))
    U[0] = np.cross(tang[0], ref); U[0] /= max(np.linalg.norm(U[0]), 1e-12)
    for i in range(1, n):
        _t0, _t1 = tang[i - 1], tang[i]
        ax = _cross3(_t0[0], _t0[1], _t0[2], _t1[0], _t1[1], _t1[2])
        sn = np.linalg.norm(ax)
        cs = float(np.clip(np.dot(tang[i - 1], tang[i]), -1.0, 1.0))
        if sn < 1e-9:
            U[i] = U[i - 1] if cs > 0 else -U[i - 1]
            continue
        ax /= sn
        ang = np.arctan2(sn, cs)
        u = U[i - 1]
        U[i] = (u * np.cos(ang)
                + _cross3(ax[0], ax[1], ax[2], u[0], u[1], u[2]) * np.sin(ang)
                + ax * np.dot(ax, u) * (1.0 - np.cos(ang)))
        U[i] -= tang[i] * np.dot(U[i], tang[i])
        U[i] /= max(np.linalg.norm(U[i]), 1e-12)
    V = np.cross(tang, U)

    # 螺旋纹理（spiral grain）：截面标架整体绕切线旋转 θ(s)=∫τds。
    # 只在此处转几何是不够的 —— 着生站（叶/花）必须用同一角度，见 hosts.py。
    _tw = float(getattr(p, "twist_deg_per_m", 0.0) or 0.0)
    if abs(_tw) > 1e-12:
        _a = np.deg2rad(stem_twist_deg(p, uu))
        _c, _s = np.cos(_a)[:, None], np.sin(_a)[:, None]
        U, V = U * _c + V * _s, V * _c - U * _s

    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    shape = _cross_profile(th, p)                       # ①
    nodef = _node_offset(uu[:, None], th[None, :], p)    # ③（节点）
    rad = radii[:, None] * shape[None, :] * (1.0 + nodef)
    ct, st = np.cos(th)[None, :], np.sin(th)[None, :]

    pos = (pts[:, None, :]
           + U[:, None, :] * (rad * ct)[..., None]
           + V[:, None, :] * (rad * st)[..., None]).reshape(-1, 3)
    nrm = (U[:, None, :] * ct[..., None] + V[:, None, :] * st[..., None]
           ).reshape(-1, 3)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)

    idx = np.arange(n * n_theta).reshape(n, n_theta)
    if base_ring_pos is not None:
        # 第 0 环**位置**改用父枝那一圈（完全重合）→ 后续 weld 会合并成同一圈顶点
        pos[:n_theta] = np.asarray(base_ring_pos, np.float64)
    a_ = idx[:-1].ravel(); b_ = idx[1:].ravel()
    a_r = np.roll(idx[:-1], -1, axis=1).ravel()
    b_r = np.roll(idx[1:], -1, axis=1).ravel()
    f = np.concatenate([np.stack([a_, b_, b_r], 1), np.stack([a_, b_r, a_r], 1)], 0)

    # 端盖（schema §3.1.2 is_pith_solid：截面中心实心 / 中空，只影响横切端面）
    wall = float(_d("stem.coef.pith_wall_ratio"))
    extra_pos, extra_f, extra_n = [], [], []
    extra_u, extra_th, extra_r = [], [], []
    for end, sgn in ((0, -1), (n - 1, 1)):
        ring_i = idx[end]
        ctr = pts[end].copy()
        if end == n - 1 and bool(getattr(p.assembly, "open_tip", False)):
            # 顶生花：不封平盖，改在同一管内收一个**短花托颈**到极点（线性快速收窄），
            # 长度只到花基部内，极点藏进花的 receptacle ⇒ 无硬开口环、无间隙、无法兰。
            r_base = float(np.asarray(rad[end], np.float64).mean())
            # 花托颈也是锥：长度按半径自动（open_tip_length_ratio），不再用 0.5×r 的钝头；
            # 末环留 12% 半径的圆鼻后封极点，与 tapered_tip 同一套口径（docs/30 §2.2b）。
            nlen = max(r_base * float(_d("stem.coef.open_tip_length_ratio")),
                       float(_d("stem.coef.tip_cap_length_min_mm")))
            t0 = np.asarray(tang[end], np.float64)
            base_ring_v = np.asarray(pos[ring_i], np.float64)
            ncap = max(4, int(_d("stem.coef.tip_cone_rings")))
            _nose_o = float(np.clip(_d("stem.coef.tip_cap_nose_frac"), 0.0, 0.9))
            _nose_ro = float(np.clip(_d("stem.coef.tip_cap_nose_radius_ratio"), 0.0, 0.9))
            _nm = max(3, ncap - 2)
            _uso = [(1.0 - _nose_o) * (jj + 1) / float(_nm) for jj in range(_nm)]
            if _nose_o > 0.0:
                _uso.append(1.0 - 0.5 * _nose_o)
            prev = [int(x) for x in ring_i]
            for uj in _uso:
                cj = np.asarray(ctr, np.float64) + t0 * (uj * nlen)
                if _nose_o <= 0.0 or uj <= 1.0 - _nose_o:
                    _so = min(uj / max(1.0 - _nose_o, 1e-9), 1.0)
                    rj = r_base * (1.0 - (1.0 - _nose_ro) * _so)
                else:
                    _so = (uj - (1.0 - _nose_o)) / _nose_o
                    rj = r_base * _nose_ro * float(np.cos(0.5 * np.pi * min(_so, 1.0)))
                ringv = cj[None] + (base_ring_v - np.asarray(ctr)) * (rj / max(r_base, 1e-12))
                ii = len(pos) + len(extra_pos)
                extra_pos.extend(list(ringv))
                rad_u = (ringv - cj) / max(rj, 1e-9)
                nn = rad_u + t0[None]
                extra_n.extend(list(nn / np.linalg.norm(nn, axis=1, keepdims=True)))
                extra_u.extend([uu[end]] * n_theta); extra_th.extend(list(th))
                extra_r.extend([rj] * n_theta)
                cur = [ii + k for k in range(n_theta)]
                for k in range(n_theta):
                    k1 = (k + 1) % n_theta
                    extra_f.append((prev[k], prev[k1], cur[k1]))
                    extra_f.append((prev[k], cur[k1], cur[k]))
                prev = cur
            pi = len(pos) + len(extra_pos)
            extra_pos.append(np.asarray(ctr, np.float64) + t0 * nlen)
            extra_n.append(t0); extra_u.append(uu[end]); extra_th.append(0.0); extra_r.append(0.0)
            for k in range(n_theta):
                extra_f.append((prev[k], prev[(k + 1) % n_theta], pi))
            continue
        if end == n - 1 and bool(getattr(p.assembly, "tapered_tip", False)):
            # 末环啮合（docs/30 §2.2b 新口径）：不新增锥环、不封极点，只把末环
            # 已有顶点向环心按系数 k 收缩，k ∈ [1/5, 1/2] 由子种子随机派生。
            # 末环保留一圈开口小截面，相位/边数与管身一致，无焊接依赖。
            k = _tip_merge_scale(p)
            ring_v = np.asarray(pos[ring_i], np.float64)
            pos[ring_i] = ctr[None] + (ring_v - ctr[None]) * k
            rad[end] = rad[end] * k
            continue
        if p.is_pith_solid:
            ci = len(pos) + len(extra_pos)
            extra_pos.append(ctr)
            extra_n.append(tang[end] * sgn)
            extra_u.append(uu[end]); extra_th.append(0.0); extra_r.append(0.0)
            for k in range(n_theta):
                a2 = int(ring_i[k]); b2 = int(ring_i[(k + 1) % n_theta])
                extra_f.append((a2, b2, ci) if sgn > 0 else (b2, a2, ci))
        else:
            inner = ctr + (pos[ring_i] - ctr) * (1.0 - wall)
            base_i = len(pos) + len(extra_pos)
            extra_pos.extend(list(inner))
            extra_n.extend([tang[end] * sgn] * n_theta)
            extra_u.extend([uu[end]] * n_theta)
            extra_th.extend(list(th))
            extra_r.extend(list(rad[end]))
            for k in range(n_theta):
                k2 = (k + 1) % n_theta
                o1, o2 = int(ring_i[k]), int(ring_i[k2])
                i1, i2 = base_i + k, base_i + k2
                if sgn > 0:
                    extra_f.append((o1, o2, i2)); extra_f.append((o1, i2, i1))
                else:
                    extra_f.append((o2, o1, i1)); extra_f.append((o2, i1, i2))
    if extra_pos:
        pos = np.concatenate([pos, np.asarray(extra_pos, np.float64)], 0)
        nrm = np.concatenate([nrm, np.asarray(extra_n, np.float64)], 0)
        f = np.concatenate([f, np.asarray(extra_f, np.int32)], 0)

    mesh = OrganMesh(pos, f.astype(np.int32), nrm.astype(np.float32),
                     np.zeros((len(pos), 3), np.float32), kind="stem")
    # 记录顶点参数，供 ⑥⑦ 使用
    mesh._u = np.concatenate([np.repeat(uu, n_theta), np.asarray(extra_u, np.float64)]) \
        if extra_u else np.repeat(uu, n_theta)
    mesh._theta = np.concatenate([np.tile(th, n), np.asarray(extra_th, np.float64)]) \
        if extra_th else np.tile(th, n)
    mesh._radius = np.concatenate([rad.reshape(-1), np.asarray(extra_r, np.float64)]) \
        if extra_r else rad.reshape(-1)
    mesh._n_theta = n_theta
    mesh._frame = (pts, tang, U, V, radii)
    # 可选树皮贴图 UV（docs/30 §3.4.2）：默认关 ⇒ uvs=None，旧行为不变。
    #   开关判断隔离：仅 bark_uv_map=true 才生成 UV；关时完全走旧流程，不出贴图通道。
    #   U（弧面/周向）= θ/2π，绕截面一圈；V（长度/轴向）= 轴向归一化 u。
    #   两分量都压在 [0,1]，引擎 UV 不做重复烘入；贴图重复倍率由 Blender
    #   Mapping 节点 Scale 在材质侧控制（见 plant_env._make_bark_material）。
    if bool(getattr(getattr(p, "material", None), "bark_uv_map", False)):
        uv_u = (mesh._theta / (2.0 * np.pi)) % 1.0
        uv_v = mesh._u % 1.0
        mesh.uvs = np.stack([uv_u, uv_v], axis=-1).reshape(-1, 2)
    return mesh, mesh._frame


def _terminal_bud(base, tang, r_base, n_theta, length_mm, u_base=1.0):
    """骨架枝末端的闭合小顶芽（芽鳞尖）：沿末端切线的卵形锥，尖端闭合、半径归零。

    `u_base`：芽基环继承的枝尖轴向参数（≈1.0 = apex 色），芽段在此基础上过渡到
    u=1.0，保证芽与枝尖同色连续；颜色由调用方 `_vertex_channels` 套同一套茎色参数，
    不另配纯色、不做跨部件平均。
    """
    tang = np.asarray(tang, np.float64)
    tang = tang / max(np.linalg.norm(tang), 1e-12)
    a = np.abs(tang)
    ref = np.zeros(3)
    ref[int(np.argmin(a))] = 1.0
    U = np.cross(tang, ref)
    U /= max(np.linalg.norm(U), 1e-12)
    V = np.cross(tang, U)
    # 芽形：长锥 + 末端 12% 半径的圆鼻（docs/30 §2.2b）。旧的 cos(π/2·u) 是卵形，
    # 长度只有 2.2×r，整株尺度下就是钝头 —— 枝梢看着"没收尖"的根因就在这里。
    _nose = float(np.clip(_d("stem.coef.tip_cap_nose_frac"), 0.0, 0.9))
    _nose_r = float(np.clip(_d("stem.coef.tip_cap_nose_radius_ratio"), 0.0, 0.9))
    _nm = 4

    def _bud_rad(u):
        if _nose <= 0.0 or u <= 1.0 - _nose:
            _s = min(u / max(1.0 - _nose, 1e-9), 1.0)
            return float(r_base) * (1.0 - (1.0 - _nose_r) * _s)
        _s = (u - (1.0 - _nose)) / _nose
        return float(r_base) * _nose_r * float(np.cos(0.5 * np.pi * min(_s, 1.0)))

    us = [0.0] + [(1.0 - _nose) * (j + 1) / float(_nm) for j in range(_nm)]
    if _nose > 0.0:
        us.append(1.0 - 0.5 * _nose)
    us = np.asarray(us, np.float64)
    n_rings = len(us)
    th = np.linspace(0.0, 2 * np.pi, n_theta, endpoint=False)
    ct, st = np.cos(th), np.sin(th)
    rad = np.asarray([_bud_rad(u) for u in us], np.float64)
    pos, nrm = [], []
    for i, u in enumerate(us):
        c = np.asarray(base, np.float64) + tang * (float(u) * float(length_mm))
        radial = U[None] * ct[:, None] + V[None] * st[:, None]
        _u2 = min(float(u) + 1e-3, 1.0); _u1 = max(float(u) - 1e-3, 0.0)
        dr_du = (_bud_rad(_u2) - _bud_rad(_u1)) / max(_u2 - _u1, 1e-9)
        axial = -tang * (dr_du / max(length_mm, 1e-9))
        nn = radial + axial[None]
        nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
        p = c[None] + radial * rad[i]
        pos.append(p)
        nrm.append(nn)
    # 尖端顶点（半径0，法线沿切线）
    tip = np.asarray(base, np.float64) + tang * float(length_mm)
    pos = np.concatenate(pos + [tip[None]], 0)
    nrm = np.concatenate(nrm + [tang[None]], 0)
    f = []
    for i in range(n_rings - 1):
        for k in range(n_theta):
            a0 = i * n_theta + k
            b0 = i * n_theta + (k + 1) % n_theta
            a1 = (i + 1) * n_theta + k
            b1 = (i + 1) * n_theta + (k + 1) % n_theta
            f.append((a0, b0, b1))
            f.append((a0, b1, a1))
    tip_i = n_rings * n_theta
    last = (n_rings - 1) * n_theta
    for k in range(n_theta):
        f.append((last + k, last + (k + 1) % n_theta, tip_i))
    mesh = OrganMesh(pos, np.asarray(f, np.int32), np.asarray(nrm, np.float32),
                     np.zeros((len(pos), 3), np.float32), kind="stem")
    # 顶点参数，供 _vertex_channels 复用茎基色→端色渐变口径（与 _sweep 同构）
    u_ring = u_base + (1.0 - u_base) * us
    mesh._u = np.concatenate([np.repeat(u_ring, n_theta), [1.0]])
    mesh._theta = np.concatenate([np.tile(th, n_rings), [np.pi * 0.5]])
    mesh._radius = np.concatenate([np.repeat(rad, n_theta), [0.0]])
    mesh._n_theta = n_theta
    return mesh


# ============================================================
# ⑥ 表面（树皮 / 皮孔 / 毛 / 微噪声）
# ============================================================

def _surface_displace(mesh: OrganMesh, p: StemParams, skip_idx=None):
    """沿法向位移：树皮纵裂 / 皮孔 / 腺点 / 毛层 / 微噪声。

    `skip_idx`：这些顶点**不再位移**（共享基环已由父枝位移过）。
    """
    surf = p.surface
    u = mesh._u
    th = mesh._theta
    r = mesh._radius
    nrm = mesh.normals.astype(np.float64)
    disp = np.zeros(len(mesh.positions))
    rough_extra = np.zeros(len(mesh.positions))

    # 树皮纵裂：沿轴的条带（fissured 最强）
    fissured = surf.stem_surface == "fissured" or surf.bark_texture == "fissured"
    if fissured:
        cnt = float(_d("stem.coef.bark_fissure_count"))
        dep = float(_d("stem.coef.bark_fissure_depth"))
        stripe = np.cos(cnt * th + float(_d("stem.coef.bark_stripe_phase"))
                         * np.sin(float(_d("stem.coef.bark_stripe_freq")) * u))
        disp += dep * stripe * r
        rough_extra += float(_d("stem.coef.bark_rough_gain")) * np.abs(stripe)
    if surf.stem_surface == "ribbed":
        disp += float(_d("stem.coef.bark_fissure_depth")) * 0.5 * \
            np.cos(max(2, int(p.rib_count)) * th) * r
    if surf.stem_surface == "papery":
        disp += float(_d("stem.coef.bark_fissure_depth")) \
            * float(_d("stem.coef.papery_depth_frac")) \
            * np.sin(float(_d("stem.coef.papery_freq")) * u * np.pi) * r

    # 皮孔：沿轴成行的椭圆小点
    if surf.has_lenticels:
        rows = float(_d("stem.coef.lenticel_rows"))
        per = float(_d("stem.coef.lenticel_per_row"))
        # 每行独立相位（否则角向图案在 24 个 θ 采样下混叠为常数 → 皮孔消失）
        row_id = np.floor(u * rows)
        gv = np.mod(u * rows, 1.0)
        gh = np.mod(th * per / (2.0 * np.pi)
                     + row_id * float(_d("stem.coef.lenticel_row_phase")), 1.0)
        dot = np.exp(-((gv - 0.5) / 0.06) ** 2) * np.exp(-((gh - 0.5) / 0.10) ** 2)
        disp -= float(_d("stem.coef.lenticel_depth")) * dot * r
        rough_extra += float(_d("stem.coef.lenticel_rough_gain")) * dot

    # 腺点
    if surf.gland_dot_count > 0:
        rng = sub_rng(p.global_seed, "stem.surface.gland_dot_count")
        for _ in range(int(surf.gland_dot_count)):
            uu0 = rng.uniform(); th0 = rng.uniform() * 2 * np.pi
            d = np.exp(-((u - uu0) / 0.01) ** 2) * \
                np.exp(-((np.mod(th - th0 + np.pi, 2 * np.pi) - np.pi) / 0.05) ** 2)
            disp += float(_d("stem.coef.gland_depth")) * d * r
            rough_extra += float(_d("stem.coef.gland_rough_gain")) * d

    # 毛层：沿法向的细密短毛（用高频条纹近似，不逐根建几何）
    if surf.pubescence_density > 0.0:
        rng = sub_rng(p.global_seed, "stem.surface.pubescence")
        d = surf.pubescence_density * surf.pubescence_length * \
            rng.uniform(0.6, 1.4) * np.abs(np.sin(97.0 * th + 31.0 * u))
        disp += d * r
        rough_extra += float(_d("stem.coef.pubescence_rough_gain")) * d

    # 微噪声
    if surf.micro_noise_amplitude > 0.0:
        f = float(surf.micro_noise_frequency)
        disp += surf.micro_noise_amplitude * float(_d("stem.coef.micro_noise_depth")) * \
            np.sin(f * th) * np.sin(f * u * 2.0 * np.pi) * r

    if skip_idx is not None:
        disp[np.asarray(skip_idx, np.int64)] = 0.0
    mesh.positions = mesh.positions + nrm * disp[:, None]
    mesh._rough_extra = rough_extra
    # 杠杆 3 · 法线补偿：保留 `_sweep` 写出的理想圆管法线（U·cosθ+V·sinθ，
    # 与截面边数无关）。此处**不再用面叉积重算**——低截面下面法线沿环向是
    # 多边形折线，会把理想补偿作废（枝干显棱角）。位移只沿原法向推顶点，不改方向。
    return mesh


# ============================================================
# ⑦ 色彩 + 材质
# ============================================================

def _vertex_channels(mesh: OrganMesh, p: StemParams):
    """顶点色渐变 + 粗糙度 / 次表面 / 透光 / 绒光 / 厚度。"""
    c = p.color
    m = p.material
    u = mesh._u
    n = len(mesh.positions)

    base = np.array(_hsl_lin(c.base_hue, c.base_saturation, c.base_lightness))
    apex = np.array(_hsl_lin(c.apex_hue, c.apex_saturation, c.apex_lightness))
    g = float(np.clip(c.gradient_strength, 0.0, 1.0))
    col = (base[None, :] * (1.0 - g * u)[:, None]
           + apex[None, :] * (g * u)[:, None])

    # 基部斑块
    if c.base_blotch_strength > 0.0:
        rng = sub_rng(p.global_seed, "stem.color.base_blotch")
        blot = np.clip(rng.normal(0.0, 0.5, n), -1.0, 1.0) * \
            np.clip(1.0 - u / 0.35, 0.0, 1.0)
        col *= (1.0 - c.base_blotch_strength
                 * float(_d("stem.coef.blotch_depth_frac")) * blot)[:, None]
    # 色彩噪声
    if c.variation_noise_strength > 0.0:
        rng = sub_rng(p.global_seed, "stem.color.variation_noise")
        v = rng.normal(0.0, 1.0, n)
        col *= (1.0 + c.variation_noise_strength
                 * float(_d("stem.coef.variation_depth_frac")) * v)[:, None]
    mesh.albedo = np.clip(col, 0.0, 1.0).astype(np.float32)

    # 材质
    rough = np.full(n, float(m.roughness))
    rough += getattr(mesh, "_rough_extra", np.zeros(n))
    mesh.rough = np.clip(rough, 0.02, 1.0).astype(np.float32)
    mesh.spec = np.full(n, float(m.gloss_strength)).astype(np.float32)
    mesh.trans = np.full(n, float(m.translucency)).astype(np.float32)
    mesh.sheen = np.full(n, float(m.velvet_sheen)).astype(np.float32)
    mesh.thickness = np.full(n, float(m.sss_strength)).astype(np.float32)
    return mesh


# ============================================================
# 组装
# ============================================================

def _child_radius_profile(parent_r, ratio, collar_frac, taper_exp, tip_ratio, n,
                          collar_bulge=None):
    """子枝半径剖面：基部 = 母枝半径 × `ratio` × **枝领膨大**，枝领段内收平。

    ⚠ **设计修正（2026-11-03，用户指出竹子的分枝焊接处很丑）**：
    原实现让子枝基部半径 == **母枝半径**（"半径连续"），并让子枝第 0 环
    **直接复用母枝整圈顶点**。对粗细接近的枝没问题，但竹子是**细枝插粗秆**
    （ratio≈0.3）：母枝整圈(36 点绕秆一周)连到子枝细圆(ratio×r) 的四边形带
    被扭成一张**扁平三角鳍** —— 渲染出来就是节点处一片难看的喇叭裙。

    正解（也是植物学的真实形态）：子枝基部半径 = 母枝半径 × 直径比，
    再叠加一个**局部枝领膨大**（`collar_bulge`，约 1.35×），使基部略粗于枝身；
    整个基环半径 < 母枝半径 → 环**完全落在母枝内部** → 子枝从母枝表面干净地穿出，
    交界处是解剖学上正确的**枝领折痕**，没有鳍、没有裙边。
    """
    if collar_bulge is None:
        collar_bulge = float(_d("stem.coef.branch_collar_bulge"))
    u = np.linspace(0.0, 1.0, n)
    cf = float(np.clip(collar_frac, 0.02, 0.9))
    s = np.clip(u / cf, 0.0, 1.0)
    smooth = s * s * (3.0 - 2.0 * s)
    r0 = parent_r * ratio * float(max(collar_bulge, 1.0))
    # 上限：子枝基部**永远细于母枝**。枝领膨大再大也不能让子枝基部等于母枝，
    # 否则子枝第 0 环会与母枝同径 → 又回到「扁平三角鳍」的老问题。
    r0 = min(r0, parent_r * float(_d("stem.coef.branch_base_max_frac")))
    r_steady = min(parent_r * ratio, r0)
    r = np.empty(n)
    m = u <= cf
    r[m] = r0 - (r0 - r_steady) * smooth[m]      # 枝领膨大 → 收到稳态枝径
    v = np.clip((u[~m] - cf) / (1.0 - cf), 0.0, 1.0)
    r[~m] = r_steady * (tip_ratio + (1.0 - tip_ratio) * (1.0 - v) ** taper_exp)
    return r



def _resample_polyline(pts, tang, radii, uu, spacing_mm):
    """按弧长把折线重采样到 spacing_mm 间隔（仅用于条带：圆管/树干不受影响）。"""
    pts = np.asarray(pts, np.float64); tang = np.asarray(tang, np.float64)
    radii = np.asarray(radii, np.float64); uu = np.asarray(uu, np.float64)
    if len(pts) < 2 or spacing_mm <= 0:
        return pts, tang, radii, uu
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(cum[-1])
    if total <= spacing_mm:
        return pts, tang, radii, uu
    n = max(2, int(np.ceil(total / spacing_mm)) + 1)
    s = np.linspace(0.0, total, n)
    new_pts = np.stack([np.interp(s, cum, pts[:, i]) for i in range(3)], 1)
    new_tang = np.stack([np.interp(s, cum, tang[:, i]) for i in range(3)], 1)
    new_tang /= np.maximum(np.linalg.norm(new_tang, axis=1, keepdims=True), 1e-12)
    new_radii = np.interp(s, cum, radii)
    new_uu = np.interp(s, cum, uu)
    return new_pts, new_tang, new_radii, new_uu


def _sweep_ribbon(pts, tang, radii, p: StemParams, uu=None,
                       lock_frame=False, no_taper=False):
    """细枝条带（低模）：RMF 与 _sweep 同源，但每环只取 ±U·r 两顶点，相邻环 2 三角。

    代替多边圆管：面数从 (n-1)×2·n_theta 降到 (n-1)×2，保留轴线弯曲与锥度。
    条带宽度 = 2r（直径口径），双面渲染；顶点参数 _u/_theta/_radius 与 _sweep
    同口径，使 _surface_displace / _vertex_channels 可直接复用，无需分支。
    """
    n = len(pts)
    if uu is None:
        uu = np.linspace(0.0, 1.0, n)
    a = np.abs(tang[0]); ref = np.zeros(3); ref[int(np.argmin(a))] = 1.0
    U = np.zeros((n, 3))
    U[0] = np.cross(tang[0], ref); U[0] /= max(np.linalg.norm(U[0]), 1e-12)
    if lock_frame:
        # **锁定宽度标架**（花柄等短柄用）：U 只做向切线法平面的投影平行移动，
        # 不绕切线自旋 ⇒ 条带宽度方向在空间里朝向固定，弯曲时不拧条。
        for i in range(1, n):
            u = U[i - 1] - tang[i] * float(np.dot(U[i - 1], tang[i]))
            nl = float(np.linalg.norm(u))
            if nl < 1e-9:
                u = np.cross(tang[i], ref)
                nl = float(np.linalg.norm(u))
            U[i] = u / max(nl, 1e-12)
    else:
        for i in range(1, n):
            ax = np.cross(tang[i - 1], tang[i])
            sn = np.linalg.norm(ax)
            cs = float(np.clip(np.dot(tang[i - 1], tang[i]), -1.0, 1.0))
            if sn < 1e-9:
                U[i] = U[i - 1] if cs > 0 else -U[i - 1]
                continue
            ax /= sn; ang = np.arctan2(sn, cs); u = U[i - 1]
            U[i] = (u * np.cos(ang)
                + _cross3(ax[0], ax[1], ax[2], u[0], u[1], u[2]) * np.sin(ang)
                    + ax * np.dot(ax, u) * (1.0 - np.cos(ang)))
            U[i] -= tang[i] * np.dot(U[i], tang[i])
            U[i] /= max(np.linalg.norm(U[i]), 1e-12)
    Vf = np.cross(tang, U)
    R = np.asarray(radii, np.float64).copy()
    # 末梢收尖（docs/30 §2.2b 新口径）：tapered_tip 开时末段沿弧长渐缩，末环不追加
    # 尖点，只把末环宽度啮合到随机残留系数 k ∈ [1/5, 1/2]（与圆管同口径）。
    _taper = (not no_taper) and bool(getattr(p.assembly, "tapered_tip", False)) and n >= 2
    if _taper:
        arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        Ltot = float(arc[-1])
        if Ltot > 1e-9:
            _tlen = max(float(_d("stem.coef.ribbon_tip_taper_frac")) * Ltot, float(np.min(R)) * 3.0)
            w = np.clip((Ltot - arc) / _tlen, 0.0, 1.0)
            k = _tip_merge_scale(p)
            R = R * (k + (1.0 - k) * w)
    # 每环两顶点：左 -U（θ=π）、右 +U（θ=0）
    pos = np.stack([pts - U * R[:, None], pts + U * R[:, None]], 1).reshape(-1, 3)
    # 法线补偿：条带是圆管的降级，法线必须按圆管两侧走（左缘 -U / 右缘 +U，
    # 两者相差 180°）。原先两顶点共用 Vf ⇒ 条带被当成一张平面纸，只有一面受光、
    # 从背面看整根枝是黑的。改成两侧径向法线后，着色插值出圆柱感，正反两面都亮。
    nrm = np.stack([-U, U], 1).reshape(-1, 3).astype(np.float32)
    # 末环不追加尖点：两顶点保留在末环弧长处，宽度已由 R[-1] 啮合到随机残留系数。
    f = []
    for i in range(n - 1):
        l0, r0 = 2 * i, 2 * i + 1
        l1, r1 = 2 * (i + 1), 2 * (i + 1) + 1
        f.append([l0, r1, r0]); f.append([l0, l1, r1])
    mesh = OrganMesh(pos, np.array(f, np.int32), nrm,
                     np.zeros((len(pos), 3), np.float32), kind="stem")
    mesh._u = np.repeat(uu, 2)
    mesh._theta = np.tile(np.array([np.pi, 0.0]), n)
    mesh._radius = np.repeat(R, 2)
    mesh._n_theta = 2
    mesh._frame = (pts, tang, U, Vf, np.asarray(radii))
    return mesh, mesh._frame


def build_stem(p: StemParams, n_seg=None, n_theta=None, radii=None,
               base_ring_pos=None):
    """构建一节段的茎。Returns (OrganMesh, frame)。

    密度**按几何自适应**（docs/148 R4/R5）：`n_theta` 由直径的弦高误差决定（≈23），
    `n_seg` 由轴线转角决定（直杆 ≈6，弯秆自动加密）。显式传值仍可覆盖（LOD/测试用）。
    """
    _asm = getattr(p, "assembly", None)
    _ts = float(getattr(_asm, "twig_sides", 0.0) or 0.0)
    _auto_side = bool(n_theta is None and _auto_on(_ts))     # 哨兵 -1：截面按半径反算
    if n_theta is None and not _auto_side:
        n_theta = int(_ts) if _ts > 0 else _auto_n_theta(p, radii)
    _sp = (float(getattr(_asm, "trunk_axial_spacing_mm", 0.0) or 0.0)
           or float(getattr(_asm, "axial_spacing_mm", 0.0) or 0.0))
    # 哨兵 -1：环位按曲率反算（显式 n_seg / radii 的调用方 = LOD/测试口径，不接管）
    _auto_ring = bool(_auto_on(_sp) and n_seg is None and radii is None)
    _px = _px_per_mm(p) if (_auto_side or _auto_ring) else 0.0
    _own = False
    _meander_done = False
    if _sp > 0:
        _Lmm = float(p.axis_length) * float(p.ref_length_mm)
        n_seg = int(np.clip(round(_Lmm / _sp), 6, 200))
        uu = np.linspace(0.0, 1.0, n_seg)
    elif _auto_ring:
        uu0 = _sample_u(p, _auto_n_seg(p))                   # 密参考（旧口径：≤3°/段）
        pts0, tang0 = _axis_curve(p, len(uu0), uu0)
        # 蛇形必须在**环位反算之前**落到位：否则 `_adaptive_arc` 看到的还是直线，
        # 环数按 0 曲率给（实测 7 环 / 418 mm），S 形会被折成几段折线。
        pts0, tang0 = _apply_meander(pts0, tang0, p)
        _s = _adaptive_arc(pts0, _px, _trunk_node_arc(p, pts0, uu0))
        if _s is None:
            pts, tang, uu = pts0, tang0, uu0
            radii = _radius_profile(p, uu)
        else:
            pts, tang, radii, uu = _resample_arc(pts0, tang0, _radius_profile(p, uu0), uu0, _s)
        n_seg = len(uu)
        _own = True
        _meander_done = True
    else:
        if n_seg is None:
            n_seg = _auto_n_seg(p)
        uu = _sample_u(p, n_seg)
    if not _own:
        pts, tang = _axis_curve(p, n_seg, uu)
        if radii is None:
            radii = _radius_profile(p, uu)
    if _auto_side:
        n_theta = _auto_trunk_sides()
    # 非直线性（2026-12-01）：先蛇形（改点位与切线），再扫掠（截面内再叠扭转）。
    # 顺序不能反：蛇形重算切线，若先扫掠，环截面仍朝旧方向 ⇒ 斜切台阶。
    if not _meander_done:
        pts, tang = _apply_meander(pts, tang, p)
    mesh, frame = _sweep(pts, tang, radii, p, n_theta, uu,
                          base_ring_pos=base_ring_pos)
    mesh = _surface_displace(mesh, p)
    mesh = _vertex_channels(mesh, p)
    mesh._uu = np.asarray(uu, np.float64)     # 实际采样轴（下游必须用同一份）
    return mesh, frame


def build_spine_extension(p: StemParams, tip_pos, tip_tangent, length_mm,
                          r_start_mm, r_end_mm, n_theta=None,
                          ring_spacing_mm=20.0):
    """**花序轴延拓段**（docs/232）：从茎梢沿切线再长一段，由茎模块来造。

    为什么要在这里造：轴是茎的延续，不是花序自己的器官。花序只输出"要不要轴、
    多长、半径从多少收到多少"，几何必须由茎以同一截面 / 同一环数 / 同一顶点通道
    生成 —— 否则就是两根管子串接，接缝一圈台阶（现状那根绿色柱子）。

    Args:
        tip_pos: 茎梢（或花梗梢）位置，延拓段的第 0 环基点
        tip_tangent: 该处切线（生长方向）
        length_mm: 延拓长度（= 花序轴长）
        r_start_mm / r_end_mm: 起止半径（起 = 梢半径；止 = 起 × axis_radius_ratio）
        n_theta: 截面边数；None ⇒ 与主干同一套规则反算（保证环点一一对应）
        ring_spacing_mm: 轴向环间距（结构常数，20mm 对 mm 级花序足够）

    Returns:
        (OrganMesh, frame)：kind="stem"，无节点隆起（序轴不是营养茎）
    """
    import copy as _cp
    tip = np.asarray(tip_pos, np.float64).reshape(3)
    t = np.asarray(tip_tangent, np.float64).reshape(3)
    _n = float(np.linalg.norm(t))
    t = t / _n if _n > 1e-12 else np.array([0.0, 1.0, 0.0])
    L = max(float(length_mm), 1e-3)
    r0 = max(float(r_start_mm), 1e-4)
    r1 = max(float(r_end_mm), 1e-4)
    n = int(np.clip(round(L / max(float(ring_spacing_mm), 1e-3)) + 1, 3, 40))
    uu = np.linspace(0.0, 1.0, n)
    pts = tip[None, :] + t[None, :] * (L * uu)[:, None]
    tang = np.tile(t, (n, 1))
    radii = np.linspace(r0, r1, n)
    if n_theta is None:
        _asm = getattr(p, "assembly", None)
        _ts = float(getattr(_asm, "twig_sides", 0.0) or 0.0)
        n_theta = int(_ts) if _ts > 0 else _auto_n_theta(p, radii)
    # 序轴不是营养茎：关掉节点隆起/节间色带，避免延拓段上凭空出现"节"
    sub = _cp.copy(p)
    try:
        sub.has_nodes = False
        sub.node_trace = "none"
        sub.curvature = 0.0
        # 延拓段与茎梢逐点焊接：扭转若从 0 重新起算，接缝会多转一个角度 ⇒ 剪切台阶。
        # 蛇形同理（pts 已是直线的延拓，不能再叠加）。
        sub.twist_deg_per_m = 0.0
        sub.meander_amp_ratio = 0.0
        sub.nutation_jitter_ratio = 0.0
    except Exception:
        pass
    mesh, frame = _sweep(pts, tang, radii, sub, int(n_theta), uu)
    mesh = _surface_displace(mesh, sub)
    mesh = _vertex_channels(mesh, sub)
    mesh._uu = np.asarray(uu, np.float64)
    mesh._spine_ext = True
    return mesh, frame


def build_child_branch(base, T_parent, parent_r, length_mm, direction, p,
                       kind="branch", is_spur=False, ribbon=False,
                       r0_mm=None, r1_mm=None, n_rings=None, n_theta=None,
                       droop_deg=0.0, lock_frame=False, no_taper=False):
    """从母枝接缝点长出一根子枝，复用与 ``build_branch_system.spawn`` 相同的
    轴线弯曲 / 贴母枝长出 / 半径剖面 / 扫掠 / 顶点色流程。

    与普通枝的唯一区别由调用方通过 ``kind`` / ``is_spur`` 标注；花部短枝、
    花柄细长分枝都走这里，不再用器官层独立圆管/条带另建。

    返回 ``(mesh, tip_pos, end_tangent, tip_radius_mm)``。
    """
    base = np.asarray(base, dtype=np.float64)
    T_parent = np.asarray(T_parent, dtype=np.float64)
    n0 = float(np.linalg.norm(T_parent))
    T_parent = T_parent / n0 if n0 > 1e-12 else np.array([0.0, 1.0, 0.0])
    d = np.asarray(direction, dtype=np.float64)
    nd = float(np.linalg.norm(d))
    d = d / nd if nd > 1e-12 else T_parent.copy()
    length = max(float(length_mm), 1e-3)
    asm = p.assembly

    sub = StemParams(**{**p.__dict__})
    sub.ref_length_mm = length
    sub.axis_length = 1.0
    sub.branching_pattern = "none"
    sub.has_nodes = False
    # 蛇形/扭转只属于主干（2026-12-01）：子枝继承会在接缝处错位，且每根枝各转
    # 一个角度 = 整株麻花。子枝的"不直"由 curvature + _bend_from_parent 负责。
    sub.meander_amp_ratio = 0.0
    sub.nutation_jitter_ratio = 0.0
    sub.twist_deg_per_m = 0.0
    # 同 spawn：twining 螺旋起点不在原点，子枝继承会悬浮离着生点（旋花 2026-11-19）
    if str(getattr(p, "habit", "")) == "twining":
        sub.habit = "erect"
    sub.curvature = min(float(_d("stem.coef.sub_curvature_max")),
                        float(p.curvature) + float(_d("stem.coef.sub_curvature_add")))

    _sp = float(getattr(asm, "axial_spacing_mm", 0.0) or 0.0)
    _auto_r = bool(n_rings is None and _auto_on(_sp))        # 哨兵 -1：环位按曲率反算
    if n_rings is None:
        n_rings = int(np.clip(round(length / _sp), 4, 64)) if _sp > 0 else (32 if _auto_r else 10)
    uu = _sample_u(sub, n_rings)
    pts_c, tang_c = _axis_curve(sub, 32, uu)
    Rm = _rot_from_y(d)
    pts_c = pts_c @ Rm.T + base
    tang_c = tang_c @ Rm.T
    pts_c, tang_c = _bend_from_parent(
        pts_c, tang_c, T_parent, float(_d("stem.coef.branch_base_blend")))
    if not is_spur and droop_deg > 1e-9:
        pts_c, tang_c = _world_droop(pts_c, tang_c, float(droop_deg))

    parent_r = max(float(parent_r), 1e-6)   # 容差下限，非观感参数
    if r0_mm is not None and r1_mm is not None:
        radii_c = np.linspace(float(r0_mm), float(r1_mm), len(pts_c))
    elif is_spur:
        _r_cap = float(_d("stem.coef.spur_max_radius_mm"))
        _r0 = min(parent_r * float(getattr(asm, "spur_diameter_ratio", 0.0)
                  or _d("stem.assembly.spur_diameter_ratio")), _r_cap)
        _r0 = max(_r0, float(_d("stem.coef.spur_min_radius_mm")))
        _rt = max(_r0 * float(_d("stem.coef.spur_radius_ratio")),
                  float(_d("stem.coef.spur_min_radius_mm")))
        radii_c = np.linspace(_r0, _rt, len(pts_c))
    else:
        dia = float(np.clip(p.branch_diameter_ratio, 0.05, 1.0))
        radii_c = _child_radius_profile(
            parent_r, dia, float(_d("stem.coef.branch_collar_frac")),
            float(_d("stem.coef.branch_taper_exp")),
            float(_d("stem.coef.branch_tip_ratio")), len(pts_c))
    _px = _px_per_mm(p)
    if _auto_r:
        _s = _adaptive_arc(pts_c, _px)
        if _s is not None and len(_s) != len(pts_c):
            pts_c, tang_c, radii_c, uu = _resample_arc(pts_c, tang_c, radii_c, uu, _s)

    if ribbon:
        sm, _ = _sweep_ribbon(pts_c, tang_c, radii_c, sub, uu,
                              lock_frame=lock_frame, no_taper=no_taper)
    else:
        if n_theta is None:
            _tw = float(getattr(asm, "twig_sides", 0.0) or 0.0)
            if _auto_on(_tw):
                n_theta = _auto_sides(float(np.max(radii_c)), _px)
            else:
                _base_nt = int(getattr(p, "_n_theta", 36)) if hasattr(p, "_n_theta") else 36
                n_theta = int(_tw) if _tw > 0 else _base_nt
        sm, _ = _sweep(pts_c, tang_c, radii_c, sub, int(n_theta), uu)
    sm = _surface_displace(sm, sub)

    # 嵌入推壁：短枝跳过（细枝不推成大环）；普通子枝把深入母枝的顶点推到壁内
    if not is_spur:
        _emb = float(_d("stem.coef.branch_embed_frac"))
        _rel = sm.positions - base
        _ax = _rel @ T_parent
        _rad = _rel - _ax[:, None] * T_parent
        _rr = np.linalg.norm(_rad, axis=1)
        _inside = ((_rr < parent_r * _emb)
                   & (np.abs(_ax) < parent_r * float(_d("stem.coef.branch_embed_axial"))))
        if np.any(_inside):
            _nr = _rad[_inside] / np.maximum(_rr[_inside, None], 1e-12)
            sm.positions[_inside] = (base + _ax[_inside, None] * T_parent
                                     + _nr * (parent_r * _emb))
    sm = _vertex_channels(sm, sub)
    sm.kind = kind
    tip = pts_c[-1].copy()
    tan = tang_c[-1].copy()
    return sm, tip, tan, float(radii_c[-1])


# ============================================================
# ⑤ 附加结构（assembly 装配）
# ============================================================

def _effective_radial_step(asm: AssemblyParams):
    """A-01：radial_step_deg ≡ 360 / count（docs/30 §4.3 ①）。"""
    if asm.count > 1:
        return 360.0 / int(asm.count)
    return float(asm.radial_step_deg)


def _rot_from_y(d):
    d = np.asarray(d, np.float64)
    d = d / max(np.linalg.norm(d), 1e-12)
    y = np.array([0.0, 1.0, 0.0])
    c = float(np.clip(np.dot(y, d), -1.0, 1.0))
    if c > _ROT_EPS:
        return np.eye(3)
    if c < -_ROT_EPS:
        return np.diag([1.0, -1.0, 1.0])
    ax = _cross3(0.0, 1.0, 0.0, d[0], d[1], d[2]); ax /= np.linalg.norm(ax)
    ang = np.arccos(c)
    K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * (K @ K)


def _branch_dir(T, tilt_deg, azimuth_deg, up_bias=0.0):
    """侧枝方向。

    `up_bias` ∈ [0,1]：侧枝方向在「沿方位角侧出」与「向上（趋光）」之间的混合。
    - 一级枝（主干上的侧枝）：up_bias = 0 → 纯侧出（沿方位角）
    - 二级及以下：up_bias → 1 → **向上生长**（真实侧枝趋光），
      否则会横穿邻近的一级枝（实测 1086 处自交）
    """
    a = np.deg2rad(tilt_deg); ph = np.deg2rad(azimuth_deg)
    ref = np.array([0.0, 1.0, 0.0])
    if abs(np.dot(T, ref)) > _ORTHO_EPS:
        ref = np.array([1.0, 0.0, 0.0])
    e1 = _cross3(T[0], T[1], T[2], ref[0], ref[1], ref[2]); e1 /= max(np.linalg.norm(e1), 1e-12)
    e2 = _cross3(T[0], T[1], T[2], e1[0], e1[1], e1[2])
    lateral = e1 * np.cos(ph) + e2 * np.sin(ph)
    side = lateral
    b = float(np.clip(up_bias, 0.0, 1.0))
    if b > 0.0:
        up = np.array([0.0, 1.0, 0.0])
        perp = up - T * float(np.dot(up, T))
        nl = np.linalg.norm(perp)
        if nl > 1e-6:
            perp = perp / nl
            side = perp * b + lateral * (1.0 - b)
            side = side / max(np.linalg.norm(side), 1e-12)
    d = T * np.cos(a) + side * np.sin(a)
    return d / max(np.linalg.norm(d), 1e-12)


def _bend_from_parent(pts, tang, T_parent, blend):
    """把子枝轴线**前段**从「母枝切线方向」平滑弯到自身方向。

    为什么必须有（2026-11-03 用户第二次指出「还是插进去的」）：
        子枝原先一出节点就以 `tilt_deg` 扎出去，交界处是一圈锐折痕，
        视觉上就是「插进去」。真实树木的枝**先贴着母枝走一小段，再弯出去** ——
        起始切线连续，才是「长出来」。

    Args:
        pts, tang: 子枝轴线与切线（已摆到世界坐标）
        T_parent: 母枝在该处的切线（单位向量）
        blend: 过渡段占子枝长度的比例
    """
    n = len(pts)
    if n < 3 or blend <= 1e-6:
        return pts, tang
    seg = np.zeros(n)
    seg[1:] = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    u = np.linspace(0.0, 1.0, n)
    s = np.clip(u / float(blend), 0.0, 1.0)
    s = s * s * (3.0 - 2.0 * s)
    dirs = (1.0 - s)[:, None] * T_parent[None, :] + s[:, None] * tang
    dirs /= np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-12)
    out = [pts[0]]
    for i in range(1, n):
        out.append(out[-1] + dirs[i] * seg[i])
    new = np.asarray(out, np.float64)
    tg = np.gradient(new, axis=0)
    tg /= np.maximum(np.linalg.norm(tg, axis=1, keepdims=True), 1e-12)
    return new, tg


def _world_droop(pts, tang, droop_deg):
    """**世界空间**重力下垂：方向严格朝世界 -Y，与枝的方位无关（各向同性）。

    为什么不用局部 tropism 的 droop_override：局部重力经最短 Rm 旋转后，
    世界 Z 分量系统性为正，整冠像被风吹向一个水平方向。
    这里在 Rm 之后的世界坐标积分，重力恒为世界 -Y，所有枝均匀向下垂。
    """
    n = len(pts)
    if n < 3 or droop_deg <= 1e-9:
        return pts, tang
    seg = np.zeros(n)
    seg[1:] = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    L = float(seg.sum())
    if L <= 1e-9:
        return pts, tang
    grav = np.array([0.0, -1.0, 0.0])
    dvec = np.asarray(tang[0], float).copy()
    dvec /= max(np.linalg.norm(dvec), 1e-12)
    k_mag = float(np.deg2rad(droop_deg)) / L
    out = [np.asarray(pts[0], float).copy()]
    tg = [dvec.copy()]
    for i in range(1, n):
        gp = grav - np.dot(grav, dvec) * dvec
        gn = np.linalg.norm(gp)
        if gn > 1e-9:
            dvec = dvec + (k_mag * gp / gn) * seg[i]
            dvec /= max(np.linalg.norm(dvec), 1e-12)
        out.append(out[-1] + dvec * seg[i])
        tg.append(dvec.copy())
    return np.asarray(out), np.asarray(tg)



def _add_branch_collars(mesh, junctions, child_scale=0.0, proud_override=None):
    """在母枝表面、每个分枝着生处**鼓出局部枝领（knuckle）**。

    为什么必须有这一步（2026-11-03 用户指出「模型看起来像插进去的」）：
        子枝如果只是一根管子插进母枝，交界处就是一圈**尖锐的折痕**，视觉上
        明显是「插进去」。真实树木在分枝处，**母枝会鼓出一个枝领**（branch
        collar / knuckle），子枝从这个鼓包里连续长出去 —— 这才是「长出来」。

        做法：对母枝顶点做一次**高斯径向位移**，中心 (u_j, φ)，沿轴向按子枝半径
        展布、沿环向按 asin(r_b/r_p) 展布。幅度 = 母枝半径 × `branch_collar_proud`。

    Args:
        mesh: 母枝 OrganMesh（需带 `_u` / `_theta` / `_frame` 通道）
        junctions: [(u_j, azimuth_rad, child_radius_mm), ...]
    """
    if not junctions:
        return
    if not (hasattr(mesh, "_u") and hasattr(mesh, "_theta") and hasattr(mesh, "_frame")):
        return
    u = np.asarray(mesh._u, np.float64)
    th = np.asarray(mesh._theta, np.float64)
    pts = np.asarray(mesh._frame[0], np.float64)
    radii = np.asarray(mesh._frame[4], np.float64)
    n_theta = int(getattr(mesh, "_n_theta", 36))
    n_ring = len(pts)
    proud = float(_d("stem.coef.branch_collar_proud") if proud_override is None else proud_override)
    # **枝领幅度应按子枝粗细（rb）定**，不该按母枝半径（rp）——否则 1.5 m 粗的树干上，
    # 每根 4 mm 短枝都能鼓出几百 mm 的大包，几百个接缝连成"竹节"。
    # `child_scale>0` 时启用：amp = proud × min(rp, k·rb)；0 = 旧行为（逐字节不变）
    child_scale = float(child_scale or 0.0)
    u_scale = float(_d("stem.coef.branch_collar_u_scale"))
    th_scale = float(_d("stem.coef.branch_collar_th_scale"))
    # 环序号（端盖顶点 clamp 到末端环）
    ring = np.minimum(np.arange(len(u)) // max(n_theta, 1), n_ring - 1)
    axis = pts[ring]
    rad_vec = mesh.positions - axis
    rlen = np.linalg.norm(rad_vec, axis=1, keepdims=True)
    radial = rad_vec / np.maximum(rlen, 1e-12)
    # 母枝弧长（不能用 y 跨度：倾斜的枝会严重低估）
    L = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
    L = max(L, 1e-9)
    disp = np.zeros(len(u), np.float64)
    for uj, phi, rb in junctions:
        rp = float(radii[min(int(np.argmin(np.abs(np.linspace(0,1,n_ring) - uj))), n_ring-1)])
        if rp <= 1e-9 or rb <= 1e-9:
            continue
        # 沿轴向展布：∝ 子枝半径
        su = u_scale * (rb / max(L, 1e-9))
        su = float(np.clip(su, 1e-4, 0.25))
        # 沿环向展布：子枝在母枝圆周上占的半角
        sth = th_scale * float(np.arcsin(min(float(_d("stem.coef.arcsin_clip")), rb / rp)))
        sth = float(np.clip(sth, 0.05, 1.6))
        dth = np.abs((th - phi + np.pi) % (2.0 * np.pi) - np.pi)
        g = np.exp(-np.square((u - uj) / su)) * np.exp(-np.square(dth / sth))
        if child_scale > 0:
            _amp = proud * min(rp, child_scale * rb)
        else:
            _amp = proud * rp
        disp = np.maximum(disp, _amp * g)
    mesh.positions = mesh.positions + radial * disp[:, None]



class StemCalibrationError(ValueError):
    """冠形反解超出可行域（docs/176 T1）——报错，不静默 clamp（铁律 3）。"""


def _crown_target(p):
    """→ (目标冠/高 或 None, crown_form)。"""
    cf = str(getattr(p, "crown_form", "") or "none")
    tgt = float(getattr(p, "crown_height_ratio", 0.0) or 0.0)
    if tgt > 0.0:
        return tgt, cf
    if cf in CROWN_FORMS and cf != "none":
        return float(_d("stem.coef.crown_form_%s_ratio" % cf)), cf
    return None, cf


def _with_crown_form_taper(p, cf):
    """crown_form ⇒ 补冠形梯度（只在 preset 未写 length_taper / tilt_taper 时补）。"""
    if cf in ("", "none") or cf not in CROWN_FORMS:
        return p
    from dataclasses import replace
    asm = p.assembly
    lt = float(getattr(asm, "length_taper", 0.0) or 0.0)
    tt = float(getattr(asm, "tilt_taper", 0.0) or 0.0)
    lt_n = lt if lt > 0.0 else float(_d("stem.coef.crown_form_%s_length_taper" % cf))
    tt_n = tt if tt > 0.0 else float(_d("stem.coef.crown_form_%s_tilt_taper" % cf))
    if lt_n == lt and tt_n == tt:
        return p
    return replace(p, assembly=replace(asm, length_taper=lt_n, tilt_taper=tt_n))


def _crown_profile_table():
    """冠形档案表（engine/stem/crown/data/crown_form_profile.json → profiles）。"""
    global _CROWN_PROFILE_TABLE
    if _CROWN_PROFILE_TABLE is None:
        import json as _json
        from pathlib import Path as _P
        f = _P(__file__).with_name("crown") / "data" / "crown_form_profile.json"
        try:
            _CROWN_PROFILE_TABLE = dict(_json.loads(f.read_text(encoding="utf-8"))["profiles"])
        except Exception:
            _CROWN_PROFILE_TABLE = {}
    return _CROWN_PROFILE_TABLE


def _asm_defaults():
    """AssemblyParams 的缺省实例（判断 preset 是否"显式给过"某键）。"""
    global _ASM_DEFAULTS
    if _ASM_DEFAULTS is None:
        _ASM_DEFAULTS = AssemblyParams()
    return _ASM_DEFAULTS


def _apply_crown_profile(p, cf):
    """crown_profile=True ⇒ 按 crown_form 铺整套骨架梯度（tilt/taper/limb_len/apex/droop）。

    · 与 `_with_crown_form_taper` 的区别：这里**是有意覆盖**（preset 说"我要这个冠型"），
      不再是"只补空缺"。所以只在 `stem.geometry.crown_profile` 打开时调用。
    · preset 里显式给的 tilt_taper（≠0）仍然优先，避免档案把人工调好的角度抹掉。
    """
    if cf in ("", "none") or cf not in CROWN_FORMS:
        return p
    prof = _crown_profile_table().get(cf)
    if not prof:
        return p
    from dataclasses import replace
    asm = p.assembly
    _base = _asm_defaults()
    kw = {}
    # 档案只铺**空缺**：preset 已显式给过的键（≠ dataclass 缺省）保留人工值
    for key in ("tilt_deg", "tilt_taper", "length_taper", "limb_len_ratio",
                "apex_damp_scale", "limb_droop_deg", "up_bias", "length_peak_u"):
        if key not in prof:
            continue
        cur = float(getattr(asm, key, 0.0) or 0.0)
        dflt = float(getattr(_base, key, 0.0) or 0.0)
        if abs(cur - dflt) < 1e-12 or cur == 0.0:
            kw[key] = float(prof[key])
    _d0 = float(getattr(p, "droop_override_deg", 0.0) or 0.0)
    kw_p = {}
    if _d0 == 0.0 and float(prof.get("droop_override_deg", 0.0) or 0.0) > 0.0:
        kw_p["droop_override_deg"] = float(prof["droop_override_deg"])
    return replace(p, assembly=replace(asm, **kw), **kw_p)


def _eff_branch_length_ratio(p):
    """侧枝基础长度比：assembly 覆盖 >0 时优先，否则用数据层 coef。"""
    _o = float(getattr(p.assembly, "branch_length_ratio", 0.0) or 0.0)
    return _o if _o > 0.0 else float(_d("stem.coef.branch_length_ratio"))


def _with_branch_length_ratio(p, lr):
    from dataclasses import replace
    return replace(p, assembly=replace(p.assembly, branch_length_ratio=float(lr)))


def _measured_crown_ratio(mesh):
    """从已建网格实测 冠/高（米制，比值无量纲）。"""
    P = np.asarray(mesh.positions, np.float64).reshape(-1, 3)
    H = float(np.ptp(P[:, 1]))
    C = float(max(np.ptp(P[:, 0]), np.ptp(P[:, 2])))
    return (C / H) if H > 1e-9 else 0.0


def _node_azimuths(p, asm, az0, cnt, node_idx, step):
    """节点方位角表（docs/30 §3.1.6 芽序 + §4.3 拓扑规则；docs/176 T2）。

    **只改方位角序列，不改每节枝数** —— 枝序一改就把分枝数翻倍会撑爆
    `max_branches`/顶点预算（实测 decussate 复数化：791 → 2744 → 4274 枝、50 s）。

    alternate（默认）⇒ 旧行为 az0 + k·step（逐字节不变，`snap_geo` 依此保证）
    opposite        ⇒ 同节成对 180°，**相邻节不转**（所有节同平面）
    decussate       ⇒ 交互对生：相邻节整体旋转 `opposite_node_rotation_deg`（90°），
                      成对节点每两节前进 90°（0/180 → 90/270 → 180/0 …）
    whorled         ⇒ 轮生：节点按 n 个方位循环（0/120/240 …），每转完一轮前进半格
    """
    arr = str(getattr(p, "bud_arrangement", "") or "alternate")
    idx = max(0, int(node_idx or 0))
    n = max(1, int(cnt))
    _start = float(getattr(asm, "radial_start_deg", 0.0) or 0.0)
    _half = float(_d("stem.coef.opposite_azimuth_deg"))     # 对生两枚相隔 180°
    _circle = float(_d("stem.coef.circle_deg"))             # 整圆 360°
    if arr == "opposite":
        if n == 1:
            return [_start]                                   # 每节一枚：方位恒等，不随节递进
        return [_start + _half * k for k in range(n)]
    if arr == "decussate":
        rot = float(_d("stem.coef.opposite_node_rotation_deg"))    # 相邻节旋转 90°
        turns = max(1, int(round(_circle / max(rot, 1e-9))))       # 90° ⇒ 4 档循环
        base = _start + (idx % 2) * _half + (idx // 2) % turns * rot
        return [base + (_half * k if n > 1 else 0.0) for k in range(n)]
    if arr == "whorled":
        sides = max(int(_d("stem.coef.whorled_min_sides")), n)
        base = _start + (idx % sides) * (_circle / sides) \
               + (idx // sides) * (_circle / (2.0 * sides))
        return [base + (_circle / sides) * k for k in range(n)]
    # alternate + 每节 1 枚：默认（step=360=360/count）方位恒等，与旧行为一致；
    # 显式把 radial_step_deg 调到 <360（螺旋/2/5 叶序类）⇒ 方位随节递进，避免全株枝同向。
    if n == 1 and float(step) < 360.0 - 1e-9:
        return [az0 + float(idx) * float(step)]
    return [az0 + k * step for k in range(n)]


_ENV_GATE_ORDER = None
_CROWN_PROFILE_TABLE = None
_ASM_DEFAULTS = None


def _crown_env_gate_order():
    """包络只约束到第几级枝（数据层 crown_growth.json: growth.envelope_gate_order）。"""
    global _ENV_GATE_ORDER
    if _ENV_GATE_ORDER is None:
        import json as _json
        from pathlib import Path as _P
        d = _P(__file__).with_name("crown") / "data" / "crown_growth.json"
        try:
            _ENV_GATE_ORDER = int(_json.loads(d.read_text(encoding="utf-8"))["growth"].get("envelope_gate_order", 2))
        except Exception:
            _ENV_GATE_ORDER = 2
    return _ENV_GATE_ORDER


def _build_crown_env(p: "StemParams"):
    """按 preset 的冠形目标建包络；无目标返回 None（envelope 模式退化为旧路径）。"""
    from .crown import CrownEnvelope, form_target_ratio
    form = str(getattr(p, "crown_form", "") or "none")
    preset_ratio = float(getattr(p, "crown_height_ratio", 0.0) or 0.0)
    ratio = preset_ratio if preset_ratio > 0.0 else form_target_ratio(form)
    if ratio <= 0.0:
        return None
    H = float(p.axis_length) * float(p.ref_length_mm)
    return CrownEnvelope(form=form, height_mm=H, crown_ratio=ratio,
                         base_ratio=float(p.assembly.start_ratio))


def _crown_env_limit(env, base, d, max_len):
    """从 base 沿 d 步进，返回撞到包络界面前的最大长度（无闭式解，步长 株高/400）。"""
    o = np.asarray(base, float)
    v = np.asarray(d, float)
    nv = float(np.linalg.norm(v))
    if nv < 1e-9:
        return float(max_len)
    v = v / nv
    # ⚠ 2026-11-29 性能：旧实现逐步（7.5mm）`while` + 每步一次标量 radius_at
    #   ⇒ 132k 次 Python 调用 / 每次构建（1.1 s）。改成一次性生成所有步点、
    #   向量化取半径，`argmax` 找第一个越界点。结果与逐步判定的步长精度一致。
    step = max(float(env.height_mm) / 400.0, 1.0)
    _n = int(math.ceil(float(max_len) / step)) + 1
    if _n <= 1:
        return float(max_len)
    _s = np.arange(1, _n + 1, dtype=float) * step
    _q = o[None, :] + _s[:, None] * v[None, :]
    _rr = np.hypot(_q[:, 0], _q[:, 2])
    _lim = np.asarray(env.radius_at(_q[:, 1]), float)
    _bad = (_q[:, 1] > env.y_top) | (_q[:, 1] < 0.0) | (_rr > _lim)
    if not bool(_bad.any()):
        return float(max_len)
    _i = int(np.argmax(_bad))
    return float(_s[_i] - step) if _i > 0 else 0.0


def _crown_tube_mesh(b, n_theta=8, stem_col=None, kind="stem", spacing_mm=0.0,
                     cap_start=True):
    """把一根包络骨架枝扫成**环序**管体（环序遍历 = host_stations 的挂点契约）。

    `_u`（每顶点沿枝的归一化位置）与 `_n_theta`（每环顶点数）必须挂上：
    host_stations 靠它们把顶点切成环、再取环心当叶/花着生点；
    缺任一项 ⇒ 该枝取不到环心 ⇒ 不出站 ⇒ 叶/花全丢（只剩裸枝）。
    """
    from .crown.mesh import _frames
    from ..mesh.decimate import _vertex_normals
    from ..flower.organs import OrganMesh

    pts = np.asarray(b.points, float)
    rad = np.asarray(b.radii, float)
    if len(pts) < 2 or len(pts) != len(rad):
        return None
    # ⚠ 2026-11-29：包络路径的骨架点是**生长步长**给的（非常密），不读轴向采样间距
    #   ⇒ `crown_form=rounded` 时主干/枝基被切成上千个环（实测冠下 6,258 顶点，
    #   轴向间距拉到 810 仍是 3,697）。这里按 spacing 等弧长重采样，口径与 legacy 的
    #   `axial_spacing_mm` 一致；`0` 保持旧行为（逐字节不变）。
    _sp = float(spacing_mm or 0.0)
    if _sp > 1e-6 and len(pts) >= 3:
        _seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        _s = np.concatenate([[0.0], np.cumsum(_seg)])
        _tot = float(_s[-1])
        if _tot > _sp * 1.5:
            _n_new = max(2, int(round(_tot / _sp)) + 1)
            _t = np.linspace(0.0, _tot, _n_new)
            pts = np.stack([np.interp(_t, _s, pts[:, _k]) for _k in range(3)], axis=1)
            rad = np.interp(_t, _s, rad)
    nt = max(3, int(n_theta))
    _t, U, V = _frames(pts)
    ang = np.linspace(0.0, 2.0 * np.pi, nt, endpoint=False)
    cos, sin = np.cos(ang), np.sin(ang)
    # 环序顶点：第 i 环占 [i*nt, (i+1)*nt)，hosts 依赖这个连续布局
    P = (pts[:, None, :]
         + (U[:, None, :] * cos[None, :, None]
            + V[:, None, :] * sin[None, :, None]) * rad[:, None, None]).reshape(-1, 3)
    idx = np.arange(len(pts) * nt).reshape(len(pts), nt)
    a, c = idx[:-1], idx[1:]
    nxt = np.roll(c, -1, axis=1)
    # 外法线朝外：环间两三角 (a_k, c_k+1, c_k) + (a_k, a_k+1, c_k+1)
    f1 = np.stack([a, nxt, c], axis=-1).reshape(-1, 3)
    f2 = np.stack([a, np.roll(a, -1, axis=1), nxt], axis=-1).reshape(-1, 3)
    faces = np.concatenate([f1, f2])
    # 末端封口（中心点追加在尾部，不影响前面环序切片）；根部封口默认也做，
    # 但包络子枝的根部埋在母枝里 ⇒ 调用方传 cap_start=False 省掉这圈废面。
    tip_i = len(P)
    P = np.vstack([P, pts[-1][None, :]])
    last = idx[-1]
    cap = np.stack([np.full(nt, tip_i), last, np.roll(last, -1)], axis=-1)
    faces = np.concatenate([faces, cap])
    nrm = _vertex_normals(P, faces) if len(faces) else np.zeros_like(P)
    col = np.tile(np.asarray(stem_col if stem_col is not None else (0.5, 0.5, 0.5), float),
                  (len(P), 1)).astype(np.float32)
    om = OrganMesh(P, faces, nrm, col, kind=kind)
    om._u = np.concatenate([np.repeat(np.linspace(0.0, 1.0, len(pts)), nt),
                            np.array([1.0])])
    om._n_theta = int(nt)
    return om


def _branch_keep_frac(seed, order, node_idx, parent_u, az0_deg, k):
    """分枝保留率的确定性判量（0..1）：同 seed / 同枝位永远同一结果。

    键只用**参数派生量**（枝序 / 父枝节点序号 / 父枝 u / 基准方位 / 兄妹序号），
    不用抖动后的方位与坐标 —— 抖动由 rng 顺序决定，稀疏后 rng 顺序变了键就会漂，
    表现为"往低调之后上一档砍掉的枝又长回来"，渐变不成立。
    """
    import zlib
    # 结构常数：u 量化 1e-4、方位量化 0.1°、crc32 归一 2^32 —— 只为把浮点键变成稳定整数键
    _u = -1 if parent_u is None else int(round(float(parent_u) * 10000.0))   # 结构常数
    _az = int(round(float(az0_deg) * 10.0)) % 3600                            # 结构常数
    _s = "%d|%d|%d|%d|%d|%d" % (int(seed), int(order), int(node_idx or 0), _u, _az, int(k))
    return (zlib.crc32(_s.encode("ascii")) & 0xFFFFFFFF) / 4294967296.0      # 结构常数




def _drop_subcrown_stubs(mesh, base_y_mm, min_span_mm=1.0):
    """删掉**整块落在冠基之下**的碎枝（后处理）。

    2026-11-29 实测：`start_ratio=0.38` 的 3m 树上，冠基下方仍挂着 24 个碎枝块
    （合计 1,608 顶点），它们在树干内部互相重叠，线框下就是"树干里的一团"。
    判据：按连通块分组，块的最高点 < base_y_mm ⇒ 整块删（主干跨全高，不会被误删）。
    """
    try:
        import numpy as _np
        P = _np.asarray(mesh.positions, _np.float64)
        F = _np.asarray(mesh.faces, _np.int64)
        if len(F) == 0:
            return mesh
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
        top = {}
        for i in range(n):
            r = _f(i)
            y = float(P[i, 1])
            if y > top.get(r, -1e9):
                top[r] = y
        keep = _np.array([top[_f(f[0])] >= float(base_y_mm) - float(min_span_mm) for f in F])
        if not bool(keep.all()):
            mesh.faces = F[keep]
        return mesh
    except Exception:
        return mesh



def _snap_inside_verts_to_trunk(mesh, trunk_pts, trunk_radii, k=0.975):
    """把**埋在主干里**的顶点收到主干壁厚**以内**（k=0.975，不贴表面）。

    ⚠ 2026-11-29：原来推到 1.005×半径 ⇒ 与主干表面**几乎共面** ⇒ z-fighting，
    渲染出来是树干上一片"脏斑"。收到 0.975 后完全被主干挡住，不参与深度竞争。

    删面会开洞，所以分两步：先把「沾到内部的面」剩下的内部顶点贴到主干表面，
    再删「三顶点全在内部」的面。实测 `sparse_tree_01`：内部顶点 12.2% → <1%，
    子枝根部不再在树干里打结。
    """
    try:
        import numpy as _np
        P = _np.asarray(mesh.positions, _np.float64).copy()
        A = _np.asarray(trunk_pts, _np.float64); R = _np.asarray(trunk_radii, _np.float64)
        if len(A) < 2 or len(P) == 0:
            return mesh
        d2 = ((P[:, None, :] - A[None, :, :]) ** 2).sum(-1)
        near = _np.argmin(d2, axis=1)
        axis = A[near]
        rad = R[_np.clip(near, 0, len(R) - 1)]
        rel = P - axis
        r = _np.linalg.norm(rel[:, (0, 2)], axis=1)
        dist = _np.sqrt(d2[_np.arange(len(P)), near])
        bad = dist < rad * float(k)
        if not bool(bad.any()):
            return mesh
        # 径向（水平面）推出去：r_y 保持，水平分量放大到 rad*k
        scale = _np.ones(len(P))
        nz = r > 1e-6
        scale[bad & nz] = (rad[bad & nz] * float(k)) / r[bad & nz]
        # 正好在轴上的点（r≈0）沿 +X 推
        on_axis = bad & ~nz
        P[:, 0] = _np.where(on_axis, axis[:, 0] + rad * float(k), axis[:, 0] + rel[:, 0] * scale)
        P[:, 2] = _np.where(on_axis, axis[:, 2], axis[:, 2] + rel[:, 2] * scale)
        mesh.positions = P
        return mesh
    except Exception:
        return mesh

def _drop_components_inside_trunk(mesh, trunk_pts, trunk_radii, shrink=0.95, max_verts=600):
    """按**连通块**删掉整块埋在主干里的碎件（2026-11-29）。

    实测 `sparse_tree_01`：y≈125 与 y≈251 处各有 **两块 93 顶点的短管**，
    半径 ≤19mm（该处主干半径 ~75mm）⇒ 完全埋在树干里，且是**重复件**
    （成对、中心差 1–2mm，超出焊接容差没合上）。线框下就是"树干内部的一团"。
    判据：块的顶点数 < max_verts（主干跨全高、约 150+ 顶点且 y 跨全高）
          且 块内所有顶点到主干轴线距离 < 该处主干半径 × shrink。
    """
    try:
        import numpy as _np
        P = _np.asarray(mesh.positions, _np.float64)
        F = _np.asarray(mesh.faces, _np.int64)
        A = _np.asarray(trunk_pts, _np.float64); R = _np.asarray(trunk_radii, _np.float64)
        n = len(P)
        if len(F) == 0 or len(A) < 2:
            return mesh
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
        seg = A[1:] - A[:-1]
        keep_v = _np.ones(n, bool)
        for v in groups.values():
            if len(v) >= max_verts:
                continue                     # 主干/长枝：留着
            idx = _np.array(v)
            pts = P[idx]
            # 到主干轴线最近距离（按最近节点取半径，够用）
            d2 = ((pts[:, None, :] - A[None, :, :]) ** 2).sum(-1)
            near = _np.argmin(d2, axis=1)
            dist = _np.sqrt(d2[_np.arange(len(pts)), near])
            rad = R[_np.clip(near, 0, len(R) - 1)]
            if bool(_np.all(dist < rad * float(shrink))):
                keep_v[idx] = False          # 整块埋在主干里 ⇒ 删
        if not keep_v.all():
            keep_f = keep_v[F[:, 0]] & keep_v[F[:, 1]] & keep_v[F[:, 2]]
            mesh.faces = F[keep_f]
        return mesh
    except Exception:
        return mesh

def _strip_faces_inside_trunk(mesh, trunk_pts, trunk_radii, margin=1.02):
    """删掉**整块落在主干内部**的面（后处理）。

    为什么需要（2026-11-29）：子枝的接缝环焊在母枝表面，管子本身从母枝里长出来
    ⇒ 母枝内部留着一大团看不见的面（实测冠下 y<1.14m 有 6k 顶点）。
    这些面 100% 被主干挡住，删掉不影响外观，只掉三角数。

    判据：顶点到主干轴线的最近距离 < 该处主干半径 × margin ⇒ 判「在主干内部」；
    三个顶点都在内部的面才删（贴表面的那一圈保留，避免接缝开缝）。
    """
    try:
        import numpy as _np
        P = _np.asarray(mesh.positions, _np.float64)
        F = _np.asarray(mesh.faces, _np.int64)
        if len(F) == 0 or len(P) == 0:
            return mesh
        A = _np.asarray(trunk_pts, _np.float64)
        R = _np.asarray(trunk_radii, _np.float64)
        if len(A) < 2 or len(A) != len(R):
            return mesh
        seg = A[1:] - A[:-1]
        seg_len = _np.linalg.norm(seg, axis=1)
        seg_len = _np.maximum(seg_len, 1e-9)
        # 每个顶点：到所有线段的最近距离（点数×段数量级 = 1e4×1e2，可接受）
        d2 = ((P[:, None, :] - A[None, :, :]) ** 2).sum(-1)          # 到各节点的距离²
        i0 = _np.argmin(d2, axis=1)
        # 再用最近节点的相邻两段做点到线段距离，修正
        dist = _np.full(len(P), _np.inf)
        for k in range(len(A) - 1):
            ab = seg[k]
            ap = P - A[k]
            t = _np.clip((ap @ ab) / (seg_len[k] ** 2), 0.0, 1.0)
            proj = A[k] + t[:, None] * ab
            dist = _np.minimum(dist, _np.linalg.norm(P - proj, axis=1))
        rad_at = R[_np.clip(i0, 0, len(R) - 1)]
        inside = dist < (rad_at * float(margin))
        keep = ~(inside[F[:, 0]] & inside[F[:, 1]] & inside[F[:, 2]])
        if not bool(keep.all()):
            mesh.faces = F[keep]
            if hasattr(mesh, "normals") and mesh.normals is not None:
                pass   # 法线按面重算交给下游 (_vertex_normals 在下游已跑过，这里不动)
        return mesh
    except Exception:
        return mesh

def _build_branch_system_envelope(p: "StemParams", max_total=180, return_info=False):
    """包络驱动树冠（docs/210 §8）：形状由全局包络定，植物学局部规则保留。

    与 legacy 完全独立：复用 build_stem 拿同一根主干，用 engine.stem.crown 生成
    包络骨架，只扫子枝后与主干焊接。默认不被调用，旧行为逐字节不变。
    叶/花挂点：逐枝输出 branch_meshes（环序 + _u/_n_theta），复用引擎 hosts.py。
    """
    import json as _json
    from pathlib import Path as _Path
    from .crown import (CrownEnvelope, CrownParams, form_target_ratio,
                        sample_attractors, grow_crown, skeleton_to_mesh)
    from ..mesh.decimate import _vertex_normals
    from ..flower.organs import OrganMesh, weld_meshes_batch

    _budget = int(getattr(p.assembly, "max_branches", 0) or 0)
    if _budget > 0:
        max_total = min(int(max_total), _budget)
    # 包络线同样吃保留率：grow_crown 按吸引子空间分布生长，缩预算即均匀稀疏
    _keep = float(np.clip(float(getattr(p.assembly, "branch_keep_ratio", 1.0) or 1.0), 0.0, 1.0))
    if _keep < 0.999:
        max_total = max(3, int(round(int(max_total) * _keep)))

    # 主干（与 legacy 同一根）
    main, frame = build_stem(p)
    from ..plant.flex import flex_stem as _flex_stem, flex_at as _flex_at
    _flex_stem(main, 0)
    pts, _tang, _U, _V, radii = frame
    trunk_pts = np.asarray(pts, float)
    trunk_radii = np.asarray(radii, float)
    H_mm = float(p.axis_length) * float(p.ref_length_mm)

    # 冠形目标：ratio 优先 preset 的 crown_height_ratio，否则形态规范值
    form = str(getattr(p, "crown_form", "") or "none")
    preset_ratio = float(getattr(p, "crown_height_ratio", 0.0) or 0.0)
    ratio = preset_ratio if preset_ratio > 0.0 else form_target_ratio(form)
    base_ratio = float(getattr(p.assembly, "start_ratio", 0.0) or 0.0)
    if ratio <= 0.0:
        mesh = merge([main])
        return (mesh, {"branches": [], "crown_mode": "envelope"}) if return_info else mesh

    env = CrownEnvelope(form=form, height_mm=H_mm, crown_ratio=ratio,
                        base_ratio=base_ratio)
    cfg = _json.loads((_Path(__file__).resolve().parent / "crown" / "data"
                       / "crown_growth.json").read_text(encoding="utf-8"))
    g = cfg["growth"]
    spacing = float(g["attractor_spacing_ratio"]) * H_mm
    margin = float(g["attractor_margin_ratio"]) * H_mm
    seed = int(getattr(p, "global_seed", 0) or 0)
    attractors = sample_attractors(
        env, seed=seed, spacing_mm=spacing, margin_mm=margin,
        min_count=int(g["attractor_min_count"]),
        shell_ratio=float(g["attractor_shell_ratio"]),
        interior_frac=float(g["attractor_interior_frac"]))

    cparams = CrownParams(
        tilt_deg=float(p.assembly.tilt_deg),
        tilt_taper=float(getattr(p.assembly, "tilt_taper", 0.0) or 0.0),
        branch_angle_deg=float(p.branch_angle_deg),
        bud_arrangement=str(getattr(p, "bud_arrangement", "alternate") or "alternate"),
        branch_order=int(p.branch_order),
        max_branches=int(max_total),
        up_bias=float(getattr(p.assembly, "up_bias", 0.2)),
        branch_diameter_ratio=float(p.branch_diameter_ratio),
        count=int(p.assembly.count),
        divergence_deg=float(g["divergence_deg"]),
        trunk_spacing_mm=float(getattr(p.assembly, "branch_spacing_mm", 0.0) or 0.0),
        sub_length_ratio=float(getattr(p.assembly, "sub_branch_length_ratio", 0.0) or 0.0),
        radial_jitter_deg=float(getattr(p.assembly, "radial_jitter_deg", 0.0) or 0.0),
        tilt_jitter_deg=float(getattr(p.assembly, "tilt_jitter_deg", 0.0) or 0.0),
        up_bias_jitter=float(getattr(p.assembly, "up_bias_jitter", 0.0) or 0.0))
    sk = grow_crown(trunk_pts, trunk_radii, env, attractors, cparams, cfg, seed)
    # 冠基之下的骨架枝整根丢掉：`start_ratio` 要求下部裸干，但这些枝仍会被生成，
    # 它们从主干内部穿出来，线框下就是"树干里的一团"（实测 24 块 / 1,608 顶点）。
    _y_base = float(env.y_base)
    try:
        _kept = [b for b in (getattr(sk, "branches", []) or [])
                 if float(np.max(np.asarray(b.points, float)[:, 1])) >= _y_base - 1.0]
        if len(_kept) != len(getattr(sk, "branches", []) or []):
            sk.branches = _kept
    except Exception:
        pass

    # ── 子枝：逐枝独立成网格，并把 branch_meshes 登记进 info ──────────────
    #   branch_meshes 是挂点契约（host_stations(sp, info) 只认它，见 engine/stem/hosts.py:160）
    #   缺它 ⇒ 叶/花一站都挂不上，整株只剩裸枝 ⇒ 进不了交付链。
    #   截面边数走数据层：细枝 twig_sides，未配则继承主轴边数（不写死数字）。
    _tw = float(getattr(getattr(p, "assembly", None), "twig_sides", 0.0) or 0.0)
    _main_nt = int(getattr(main, "_n_theta", 0) or 0)
    _nt_branch = int(_tw) if _tw >= 3.0 else (_main_nt if _main_nt >= 3 else 8)
    if _auto_on(_tw) and len(getattr(sk, "branches", []) or []) > 0:
        _nt_branch = _auto_sides(float(np.max([float(np.mean(np.asarray(_bb.radii, np.float64)))
                                                  for _bb in sk.branches])), _px_per_mm(p))
    _nt_branch = int(np.clip(_nt_branch, 3, 36))
    stem_col = np.median(np.asarray(main.albedo, float), axis=0)
    parts = [main]
    branch_meshes = []
    branches = []
    for _bi, _b in enumerate(sk.branches):
        _om = _crown_tube_mesh(_b, _nt_branch, stem_col, getattr(main, "kind", "stem"),
                               spacing_mm=(float(getattr(p.assembly, "trunk_axial_spacing_mm", 0.0) or 0.0)
                                           or float(getattr(p.assembly, "axial_spacing_mm", 0.0) or 0.0)))
        if _om is None:
            continue
        # 后处理：把整块落在主干内部的面删掉（子枝从母枝里长出来留下的隐藏面）
        _om = _strip_faces_inside_trunk(_om, pts, radii)
        _pts = np.asarray(_b.points, float)
        _len_mm = float(np.sum(np.linalg.norm(np.diff(_pts, axis=0), axis=1)))
        _dir = _pts[min(1, len(_pts) - 1)] - _pts[0]
        _dn = float(np.linalg.norm(_dir))
        _az = float(np.degrees(np.arctan2(_dir[2], _dir[0])) % 360.0)
        _tilt = float(np.degrees(np.arccos(np.clip(_dir[1] / max(_dn, 1e-12), -1.0, 1.0))))
        parts.append(_om)
        branch_meshes.append({"order": int(_b.order), "mesh": _om,
                              "kind": "branch", "spur": None,
                              "parent": int(getattr(_b, "parent", -1)),
                              "is_leader": False, "n_theta": int(_nt_branch),
                              "params": p, "seam_ring": 0, "parent_ring": 0})
        branches.append({"order": int(_b.order), "azimuth_deg": _az,
                         "tilt_deg": _tilt, "length_mm": _len_mm,
                         "radius_mm": float(_b.radii[0]),
                         "base_radius_mm": float(_b.radii[0]),
                         "parent_radius_mm": float(getattr(_b, "base_radius_mm", 0.0) or 0.0),
                         "axis_angle_deg": _tilt,
                         "junction_u": None, "ring_index": 0,
                         "is_ribbon": False,
                         "n_rings": int(len(_pts)),
                         "ring_spacing_mm": float(_len_mm / max(len(_pts) - 1, 1)),
                         "crown_branch_index": int(_bi)})
    info = {"branches": branches, "crown_mode": "envelope",
            "branch_meshes": branch_meshes,
            "n_crown_branches": len(branch_meshes),
            "n_theta": int(_nt_branch),
            "parts": [], "welds": [],
            "radial_step_deg": float(getattr(getattr(p, "assembly", None),
                                             "radial_step_deg", 0.0) or 0.0)}
    if len(parts) <= 1:
        mesh = merge([main])
        return (mesh, info) if return_info else mesh
    for _i, (_rec, _q) in enumerate(zip(branch_meshes, parts[1:])):
        _pi = int(_rec.get("parent", -1))
        _pm = branch_meshes[_pi]["mesh"] if 0 <= _pi < len(branch_meshes) else None
        _fb = _flex_at(_pm, None)
        _flex_stem(_q, int(_rec.get("order", 1)), f_base=_fb)
    mesh, _wsum = weld_meshes_batch(parts, tol=1e-4)
    # 后处理：删掉**整块落在主干内部**的面（母枝内壁、子枝根段、段间封口）。
    # 这些面 100% 被主干挡住，但会占掉 30–70% 的茎面数（实测冠下 6,242 顶点）。
    mesh = _strip_faces_inside_trunk(mesh, pts, radii, margin=0.98)
    mesh = _drop_components_inside_trunk(mesh, pts, radii)
    _base_y = float(getattr(p.assembly, "start_ratio", 0.0) or 0.0) * float(p.axis_length) * float(p.ref_length_mm)
    if _base_y > 1.0:
        mesh = _drop_subcrown_stubs(mesh, _base_y)
    return (mesh, info) if return_info else mesh


def _post_clean_stem(res, p):
    """统一后处理（legacy / envelope 两条路径共用）：删掉整块埋在主干里的碎件。

    实测（2026-11-29，`sparse_tree_01`）：y≈125 与 y≈251 各有**两块 93 顶点的短管**
    （半径 ≤19mm，此处主干半径 ~75mm），成对重复、中心差 1–2mm。它们 100% 在树干内部，
    线框下就是"树干里的一团"。这里按连通块整块删，不动表面几何。
    """
    try:
        mesh = res[0] if isinstance(res, tuple) else res
        main, frame = build_stem(p)
        pts, _t, _U, _V, radii = frame
        # ① 块级先删：整块埋在主干里的小碎件（重复短管）
        mesh = _drop_components_inside_trunk(mesh, pts, radii)
        # ② 再把残留的内部顶点贴到主干表面（删面会开洞，所以是"贴"不是"删"）
        mesh = _snap_inside_verts_to_trunk(mesh, pts, radii)
        # ③ 最后删三顶点全在内部的面
        mesh = _strip_faces_inside_trunk(mesh, pts, radii, margin=0.98)
        if isinstance(res, tuple):
            return (mesh,) + tuple(res[1:])
        return mesh
    except Exception:
        return res


_BRANCH_CACHE = {}
_BRANCH_CACHE_MAX = 8


def _stem_cache_key(p, max_total):
    import hashlib as _hl, json as _json, dataclasses as _dc
    def _val(v):
        if isinstance(v, float):
            return round(float(v), 6)
        if isinstance(v, (list, tuple)):
            return [_val(x) for x in v]
        return v
    blob = {}
    for f in _dc.fields(p):
        blob[f.name] = _val(getattr(p, f.name, None))
    asm = getattr(p, "assembly", None)
    if asm is not None:
        blob["_asm"] = {f.name: _val(getattr(asm, f.name, None)) for f in _dc.fields(asm)}
    blob["_max_total"] = int(max_total)
    return _hl.md5(_json.dumps(blob, sort_keys=True, default=str).encode()).hexdigest()



def _remember(key, ret):
    from copy import deepcopy as _dcp
    try:
        if isinstance(ret, tuple):
            _BRANCH_CACHE[key] = (_dcp(ret[0]), _dcp(ret[1]))
        else:
            _BRANCH_CACHE[key] = (_dcp(ret), None)
        if len(_BRANCH_CACHE) > _BRANCH_CACHE_MAX:
            for k in list(_BRANCH_CACHE)[: len(_BRANCH_CACHE) - _BRANCH_CACHE_MAX]:
                _BRANCH_CACHE.pop(k, None)
    except Exception:
        pass

def build_branch_system(p: "StemParams", max_total=180, return_info=False):
    """公开入口：有冠形目标（crown_form / crown_height_ratio）时做**反解迭代**。

    · 无目标 ⇒ 直接走旧实现，几何逐字节不变（`snap_geo` ALL_SAME）
    · 有目标 ⇒ 以 branch_length_ratio 为自由量，按实测冠/高 迭代逼近；
      越界/不收敛**报错或告警**，不静默 clamp（docs/176 T1）
    """
    _ck = _stem_cache_key(p, max_total)
    _hit = _BRANCH_CACHE.get(_ck)
    if _hit is not None:
        from copy import deepcopy as _dcp
        _mesh = _dcp(_hit[0]); _info = _dcp(_hit[1])
        return (_mesh, _info) if return_info else _mesh
    _env = None
    _mode = str(getattr(p, "crown_mode", "legacy") or "legacy")
    if _mode == "envelope":
        _env = _build_crown_env(p)
    _cf0 = str(getattr(p, "crown_form", "") or "none")
    if bool(getattr(p, "crown_profile", False)):
        _prof = _apply_crown_profile(p, _cf0)
        if _prof is not p:
            p = _prof
            if _mode == "envelope":       # 档案改了骨架参数 ⇒ 包络要按新高度重建
                _env = _build_crown_env(p)
    else:
        p = _with_crown_form_taper(p, _cf0)
    tgt, cf = _crown_target(p)
    if float(getattr(p.assembly, "limb_len_ratio", 0.0) or 0.0) > 0.0:
        tgt = None        # 主枝长度已按株高给定 ⇒ 不再反解 */
    
    if tgt is None:
        _why = ("limb_len_ratio>0：主枝长度按株高给定，免冠形反解"
                if float(getattr(p.assembly, "limb_len_ratio", 0.0) or 0.0) > 0.0
                else "无冠形目标（crown_form=none 且 crown_height_ratio<=0）")
        res = _build_branch_system_once(p, max_total, return_info, env=_env)
        if return_info:
            res[1]["crown_calib"] = {"skipped": True, "reason": _why}
        _ret = _post_clean_stem(res, p)
        _remember(_ck, _ret)
        return _ret
    tol = float(_d("stem.coef.crown_ratio_tolerance"))
    damp = float(_d("stem.coef.crown_calib_damping"))
    itmax = max(1, int(_d("stem.coef.crown_calib_max_iter")))
    lmin = float(_d("stem.coef.crown_lratio_min"))
    lmax = float(_d("stem.coef.crown_lratio_max"))
    lr = _eff_branch_length_ratio(p)
    mesh = info = None
    converged = False
    hist = []          # [(lr, 冠/高)]，供割线法插值
    for it in range(itmax):
        # 已经在可行域边界 ⇒ 再迭代也不会更好，直接停（旧实现会白跑满 9 轮）
        if it > 0 and (lr <= lmin + 1e-9 or lr >= lmax - 1e-9):
            break
        p_i = _with_branch_length_ratio(p, lr)
        mesh, info = _build_branch_system_once(p_i, max_total, True, env=_env)
        info["crown_mode"] = _mode
        info["crown_envelope"] = (_env is not None)
        r = _measured_crown_ratio(mesh)
        info["crown_calib"] = {"target": float(tgt), "measured": float(r),
                               "crown_form": cf, "branch_length_ratio": float(lr),
                               "iter": int(it), "converged": False}
        if r > 1e-9 and abs(r - tgt) <= tol * tgt:
            converged = True
            info["crown_calib"]["converged"] = True
            break
        if it == itmax - 1:
            break
        hist.append((float(lr), float(r)))
        if len(hist) >= 3 and abs(hist[-1][1] - hist[-2][1]) < 0.005 and abs(hist[-2][1] - hist[-3][1]) < 0.005:
            break      # 连续两轮实测几乎不变（已到可行域/包络上限）⇒ 停
        if len(hist) >= 2 and abs(hist[-1][1] - hist[-2][1]) > 1e-6:
            # 割线法：两点实测插值直接命中目标（比指数猜模更快、对非线性更稳）
            _l0, _r0 = hist[-2]
            _l1, _r1 = hist[-1]
            nxt = _l1 + (tgt - _r1) * (_l1 - _l0) / (_r1 - _r0)
        else:
            nxt = lr * (tgt / max(r, 1e-9)) ** damp
        if _env is not None:
            # envelope 模式：长度自由量越界不会破坏冠形（包络已封顶）⇒ 夹到可行域继续迭代
            nxt = float(min(max(nxt, lmin), lmax))
        elif not (lmin <= nxt <= lmax):
            # 割线外推在强非线性处会飞出可行域（实测 prunus_mume 86.6y：实测 0.981、
            # 两点插值给出 lr=-9.05）。退回指数猜模（恒正、单调、天然有界）；
            # 指数猜模仍越界才按 docs/176 T1 报错，不做静默 clamp。
            nxt_exp = lr * (tgt / max(r, 1e-9)) ** damp
            if lmin <= nxt_exp <= lmax:
                nxt = nxt_exp
            else:
                raise StemCalibrationError(
                    "冠形反解越界：branch_length_ratio %.3f 超出数据层可行域 [%.2f, %.2f]"
                    "（目标冠/高 %.3f，实测 %.3f，割线外推 %.3f）"
                    % (nxt_exp, lmin, lmax, tgt, r, nxt))
        # ⚠ 2026-11-29 性能：旧实现跑满 9 轮仍可能不收敛（实测目标 1.0 / 实测 0.83，
        #   branch_length_ratio 已被夹到边界 0.321）⇒ 后面每轮都是纯浪费（每轮 0.6 s）。
        #   两条提前退出：① lr 已经顶到可行域边界且方向不变 ② 相邻两轮实测变化 < 0.5%。
        if abs(nxt - lr) <= max(1e-4, 0.002 * abs(lr)):
            break
        if (nxt <= lmin + 1e-6 or nxt >= lmax - 1e-6):
            lr = float(min(max(nxt, lmin), lmax))
            hist.append((float(lr), float(r)))
            # 边界再跑一轮确认，然后退出（再改也不会变）
            p_b = _with_branch_length_ratio(p, lr)
            mesh, info = _build_branch_system_once(p_b, max_total, True, env=_env)
            info["crown_mode"] = _mode
            r_b = _measured_crown_ratio(mesh)
            info["crown_calib"] = {"target": float(tgt), "measured": float(r_b),
                                   "crown_form": cf, "branch_length_ratio": float(lr),
                                   "iter": int(it) + 1, "converged": bool(abs(r_b - tgt) <= tol * tgt),
                                   "stopped_at_bound": True}
            converged = bool(abs(r_b - tgt) <= tol * tgt)
            break
        lr = nxt
    if not converged:
        import sys
        sys.stderr.write("[stem] ⚠ 冠形反解未收敛：目标 %.3f / 实测 %.3f"
                         "（branch_length_ratio=%.3f，%d 轮，容差 %.0f%%）\n"
                         % (tgt, info["crown_calib"]["measured"], lr, itmax, tol * 100))
    _ret = _post_clean_stem((mesh, info) if return_info else mesh, p)
    _remember(_ck, _ret)
    return _ret


def _build_branch_system_once(p: "StemParams", max_total=180, return_info=False,
                              env=None):
    """按 branching_pattern + assembly 生成整株茎骨架。

    **连续骨架**（樱花树复盘失败经验 1 的正面做法）：
        子枝的第 0 环**直接引用父枝在接缝处那一圈的顶点索引**，
        不是新建一根管子再插进去 → 接缝共享顶点，无裂缝、无套筒。

    分枝几何全部来自 assembly（count / radial_step / jitter / tilt / scale /
    phase）+ geometry.branch_angle_deg；代码内不硬编码分枝角与缩放比（C-11-4）。
    """
    if bool(getattr(p.assembly, "stable_skeleton", False)):
        from dataclasses import replace as _rep
        p = _rep(p, disable_tropism=True)
    asm = p.assembly
    _budget = int(getattr(asm, "max_branches", 0) or 0)
    if _budget > 0:
        max_total = min(int(max_total), _budget)     # preset 的预算上限是硬天花板
    # ── 分枝保留率（branch_keep_ratio，docs/231）────────────────────────
    #   只卡一级枝：keep 只管"主干节点上留几根主枝"，子树随之等比减少 ⇒ 枝数≈线性，
    #   keep=1 走 _keep_on=False 的旧路径（不读系数、不改长度、逐字节不变）。
    _keep = float(np.clip(float(getattr(asm, "branch_keep_ratio", 1.0) or 1.0), 0.0, 1.0))
    _keep_on = _keep < 0.999
    _keep_seed = int(getattr(p, "global_seed", 0) or 0)
    _keep_len_gain = 1.0
    _keep_tilt_deg = 0.0
    if _keep_on:
        _lg = float(_d("stem.coef.branch_keep_length_gain"))
        _lcap = float(_d("stem.coef.branch_keep_length_cap"))
        _keep_len_gain = min(_lcap, float(_keep) ** (-_lg)) if _keep > 1e-6 else _lcap
        _keep_tilt_deg = float(_d("stem.coef.branch_keep_tilt_gain")) * (1.0 - _keep)
    main, frame = build_stem(p)
    parts = [main]
    pts, tang, U, V, radii = frame
    n = len(pts)
    L = float(p.axis_length) * float(p.ref_length_mm)
    step = _effective_radial_step(asm)
    lratio = _eff_branch_length_ratio(p)
    subratio = float(_d("stem.coef.sub_branch_length_ratio"))
    _sub_ratio = float(getattr(asm, "sub_branch_length_ratio", 0.0) or 0.0) or subratio
    otaper = float(_d("stem.coef.order_taper"))
    collar = float(_d("stem.coef.branch_collar_frac"))
    tip_ratio = float(_d("stem.coef.branch_tip_ratio"))
    dia_ratio = float(np.clip(p.branch_diameter_ratio, 0.05, 1.0))
    _dtap = float(getattr(asm, "branch_diameter_order_taper", 1.0) or 1.0)
    branches = []
    branch_meshes = []          # 焊接前的枝局部网格（自交检测用）
    bud_pairs = []              # (顶芽 mesh, 所属骨架枝 mesh)，flex 继承枝梢柔度
    junctions = {}              # id(母枝 mesh) -> [(u_j, phi, child_r), ...] 供枝领使用
    total = [1]
    # 每个 part 的顶点区间（供门禁按几何测量）
    part_ranges = [{"kind": "main", "order": 0, "start": 0, "n": main.n_verts}]

    if p.branching_pattern == "none" or int(p.branch_order) <= 0:
        mesh = merge(parts)
        return (mesh, {"branches": [], "radial_step_deg": step,
                       "parts": part_ranges,
                       "n_branches": 0, "branch_keep_ratio": _keep}) if return_info else mesh

    apex_y = float(pts[-1][1])       # 主轴尖端高度（顶生花所在）
    rng = sub_rng(p.global_seed, "stem.branching")
    n_theta = int(getattr(main, "_n_theta", 36))   # 父枝每环顶点数
    _px_pl = _px_per_mm(p)                # 画布比例（自适应密度，docs/193 §2.11）
    parent_axis_pt = pts                  # 父枝各环中心（= 轴线点）

    _spur_queue = []          # 延后的短枝请求：先长完长枝，避免短枝把预算吃光（否则顶端"天线"）

    def spawn(base, T, length, parent_r, order, az0, parent_ring_j=None,
              parent_src=None, parent_u=None, tilt_override=None, is_leader=False,
              node_idx=None):
        # 逐级直径衰减：order 越高越细（默认 1.0 ⇒ 与旧行为逐字节一致）
        _dia = float(np.clip(dia_ratio * (_dtap ** max(0, int(order) - 1)), 0.02, 1.0))
        """parent_ring_j：父枝中接缝所在环的序号（用于共享顶点）。"""
        if order > int(p.branch_order) or total[0] >= max_total:
            return
        # ── 主枝带（scaffold_band）：一级枝只从主干下段的窗口里出生 ──
        _band = float(getattr(asm, "scaffold_band", 0.0) or 0.0)
        if _band > 0.0 and int(order) == 1 and parent_u is not None:
            _u0 = float(np.clip(getattr(asm, "start_ratio", 0.0) or 0.0, 0.0, 1.0))
            _u1 = min(1.0, _u0 + _band)
            if not (_u0 <= float(parent_u) <= _u1):
                return
        cnt = max(1, int(asm.count))
        _als = _node_azimuths(p, asm, az0, cnt, node_idx, step)
        # 短干长枝（杯状整形）：一级主枝长度按**株高**给，不按主干长给
        if int(order) == 1 and float(getattr(asm, "limb_len_ratio", 0.0) or 0.0) > 0.0:
            length = float(p.ref_length_mm) * float(asm.limb_len_ratio) / max(float(asm.scale), 1e-6)
        _len0 = float(length)      # 本轮基准长度（后续每根兄弟枝都从它算，不连乘）
        for k in range(cnt):
            if total[0] >= max_total:
                return
            az = _als[k] if k < len(_als) else (az0 + k * step)
            # 渐变稀疏：本条候选一级枝按 hash 判定是否保留（被砍的不占预算）
            if _keep_on and int(order) == 1 and _branch_keep_frac(
                    _keep_seed, order, node_idx, parent_u, az0, k) >= _keep:
                continue
            az = az + float(asm.phase)
            if asm.radial_jitter_deg > 0.0:
                az += float(rng.normal(0.0, asm.radial_jitter_deg))
            tilt = float(asm.tilt_deg if tilt_override is None else tilt_override)
            if int(getattr(asm, "spur_level", 0) or 0) == int(order):
                tilt = float(getattr(asm, "spur_angle_deg", tilt) or tilt)
            if asm.tilt_jitter_deg > 0.0:
                tilt += float(rng.normal(0.0, asm.tilt_jitter_deg))
            tilt = float(np.clip(tilt + _keep_tilt_deg, 0.0, 180.0))
            sc = float(asm.scale)
            if asm.scale_jitter > 0.0:
                sc *= 1.0 + float(rng.normal(0.0, asm.scale_jitter))
            sc = max(sc, 0.05)
            # **长度比与直径比独立**（assembly.scale 只管长度）
            # envelope 模式：每根兄弟枝都从本轮基准长度算（旧路径的连乘行为原样保留，
            # 避免改动 legacy 几何基线）
            length = (_len0 if env is not None else length) * sc
            if _keep_on:
                length = length * _keep_len_gain     # 稀疏补偿：留下的枝加长补冠幅


            _ub = float(getattr(asm, "up_bias", -1.0) if getattr(asm, "up_bias", -1.0) is not None else -1.0)
            bias = 0.0 if order <= 1 else (_ub if _ub >= 0.0 else float(_d("stem.coef.subbranch_up_bias")))
            _ubj = float(getattr(asm, "up_bias_jitter", 0.0) or 0.0)
            if order > 1 and _ubj > 0.0:
                bias = float(np.clip(bias + float(rng.normal(0.0, _ubj)), 0.0, 1.0))
            d = _branch_dir(T, tilt, az, bias)
            # ── 包络长度闸（crown_mode=envelope）：只截长度，不改方向/分枝角/下垂 ──
            if env is not None and int(order) <= _crown_env_gate_order():
                # 包络 = 外形约束：受约束的枝「撑到界面附近」，而不是被截短。
                # 方向/角度/下垂/锥度仍由旧逻辑给出，包络只决定长度，不改生长逻辑。
                # order==1 主枝保留「撑到界面附近」；order>=2 只允许被包络截短，
                # 不再用 0.85*_room 反向拉长（否则靠内侧的二级枝会从高处长成 1m+ 长杆）。
                _room = _crown_env_limit(env, base, d, L)
                if int(order) == 1:
                    length = min(_room, max(float(length), _room * 0.85))
                else:
                    length = max(0.0, min(float(length), _room))
            # ══════════ 植物学约束：侧枝不得越过顶生花 ══════════
            # 依据：顶端优势 / 远端抑制（Thimann & Skoog 1933；
            #       Cline M.G. 1991, Apical dominance, Bot. Rev. 57: 318-358）
            #   · 主轴以顶生花结尾（determinate）⇒ 顶生花是最高点
            #   · 离茎尖越近腋芽越受抑制 ⇒ 侧枝越短（acropetal damping）
            # ⇒ 侧枝长度是**派生量**
            if parent_u is not None and d[1] > 1e-3:
                _clr = float(_d("stem.coef.branch_apex_clearance_frac")) * L
                _acs = float(getattr(asm, "apex_clearance_scale", -1.0))
                # ⚠ 2026-11-29 修「圆形/卵形冠总有几根枝翘出冠顶」：
                #   旧默认 `apex_clearance_scale=-1` ⇒ 下面 `if _acs > 0` 永远不成立
                #   ⇒ 「侧枝不得越过顶点」这条约束**默认是关的**；再叠加冠形档案的
                #   `limb_len_ratio`（一级枝按株高 0.5–0.7 给长）与 `apex_damp_scale<1`
                #   （反而削弱顶端抑制），上部的长枝就穿出冠顶成「几根高枝」。
                #   闭合冠形（rounded/ovoid/conical/columnar/vase）默认按 1.0 启用；
                #   显式写 0 仍是「去顶整形」（不按顶点截枝）。
                if _acs < 0.0 and str(getattr(p, "crown_form", "none")) in (
                        "rounded", "ovoid", "conical", "columnar", "vase"):
                    _acs = 1.0
                if _acs >= 0.0:
                    _clr *= _acs          # 0 ⇒ 关闭"侧枝不得越过顶点"（去顶整形）
                _room = (float(apex_y) - _clr - float(base[1])) / float(d[1])
                if _acs > 0.0:
                    length = max(0.0, min(length, _room))
                # _acs == 0 ⇒ 去顶整形：不按主干顶点截枝（虚拟顶点在树冠外）
                _ad = float(_d("stem.coef.branch_acropetal_damp"))
                _ads = float(getattr(asm, "apex_damp_scale", -1.0))
                if _ads >= 0.0:
                    _ad *= _ads
                length *= max(0.0, 1.0 - _ad * float(parent_u))
            up = np.array([0.0, 1.0, 0.0]) - d * float(np.dot(np.array([0.0, 1.0, 0.0]), d))
            nu = np.linalg.norm(up)
            up = up / nu if nu > 1e-9 else np.array([0.0, 0.0, 1.0])

            # ---- 短枝（机制 A）：某一级分枝被配置成"节间压缩的有节枝" ----
            _spur_lv = int(getattr(asm, "spur_level", 0) or 0)
            # is_leader 的末端延长枝即使 order==spur_level 也保持细长，不被当短枝
            _is_spur = bool(_spur_lv > 0 and int(order) == _spur_lv and not is_leader)
            if _is_spur:
                _sn = max(2, int(getattr(asm, "spur_nodes", 5) or 5))
                _si_mm = max(float(_d("stem.coef.spur_internode_min_mm")),
                             float(getattr(asm, "spur_internode_mm", 0.0) or _d("stem.assembly.spur_internode_mm")))
                length = _sn * _si_mm          # 短枝总长 = 节数 × 节间（mm）
            sub = StemParams(**{**p.__dict__})
            sub.ref_length_mm = max(length, 1e-3)
            sub.axis_length = 1.0
            sub.branching_pattern = "none"
            sub.has_nodes = False
            # 缠绕是主茎的生长习性：螺旋轴线起点在 [helix_r,0,0] 而非原点，
            # 子枝若继承 twining 会悬浮离着生点一个螺旋半径（旋花 2026-11-19）。
            # 子枝从着生点沿 d 向外长，轴线必须从原点出发。
            if str(getattr(p, "habit", "")) == "twining":
                sub.habit = "erect"
            # 蛇形/扭转只属于主干（2026-12-01），子枝一律归零
            sub.meander_amp_ratio = 0.0
            sub.nutation_jitter_ratio = 0.0
            sub.twist_deg_per_m = 0.0
            if _is_spur:
                # 短枝必须有节：internode_count × internode_length = axis_length(1.0)
                sub.has_nodes = True
                sub.internode_count = _sn
                sub.internode_length = min(1.0 / _sn, 0.999)
                sub.node_ring_count = 0     # 短枝叶痕密集，不加节环隆起（避免腊肠感）
                sub.count = 1
            sub.branch_diameter_ratio = dia_ratio
            sub.curvature = min(float(_d("stem.coef.sub_curvature_max")),
                                float(p.curvature) + float(_d("stem.coef.sub_curvature_add")))
            # 圆弧方向随机化：避免所有枝朝局部 +Z 弯、经 Rm 后系统性偏同一水平方向
            if not _is_spur:
                sub.curvature_direction_deg = float(rng.uniform(0.0, 360.0))
                if bool(getattr(asm, "stable_skeleton", False)):
                    sub.disable_tropism = True   # 关闭有偏积分，避免屈曲失稳
            # 重力下垂改在世界空间（Rm 之后）施加，避免局部旋转导致整冠同向偏斜。
            # 只作用于细长枝（is_leader=whip/leader）；普通枝保持原样、不被带弯。
            _world_droop_deg = (float(getattr(asm, "leader_droop_deg", 0.0) or 0.0)
                                if is_leader
                                else float(getattr(asm, "limb_droop_deg", 0.0) or 0.0))

            # 子枝自身轴线：从接缝点沿 d 出发，带自身弯曲
            _sp = float(getattr(asm, "axial_spacing_mm", 0.0) or 0.0)
            # 哨兵 -1：先按旧口径出 32 环密参考，弯出/下垂后按曲率重采样（docs/193 §2.11）
            _auto_rings = bool(not _is_spur and _auto_on(_sp))
            if _is_spur:
                _rings = int(_d("stem.coef.spur_rings"))
            elif _sp > 0:
                _rings = int(np.clip(round(float(length) / _sp), 4, 64))
            else:
                _rings = 32
            uu_c = _sample_u(sub, _rings)
            pts_c, tang_c = _axis_curve(sub, 32, uu_c)
            # 把轴线摆到 d 方向
            Rm = _rot_from_y(d)
            pts_c = pts_c @ Rm.T + base
            tang_c = tang_c @ Rm.T
            # **先从母枝切线方向弯出去**（"长出来"的关键）
            pts_c, tang_c = _bend_from_parent(
                pts_c, tang_c, np.asarray(T, np.float64),
                float(_d("stem.coef.branch_base_blend")))
            # 世界空间重力下垂（严格朝世界 -Y，各向同性，不产生水平方向偏斜）
            if not _is_spur:
                pts_c, tang_c = _world_droop(pts_c, tang_c, _world_droop_deg)

            # ---- 骨架层（docs/164）：短枝横向噪声 ≤ spur_noise_mm（短枝要硬、偏直）----
            if _is_spur:
                _nz = float(getattr(asm, "spur_noise_mm", 0.0) or 0.0)
                if _nz > 0.0:
                    _rgn = np.random.default_rng(derive_seed(p.global_seed, "stem.spur.noise.%d" % total[0]))
                    _ang = float(_rgn.uniform(0.0, 2 * np.pi))
                    _up3 = np.array([0.0, 1.0, 0.0])
                    _p1 = np.cross(d, _up3)
                    if float(np.linalg.norm(_p1)) < 1e-6:
                        _p1 = np.cross(d, np.array([1.0, 0.0, 0.0]))
                    _p1 = _p1 / max(float(np.linalg.norm(_p1)), 1e-9)
                    _p2 = np.cross(d, _p1)
                    _dir = _p1 * np.cos(_ang) + _p2 * np.sin(_ang)
                    _u01 = np.linspace(0.0, 1.0, len(pts_c))
                    pts_c = pts_c + _dir[None, :] * (_nz * np.sin(np.pi * _u01))[:, None]

            if _is_spur and float(getattr(asm, "spur_stem_mesh", 1.0) or 0.0) <= 0.0:
                # ── **无网格短枝**：只输出骨架线（positions/tangents），不建 mesh、不焊接 ──
                _u01s = np.linspace(0.0, 1.0, max(3, len(pts_c)))
                _npos = _node_positions(sub)
                branch_meshes.append({
                    "order": int(order), "mesh": None, "kind": "spur",
                    "spine": {"u": _u01s, "pos": np.asarray(pts_c, np.float64),
                              "tangent": np.asarray(tang_c, np.float64)},
                    "spur": {"nodes": int(_sn), "internode_mm": float(_si_mm),
                             "u_nodes": [float(v) for v in _npos],
                             "radius_mm": float(max(1.0, min(float(_d("stem.coef.spur_max_radius_mm")) * 0.5, 3.0)))},
                    "n_theta": 0,
                })
                total[0] += 1
                continue

            # 子枝半径剖面：接缝处 == 母枝半径，枝领段衰减到直径比
            if _is_spur:
                # 短枝是**细枝**（2–5 mm）：不能按 parent_r × ratio 走（1.2 m 树干 ⇒ 61 mm 的球）
                _r_cap = float(_d("stem.coef.spur_max_radius_mm"))
                _r0 = min(float(parent_r) * float(getattr(asm, "spur_diameter_ratio", 0.0) or _d("stem.assembly.spur_diameter_ratio")), _r_cap)
                _r0 = max(_r0, float(_d("stem.coef.spur_min_radius_mm")))
                _rt = max(_r0 * float(_d("stem.coef.spur_radius_ratio")), float(_d("stem.coef.spur_min_radius_mm")))
                radii_c = np.linspace(_r0, _rt, len(pts_c))
            else:
                radii_c = _child_radius_profile(parent_r, _dia, collar,
                                                float(_d("stem.coef.branch_taper_exp")), tip_ratio, len(pts_c))
            # 枝径下限（直径口径）：细枝末端不得低于该直径，避免细到不可见
            _min_dia = float(getattr(asm, "min_branch_diameter_mm", 0.0) or 0.0)
            _min_ratio = float(getattr(asm, "min_branch_diameter_ratio", 0.0) or 0.0)
            if _min_ratio > 0.0:
                # 比例口径：极细枝下限随整株尺度缩放（docs/30 §2.2b），与绝对下限取大
                _cap = float(_d("stem.coef.twig_min_diameter_cap_mm"))
                _min_dia = max(_min_dia, min(_min_ratio * float(p.ref_length_mm), _cap))
            if _min_dia > 0.0:
                radii_c = np.maximum(radii_c, 0.5 * _min_dia)
            if _auto_rings:
                _s = _adaptive_arc(pts_c, _px_pl)
                if _s is not None and len(_s) != len(pts_c):
                    pts_c, tang_c, radii_c, uu_c = _resample_arc(pts_c, tang_c, radii_c, uu_c, _s)
            # 条带化：稳态枝径（直径，取中位数）≤ 阈值时用长条面代替圆管
            _rib_dia = float(getattr(asm, "ribbon_diameter_mm", 0.0) or 0.0)
            if _auto_on(_rib_dia):
                _rib_dia = float(_d("stem.auto.ribbon_px")) / _px_pl   # 投影宽 ≤ ribbon_px 的枝走条带
            _use_ribbon = bool(_rib_dia > 0.0
                               and 2.0 * float(np.median(radii_c)) <= _rib_dia)

            # **共享基环**：位置取父枝接缝那一圈（完全重合 → 由 weld 合并）
            # **不共享母枝整圈顶点**（见 _child_radius_profile 的设计修正）：
            # 子枝基环用自身半径生成，整环落在母枝内部，从母枝表面穿出。
            base_ring_pos = None
            if _use_ribbon:
                # 细枝条带：每环 2 顶点的长条面，代替圆管
                _n_th = 2
                _rib_sp = float(getattr(asm, "ribbon_axial_spacing_mm", 0.0) or 0.0)
                if _rib_sp > 0.0:
                    # 只对条带重采样（更密），圆管/树干仍用 axial_spacing_mm
                    pts_c, tang_c, radii_c, uu_c = _resample_polyline(
                        pts_c, tang_c, radii_c, uu_c, _rib_sp)
                sm, sframe = _sweep_ribbon(pts_c, tang_c, radii_c, sub, uu_c)
            else:
                _tw_side = float(getattr(asm, "twig_sides", 0.0) or 0.0)
                if _is_spur:
                    _n_th = min(n_theta, int(_d("stem.coef.spur_sides")))
                elif _tw_side > 0:
                    _n_th = min(n_theta, int(_tw_side))
                elif _auto_on(_tw_side):
                    # 自动档：分枝按自身半径反算边数，不再被主干边数夹住
                    # （旧口径 min(n_theta, …) 是为显式 twig_sides 不超过主干边数）
                    _n_th = _auto_sides(float(np.max(radii_c)), _px_pl)
                else:
                    _n_th = n_theta
                sm, sframe = _sweep(pts_c, tang_c, radii_c, sub, _n_th, uu_c,
                                     base_ring_pos=base_ring_pos)
            sm = _surface_displace(sm, sub)
            # ── 消除「残留」──
            # 子枝基环/端盖原本伸进母枝内部；空心母枝（竹/禾草）能看见半截管子。
            # 把深入母枝的顶点沿径向推到母枝壁内（r = embed·母枝半径，落在壁厚里），
            # 既保留封闭性，又不在中空腔内露出。
            # 短枝是**细枝**（半径 ~4 mm）：这段"把伸进母枝内部的顶点推到母枝壁上"的处理
            # 会把整根短枝的顶点都推到 parent_r*0.99（1.2 m 树干 ⇒ 223 mm）⇒ 短枝变成大环。
            # ⇒ 短枝跳过该处理（它本来就整根贴在母枝表面之外）。
            if _is_spur:
                _emb = None
            else:
                _emb = float(_d("stem.coef.branch_embed_frac"))
            _rel = sm.positions - base
            _ax = _rel @ T
            _rad = _rel - _ax[:, None] * T
            _rr = np.linalg.norm(_rad, axis=1)
            _inside = ((_rr < parent_r * _emb) & (np.abs(_ax) < parent_r * float(_d("stem.coef.branch_embed_axial")))
                       if _emb is not None else np.zeros(len(sm.positions), bool))
            if np.any(_inside):
                # ⚠ 2026-11-29：原来一律推到 `parent_r × embed`（≈0.9×主干半径）。
                #   3 m 树干半径 75mm ⇒ 每根子枝的基环被撑到 67mm，形成一圈**宽扁的扇面**
                #   （线框下就是沿主干每隔一段一坨的"补丁"）。那是为了中空秆（竹/禾草）
                #   不露出半截管子；实心树干不需要。
                #   ⇒ 基环外扩上限改成「子枝自身半径的 2.5 倍」，实心树干只做小倒角。
                _r0_child = float(np.min(radii_c)) if len(radii_c) else 1.0
                _emb_abs = min(float(parent_r) * float(_emb), max(2.5 * _r0_child, _r0_child + 1.0))
                _nr = _rad[_inside] / np.maximum(_rr[_inside, None], 1e-12)
                sm.positions[_inside] = (base + _ax[_inside, None] * T + _nr * _emb_abs)
            sm = _vertex_channels(sm, sub)
            sm._ext_ring = (np.arange(n_theta)
                            if base_ring_pos is not None else None)

            start_i = sum(pp.n_verts for pp in parts)
            parts.append(sm)
            # 父枝着生点轴向 u：显式 parent_u 优先；否则按接缝环索引回退到父 `_u`。
            _pu_eff = parent_u
            if _pu_eff is None and parent_src is not None and parent_ring_j is not None:
                _pu_arr = getattr(parent_src, "_u", None)
                if _pu_arr is not None and len(_pu_arr) > 0:
                    _k = min(int(parent_ring_j) * n_theta, len(_pu_arr) - 1)
                    _pu_eff = float(_pu_arr[_k])
            _spur_meta = None
            if _is_spur:
                from .stem import _node_positions as _np_pos
                _u_nodes = [float(v) for v in _np_pos(sub)]
                _spur_meta = {"nodes": int(_sn), "internode_mm": float(_si_mm),
                              "u_nodes": _u_nodes}
            branch_meshes.append({"order": order, "mesh": sm,
                                  "kind": ("spur" if _is_spur else "branch"),
                                  "spur": _spur_meta,
                                  "is_leader": bool(is_leader),
                                  "parent_mesh": parent_src,
                                  "parent_u": _pu_eff,
                                  "n_theta": int(_n_th),
                                  "params": sub,
                                  "seam_ring": 0,
                                  "parent_ring": parent_ring_j})
            total[0] += 1
            part_ranges.append({"kind": "branch", "order": order,
                                "start": start_i, "n": sm.n_verts})

            # ── 记录枝领着生点（用母枝该环的 U/V 基算方位角，与 _sweep 的
            #    `_theta` 同一基；否则枝领会加错方位）──
            if parent_src is not None and parent_ring_j is not None:
                try:
                    _fr = parent_src._frame
                    _T = np.asarray(_fr[1][parent_ring_j], np.float64)
                    _U = np.asarray(_fr[2][parent_ring_j], np.float64)
                    _V = np.asarray(_fr[3][parent_ring_j], np.float64)
                    _rad = d - _T * float(np.dot(d, _T))
                    _phi = float(np.arctan2(float(np.dot(_rad, _V)),
                                            float(np.dot(_rad, _U))))
                    _uj = float(np.asarray(parent_src._u, np.float64)
                                [int(parent_ring_j) * n_theta])
                    junctions.setdefault(id(parent_src), (parent_src, []))[1].append(
                        (_uj, _phi, float(radii_c[0])))
                except Exception:
                    pass

            # 实测：轴线夹角（从几何量）与半径
            ax_ang = float(np.degrees(np.arccos(
                np.clip(np.dot(d, T), -1.0, 1.0))))
            collar_idx = int(np.clip(round(collar * (len(radii_c) - 1)),
                                     0, len(radii_c) - 1))
            branches.append({
                "order": order, "azimuth_deg": az % 360.0, "tilt_deg": tilt,
                "scale": sc, "length_mm": float(length),
                "radius_mm": float(radii_c[0]),
                "parent_radius_mm": float(parent_r),
                "base_radius_mm": float(radii_c[0]),
                "collar_end_radius_mm": float(radii_c[collar_idx]),
                "axis_angle_deg": ax_ang,
                "junction_u": (float(parent_u) if parent_u is not None else None),
                "ring_index": parent_ring_j,
                # ── QA 字段（docs/187 层级闸用；纯记录，不改几何）──
                "is_ribbon": bool(_use_ribbon),          # 该枝是否走条带面（2 顶点/环）
                "n_rings": int(len(radii_c)),            # 实际环数（含条带重采样后）
                "ring_spacing_mm": float(length) / max(len(radii_c) - 1, 1),
                "min_radius_mm": float(np.min(radii_c)),  # 该枝最细处半径
            })

            if order < int(p.branch_order):
                _lv = int(getattr(asm, "spur_level", 0) or 0)
                if _lv > 0 and int(order) + 1 == _lv:
                    # **短枝长在长枝上，每隔 spur_spacing_mm 一根**（银杏/苹果/梨）
                    # ⚠ 延后生成：先让所有长枝（order < spur_level）占好位，再用剩余预算长短枝；
                    #   否则自下而上生成时短枝会先把 max_branches 吃光 ⇒ 上部树干光秃（"天线"）。
                    _sp_mm = max(float(_d("stem.coef.spur_spacing_min_mm")),
                             float(getattr(asm, "spur_spacing_mm", 0.0) or _d("stem.assembly.spur_spacing_mm")))
                    _n_sp = max(1, int(round(length / _sp_mm)))
                    _fr = [(i + 0.5) / _n_sp for i in range(_n_sp)]
                    _wr = float(getattr(asm, "whip_ratio", 0.0) or 0.0)
                    for _i, _f in enumerate(_fr):
                        _idx = min(max(int(round(_f * (len(pts_c) - 1))), 1), len(pts_c) - 2)
                        _whip_az = az + float(_d("stem.coef.divergence_deg")) + _i * float(_d("stem.coef.divergence_step_deg"))
                        _spur_queue.append((pts_c[_idx], tang_c[_idx], length * subratio,
                                            radii_c[_idx], int(order) + 1,
                                            _whip_az, _idx, sm, None, None, _i))
                        # 每个短枝点额外长出一根细长下垂枝（is_leader 不被当短枝，走重力弯折）
                        if _wr > 0 and total[0] < max_total:
                            spawn(pts_c[_idx], tang_c[_idx], length * _wr,
                                  radii_c[_idx], int(order) + 1, _whip_az,
                                  tilt_override=None, is_leader=True,
                                  parent_ring_j=_idx, parent_src=sm, parent_u=None)
                    # 末端延长枝：短枝之外，骨架枝末端保留一根细长下垂的 leader（is_leader 不被当短枝）
                    _lr = float(getattr(asm, "leader_ratio", 0.0) or 0.0)
                    if _lr > 0 and total[0] < max_total:
                        _end_i = len(pts_c) - 1
                        spawn(pts_c[_end_i], tang_c[_end_i], length * _lr,
                              radii_c[_end_i], order + 1, az,
                              tilt_override=None, is_leader=True,
                              parent_ring_j=_end_i, parent_src=sm, parent_u=None)
                elif bool(getattr(asm, "no_side_branches", False)):
                    # 长枝型（银杏）：不生侧面短粗子枝，只在末端延长，叶直接沿长枝螺旋着生
                    _lr = float(getattr(asm, "leader_ratio", 0.0) or 0.0)
                    if _lr > 0 and total[0] < max_total:
                        _end_i = len(pts_c) - 1
                        spawn(pts_c[_end_i], tang_c[_end_i], length * _lr,
                              radii_c[_end_i], order + 1, az,
                              tilt_override=None, is_leader=True,
                              parent_ring_j=_end_i, parent_src=sm, parent_u=None)
                else:
                    _bsp = float(getattr(asm, "branch_spacing_mm", 0.0) or 0.0)
                    if _bsp > 0.0:
                        # **沿父枝按间距生多根子枝**（真实树木的二/三级枝密度）
                        _n_ch = max(1, int(round(length / _bsp)))
                        for _ci in range(_n_ch):
                            if total[0] >= max_total:
                                break
                            _f = (_ci + 0.5) / _n_ch
                            _idx2 = min(max(int(round(_f * (len(pts_c) - 1))), 1), len(pts_c) - 2)
                            spawn(pts_c[_idx2], tang_c[_idx2], length * _sub_ratio,
                                  radii_c[_idx2], order + 1,
                                  az + float(_d("stem.coef.divergence_deg")) + _ci * float(_d("stem.coef.divergence_step_deg")),
                                  parent_ring_j=_idx2, parent_src=sm, parent_u=None, node_idx=_ci)
                    else:
                        mid = int(len(pts_c) // 2)
                        # 子枝自身的接缝环（它自己的第 mid 环）——子枝是独立 part，
                        # 其顶点区间已知
                        spawn(pts_c[mid], tang_c[mid], length * _sub_ratio,
                              radii_c[mid], order + 1,
                              az + float(_d("stem.coef.divergence_deg")),
                              parent_ring_j=mid, parent_src=sm, parent_u=None)
                    # 顶端延长枝（顶芽优势）：沿父枝末端切线继续细长延伸，不被压短
                    _lr = float(getattr(asm, "leader_ratio", 0.0) or 0.0)
                    if _lr > 0 and total[0] < max_total:
                        _end_i = len(pts_c) - 1
                        spawn(pts_c[_end_i], tang_c[_end_i], length * _lr,
                              radii_c[_end_i], order + 1, az,
                              tilt_override=None, is_leader=True,
                              parent_ring_j=_end_i, parent_src=sm, parent_u=None)

    # 分枝拓扑（docs/30 §4.3 拓扑规则表）
    nseg = max(1, int(p.internode_count))
    div = float(p.branch_angle_deg)
    pat = p.branching_pattern

    def junction_ring(u_target):
        """找父枝中 u 最接近 u_target 的环序号 + 该环中心 + 该处切线。

        ⚠ 必须用**实际采样轴** `frame` 里返回的 uu（茎密度自适后不再是固定 72 段；
        原先写死 72 ⇒ 环序号越界 IndexError）。
        """
        _uu = np.asarray(getattr(main, "_uu", _sample_u(p, len(pts))), np.float64)
        j = int(np.argmin(np.abs(_uu - u_target)))
        j = min(max(j, 1), len(_uu) - 2)
        return j, pts[j], tang[j], float(_uu[j])

    if pat == "dichotomous":
        saved = asm.count
        asm = AssemblyParams(**{**asm.__dict__})
        asm.count = 2
        j, c, t, uu0 = junction_ring(1.0)
        spawn(c, t, L * lratio, radii[j], 1, float(asm.radial_start_deg),
              parent_ring_j=j, parent_src=parts[0], parent_u=uu0)
        asm.count = saved
    elif pat == "whorled":
        for i in range(1, nseg):
            u_t = _node_positions(p)[i] if i < len(_node_positions(p)) else i / nseg
            j, c, t, uu0 = junction_ring(u_t)
            spawn(c, t, L * lratio * float(_d("stem.coef.whorl_length_frac")),
                  radii[j], 1, float(asm.radial_start_deg),
                  parent_ring_j=j, parent_src=parts[0], parent_u=uu0, node_idx=i)
    elif pat == "fastigiate":
        tilt_cap = float(_d("stem.coef.fastigiate_tilt_deg"))
        asm = AssemblyParams(**{**asm.__dict__})
        asm.tilt_deg = min(asm.tilt_deg, tilt_cap)
        for i in range(1, nseg):
            u_t = _node_positions(p)[i] if i < len(_node_positions(p)) else i / nseg
            j, c, t, uu0 = junction_ring(u_t)
            spawn(c, t, L * lratio * float(_d("stem.coef.fastigiate_length_frac")),
                  radii[j], 1, float(asm.radial_start_deg) + div * i,
                  parent_ring_j=j, parent_src=parts[0], parent_u=uu0, node_idx=i)
    elif pat == "sympodial":
        # 合轴（桃/苹果等）：每节出 1 根一级枝，长度按 sympodial_length_frac。
        # crown_profile=True 时额外吃 length_taper / tilt_taper（冠形梯度），
        # 默认 False ⇒ 与旧实现逐字节一致（桃 preset 未打开）。
        _prof_on = bool(getattr(p, "crown_profile", False))
        _ltaper = float(getattr(asm, "length_taper", 0.0) or 0.0)
        _ttaper_s = float(getattr(asm, "tilt_taper", 0.0) or 0.0)
        # 冠形档案的"最长处在哪一高度"（0=底部最长→圆锥；0.5=中部最长→圆球/卵形）
        _peak = float(getattr(asm, "length_peak_u", 0.0) or 0.0)

        def _len_factor(u):
            u = float(u)
            if _peak > 1e-9:
                half = _peak if u < _peak else max(1.0 - _peak, 1e-6)
                k = (u - _peak) / half
                return float(np.clip(1.0 - _ltaper * k * k, 0.10, 1.5))
            return float(np.clip(1.0 - _ltaper * u, 0.10, 1.5))

        def _sp_len(u):
            f = float(_d("stem.coef.sympodial_length_frac"))
            if _prof_on:
                f *= _len_factor(u)
            return L * lratio * f

        def _sp_tilt(u):
            if not _prof_on or abs(_ttaper_s) <= 1e-9:
                return None
            k = 1.0 + _ttaper_s * (0.5 - float(u))
            return float(np.clip(float(asm.tilt_deg) * k, 0.0, 89.0))

        for i in range(1, nseg):
            u_t = _node_positions(p)[i] if i < len(_node_positions(p)) else i / nseg
            j, c, t, uu0 = junction_ring(u_t)
            spawn(c, t, _sp_len(u_t),
                  radii[j], 1, float(asm.radial_start_deg) + div * i,
                  parent_ring_j=j, parent_src=parts[0], parent_u=uu0,
                  tilt_override=_sp_tilt(u_t), node_idx=i)
    else:                                   # monopodial
        _start = float(np.clip(getattr(asm, "start_ratio", 0.0) or 0.0, 0.0, 0.95))
        _taper = float(np.clip(getattr(asm, "length_taper", 0.0) or 0.0, 0.0, 1.0))

        _ttaper = float(np.clip(getattr(asm, "tilt_taper", 0.0) or 0.0, 0.0, 1.0))

        def _len_at(u):
            """侧枝长随着生高度递减：u=0 全长，u=1 为 (1-taper) 倍（圆锥冠）。"""
            return L * lratio * float(np.clip(1.0 - _taper * float(u), 0.15, 1.5))

        def _tilt_at(u):
            """分枝仰角随高度渐变：taper>0 ⇒ 下部更平展、上部更上翘（伞形古树冠）。"""
            if _ttaper <= 1e-9:
                return None
            k = 1.0 + _ttaper * (0.5 - float(u))
            return float(np.clip(float(asm.tilt_deg) * k, 0.0, 89.0))

        _spur_lv1 = int(getattr(asm, "spur_level", 0) or 0) == 1
        _sp_mm1 = max(float(_d("stem.coef.spur_spacing_min_mm")),
                              float(getattr(asm, "spur_spacing_mm", 0.0) or _d("stem.assembly.spur_spacing_mm")))
        for i in range(1, nseg):
            u_t = _node_positions(p)[i] if i < len(_node_positions(p)) else i / nseg
            if float(u_t) < _start:          # 裸干段：不出侧枝
                continue
            j, c, t, uu0 = junction_ring(u_t)
            if _spur_lv1:
                # 主轴上的短枝：按节间长度决定"每几节一根"（节间≈L/nseg）
                _step_mm = L / max(nseg, 1)
                _every = max(1, int(round(_sp_mm1 / max(_step_mm, 1e-6))))
                if (i - 1) % _every != 0:
                    continue
            spawn(c, t, _len_at(u_t), radii[j], 1,
                  float(asm.radial_start_deg) + div * i,
                  parent_ring_j=j, parent_src=parts[0], parent_u=uu0,
                  tilt_override=_tilt_at(u_t), node_idx=i)

    # ── 短枝统一生成（延后；预算不够时截断的是短枝，不是骨架）──
    # **空间均匀化**：按固定种子打散队列，避免"自下而上吃预算 ⇒ 顶部光杆"（天线）。
    _spr_budget = max(0, int(max_total) - total[0])
    if len(_spur_queue) > _spr_budget > 0:
        _rq = np.random.default_rng(derive_seed(p.global_seed, "stem.spur.order"))
        _ord = _rq.permutation(len(_spur_queue))
        _spur_queue = [_spur_queue[i] for i in _ord[:_spr_budget]]
    for _a in _spur_queue:
        if total[0] >= max_total:
            break
        spawn(_a[0], _a[1], _a[2], _a[3], _a[4], _a[5],
              parent_ring_j=_a[6], parent_src=_a[7], parent_u=_a[8], tilt_override=_a[9],
              node_idx=(_a[10] if len(_a) > 10 else None))

    # ── 枝领：母枝在每个着生处鼓出（"枝从树干长出来"的关键）──
    for _src, _jlist in junctions.values():
        _add_branch_collars(_src, _jlist,
                            child_scale=float(getattr(asm, "collar_child_scale", 0.0) or 0.0),
                            proud_override=(None if getattr(asm, "collar_proud", None) is None
                                            else float(getattr(asm, "collar_proud"))))

    # ── 顶芽：每根骨架枝（非短枝）末端补闭合小芽，替代光杆尖端 ──
    if bool(getattr(asm, "terminal_bud", False)):
        for _rec in branch_meshes:
            if _rec.get("kind") == "spur":
                continue
            _mm = _rec["mesh"]
            _fr = getattr(_mm, "_frame", None)
            if _fr is None:
                continue
            _pts, _tg = _fr[0], _fr[1]
            _base = np.asarray(_pts[-1], np.float64)
            _t = np.asarray(_tg[-1], np.float64)
            _r = float(_rec.get("mesh")._radius[-1]) if hasattr(_mm, "_radius") else 1.0
            _blen = float(getattr(asm, "bud_length_mm", 0.0) or 0.0)
            if _blen <= 0.0:
                _blen = max(_r * float(_d("stem.coef.bud_length_ratio")), float(_d("stem.coef.bud_length_min_mm")))        # 自动：按末端半径的固定倍数（倍数取自数据层 coef）
            _u_tip = float(_mm._u[-1]) if hasattr(_mm, "_u") else 1.0
            _bud = _terminal_bud(_base, _t, _r, max(3, int(_rec.get("n_theta") or 8)),
                                 _blen, u_base=_u_tip)
            _sub = _rec.get("params")
            if _sub is not None:
                # 顶芽复用该枝的茎色参数走同一渐变（不另配纯色、不跨部件平均）
                _bud = _vertex_channels(_bud, _sub)
            parts.append(_bud)
            total[0] += 1
            bud_pairs.append((_bud, _mm))
            part_ranges.append({"kind": "bud", "order": int(_rec.get("order", 1)),
                                "start": sum(pp.n_verts for pp in parts[:-1]),
                                "n": _bud.n_verts})

    # ── flex 摆幅权重：柔度沿枝树父子继承累积，焊接前逐段写入 ──
    # 主干根颈锚定(f_base=0)；子枝根部继承母枝着生点柔度，沿自身轴向继续放开；
    # 顶芽跟随所属枝梢柔度。焊接/减面再随通道重映射。
    from ..plant.flex import (flex_stem as _flex_stem, flex_at as _flex_at,
                              flex_fixed as _flex_fixed)
    _flex_stem(main, 0, f_base=0.0)
    for _rec in branch_meshes:
        if _rec.get("mesh") is None:
            continue
        _fb = _flex_at(_rec.get("parent_mesh"), _rec.get("parent_u"))
        _flex_stem(_rec["mesh"], int(_rec.get("order", 1)), f_base=_fb)
    for _bud, _mm in bud_pairs:
        _tip = float(np.max(_mm.flex)) if getattr(_mm, "flex", None) is not None and len(_mm.flex) else 0.0
        _flex_fixed(_bud, _tip)

    # **焊接**（不是拼装）：接缝处位置完全重合的顶点合并为同一圈
    from ..flower.organs import weld_meshes
    # **一次性批量焊接**（向量化）。原先是逐枝增量焊接 → O(N²)：
    #   22 枝 5.6s / 66 枝 44.2s / 261 枝 152s（cProfile: weld 占 98.4%，建几何只占 0.9%）
    from ..flower.organs import weld_meshes_batch
    mesh, weld_summary = weld_meshes_batch(parts, tol=1e-4)
    weld_info = [weld_summary]
    info = {"branches": branches, "radial_step_deg": step,
            "parts": part_ranges, "welds": weld_info,
            "n_branches": len(branches), "branch_keep_ratio": _keep,
            "branch_meshes": branch_meshes,
            "a01_corrected": abs(step - float(asm.radial_step_deg)) > 1e-6
            and int(asm.count) > 1}
    return (mesh, info) if return_info else mesh


def _rot_from_y(d):
    d = np.asarray(d, np.float64)
    d = d / max(np.linalg.norm(d), 1e-12)
    y = np.array([0.0, 1.0, 0.0])
    c = float(np.clip(np.dot(y, d), -1.0, 1.0))
    if c > _ROT_EPS:
        return np.eye(3)
    if c < -_ROT_EPS:
        return np.diag([1.0, -1.0, 1.0])
    ax = _cross3(0.0, 1.0, 0.0, d[0], d[1], d[2]); ax /= np.linalg.norm(ax)
    ang = np.arccos(c)
    K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * (K @ K)
