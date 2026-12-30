#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/gen_seed_parameter_defs.py — 从 schemas/*.schema.json 生成 db/seed_parameter_defs.sql

为什么需要生成器
    参数词表的权威定义在 schemas/（TF3 域），且已按 docs/00-meta-conventions.md
    §3 类型系统 / §7 单位后缀 / §8 三级辨识 标注。DB 侧手写副本必然漂移。
    生成器保证：
      · 每个参数行的 code / 域 / 单位 / 枚举引用 与 schema 逐字一致
      · 角度参数域自动夹到 [-180, 180]（§3.4 V-06）
      · _mm 参数自动标记 track='absolute'（§2.3）
      · 一级辨识参数按 docs §8.2 的各器官三级表预填 progressive_level

用法
    python3 db/gen_seed_parameter_defs.py            # 写 db/seed_parameter_defs.sql
    python3 db/gen_seed_parameter_defs.py --check    # 只校验一致性

生成器只搬运「参数结构定义」，不引入任何物种数据。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DB_DIR.parent
SCHEMA_DIR = PROJECT_ROOT / "schemas"
OUT_SQL = DB_DIR / "seed_parameter_defs.sql"

# ── 八模块 A–H ↔ schema 顶层块名 的映射（§7.2 模块表）──
MODULE_LETTER = {
    "geometry":    ("A", "整体几何与轮廓"),
    "margin":      ("B", "边缘形态"),
    "venation":    ("C", "脉纹结构"),
    "surface":     ("D", "表面微观质感"),
    "color":       ("E", "色彩与色素"),
    "pattern":     ("F", "斑纹与蜜导"),
    "deformation": ("G", "三维形变"),
    "material":    ("H", "材质光照响应"),
    "attachment":  ("X", "着生与连接"),
    "assembly":    ("X", "装配参数"),
    "absolute":    ("X", "绝对尺度"),
    "meta":        ("X", "元信息"),
    "species":     ("X", "物种信息"),
    "phenology":   ("X", "物候"),
    "evidence":    ("X", "证据"),
}

# ── §8.2 各器官三级辨识参数表（占位示例，非物种数据）──
#    key = (organ_code, 模块块名, 参数名) → progressive_level
LEVEL_OVERRIDE: dict[tuple[str, str, str], int] = {}


def _lv(organ: str, block: str, name: str, level: int) -> None:
    LEVEL_OVERRIDE[(organ, block, name)] = level


# 花瓣 / 瓣片（§8.2 行 1）
for _n in ("outline_shape", "length_width_ratio"):
    _lv("petal", "geometry", _n, 1)
_lv("petal", "color", "base_color", 1)
for _n in ("apex", "base"):
    _lv("petal", "geometry", _n, 2)
_lv("petal", "venation", "venation", 2)
_lv("petal", "surface", "surface_quality", 2)
# 萼片
for _n in ("outline_shape", "length_width_ratio"):
    _lv("sepal", "geometry", _n, 1)
_lv("sepal", "color", "base_color", 1)
for _n in ("apex", "base"):
    _lv("sepal", "geometry", _n, 2)
# 舌片（§8.2）：一级 outline_shape / base_color / length_width_ratio；二级 apex
_lv("ligule", "geometry", "outline_shape", 1)
_lv("ligule", "color", "base_color", 1)
_lv("ligule", "geometry", "length_width_ratio", 1)
_lv("ligule", "geometry", "apex", 2)
# 苞片（§8.2）：一级 outline_shape / length_width_ratio / base_color；二级 base
_lv("bract", "geometry", "outline_shape", 1)
_lv("bract", "geometry", "length_width_ratio", 1)
_lv("bract", "color", "base_color", 1)
_lv("bract", "geometry", "base", 2)
# 小花 floret 与 被片 tepal 同构于瓣片类（§4.5）：沿用花瓣的级别
for _n in ("outline_shape", "length_width_ratio"):
    _lv("floret", "geometry", _n, 1)
    _lv("tepal", "geometry", _n, 1)
_lv("floret", "color", "base_color", 1)
_lv("tepal", "color", "base_color", 1)
for _n in ("apex", "base"):
    _lv("floret", "geometry", _n, 2)
    _lv("tepal", "geometry", _n, 2)
_lv("floret", "venation", "venation", 2)
_lv("tepal", "venation", "venation", 2)
_lv("floret", "surface", "surface_quality", 2)
_lv("tepal", "surface", "surface_quality", 2)
# 叶片
for _n in ("outline_shape", "length_width_ratio"):
    _lv("leaf", "geometry", _n, 1)
_lv("leaf", "color", "base_color", 1)
for _n in ("apex", "base"):
    _lv("leaf", "geometry", _n, 2)
_lv("leaf", "venation", "venation", 2)
# 苞片
for _n in ("outline_shape", "length_width_ratio"):
    _lv("bract", "geometry", _n, 1)
_lv("bract", "color", "base_color", 1)
_lv("bract", "geometry", "base", 2)
# 舌片
_lv("ligule", "geometry", "outline_shape", 1)
_lv("ligule", "color", "base_color", 1)
_lv("ligule", "geometry", "length_width_ratio", 1)
_lv("ligule", "geometry", "apex", 2)
# 果实
_lv("fruit", "geometry", "outline_shape", 1)
_lv("fruit", "color", "base_color", 1)
# 种子
_lv("seed", "geometry", "outline_shape", 1)
_lv("seed", "color", "base_color", 2)

# ── 器官 → schema 文件 ──
# ==== 算法实现说明（P0' 补全：E 色彩 / H 材质）====
# 这些参数原先 program_hint 为空或仅复用 description，
# 现补为可执行的程序化实现说明（图层归属 + 具体算法）。
ALGO_HINTS = {
    'root_hair_length': '根毛长度 ÷ ref_length。根毛几何/法线的长度缩放；由 has_root_hairs 开关控制。',
    # ---- 色彩 ----
    'base_color': 'L1 基底层。解析为 HSL(h∈[0,360], s,l∈[0,1]) → 转线性 RGB 作为 albedo 基色；受 pigment_class 约束合法色相域（carotenoid 禁蓝相、achromatic 强制 s→0）。',
    'color_apex': 'L1 渐变端点。与 color_base 构成两端色，按 gradient_axis 的空间权重 w(p)∈[0,1] 混合：c(p)=lerp(c_base, c_apex, w·gradient_strength)，混合在线性空间做。未设则退化为 base_color。',
    'color_base': 'L1 渐变端点（基部端色）。语义同 color_apex，权重在 t=0（基部）处为 1。',
    'base_blotch': 'L2 色晕层。以几何中心 t=0 为原点生成径向场 r=|p−origin|/ref_length；shape 决定等值面（round=圆 / triangle=三角 / cloud=噪声扰动）；mask=smoothstep(1, feather, r/size)，再 alpha 混合 blotch.color 覆盖 L1。',
    'edge_band': 'L2 边缘色带。以 L0 Mask 的距离变换 d(p) 为输入，mask=1−smoothstep(0, width, d/ref_length)，feather 控制过渡带宽；混合 edge_band.color。',
    'color_variation_noise': 'L2 斑驳层。二维场噪声（perlin/fractal_noise）按 amplitude 调制 HSL 的 l 与 h；frequency 为相对 ref_length 的周期数；seed 独立派生。输出乘以 L0 Mask。',
    'color_shift': 'L2 色彩修饰。对当前像素做可计算 delta：h+=delta_h（环绕 360），s=clamp(s+delta_s,0,1)，l=clamp(l+delta_l,0,1)。禁止相对描述，必须给数值。',
    'color_mix': 'L2 混色。按 weight∈[0,1] 将当前色向 target 线性插值：c=lerp(c,target,weight)。混合在转线性空间后进行，避免 sRGB 直混产生灰化。',
    'tint': 'L2 状态叠加。按 state（bud/half_open/senescent…）触发，全局乘 weight 混入 color；用于衰老转黄、蕾期偏绿等状态色，不改变本体固有色。',
    'translucent_tint': 'L1 透光色 + L7 SSS 输入。背光散射时叠加的颜色；与 material.sss_tint 联动：本字段定 Albedo 侧亮部色偏，sss_tint 定散射核颜色。',
    'abaxial_color': '背面朝向。当 face=both 时，背面子网格使用该色（通常更浅/更哑）；未设则背面 = 正面色 × (1−material.color_attenuation)。',
    'autumn_color': 'L2 季节替换。按 phenology 阶段替换 L1 基色（秋色），空间上由叶缘向内推进：mask=smoothstep 基于边缘距离 × 推进进度。',
    'immature_color': 'L2 阶段替换。未成熟阶段的基色（通常更绿更暗）；与 ripe_color 构成成熟度渐变。',
    'ripe_color': 'L2 阶段替换。成熟期基色；与 immature_color 按成熟度 m∈[0,1] 线性混合。',
    'base_color_fruit': 'L1 果实基底色。语义同 base_color。',
    'appendage_color': 'L2 附属物独立着色。翅/芒/冠毛等附属物用该色，独立于果体；未设继承 base_color。',
    'hilum_color': 'L2 种脐斑块。以 hilum 位置为中心的小尺度斑块，按 hilum_type 决定形状（punctate=圆点 / linear=短线 / oval=椭圆）。',
    'anther_color': 'L4/L1 花药着色。成熟期常变（黄→褐）；以该色覆盖花药子网格 albedo，不影响花粉色（见 pollen_color）。',
    'filament_color': 'L1 花丝着色。细长回转体，通常为浅色；直接作为 albedo 基色。',
    'ovary_color': 'L1 子房着色。位于花内，多为绿色系；作为子房子网格 albedo。',
    'style_color': 'L1 花柱着色。作为花柱子网格 albedo 基色。',
    'stigma_color': 'L1/L2 柱头着色。柱头常有醒目的对比色（乳突色），按 stigma_surface 决定是否叠加细微色斑。',
    'involucre_color': 'L1 总苞着色。苞片群的整体色，独立于花序单元色。',
    'peduncle_color': 'L1 花序梗着色。与茎色相近但可独立设定。',
    # ---- 材质 ----
    'roughness': 'L6 粗糙度基值。输出到 roughness 通道（0=镜面,1=全漫反射）。由 surface_quality 给基准（waxy 0.15 / glossy 0.3 / velvety 0.75），本字段为覆盖值。',
    'gloss_strength': 'L7 高光强度。调制 GGX 镜面反射的 F0 缩放系数；0=无高光，1=完整菲涅耳。',
    'gloss_size': 'L7 高光范围。映射到 GGX α（粗糙度的倒数）：size→0 高光亮而窄（α≈0.05），size→1 高光宽而散（α≈0.4）。',
    'clearcoat': 'L7 清漆层权重。叠加一层独立的高光叶瓣（IOR 1.5，低粗糙）；模拟蜡质角质层，对应 epidermal_cell=flat_striated 且 surface_quality=waxy 的情形。',
    'sss_strength': 'L7 次表面散射权重。控制透光量；薄软膜质瓣（thin_membranous）高值，肉质瓣（succulent）低值。实现为 BSSRDF 或厚度场近似。',
    'sss_tint': 'L7 散射色。SSS 核的 tint 颜色，与 translucent_tint 联动；未设则由 base_color 向白偏移 30% 得到。',
    'velvet_sheen': 'L7 绒面 Sheen 权重。在掠射角处增加柔和高光叶瓣（Sheen BRDF）；对应锥形乳头状细胞（epidermal_cell=conical）+ 深底色的绒面观感。',
    'color_attenuation': 'L7/L2 边缘加深。按 L0 Mask 的边缘距离线性加深 albedo：c *= (1 − color_attenuation × smoothstep(0, 1, edge_dist))，模拟厚处吸收。',
    'surface_noise_on_roughness': 'L6 粗糙度微扰。用微观噪声场调制 roughness：r_final = r_base + surface_noise_on_roughness × (noise(p)−0.5) × 0.3，避免塑料感的均匀反射。',
    'anisotropy': 'L7 各向异性。GGX 的切线/副切线方向粗糙度比；对应 surface.striation_direction 为 parallel/radiate 时的方向性反光（如花瓣纵向条纹）。',
    'normal_strength': 'L5 法线强度。微观法线贴图的混合系数：N_final = normalize(N_geo + normal_strength × (N_micro − N_geo))；0=完全平坦，1=完整微观法线。',
}

# ==== 第二批算法说明（P0' 补全：A/B/C/D/F/G/X）====
ALGO_HINTS.update({
    'asymmetry_amount': '左右边界不等量。w_L(t)=w(t)·(1+k), w_R(t)=w(t)·(1−k)，k∈[0,1] 由本字段给出；左右分别采样样条。',
    'outline_spline': '轮廓样条覆盖。给定时直接作为边界控制点（[x,y] 序列，x∈[-0.5,0.5], y∈[0,1]），不再由 outline_shape 查表生成。',
    'shape_spline': '形状样条。用于非薄片类器官的轴向轮廓：沿长轴给出半径剖面 [r,t]，再绕轴回转成体。',
    'surface_spline': '曲面样条。三维网格的边界控制曲面（u,v 双参数），用于壳体类器官。',
    'axis_spline': '轴线样条。轴扫掠器官的主轴路径控制点；决定弯曲、下垂、缠绕形态。',
    'axis_diameter': '轴向直径。轴扫掠时沿 t 的半宽包络基准值（相对 ref_length）。',
    'volume_ratio': '体积比。回转体半径包络的整体缩放系数，用于区分胖瘦（梨果 vs 浆果）。',
    'rib_count': '纵棱数。绕轴等角分布的脊数；网格上表现为径向突起，2D 侧为纵向明暗条纹。',
    'rib_depth_ratio': '棱深比。脊高 ÷ 局部半径；决定棱的明显程度。',
    'lobe_count': '裂片数。主轮廓的非对称裂口数；配合 lobe_type 决定裂的方式。',
    'is_pinnate_venation': '是否羽状脉。true 时侧脉按 secondary_vein_angle_deg 从主脉斜向分出。',
    'appendage_length': '附属物长 ÷ ref_length（翅/芒/冠毛的轴向尺寸）。',
    'appendage_width': '附属物宽 ÷ ref_length（翅宽/冠毛幅宽）。',
    'branch_count_primary': '一级枝数。主干直接分出的枝数；决定装配第一级数量。',
    'branch_count_total': '总枝数。所有层级枝条求和；用于冠层密度估算与实例预算。',
    'branch_depth': '分枝级数。主干→一级→二级…的最大深度；递归装配的终止条件。',
    'branch_levels': '分枝级数（同 branch_depth，命名兼容）。',
    'branching_level_count': '分枝层数。与 branch_depth 同义，用于整株装配循环。',
    'branch_diameter_ratio': '枝径递减比。子枝直径 ÷ 父枝直径（≤1）；沿层级连乘得各级直径。',
    'trunk_diameter_ratio': '干径比。主干直径 ÷ 株高。',
    'trunk_height_ratio': '干高比。主干净高 ÷ 株高（分枝起始高度）。',
    'branch_angle_deg': '分枝角。侧枝相对主轴的夹角；控制冠形张开度。',
    'branch_order': '枝序。该枝所处的层级序号（0=主干），用于几何缩放与着色分层。',
    'branching_pattern': '分枝拓扑。monopodial 单轴（主轴一直延伸）/ sympodial 合轴 / dichotomous 二歧 / whorled 轮生 / fastigiate 直立。决定装配递归的拓扑结构。',
    'phyllotaxy_angle_deg': '叶序角。相邻叶的方位角差（黄金角≈137.5° 为螺旋叶序）；驱动 phyllotaxis 散布。',
    'internode_count': '节间数。沿轴的节数；决定叶/芽的着生位点数。',
    'lateral_root_angle_deg': '侧根角。侧根相对主根的夹角；控制根系展开形态。',
    'lateral_root_density': '侧根密度。单位主根长的侧根数。',
    'fiber_root_count': '须根数。须根系的总根条数。',
    'flower_count': '花数。整株/花序上的花总数。',
    'flower_size': '花尺寸。花直径 ÷ 株高（相对量）。',
    'flower_density_per_length': '花密度。单位枝长的花数。',
    'leaf_density_per_length': '叶密度。单位枝长的叶数。',
    'spread_radius': '冠幅半径 ÷ 株高。',
    'density': '密度。单位体积/面积内的单元数，用于散布算法的点数预算。',
    'seed_count': '种子数（每果或每株，按器官上下文）。',
    'seed_count_per_fruit': '每果种子数。',
    'floret_length': '小花长 ÷ ref_length（头状花序单元尺寸）。',
    'floret_width': '小花宽 ÷ ref_length。',
    'involucre_bract_count': '总苞片数。头状花序外层苞片数量。',
    'receptacle_diameter': '花托直径 ÷ ref_length。',
    'pedicel_length': '花梗长 ÷ ref_length。',
    'pedicel_diameter': '花梗直径 ÷ ref_length。',
    'rotation_offset_deg': '旋转偏置。该器官相对父级的初始相位角。',
    'pollination_order': '开花顺序。acropetal 向顶（自基向上）/ basipetal 向基 / centripetal 向心。控制开花动画的空间传播方向。',
    'flowering_order': '开花顺序（同 pollination_order）。',
    'flowering_period_days': '花期天数。用于物候驱动的状态插值。',
    'viability_months': '种子活力月数。仅作标签，不影响几何/贴图。',
    'billboard_cross_count': '广告牌交叉数。2D 表现时用 N 张十字交叉面片近似 3D 观感。',
    'has_thorns': '有无刺。true 时在茎表面撒点生成刺几何。',
    'flower_profile_ref': '花档案引用。指向 flower 的 organ_profile id。',
    'fruit_profile_ref': '果档案引用。指向 fruit 的 organ_profile id。',
    'leaf_profile_ref': '叶档案引用。指向 leaf 的 organ_profile id。',
    'root_profile_ref': '根档案引用。指向 root 的 organ_profile id。',
    'seed_profile_ref': '种子档案引用。指向 seed 的 organ_profile id。',
    'stem_profile_ref': '茎档案引用。指向 stem 的 organ_profile id。',
    'anther_pollen_color': '花药内花粉色。开裂后可见；abaxial 视图不可见。',
    'pollen_color': '花粉颜色（L4 细点层）。按花粉粒尺度撒点，密度由 pollen_presence 控制。',
    'margin_irregularity': '齿/波不规则度。每个齿的振幅乘以 (1 + irregularity·(u−0.5)·2)，u 由 seed 派生；0=完全规则，1=最大随机。',
    'secondary_vein_density': '侧脉密度。单位主脉长的侧脉条数；映射为生成器的采样间隔。',
    'vein_branching': '是否分叉。true 时每级侧脉按 vein_branch_count 继续二分，形成层级脉网。',
    'vein_bump_strength': '脉凸起强度。写入 L5 法线层：沿脉线法线偏移量 = vein_bump_strength × 线宽。',
    'vein_color': '脉线颜色（覆盖 vein_color_mode）。给定时直接作为脉色，不再由主色偏移计算。',
    'vein_opacity': '脉线不透明度。与 L1 基色的 alpha 混合权重；0=完全不可见（隐脉）。',
    'gland_count': '腺点数。表皮腺体的撒点数量（如柑橘油腺）。',
    'wart_count': '疣突数。表皮疣状突起的撒点数量。',
    'has_periderm': '有无周皮。控制是否生成木栓层法线与粗糙度。',
    'has_root_hairs': '有无根毛。控制根毛几何/法线的生成开关。',
    'pattern_color': '图案统一色。当图案各元素同色时用本字段，避免逐个 spot_color。',
    'pattern_feather': '图案羽化。mask 边缘的 smoothstep 过渡宽度；0=硬边，1=完全柔化融入底色。',
    'spot_color': '斑点色。按 spot_shape 生成 alpha 后与 L1 混合。',
    'spot_shape': '斑点形状。round=圆 / oval=椭圆 / irregular=噪声扰动圆 / elongated=沿轴拉长。',
    'stripe_direction': '条纹走向。parallel=沿长轴 / radial=自基部放射 / diagonal=斜向；决定条纹生成器的角度场。',
    'stripe_spacing': '条纹间距 ÷ ref_length。条纹生成器的周期参数。',
    'stripe_width': '条纹宽度 ÷ ref_length。单条条纹的线宽。',
    'cup_depth': '杯深。纵向剖面的凹陷深度 ÷ ref_length；与 cup_shape 配合，flat 时忽略。',
    'twist': '扭转量。绕长轴的旋转角（弧度归一化到 [-1,1]）；决定叶片/花瓣的螺旋扭曲。',
    'longitudinal_curve_spec': '⚠ 已下线（2026-11-06 曲线模式下线）。纵向形状请用 longitudinal_growth_bias + longitudinal_bend_pos 滑杆。',
    'transverse_curve_spec': '⚠ 已下线（2026-11-06 曲线模式下线）。横向形状请用 lateral_growth_bias 滑杆。',
    'wrinkle_amount': '褶皱强度。中尺度褶皱的振幅 ÷ ref_length；沿 u,v 叠加噪声位移。',
    'wrinkle_frequency': '褶皱频率。褶皱场的周期数（沿横向与纵向各一份）。',
    'edge_wave_2d': '2D 边缘起伏。无 3D 网格时用轮廓上下波动 + 边缘明暗带近似三维波浪。',
    'attachment': '着生参数对象。包含 attachment_type/insertion_point/insertion_axis 等子字段，装配时读取。',
    'count_distribution': '计数分布。{min,max,shape,mean,stddev}；shape 取值见 distribution_method 词表。',
    'distribution': '散布分布对象。{method,density,min_distance,domain,edge_fade}；决定子实例的空间布局算法。',
    'parent': '父级引用。{organ_code,instance_id}，装配时用于定位父坐标。',
    'organ_code': '器官 code。唯一标识该档案的器官类型，决定选用哪个生成器。',
    'detachment_notes': '剥离说明。记录该器官在采集/建模时的附着物风险，不影响生成。',
    'height_mm': '绝对高度（mm）。总尺度的辅轨，不参与生成，用于场景内真实尺度摆放。',
    'length_mm': '绝对长度（mm）。同上。',
    'width_mm': '绝对宽度（mm）。同上。',
    'mass_mg': '绝对质量（mg）。仅作元数据，不参与生成。',
    'deciduous_start_doy': '落叶开始日（年积日，doy∈[1,365]）。驱动落叶动画的起始时间。',
    'deciduous_end_doy': '落叶结束日（doy）。',
    'leaf_fall_start_doy': '落叶起始日（doy，同 deciduous_start_doy）。',
    'flowering_start_doy': '开花开始日（doy）。',
    'flowering_end_doy': '开花结束日（doy）。',
    'fruiting_start_doy': '结果开始日（doy）。',
})

ORGAN_SCHEMA = {
    # §4.5 瓣片类 6 个 code 共用同一套 8 模块参数结构 → 共用 petal.schema.json
    "petal": "petal.schema.json",
    "sepal": "petal.schema.json",
    "bract": "petal.schema.json",
    "ligule": "petal.schema.json",
    "floret": "petal.schema.json",
    "tepal": "petal.schema.json",
    "leaf": "leaf.schema.json",
    "stem": "stem.schema.json",
    "root": "root.schema.json",
    "fruit": "fruit.schema.json",
    "seed": "seed.schema.json",
    "inflorescence": "inflorescence.schema.json",
    "whole_plant": "whole_plant.schema.json",
    # ---- 花部器官（docs/10-flower-parts.md §3.3–§3.6）----
    "stamen": "stamen.schema.json",
    "anther": "anther.schema.json",
    "filament": "filament.schema.json",
    "carpel": "carpel.schema.json",
    "ovary": "ovary.schema.json",
    "style": "style.schema.json",
    "stigma": "stigma.schema.json",
    "receptacle": "receptacle.schema.json",
    "pedicel": "pedicel.schema.json",
    "corolla_tube": "corolla_tube.schema.json",
    "bud": "bud.schema.json",
    "flower": "flower.schema.json",
    # ---- 3D-only 器官（docs/30-stem-branch.md §3.6–§3.8 / docs/40-root.md §3.6）----
    "tendril": "tendril.schema.json",
    "thorn": "thorn.schema.json",
    "bulb": "bulb.schema.json",
    "corm": "corm.schema.json",
    "tuber": "tuber.schema.json",
    "rhizome": "rhizome.schema.json",
}

# 哪些 schema 块视为「参数块」（meta/species/evidence 是档案元数据，不是参数）
META_BLOCKS = {"meta", "species", "evidence"}

# §4.7 瓣片类「分类专有字段」：只在对应 code 下有效（V-28 扩展）。
#   key = 参数 code → 适用器官集合。
#   这些字段的权威定义在 docs/01-organ-taxonomy.md §4.7；schemas/ 侧尚未收录，
#   因此由本生成器在此处补齐 DB 侧定义（organ-schemas 补进 schema 后可删本块）。
ORGAN_SPECIFIC: dict[str, set[str]] = {
    "whorl_index":       {"petal", "sepal"},
    "fusion_depth":      {"sepal"},
    "throat_length":     {"ligule"},
    "rays_count":        {"floret"},
    "bract_position":    {"bract"},
}

# §4.7 专有字段的定义（code, 适用器官, 中文, 英文, data_type, unit, domain, 枚举, 说明, 程序化提示）
ORGAN_SPECIFIC_DEFS = [
    ("whorl_index", {"petal", "sepal"}, "花被轮次", "whorl index",
     "integer", None, None, None, None, "第几轮花被（0 起）",
     "装配层按 whorl 分组排列；同轮花瓣共享 radial_step_deg = 360 / count"),
    ("fusion_depth", {"sepal"}, "融合深度", "fusion depth",
     "number", "_ratio", 0.0, 1.0, None, "萼片与花萼筒的融合深度（相对萼片长）",
     "驱动萼片基部向筒壁的过渡带宽度；0 = 完全游离",
     ),
    ("throat_length", {"ligule"}, "喉部长度", "throat length",
     "number", "_ratio", 0.0, 1.0, None, "舌片与管状花冠连接喉部长度（相对舌片长）",
     "驱动舌片基部窄缩段的纵向长度；与管状花冠几何对接"),
    ("rays_count", {"floret"}, "舌状花数", "rays count",
     "integer", "_count", 0, None, None, "头状花序单元中的舌状花数量",
     "装配层生成舌状花环；数量为 0 时该单元只有管状花"),
    ("bract_position", {"bract"}, "苞片位置", "bract position",
     "enum", None, None, None, "bract_position", "苞片位置：小苞片 vs 总苞片",
     "subtend = 贴近单花下方；involucre = 整个花序共有"),
]

# schema 文件 → 使用该 schema 的器官列表（瓣片类共用 petal.schema.json）
file_to_organs: dict[str, list[str]] = {}
for _org, _fn in ORGAN_SCHEMA.items():
    file_to_organs.setdefault(_fn, []).append(_org)


def sql_str(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def unwrap_type(t) -> str:
    """把 ['number','null'] 归一为 'number'。"""
    if isinstance(t, list):
        for cand in ("number", "integer", "boolean", "string", "enum",
                     "color_hsl", "color_rgb", "object", "array"):
            if cand in t:
                return cand
        return "string"
    return t or "string"


def detect_unit(name: str, desc: str, dtype: str) -> str | None:
    """按 §7.3 单位后缀表判定单位。"""
    if name.endswith("_mm"):
        return "_mm"
    if name.endswith("_deg"):
        return "_deg"
    if name.endswith("_ratio"):
        return "_ratio"
    if name.endswith("_count"):
        return "_count"
    if name.endswith("_px"):
        return "_px"
    if name.endswith("_uv"):
        return "_uv"
    if name.endswith("_id"):
        return "_id"
    if name.endswith("_at"):
        return "_at"
    if dtype in ("integer", "number") and re.search(r"计数|count", desc or "", re.I):
        return "_count"
    return None


def detect_normalization(unit: str | None, dtype: str, desc: str) -> str | None:
    if unit == "_deg":
        return "angle_signed_90"
    if unit == "_ratio":
        return "ratio_of_length"
    if unit == "_mm":
        return "absolute"
    if unit == "_count":
        return "none"
    if dtype in ("number", "integer"):
        return "normalized_0_1"
    return None


def enum_ref_of(props: dict, name: str) -> str | None:
    """推断参数对应的枚举词表名。"""
    # 1) 显式 x-enum-ref / enum_ref
    for k in ("x-enum-ref", "enum_ref", "x-enumRef"):
        if k in props:
            v = props[k]
            if isinstance(v, dict):
                return v.get("enum_id") or v.get("ref")
            return v
    # 2) $ref 指向 #/$defs/enumXxx
    ref = props.get("$ref", "")
    m = re.search(r"#/\$defs/(enum\w+)", ref)
    if m:
        return m.group(1)[4:].lower()
    # 3) 具名 $defs
    return None


def collect() -> tuple[list[dict], list[dict]]:
    """从所有器官 schema 抽取参数定义。

    返回 (parameter_def 行, parameter_def_organ 行)。
    概念级：code 全局唯一，organ_code = 首个登记器官。
    器官级：parameter_def_organ 记录每个概念适用哪些器官 + 该器官下的辨识级别。
    """
    defs_rows: dict[str, dict] = {}       # code -> concept row
    org_rows: list[dict] = []              # (code, organ, level)

    for fn, organs in sorted(file_to_organs.items()):
        f = SCHEMA_DIR / fn
        if not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        defs = d.get("$defs", {})
        for block, bspec in d.get("properties", {}).items():
            if block in META_BLOCKS:
                continue
            # 展开 $ref：瓣片类 schema 用 {"$ref": ".../petal/v1.0#/$defs/lamina_color"}
            if isinstance(bspec, dict) and "$ref" in bspec and "properties" not in bspec:
                mref = re.search(r"#/\$defs/(\w+)", bspec["$ref"])
                if mref and mref.group(1) in defs:
                    bspec = defs[mref.group(1)]
            if bspec.get("type") != "object" or "properties" not in bspec:
                continue
            letter, cname = MODULE_LETTER.get(block, ("X", block))
            # 展开：除直接属性外，数组项对象的属性也要登记
            # （例：whole_plant.assembly.organ_refs[] 的 organ_code/profile_ref/rotation_offset_deg）
            expanded = {}
            for pname, pspec in bspec["properties"].items():
                expanded[pname] = pspec
                items = pspec.get("items") if isinstance(pspec, dict) else None
                if isinstance(items, dict) and items.get("type") == "object" \
                        and isinstance(items.get("properties"), dict):
                    for ipname, ipspec in items["properties"].items():
                        # 避免与顶层属性重名（顶层优先）
                        if ipname not in expanded:
                            expanded[ipname] = ipspec
            # 展开嵌套对象块的子属性（例：geometry.lowpoly.* —— docs/216 片状低模四参数）
            for pname, pspec in list(bspec["properties"].items()):
                if isinstance(pspec, dict) and pspec.get("type") == "object" \
                        and isinstance(pspec.get("properties"), dict):
                    for ipname, ipspec in pspec["properties"].items():
                        expanded.setdefault(ipname, ipspec)
            for pname, pspec in expanded.items():
                code = pname
                target = pspec
                dtype = unwrap_type(pspec.get("type"))
                desc = pspec.get("description") or ""
                if "$ref" in pspec:
                    m = re.search(r"#/\$defs/(\w+)", pspec["$ref"])
                    if m and m.group(1) in defs:
                        target = defs[m.group(1)]
                        dtype = unwrap_type(target.get("type"))
                        desc = target.get("description") or desc
                unit = detect_unit(pname, desc, dtype)
                dmin = pspec.get("minimum", target.get("minimum"))
                dmax = pspec.get("maximum", target.get("maximum"))
                if unit == "_deg":
                    dmin = -180 if dmin is None else max(-180, dmin)
                    dmax = 180 if dmax is None else min(180, dmax)
                enum_ref = enum_ref_of(pspec, pname)
                inline_enum = pspec.get("enum") or target.get("enum")
                items = pspec.get("items", {}) or {}
                it_enum = items.get("enum") if isinstance(items, dict) else None
                is_multi = dtype == "array"
                if enum_ref is None and inline_enum:
                    cand = pname
                    if (SCHEMA_DIR / "enums" / f"{cand}.json").exists():
                        enum_ref = cand
                if enum_ref is None and it_enum:
                    cand = pname if (SCHEMA_DIR / "enums" / f"{pname}.json").exists() else pname.rstrip("s")
                    if (SCHEMA_DIR / "enums" / f"{cand}.json").exists():
                        enum_ref = cand
                if dtype == "enum" and enum_ref is None and inline_enum:
                    enum_ref = pname
                if enum_ref and not (SCHEMA_DIR / "enums" / f"{enum_ref}.json").exists():
                    enum_ref = None
                if enum_ref:
                    dtype = "enum"

                if code not in defs_rows:
                    defs_rows[code] = {
                        "code": code,
                        "organ_code": organs[0],   # 首个登记器官
                        "module_letter": letter,
                        "module_name": cname,
                        "label_cn": (desc.split("\n")[0][:120] if desc else code),
                        "label_en": code,
                        "description": desc,
                        "data_type": dtype,
                        "unit": unit,
                        "normalization": detect_normalization(unit, dtype, desc),
                        "track": "absolute" if unit == "_mm" else "relative",
                        "is_absolute_anchor": 1 if code == "ref_length_mm" else 0,
                        "domain_min": dmin,
                        "domain_max": dmax,
                        "enum_ref": enum_ref,
                        "is_required": 0,
                        "is_multi": 1 if is_multi else 0,
                        "progressive_level": 3,
                        "program_hint": ALGO_HINTS.get(code) or desc,
                        "schema_path": f"$.{block}.{pname}",
                        "sort_order": 0,
                    }
                # §4.7 器官专有字段：只在对应 code 下登记到 parameter_def_organ
                if code in ORGAN_SPECIFIC:
                    allowed = ORGAN_SPECIFIC[code]
                    organs_for_code = [o for o in organs if o in allowed]
                    if not organs_for_code:
                        continue
                else:
                    organs_for_code = organs
                # 概念级级别 = 各器官中的最高优先（数字小者更关键）
                for org in organs_for_code:
                    lvl = LEVEL_OVERRIDE.get((org, block, pname), 3)
                    existing = next((r for r in org_rows
                                     if r["parameter_code"] == code and r["organ_code"] == org), None)
                    if existing:
                        existing["progressive_level"] = min(existing["progressive_level"], lvl)
                    else:
                        org_rows.append({
                            "parameter_code": code, "organ_code": org,
                            "progressive_level": lvl,
                            "is_primary": 1 if org == organs[0] else 0,
                        })

    # 概念级 progressive_level = 所有适用器官中的最高优先（数字小者更关键）。
    # 必须在全部器官处理完后统一聚合：否则按文件名字母序先处理的 schema
    # 会独占该概念，掩盖其它器官的级别。
    for r in org_rows:
        c = defs_rows.get(r["parameter_code"])
        if c is not None:
            c["progressive_level"] = min(c["progressive_level"], r["progressive_level"])

    # ---- 注入 §4.7 器官专有字段（schemas/ 尚未收录，由 DB 侧补齐）----
    for (code, orgs, cn, en, dtype, unit, dmin, dmax, enum_ref, desc, hint) in ORGAN_SPECIFIC_DEFS:
        if code not in defs_rows:
            defs_rows[code] = {
                "code": code,
                "organ_code": sorted(orgs)[0],
                "module_letter": "X",
                "module_name": "着生与连接",
                "label_cn": cn,
                "label_en": en,
                "description": desc,
                "data_type": dtype,
                "unit": unit,
                "normalization": detect_normalization(unit, dtype, desc),
                "track": "absolute" if unit == "_mm" else "relative",
                "is_absolute_anchor": 0,
                "domain_min": dmin,
                "domain_max": dmax,
                "enum_ref": enum_ref,
                "is_required": 0,
                "is_multi": 0,
                "progressive_level": 3,
                "program_hint": hint,
                "schema_path": f"$.attachment.{code}",
                "sort_order": 0,
            }
        lvl = LEVEL_OVERRIDE.get((sorted(orgs)[0], "attachment", code), 3)
        for org in sorted(orgs):
            if any(r["parameter_code"] == code and r["organ_code"] == org for r in org_rows):
                continue
            org_rows.append({
                "parameter_code": code, "organ_code": org,
                "progressive_level": lvl, "is_primary": 0,
            })

    rows = sorted(defs_rows.values(), key=lambda r: (r["module_letter"], r["code"]))
    for i, r in enumerate(rows):
        r["sort_order"] = i + 1
    org_rows.sort(key=lambda r: (r["organ_code"], r["parameter_code"]))
    return rows, org_rows


def render(rows: list[dict], org_rows: list[dict]) -> str:
    L: list[str] = []
    A = L.append
    A("-- =============================================================================")
    A("-- db/seed_parameter_defs.sql")
    A("-- 参数词表 parameter_def + parameter_def_organ 的种子数据")
    A("--")
    A("-- ★ 本文件由 db/gen_seed_parameter_defs.py 从 schemas/*.schema.json 自动生成，请勿手改。")
    A("--   改参数请改对应 schema，然后重新运行：")
    A("--       python3 db/gen_seed_parameter_defs.py")
    A("--")
    A("-- ★ 这是「参数结构定义」，不是物种数据：没有一条具体物种的形态取值。")
    A("--   字段语义遵循 docs/00-meta-conventions.md：")
    A("--     §3.1 类型系统 / §3.4 角度域 [-180,180] / §3.5 禁用 _pct / §4.1 三态缺测")
    A("--     §2.3 双轨归一化（相对主轨 + 绝对辅轨 _mm）/ §7.3 单位后缀 / §8.2 三级辨识")
    A("--")
    A("-- 可重复执行（INSERT OR REPLACE）。")
    A("-- =============================================================================")
    A("")
    A("BEGIN;")
    A("")
    A("-- ---- 参数概念级定义（code 全局唯一）----")
    A("INSERT OR REPLACE INTO parameter_def")
    A(" (code, organ_code, module_letter, module_name, label_cn, label_en, description,")
    A("  data_type, unit, normalization, track, is_absolute_anchor,")
    A("  domain_min, domain_max, domain_default, enum_ref,")
    A("  is_required, is_multi, progressive_level, program_hint, schema_path,")
    A("  default_value, unit_system, sort_order)")
    A("VALUES")
    vals = []
    for r in rows:
        vals.append("  ({})".format(", ".join([
            sql_str(r["code"]), sql_str(r["organ_code"]), sql_str(r["module_letter"]),
            sql_str(r["module_name"]), sql_str(r["label_cn"]), sql_str(r["label_en"]),
            sql_str(r["description"]), sql_str(r["data_type"]), sql_str(r["unit"]),
            sql_str(r["normalization"]), sql_str(r["track"]), sql_str(r["is_absolute_anchor"]),
            sql_str(r["domain_min"]), sql_str(r["domain_max"]), "NULL",
            sql_str(r["enum_ref"]), sql_str(r["is_required"]), sql_str(r["is_multi"]),
            sql_str(r["progressive_level"]), sql_str(r["program_hint"]), sql_str(r["schema_path"]),
            "NULL", sql_str(r["normalization"]), sql_str(r["sort_order"]),
        ])))
    A(",\n".join(vals) + ";")
    A("")
    A("-- ---- 参数 ↔ 器官 关联（organ_scope 多对多；器官特定辨识级别）----")
    A("INSERT OR REPLACE INTO parameter_def_organ")
    A(" (parameter_code, organ_code, progressive_level, is_primary)")
    A("VALUES")
    vals = []
    for r in org_rows:
        vals.append("  ({})".format(", ".join([
            sql_str(r["parameter_code"]), sql_str(r["organ_code"]),
            sql_str(r["progressive_level"]), sql_str(r["is_primary"]),
        ])))
    A(",\n".join(vals) + ";")
    A("")
    A("COMMIT;")
    A("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="从 schemas/*.schema.json 生成 db/seed_parameter_defs.sql")
    ap.add_argument("--check", action="store_true", help="只校验一致性")
    args = ap.parse_args()

    rows, org_rows = collect()
    content = render(rows, org_rows)

    if args.check:
        if not OUT_SQL.exists():
            print(f"[✗] {OUT_SQL} 不存在，请先运行生成器")
            return 1
        if OUT_SQL.read_text(encoding="utf-8") != content:
            print("[✗] seed_parameter_defs.sql 与 schemas/ 不一致，请重新运行生成器")
            return 1
        print(f"[✓] seed_parameter_defs.sql 与 schemas/ 一致（{len(rows)} 个参数 / {len(org_rows)} 条器官关联）")
        return 0

    OUT_SQL.write_text(content, encoding="utf-8")
    n_lv = {lv: sum(1 for r in rows if r["progressive_level"] == lv) for lv in (1, 2, 3)}
    print(f"[✓] 已生成 {OUT_SQL.relative_to(PROJECT_ROOT)}")
    print(f"    {len(rows)} 个参数 · 一级 {n_lv[1]} / 二级 {n_lv[2]} / 三级 {n_lv[3]}"
          f" · {len(org_rows)} 条器官关联")
    return 0


if __name__ == "__main__":
    sys.exit(main())
