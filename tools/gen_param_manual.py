#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 **Web 端参数手册**（docs/130-web-parameter-manual.md）。

手册要回答的问题：**网页上每一个滑动条 / 下拉框 / 颜色 / 曲线，
在 3D 建模里到底变成了什么操作**。

生成方式（全部来自数据层，不手抄）：
  · 控件清单  ← `tools/web_preview_server.py` 的 *_PARAM_META / *_ENUM_META
  · 取值域/步长 ← 同上
  · 默认值    ← 引擎数据类默认值 + `schemas/_param_defaults.json`
  · 枚举值含义 ← `schemas/enums/*.json`（label_cn + algorithm.primitive + params + ref）
  · 引擎落点  ← 在 `engine/` 里检索该参数名的真实消费点（file:line）
  · 适用条件  ← 引擎的 `applicable_*` 声明（花/器官/叶/茎/花序/曲线模式）
  · 3D 作用   ← 本文件内的 `EFFECT` 表（人工一句话；缺失时回落到层次描述）

用法：
    python3 tools/gen_param_manual.py                 # 写 docs/130-web-parameter-manual.md
    python3 tools/gen_param_manual.py --check         # 只比对是否需要更新
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT = "docs/130-web-parameter-manual.md"

# ------------------------------------------------------------------
# 3D 作用（人工一句话；这是手册的核心列）
# ------------------------------------------------------------------
EFFECT = {
    # ---------- 花被 / 花瓣（morph 层）----------
    "auxin_peak_pos": "生长素沿瓣长的峰值位置 → 决定**最宽处**在哪（瓣的基本形）",
    "auxin_spread": "生长素峰值的弥散宽度 → 决定从最宽处向两端收得多快",
    "growth_anisotropy": "纵向 vs 横向生长比 → 瓣长/瓣宽（花瓣的长宽比）",
    "margin_activity": "边缘分生组织活性 → 边缘生长量 → 瓣缘起伏/褶皱",
    "polarity_ad_ab": "上下表皮分化差 → 表面弯曲方向与曲率（哪一面鼓、哪一面凹）",
    "lateral_growth_bias": "左右生长差 → **横截面**卷曲（兜形/筒形），滑杆模式",
    "longitudinal_growth_bias": "纵向生长差 → 沿瓣长的**弓形/反折**，滑杆模式",
    "longitudinal_bend_pos": "纵向曲率最大处（0=基部 0.5=均匀 1=先端），滑杆模式",
    "curl_radius_ratio": "瓣尖卷曲的**卷曲半径/瓣长**（≤0.9）。实际半径会被瓣长容量自动收紧以容纳圈数",
    "curl_turns": "瓣尖卷曲的**圈数**（1圈=360°，滑杆 ±2.5 圈）；正=向近轴面内卷、负=向远轴面外翻",
    "curl_start_ratio": "起卷位置 = 基部保持平直的瓣长占比（0=自动：由卷曲量反推直段长度）",
    "curl_gap_ratio": "相邻圈的净间隙/瓣厚（螺距=瓣厚×(1+gap)）⇒ ≥0 即构造上**不穿插**",
    "curve_amplitude": "曲线幅度 → 缩放纵向/横向曲线的整体高度（曲线模式）",
    "apex_arrest_length": "先端抑制前沿长度 → 瓣尖**被抑制**的范围（尖钝）",
    "arrest_indent": "先端中央凹陷深度 → 瓣尖缺口/凹头",
    "thickness_center_mm": "瓣身中线厚度 → 厚度场与透光",
    "thickness_tip_ratio": "先端/基部厚度比 → 瓣尖是变薄还是保持厚",
    "midrib_groove_ratio": "中脉纵沟深度 → 正面中线凹槽（花脉沟）",
    "midrib_groove_width": "中脉纵沟半宽 → 凹槽的宽窄",
    "twist_gradient": "沿瓣长的螺旋扭转 → 瓣片绕自身轴的旋转量",
    "pigment_concentration": "色素浓度 → 顶点色饱和度",
    "ad_ab_color_ratio": "正/背面色差 → 背面少色素、更亮（**单面网格上看不到**）",
    "cuticle_waxiness": "蜡质层 → 粗糙度降低 + 高光增强（材质层）",
    "midrib_pigment_strength": "中脉色素强度 → 中脉着色深浅",
    "throat_radius": "喉部白区范围 → 花心白斑大小",
    "throat_wobble": "喉部前沿不规则幅度 → 白斑边缘的波浪",
    "apex_arrest_shape": "先端形态 → 瓣尖形状（钝/尖/凹头/二裂…）",
    "base_arrest_shape": "基部形态 → 瓣基形状（楔/渐狭/爪/心形…）",
    "pigment_pattern": "色素分布 → 色素在瓣面上的分布（均匀/尖浓/基浓/缘浓/喉异）",
    "sheen_distribution": "绒光分布 → 绒毛高光出现在瓣的哪一部分",
    "pigment_class": "色素类别 → 决定色相**合法区间**（花青素/类胡萝卜素/叶绿素…）",
    "midrib_pigment": "中脉色素 → 中脉保留哪种色素（引导线/失色）",
    "throat_sharpness": "喉部过渡带 → 白斑边界是突变还是渐变",
    "throat_irregularity": "喉部不规则 → 白斑边缘的不规则程度",
    # ---------- 花朵构型 ----------
    "petal_count": "每轮花被数 → 花被总数 = petal_count × whorls",
    "whorls": "轮数 → 花被圈数（内圈更小/更直立）",
    "opening_angle_deg": "张开角 → 花被从直立(0°)到平展(90°)绕花轴的倾角",
    "insertion_radius": "着生半径 → 花被基部离花轴的距离（与瓣长的比）",
    "overlap_amount": "卷叠错位量 → 分层式走**径向错位**、旋转状走**边缘叠压**、镊合状不适用",
    "whorl_z_step": "圈间着生高度 → 内圈比外圈高多少（消除跨圈穿插）",
    "whorl_tilt_step_deg": "圈间仰角差 → 内圈相对外圈更直立多少",
    "whorl_angle_step_deg": "轮间角偏移 → 内圈相对外圈的方位角错位（-1=自动半扇区）",
    "spiral_angle_deg": "螺旋角 → **螺旋排布/螺卷状**时相邻花被的方位角步进",
    "tilt_jitter_deg": "单瓣抖动 → 每瓣张角的随机扰动（需 symmetry_lock=0）",
    "zygomorphy": "两侧对称强度 → 上下瓣张开角与缩放按 cos(方位角) 调制（需 symmetry=zygomorphic）",
    "roll_gain": "边缘卷曲量 → 花被左右缘的卷压深度（×厚度）",
    "relax_iters": "穿插修正预算 → 逐圈解算时的候选尝试次数（解算一次成功时无差别）",
    "self_rotation_deg": "自转角 → 花被绕自身长轴旋转（折扇式叠瓦）",
    "tip_incurvature_deg": "花被片先端内卷 → 瓣尖向花轴卷（erecto-connivent）",
    "petal_cup_deg": "花被片横向内凹 → 横截面兜形（像杯壁）",
    "petal_tip_inward_ratio": "花瓣上部向花轴收拢 → 聚拢成杯/花苞（负=外张）",
    "petal_tip_inward_exp": "收拢沿瓣长的分布指数 → 收拢集中在瓣尖还是全长",
    "self_rotation_mode": "自转角模式 → manual=手调角度；auto=解算器自己搜",
    "arrangement": "花部排列 → 方位角序列：轮状(360/n)/螺旋(黄金角)/互生(隔轮错半扇区)",
    "aestivation": "花被卷叠式 → 谁压谁：镊合/覆瓦/旋转/五数覆瓦/螺卷 ⇒ 决定叠压通道",
    "symmetry": "对称性 → 辐射对称(严格 n 重旋转) / 两侧对称(需 zygomorphy≠0)",
    # ---------- 花器官 ----------
    "receptacle_radius_mm": "花托半径 → 花被着生的圆盘大小",
    "receptacle_height_mm": "花托高度 → 花被/雄蕊/雌蕊的着生高度基准",
    "pedicel_length_mm": "花梗长度 → 花与着生点之间的柄长",
    "pedicel_bend_deg": "花梗弯曲 → 0=昂头 90=侧向 170=垂吊",
    "pedicel_radius_mm": "花梗半径 → 柄的粗细",
    "stamen_count": "雄蕊数 → 环列的雄蕊个数",
    "stamen_whorls": "雄蕊轮数 → 雄蕊分几圈",
    "filament_length_mm": "花丝长 → 雄蕊支撑的高度",
    "filament_curve": "花丝弧度 → 花丝弯曲",
    "anther_length_mm": "花药长 → 花药椭球的长轴",
    "anther_width_mm": "花药宽 → 花药椭球的短轴",
    "stamen_insertion_ratio": "雄蕊着生半径比 → 雄蕊环的半径（相对花托）",
    "carpel_count": "心皮数 → 柱头分瓣数(lobed) / 胚珠分组",
    "ovary_length_mm": "子房长 → 子房体高度",
    "ovary_width_mm": "子房宽 → 子房体粗细",
    "style_length_mm": "花柱长 → 柱头高出子房的高度",
    "style_curve": "花柱弧度 → 花柱弯曲",
    "stigma_size_mm": "柱头大小 → 柱头体尺寸",
    "n_sepal": "萼片数 → 环列萼片个数（需 show_calyx）",
    "calyx_scale": "萼片相对瓣长 → 萼片比花瓣小多少",
    "calyx_opening_deg": "萼片张开角 → 萼片外张程度",
    "calyx_width_ratio": "萼片宽/长比 → 萼片形状",
    "calyx_base_width": "萼片基部宽度 → 萼片基部宽窄",
    "calyx_vein_count": "萼片主脉数 → 萼片脉纹",
    "nectary_radius_mm": "蜜腺半径 → 花盘蜜腺大小",
    "nectary_height_mm": "蜜腺高度 → 蜜腺凸起",
    "ovule_count": "胚珠数 → 子房内胚珠个数（需 show_ovules）",
    "ovule_size_mm": "胚珠大小 → 胚珠球体大小",
    "receptacle_shape": "花托形状 → 穹/平/杯/锥",
    "anther_attach": "花药着生 → 底着/背着/丁字着",
    "stigma_type": "柱头类型 → 头状/分裂/羽状/盘状",
    "ovary_position": "子房位置 → 上位(在花瓣之上)/半下位/下位(沉进花托)",
    "stamen_arrangement": "雄蕊排列 → 轮状/螺旋",
    "placentation": "胎座式 → 胚珠在子房里的着生方式（需 show_ovules）",
    "calyx_base_shape": "萼片基部形状 → 复用 base_shape 原语",
    "calyx_apex_shape": "萼片顶端形状 → 复用 apex_shape 原语",
    # ---------- 花序 ----------
    "flower_count": "花朵数 → 花序里的小花数量",
    "axis_length_mm": "花序轴长 → 花序中轴长度",
    "axis_radius_mm": "花序轴半径 → 中轴粗细",
    "branch_angle_deg": "花梗张角 → 小花相对中轴张开角度",
    "spread_deg": "螺旋发散角 → 小花在轴上的螺旋排布步进",
    "capitulum_radius_mm": "头状花托半径 → 头状花序的花盘大小",
    "capitulum_dome_height_frac": "花托穹面高度比 → 头状花序的拱起程度",
    "capitulum_disc_radius_frac": "盘花铺盘半径比 → 盘花覆盖范围",
    "capitulum_floret_tilt_base": "盘花中心倾角 → 盘心小花的倾角",
    "capitulum_floret_tilt_gain": "盘花外缘倾角增量 → 向外缘递增的张开",
    "disc_floret_size_mm": "单枚盘花花冠直径 → 盘花大小",
    "disc_floret_lobes": "盘花花冠裂片数 → 盘花花冠的裂片",
    "ray_floret_count": "舌状花每轮片数 → 舌状花的片数",
    "ray_whorl_count": "舌状花轮数 → 舌状花分几轮",
    "ray_floret_length_mm": "单枚舌状花长 → 舌片长度",
    "ray_floret_width_mm": "单枚舌状花最宽处 → 舌片宽度",
    "inflorescence_type": "花序类型 → 总状/穗状/伞形/头状/聚伞/伞房",
    "capitulum_shape": "花盘形状 → 头状花序的花盘轮廓",
    "disc_floret_style": "盘花花冠形态 → 乳突/截平/筒状",
    # ---------- 花苞 ----------
    "bud_stage": "发育阶段 → 0=花蕾 1=盛开（连续过渡）",
    "bud_slenderness": "花苞细长倍率 → 花蕾期瓣的纵向拉伸",
    "bud_twist": "芽内螺旋卷折 → 花蕾内部卷折",
    "bud_crinkle": "压缩皱褶强度 → 花蕾期挤压皱纹",
    "sepal_wrap": "萼片包裹度 → 萼片把花蕾包住的程度",
    "bud_green_mix": "花苞掺绿强度 → 花蕾未开时的绿色素",
    "bud_shape": "芽形（**未接线**，docs/109 死开关）→ 芽的外形",
}

# ---- 茎 / 叶 / 花序 / 花苞 的 3D 作用（按 section 覆盖同名参数）----
EXT = {
    # ===== 茎 =====
    # ---------- 整株装配层（DP-13）：在 tools 装配通道里消费，不在 engine/ 单文件里 ----------
    "PLANT_ENUM_META:flower_mode": "花序着生通道：顶生（主轴末端 1 朵）/ 腋生（叶腋簇生）/ 两者；"
                                   "`none` ⇒ 整株不装花",
    "PLANT_PARAM_META:flower_density": "着生密度（个/米）：沿花序轴撒多少簇 ⇒ 花数随密度线性增加",
    "PLANT_PARAM_META:flower_scale": "花朵整体缩放（相对基准瓣长）⇒ 花冠大小",
    "PLANT_PARAM_META:flower_tilt_deg": "花面倾角 ⇒ 花朝上/侧向（双向量对齐的第二轴）",
    "PLANT_PARAM_META:flower_tilt_jitter_deg": "倾角随机抖动 ⇒ 花朝向的自然差异",
    "PLANT_PARAM_META:flower_peduncle_mm": "花柄长：0 ⇒ 花直接坐在着生点（无柄）；>0 ⇒ 建花柄网格",
    "PLANT_PARAM_META:flower_count": "每花序/每簇花数 ⇒ 一个小花簇里塞几朵",

    "STEM_PARAM_META:ref_length_mm": "全器官换算基准：茎的每个归一化长度都 × 它得毫米",
    "STEM_PARAM_META:axis_length": "茎轴长度（×ref_length）⇒ 整株高",
    "STEM_PARAM_META:diameter_base": "茎基部直径 ⇒ 干粗",
    "STEM_PARAM_META:diameter_tip": "茎先端直径 ⇒ 梢细",
    "STEM_PARAM_META:curvature": "茎的挠度（弯曲量/轴长）⇒ 弯多少",
    "STEM_PARAM_META:curvature_direction_deg": "茎弯曲的方向角",
    "STEM_PARAM_META:rib_count": "棱数/槽数 ⇒ 横截面的棱脊条数",
    "STEM_PARAM_META:rib_depth_ratio": "棱深（相对局部半径）⇒ 棱多深",
    "STEM_PARAM_META:wing_width": "翅宽 ⇒ 两侧翅状附属物的宽度",
    "STEM_PARAM_META:internode_count": "节间数 ⇒ 茎被分成几节（与 internode_length 互斥，长度优先）",
    "STEM_PARAM_META:internode_length": "节间长（×ref_length）⇒ 相邻节点间距",
    "STEM_PARAM_META:stem_diameter_profile": "直径剖面：−1=基粗梢细，+1=反之",
    "STEM_PARAM_META:node_ring_count": "节环数 ⇒ 节点处的环带条数",
    "STEM_PARAM_META:branch_angle_deg": "分枝角 ⇒ 分枝与母枝的夹角",
    "STEM_PARAM_META:branch_order": "分枝级数 ⇒ 最多分几级（0=不分枝）",
    "STEM_PARAM_META:bud_count": "芽数/节 ⇒ 节点上的芽（**未接线**，docs/109）",
    "STEM_PARAM_META:bud_scale_count": "芽鳞数 ⇒ 芽被几片鳞片包住",
    "STEM_PARAM_META:bud_length": "芽长（×ref_length）",
    "STEM_PARAM_META:bud_width": "芽宽（×ref_length）",
    "STEM_PARAM_META:ring_count": "年轮数（端面）⇒ 茎端面同心环",
    "STEM_PARAM_META:ring_width_ratio": "年轮宽比",
    "STEM_PARAM_META:count": "每节分枝数 ⇒ 每节长出几根分枝",
    "STEM_PARAM_META:radial_start_deg": "分枝起始方位角 ⇒ 第一根分枝指向哪",
    "STEM_PARAM_META:radial_jitter_deg": "方位抖动 ⇒ 每节分枝的随机转向",
    "STEM_PARAM_META:tilt_deg": "分枝仰角 ⇒ 分枝相对母枝抬起多少",
    "STEM_PARAM_META:tilt_jitter_deg": "仰角抖动",
    "STEM_PARAM_META:scale": "分枝缩放 ⇒ 子枝相对母枝的粗细/长度比",
    "STEM_PARAM_META:scale_jitter": "缩放抖动",
    "STEM_PARAM_META:phase": "相位 ⇒ 上下节分枝的错位角",
    "STEM_PARAM_META:pubescence_density": "被毛密度 ⇒ 表面毛层覆盖度",
    "STEM_PARAM_META:pubescence_length": "毛长",
    "STEM_PARAM_META:gland_dot_count": "腺点数 ⇒ 表面小腺点",
    "STEM_PARAM_META:spine_count": "刺数（**未接线**，docs/109）",
    "STEM_PARAM_META:spine_length": "刺长",
    "STEM_PARAM_META:micro_noise_frequency": "微噪声频率 ⇒ 表面细微起伏的密度",
    "STEM_PARAM_META:micro_noise_amplitude": "微噪声幅度 ⇒ 起伏大小",
    "STEM_PARAM_META:base_hue": "基部色相 ⇒ 顶点色（基部）",
    "STEM_PARAM_META:base_saturation": "基部饱和度",
    "STEM_PARAM_META:base_lightness": "基部明度",
    "STEM_PARAM_META:apex_hue": "先端色相 ⇒ 顶点色（先端）",
    "STEM_PARAM_META:apex_saturation": "先端饱和度",
    "STEM_PARAM_META:apex_lightness": "先端明度",
    "STEM_PARAM_META:gradient_strength": "基→先端渐变强度 ⇒ 两端色差插值幅度",
    "STEM_PARAM_META:base_blotch_strength": "基部斑块强度 ⇒ 基部不规则色斑",
    "STEM_PARAM_META:variation_noise_strength": "色彩噪声强度 ⇒ 低频色斑",
    "STEM_PARAM_META:roughness": "粗糙度通道（材质层）",
    "STEM_PARAM_META:gloss_strength": "光泽强度（材质层）",
    "STEM_PARAM_META:clearcoat": "清漆层（材质层）",
    "STEM_PARAM_META:sss_strength": "次表面强度（材质层）",
    "STEM_PARAM_META:translucency": "透光（材质层）",
    "STEM_PARAM_META:velvet_sheen": "绒光（材质层）",
    "STEM_ENUM_META:cross_section": "横截面 ⇒ 茎的断面形状（圆/三棱/四棱/多棱/有槽）",
    "STEM_ENUM_META:habit": "生长姿态 ⇒ 茎的整体走势（直立/斜升/匍匐/攀援/缠绕）",
    "STEM_ENUM_META:branching_pattern": "分枝方式 ⇒ 单轴/合轴/二叉/轮生/塔形（需 branch_order>0）",
    "STEM_ENUM_META:node_trace": "节痕类型 ⇒ 节点处的痕迹形态（领状/环痕…）",
    "STEM_ENUM_META:bud_shape": "芽形（**未接线**）",
    "STEM_ENUM_META:bud_arrangement": "芽序（**未接线**）",
    "STEM_ENUM_META:spine_position": "刺着生位置（**未接线**）",
    "STEM_ENUM_META:woodiness": "木质化 ⇒ 只进 2D 材质层（树皮），**不进 3D 网格**",
    "STEM_ENUM_META:stem_surface": "茎表面 ⇒ 只进 2D 材质层，**不进 3D 网格**",
    "STEM_ENUM_META:bark_texture": "树皮纹理（2D 材质层）",
    "STEM_ENUM_META:trichome_type": "毛类型 ⇒ 表面毛的形态（刚毛/腺毛/绒毛…）",
    "STEM_ENUM_META:surface_quality": "表面质感（2D 材质层）",
    # ===== 叶 =====
    "LEAF_PARAM_META:ref_length_mm": "叶的换算基准：所有归一化叶尺寸 × 它得毫米",
    "LEAF_PARAM_META:length_width_ratio": "叶长宽比 ⇒ 叶片的基本比例",
    "LEAF_PARAM_META:widest_point": "最宽处位置 ⇒ 叶片轮廓在哪一段最宽",
    "LEAF_PARAM_META:petiole_length": "叶柄长（×ref_length）⇒ 叶柄伸出多少",
    "LEAF_PARAM_META:petiole_ratio": "叶柄插入叶片比 ⇒ 叶柄插入叶身的深度",
    "LEAF_PARAM_META:petiole_diameter": "叶柄直径（×ref_length）⇒ 只对**复叶叶轴**有效",
    "LEAF_PARAM_META:phyllotaxy_angle_deg": "叶序角 ⇒ 相邻叶的方位角步进（基生/莲座不适用）",
    "LEAF_PARAM_META:internode_length": "节间长（×ref_length）⇒ 相邻着生点间距",
    "LEAF_PARAM_META:leaf_angle_deg": "叶与茎夹角 ⇒ 叶片张开程度",
    "LEAF_PARAM_META:leaf_thickness": "叶厚（×ref_length）⇒ 叶片厚度场",
    "LEAF_PARAM_META:lobe_depth": "裂深 ⇒ 叶片裂开多深（相对局部半宽）",
    "LEAF_PARAM_META:lobe_count": "裂片数 ⇒ 叶裂成几片",
    "LEAF_PARAM_META:leaflet_count": "小叶数（复叶）⇒ 复叶的小叶数量",
    "LEAF_PARAM_META:leaflet_size": "小叶长 ÷ 叶轴长 ⇒ 蕨类/棕榈的小叶比例",
    "LEAF_PARAM_META:curvature_deg": "整体拱垂角 ⇒ 叶片下垂/上翘",
    "LEAF_PARAM_META:asymmetry_amount": "不对称量 ⇒ 叶片左右不对称程度",
    "LEAF_PARAM_META:rachis_length": "叶轴长（复叶）⇒ 复叶的中轴长度",
    "LEAF_PARAM_META:stipule_length": "托叶长（×ref_length）⇒ 叶基两侧的附属物",
    "LEAF_PARAM_META:stipule_width": "托叶宽（×ref_length）",
    "LEAF_PARAM_META:stipule_direction": "托叶张角（°）⇒ 托叶朝哪张",
    "LEAF_PARAM_META:margin_depth": "叶缘起伏幅度 ⇒ 锯齿/波状边缘的深浅",
    "LEAF_PARAM_META:margin_frequency": "叶缘起伏周期数 ⇒ 边缘有多少个齿",
    "LEAF_PARAM_META:margin_irregularity": "叶缘不规则度 ⇒ 齿的不齐整程度",
    "LEAF_PARAM_META:margin_curl_angle_deg": "叶缘卷曲角（°）⇒ 边缘向背面翻卷",
    "LEAF_PARAM_META:secondary_vein_count": "单侧侧脉数 ⇒ 羽状脉的侧脉条数",
    "LEAF_PARAM_META:secondary_vein_angle_deg": "侧脉分叉角（°）⇒ 侧脉与中脉的夹角",
    "LEAF_PARAM_META:reticulation_density": "细网脉密度 ⇒ 网状脉的细密程度",
    "LEAF_PARAM_META:vein_width": "脉宽（×ref_length）⇒ 脉纹粗细",
    "LEAF_PARAM_META:vein_opacity": "脉不透明度 ⇒ 脉纹的深浅",
    "LEAF_PARAM_META:vein_bump_strength": "脉凸起强度 ⇒ 脉在几何上的隆起",
    "LEAF_PARAM_META:vein_color_delta": "脉色明度偏移 ⇒ 脉与叶面的色差",
    "LEAF_PARAM_META:pubescence_density": "毛层密度",
    "LEAF_PARAM_META:pubescence_length": "毛长（×ref_length）",
    "LEAF_PARAM_META:micro_noise_frequency": "微噪声频率 ⇒ 叶面细微起伏",
    "LEAF_PARAM_META:micro_noise_amplitude": "微噪声幅度",
    "LEAF_PARAM_META:base_hue": "基部色相 ⇒ 顶点色（叶基）",
    "LEAF_PARAM_META:base_saturation": "基部饱和度",
    "LEAF_PARAM_META:base_lightness": "基部明度",
    "LEAF_PARAM_META:apex_hue": "先端色相 ⇒ 顶点色（叶尖）",
    "LEAF_PARAM_META:apex_saturation": "先端饱和度",
    "LEAF_PARAM_META:apex_lightness": "先端明度",
    "LEAF_PARAM_META:gradient_strength": "方向梯度强度 ⇒ 基→尖的色差幅度",
    "LEAF_PARAM_META:base_blotch_strength": "基部斑驳强度",
    "LEAF_PARAM_META:variation_noise_strength": "低频斑驳强度",
    "LEAF_PARAM_META:roughness": "粗糙度通道（材质层）",
    "LEAF_PARAM_META:gloss_strength": "光泽强度（材质层）",
    "LEAF_PARAM_META:clearcoat": "清漆层（材质层）",
    "LEAF_PARAM_META:sss_strength": "次表面散射（材质层）",
    "LEAF_PARAM_META:translucency": "透光性（材质层）",
    "LEAF_PARAM_META:normal_strength": "法线强度（材质层）",
    "LEAF_PARAM_META:velvet_sheen": "绒光（材质层）",
    "LEAF_PARAM_META:anisotropy": "各向异性（材质层）",
    "LEAF_PARAM_META:count": "单节叶数 ⇒ 每节着生几片叶（**倍数**，不是片数）",
    "LEAF_PARAM_META:radial_start_deg": "起始方位角（°）⇒ 第一片叶朝哪",
    "LEAF_PARAM_META:radial_step_deg": "径向步进（°）⇒ 相邻叶的方位角间隔（由 count 推导，360/count）",
    "LEAF_PARAM_META:radial_jitter_deg": "方位抖动（°）",
    "LEAF_PARAM_META:tilt_deg": "张开角（°）⇒ 叶片相对茎的仰角",
    "LEAF_PARAM_META:tilt_jitter_deg": "张开角抖动（°）",
    "LEAF_PARAM_META:scale": "缩放 ⇒ 单片叶的大小",
    "LEAF_PARAM_META:scale_jitter": "缩放抖动",
    "LEAF_PARAM_META:phase": "相位 ⇒ 上下节叶片的错位角",
    "LEAF_ENUM_META:outline_shape": "叶形 ⇒ 叶片轮廓（卵形/披针/心形…）",
    "LEAF_ENUM_META:apex": "叶尖 ⇒ 尖端形态（急尖/渐尖/凹缺/二裂…）",
    "LEAF_ENUM_META:base": "叶基 ⇒ 基部形态（楔形/心形/箭形/盾形…）",
    "LEAF_ENUM_META:symmetry": "叶的对称性（左右对称/不对称）",
    "LEAF_ENUM_META:lamina_type": "叶型 ⇒ 单叶/复叶（复叶才有叶轴实体）",
    "LEAF_ENUM_META:leaf_arrangement": "叶序 ⇒ 互生/对生/交互对生/轮生/基生/二列/莲座",
    "LEAF_ENUM_META:lobe_pattern": "裂片排列 ⇒ 裂口怎么排",
    "LEAF_ENUM_META:lobe_type": "裂型 ⇒ 羽状裂/掌状裂/全裂…",
    "LEAF_ENUM_META:margin_type": "叶缘 ⇒ 全缘/锯齿/波状/深裂…",
    "LEAF_ENUM_META:venation": "脉序 ⇒ 羽状/掌状/平行/网状…（脉纹几何）",
    "LEAF_ENUM_META:leaf_surface": "叶面（2D 材质层）",
    "LEAF_ENUM_META:surface_quality": "表面质感（2D 材质层）",
    "LEAF_ENUM_META:trichome_type": "毛被类型（2D 材质层）",
}

EFFECT.update(EXT)

LAYER_HINT = {
    "PARAM_META": "花被形态（morph 场）", "ENUM_META": "花被形态（morph 场）",
    "FLOWER_PARAM_META": "花朵构型", "FLOWER_ENUM_META": "花朵构型",
    "ORGAN_PARAM_META": "花器官", "ORGAN_ENUM_META": "花器官",
    "STEM_PARAM_META": "茎", "STEM_ENUM_META": "茎",
    "LEAF_PARAM_META": "叶", "LEAF_ENUM_META": "叶",
    "INFL_PARAM_META": "花序", "INFL_ENUM_META": "花序",
    "BUD_PARAM_META": "花苞", "BUD_ENUM_META": "花苞",
    # 2026-11-07 补：整株装配层（着生模式/密度/缩放/倾角/花柄/花数）此前漏进手册
    "PLANT_PARAM_META": "整株 · 花序着生（DP-13）", "PLANT_ENUM_META": "整株 · 花序着生（DP-13）",
    "FLOWER_BOOL_META": "花朵 · 自适应开关", "ORGAN_TOGGLES": "花器官 · 建不建（开关）",
    "COLOR_META": "颜色（HSL）",
}

TAB_TITLE = {
    "PARAM_META": "花被 · 形态（morph）", "ENUM_META": "花被 · 形态（morph）",
    "FLOWER_PARAM_META": "花朵 · 构型", "FLOWER_ENUM_META": "花朵 · 构型",
    "ORGAN_PARAM_META": "花器官", "ORGAN_ENUM_META": "花器官",
    "STEM_PARAM_META": "茎", "STEM_ENUM_META": "茎",
    "LEAF_PARAM_META": "叶", "LEAF_ENUM_META": "叶",
    "INFL_PARAM_META": "花序", "INFL_ENUM_META": "花序",
    "BUD_PARAM_META": "花苞", "BUD_ENUM_META": "花苞",
    # 2026-11-07 补：整株装配层（着生模式/密度/缩放/倾角/花柄/花数）此前漏进手册
    "PLANT_PARAM_META": "整株 · 花序着生（DP-13）", "PLANT_ENUM_META": "整株 · 花序着生（DP-13）",
    "FLOWER_BOOL_META": "花朵 · 自适应开关", "ORGAN_TOGGLES": "花器官 · 建不建（开关）",
    "COLOR_META": "颜色（HSL）",
}


def _fmt(v) -> str:
    """默认值格式化（dataclass 实例要短）。"""
    if v is None:
        return "—"
    if isinstance(v, float):
        return ("%g" % v)
    if isinstance(v, (str, int, bool)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return ("%s…" % (", ".join(str(x) for x in list(v)[:3]))) if len(v) > 3 else str(list(v))
    return str(v).split("(")[0]


def _engine_hits(param: str) -> list:
    """找该参数被**真正消费**的位置（file:line）。口径与 `engine/qa/preset_deadkey_audit.py` 一致：

    · 引擎侧：**属性访问** `.<key>`（`fp.whorl_auto` / `s.curl_turns` / `op.show_calyx`）——
      这是唯一可信的"读了"证据；注释、元表定义、字符串列表都不算。
    · 工具侧：真实取值点 `qs.get("<key>")` / `qs["<key>"]`（装配层参数在
      `tools/web_preview_server.py` 里被读，再以同义实参传给 engine/flower/placement.py）。
    ⚠ 2026-11-07 修：旧实现用 `\b<key>\b` 全文匹配 ⇒ 元表定义行也算"已接线"，
      手册状态列全部变成 ✅（`flower_scale` 这类真值 0 个落点也显示已接线）。
    """
    hits = []
    k = re.escape(param)
    # ① 属性访问（含 getattr 字符串形式）② 工具侧真实取值 ③ dict 取值
    pat_attr = re.compile(r"\.\s*%s\b" % k)
    pat_getattr = re.compile(r"getattr\([^,)]+,\s*[\"']%s[\"']" % k)
    pat_tool = re.compile(r"qs(?:\.get\(\s*|\[\s*)[\"']%s[\"']" % k)
    for _sub in ("engine", "tools"):
        _root = str(ROOT / _sub)
        for dirpath, dirnames, filenames in os.walk(_root):
            dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "qa", "blender_backend")]
            for fn in sorted(filenames):
                if not fn.endswith(".py") or fn.startswith("gen_param_manual"):
                    continue
                pp = Path(dirpath) / fn
                try:
                    txt = pp.read_text(encoding="utf-8")
                except Exception:
                    continue
                for i, line in enumerate(txt.splitlines(), 1):
                    ok = (pat_tool.search(line) if _sub == "tools"
                          else (pat_attr.search(line) or pat_getattr.search(line)))
                    if ok:
                        hits.append("%s:%d" % (pp.relative_to(ROOT), i))
                        break
                if len(hits) >= 2:
                    break
            if len(hits) >= 2:
                break
        if len(hits) >= 2:
            break
    return hits


def _known_gap(mod_prefix: str, key: str) -> bool:
    """该键在对应器官里是否**登记为已知缺口**（几何未实现，docs/109 / docs/125）。

    ⚠ 起因（2026-11-07）：`bud_shape` / `spine_count` 这类键在**茎层**是死开关，
    但在**花器官层**有真实读取（`bp.bud_shape`）⇒ 全局按名字匹配会把茎层误标"已接线"。
    这里按 `stem_check.KNOWN_GAP` 的登记显式判死，不再靠名字猜。
    """
    try:
        txt = (ROOT / "engine" / "qa" / "stem_check.py").read_text(encoding="utf-8")
    except Exception:
        return False
    m = re.search(r"KNOWN_GAP\s*=\s*\{(.*?)\}", txt, re.S)
    if not m:
        return False
    gaps = set(re.findall(r'"([^"]+)"', m.group(1)))
    for pre in ("geometry.", "surface.", "material.", "assembly.", "color."):
        if pre + key in gaps:
            return True
    return False


_WORDLISTS = None


def _wordlists():
    """schemas/enums/*.json → [(文件名, {value: (label_cn, primitive, params, ref)})]"""
    global _WORDLISTS
    if _WORDLISTS is not None:
        return _WORDLISTS
    out = []
    for f in sorted((ROOT / "schemas" / "enums").glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        vals = {}
        for v in d.get("values") or []:
            val = v.get("value")
            if not val:
                continue
            algo = v.get("algorithm") or {}
            params = algo.get("params") or {}
            keep = {}
            for k in ("curvature", "notch_depth", "lobe_width", "claw_ratio",
                      "cap_ratio", "flat_top", "flat_bottom"):
                if k in params:
                    keep[k] = params[k]
            vals[val] = (v.get("label_cn") or val, algo.get("primitive") or "",
                         keep, v.get("ref") or algo.get("source") or "")
        out.append((f.stem, vals))
    _WORDLISTS = out
    return out


def _enum_notes(choices) -> dict:
    """枚举值 → (中文名, 原语, 关键参数, 植物学出处)。

    词表选择：**能覆盖该控件全部取值的词表**（避免 `none`/`lobed` 这类通用值串表）。
    """
    best, best_hit = {}, -1
    for _fn, vals in _wordlists():
        hit = sum(1 for c in choices if c in vals)
        if hit > best_hit:
            best, best_hit = vals, hit
    out = {}
    for c in choices:
        if c in best:
            out[c] = best[c]
    return out


def _defaults() -> dict:
    """各模块数据类的默认值。"""
    out = {}
    try:
        from engine.flower.assemble import FlowerParams
        for f in FlowerParams().__dataclass_fields__.values():
            out[f.name] = getattr(FlowerParams(), f.name)
    except Exception:
        pass
    try:
        from engine.flower.full import FlowerOrganParams
        for f in FlowerOrganParams().__dataclass_fields__.values():
            out[f.name] = getattr(FlowerOrganParams(), f.name)
    except Exception:
        pass
    try:
        from engine.morph.sources import Sources
        for f in Sources().__dataclass_fields__.values():
            out[f.name] = getattr(Sources(), f.name)
    except Exception:
        pass
    try:
        from engine.leaf.params import LeafParams
        for f in LeafParams().__dataclass_fields__.values():
            out[f.name] = getattr(LeafParams(), f.name)
    except Exception:
        pass
    try:
        from engine.stem.stem import StemParams
        for f in StemParams().__dataclass_fields__.values():
            out[f.name] = getattr(StemParams(), f.name)
    except Exception:
        pass
    return out


def _applicable() -> dict:
    """引擎声明的适用条件（单一事实源）。"""
    out = {}
    try:
        import tools.web_preview_server as W
        from engine.flower.assemble import applicable_params
        from engine.flower.full import applicable_organ_params
        from engine.leaf.params import applicable_leaf_params
        from engine.stem.stem import applicable_stem_params
        from engine.flower.inflorescence import applicable_infl_params
        from engine.morph.sources import curve_mode_applicability
        base = W._load_preset({"preset": ["tulip"]})
        pairs = (
            (applicable_params, W._apply_flower(base)),
            (applicable_organ_params, W._apply_organ(base)),
            (applicable_leaf_params, W._apply_leaf(base)),
            (applicable_stem_params, W._apply_stem(base)),
            (applicable_infl_params, W._apply_infl(base)),
            (curve_mode_applicability, W._apply(base, W.Sources(**W.PRESETS["violet"]))),
        )
        for fn, obj in pairs:
            for k, v in fn(obj).items():
                out[k] = v
    except Exception:
        pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true", help="只检查是否需要更新")
    args = ap.parse_args()

    import tools.web_preview_server as W

    defs = _defaults()
    appl = _applicable()

    groups = [
        ("PARAM_META", "ENUM_META"),
        ("FLOWER_PARAM_META", "FLOWER_ENUM_META"),
        ("ORGAN_PARAM_META", "ORGAN_ENUM_META"),
        ("STEM_PARAM_META", "STEM_ENUM_META"),
        ("LEAF_PARAM_META", "LEAF_ENUM_META"),
        ("INFL_PARAM_META", "INFL_ENUM_META"),
        ("BUD_PARAM_META", "BUD_ENUM_META"),
        ("PLANT_PARAM_META", "PLANT_ENUM_META"),     # 整株装配层（2026-11-07 补）
    ]

    L = []
    L.append("# 130 · Web 端参数手册（滑动条 / 下拉 / 颜色 / 曲线 → 3D 塑形）\n")
    L.append("> 生成：`python3 tools/gen_param_manual.py`"
             "（控件清单来自 `tools/web_preview_server.py` 的元表，"
             "枚举中文名与植物学出处来自 `schemas/enums/*.json`，"
             "落点是在 `engine/` 里检索到的真实消费位置）\n")
    L.append("> **状态列**：✅ 已接线 = 引擎真的会读（`落点`列有 file:line）；"
             "⚠️ **未接线** = UI/schema 里有、引擎不读 ⇒ **写进 preset 不生效**（死键）。"
             "未接线项按「路线图」看待：**别写进 preset，也别当作已实现**。\n")
    L.append("> 读法：**每个可调项 = 一条 3D 塑形指令**。"
             "\"适用条件\"列写的是这个参数在什么组合下才起作用（引擎声明，"
             "见 `engine/*/applicable_*`）。\n")

    L.append("__STATS_PLACEHOLDER__\n")
    L.append("## 0. 参数分五层\n")
    L.append("| 层 | 改它会动什么 | 典型参数 |\n|---|---|---|")
    L.append("| L1 形态场 | 瓣/叶**自身的表面**（长宽、弯、沟、褶）| "
             "`growth_anisotropy` `lateral_growth_bias` `margin_activity` |")
    L.append("| L2 构型 | 花被之间的**空间关系**（数、轮、张角、叠压）| "
             "`petal_count` `opening_angle_deg` `aestivation` |")
    L.append("| L3 器官 | 萼/雄/雌/蜜腺/胚珠等**器官实体** | "
             "`n_sepal` `stamen_count` `ovary_position` |")
    L.append("| L4 装配 | 器官在**植株上的位置**（着生、撒点、花梗）| "
             "`flower_mode` `flower_peduncle_mm` `internode_count` |")
    L.append("| L5 材质 | 颜色 / 粗糙度 / 透光 | "
             "`base_color_hsl` `cuticle_waxiness` `pigment_class` |\n")

    L.append("## 1. 颜色、曲线、字符串类输入（不是滑杆，但同样进 3D）\n")
    L.append("| 输入 | 格式 | 3D 作用 | 落点 |\n|---|---|---|---|")
    L.append("| `base_color_hsl` 等颜色串 | `\"H,S,L\"` | "
             "顶点基色；色相会被**色素族合法区间**夹住（花青素 250–380 等）| "
             "`engine/morph/pigment.py` |")
    L.append("| `longitudinal_curve` | `\"v:val[:slope],…\"` | "
             "沿瓣长的**轴线 z 剖面**（曲线直接就是形状）| `engine/morph/fields.py` |")
    L.append("| `transverse_curve` | 同上 | "
             "截面的**兜形剖面**（左右对称，中脉锚定）| `engine/morph/build.py` |")
    L.append("| `style_curve` / `filament_curve` | 数值 | 花柱 / 花丝的弯曲量 | "
             "`engine/flower/organs.py` |")
    L.append("| `organ.show_*` | `True/False` | "
             "器官**建不建**（萼/蜜腺/胚珠/花梗/雄蕊/雌蕊/苞片/花托）| "
             "`engine/flower/full.py` |")
    L.append("| `flower_mode` | `terminal/axillary/both…` | "
             "单花顶生还是腋生簇生 ⇒ 走**不同装配通道** | `tools/web_preview_server.py` |")
    L.append("| `flower_maturity` | `0–1` | "
             "成熟度轴：开合角 / 瓣长 / 绿色素一起插值 | `engine/flower/full.py` |\n")

    n_rows = 0
    n_stat = [0, 0]   # [已接线, 未接线]
    for gparam, genum in groups:
        pmeta = getattr(W, gparam, []) or []
        emeta = getattr(W, genum, []) or []
        if not pmeta and not emeta:
            continue
        L.append("## %s\n" % TAB_TITLE.get(gparam, gparam))
        L.append("| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |\n"
                 "|---|---|---|---|---|---|---|---|")
        for e in emeta:
            if genum == "PLANT_ENUM_META":
                name, label, choices = e[0], e[1], e[2]
            elif len(e) == 4:
                name, label, choices = e[1], e[2], e[3]
            else:
                name, label, choices = e[0], e[1], e[2]
            notes = _enum_notes(list(choices))
            rng = "、".join("`%s`%s" % (c, ("（%s）" % notes[c][0]) if c in notes else "")
                            for c in choices)
            eff = EFFECT.get("%s:%s" % (genum, name),
                             EFFECT.get(name, LAYER_HINT.get(genum, "")))
            hits = _engine_hits(name)
            _gap = (_known_gap("stem", name) if genum.startswith(("STEM",)) else False)
            if _gap:
                hits = []
            ok, why = appl.get(name, (True, ""))
            cond = "总是" if ok else "⚠ " + why
            _dflt = e[3] if genum == "PLANT_ENUM_META" else defs.get(name, "—")
            d = _fmt(_dflt)
            st = "✅ 已接线" if hits else (
                "⚠️ **未接线**（已知缺口 docs/109）" if _gap else "⚠️ **未接线**（UI 有、引擎不读）")
            L.append("| `%s`<br>%s | 下拉 | %s | `%s` | %s | %s | %s | %s |"
                     % (name, label, rng, d, eff,
                        " / ".join("`%s`" % h for h in hits[:2]), cond, st))
            n_rows += 1
        for e in pmeta:
            if gparam == "PLANT_PARAM_META":
                # (key, min, max, step, default, label)
                name, lo, hi, step, label = e[0], e[1], e[2], e[3], e[5]
            elif gparam == "PLANT_PARAM_META":
                name, lo, hi, step, label = e[0], e[1], e[2], e[3], e[5]
            elif len(e) >= 6:
                name, lo, hi, step, label = e[1], e[2], e[3], e[4], e[5]
            else:
                name, lo, hi, step, label = e[0], e[1], e[2], e[3], e[4]
            eff = EFFECT.get("%s:%s" % (gparam, name),
                             EFFECT.get(name, LAYER_HINT.get(gparam, "")))
            hits = _engine_hits(name)
            _gap = (_known_gap("stem", name) if gparam.startswith(("STEM",)) else False)
            if _gap:
                hits = []
            ok, why = appl.get(name, (True, ""))
            cond = "总是" if ok else "⚠ " + why
            _dflt = e[4] if gparam == "PLANT_PARAM_META" else defs.get(name, "—")
            d = _fmt(_dflt)
            st = "✅ 已接线" if hits else (
                "⚠️ **未接线**（已知缺口 docs/109）" if _gap else "⚠️ **未接线**（UI 有、引擎不读）")
            L.append("| `%s`<br>%s | 滑杆 | `%g … %g`（步长 %g） | `%s` | %s | %s | %s | %s |"
                     % (name, label, lo, hi, step, d, eff,
                        " / ".join("`%s`" % h for h in hits[:2]), cond, st))
            n_rows += 1
        L.append("")

    # ---------- 花朵 tab 的布尔开关（轮间自适应）----------
    bools = getattr(W, "FLOWER_BOOL_META", []) or []
    if bools:
        L.append("## %s\n" % TAB_TITLE["FLOWER_BOOL_META"])
        L.append("| 参数 | 控件 | 取值 | 默认 | 3D 塑形作用 | 适用条件 |\n|---|---|---|---|---|---|")
        for k, lb in bools:
            eff = EFFECT.get(k, "开关：开 ⇒ 逐轮参数由「枚数 × 轮数」按植物学规则派生"
                                 "（docs/10 §3.1.9）；关 ⇒ 4 个手动轮间滑杆生效")
            L.append("| `%s`<br>%s | 勾选框 | 开 / 关 | `True` | %s | 总是 |" % (k, lb, eff))
            n_rows += 1
            n_stat[0] += 1
        L.append("")

    # ---------- 器官开关（show_*）----------
    togg = getattr(W, "ORGAN_TOGGLES", []) or []
    if togg:
        L.append("## %s\n" % TAB_TITLE["ORGAN_TOGGLES"])
        L.append("| 参数 | 控件 | 取值 | 3D 作用 | 引擎落点 |\n|---|---|---|---|---|")
        for k, lb in togg:
            eff = "关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用"
            hits = _engine_hits(k)
            L.append("| `%s`<br>%s | 勾选框 | True / False | %s | %s |"
                     % (k, lb, eff, " / ".join("`%s`" % h for h in hits[:2]) or "`engine/flower/full.py`"))
            n_rows += 1
        L.append("")

    # ---------- 颜色（HSL）----------
    cols = getattr(W, "COLOR_META", []) or []
    if cols:
        L.append("## %s\n" % TAB_TITLE["COLOR_META"])
        L.append("| 输入 | 默认 (H,S,L) | 3D 作用 |\n|---|---|---|")
        for k, dft, lb in cols:
            L.append("| `%s`<br>%s | `%s` | 顶点基色；色相被色素族合法区间夹住（`engine/morph/pigment.py`） |"
                     % (k, lb, list(dft)))
            n_rows += 1
            n_stat[0] += 1
        L.append("")

    L.append("## 其它装配/调试开关（不在 tab 面板上，靠 URL / preset 传）\n")
    L.append("| 输入 | 取值 | 3D 作用 | 落点 | 适用条件 |\n|---|---|---|---|---|")
    L.append("| `flower_maturity` | 0–1 | 成熟度轴（开合/瓣长/绿色素）⇒ preset 可钉死 | "
             "`engine/flower/full.py::build_full_flower` | 总是 |")
    L.append("| `seed` | 整数 | 缺省连续量的**种子派生**（株高/成熟度等）| "
             "`engine/plant/seeded_defaults.py` | 总是 |")
    L.append("| `autotune` | `0/1/random` | 自动调参开关（关=默认不跑）| "
             "`engine/plant/autotune.py` | 总是 |")
    L.append("| `hide_internal_when_closed` | `0/1` | 闭花时隐藏雄蕊/雌蕊（郁金香这类）| "
             "`engine/flower/full.py` |")
    L.append("| `debug_parts` | `0/1` | 部位配色 debug（不改变几何）| "
             "`tools/web_preview_server.py::generate_plant_debug` |\n")

    L.append("---\n")
    L.append("## 附：怎么确认一个参数**真的**进了 3D\n")
    L.append("```bash\npython3 tools/param_exec_check.py tulip --all --required\n```\n")
    L.append("判定口径：把参数在**合法区间内**改一个值，重建，"
             "比 顶点坐标 / 顶点色 / 厚度 / 粗糙度 / 高光 五个通道，"
             "任一 `max|Δ| > 1e-12` 即为**活参数**；"
             "无变化且引擎没声明适用条件 ⇒ **死参数（必须修）**；"
             "无变化但引擎声明了条件 ⇒ **条件参数（当前组合下不适用）**。\n")

    # 统计**从成表文本反算**（避免手工计数器漂移：开关/颜色/枚举各分支记漏过）
    _body = "\n".join(L)
    _wired = _body.count("✅ 已接线")
    _dead = _body.count("未接线**（")
    _total = _wired + _dead
    L = [l if l.strip() != "__STATS_PLACEHOLDER__" else
         ("> **统计（自动）**：带状态列的可调项 **%d** 个 —— ✅ 已接线 **%d** / ⚠️ 未接线 **%d**"
          "（含 docs/109 已知缺口）。另有 8 个「开关 / 颜色」项无状态列（见文末各自小节）。"
          "未接线 = UI 有、引擎不读 ⇒ **写进 preset 不生效**。\n" % (_total, _wired, _dead))
         for l in L]
    text = "\n".join(L) + "\n"
    outp = ROOT / args.out
    if args.check:
        cur = outp.read_text(encoding="utf-8") if outp.exists() else ""
        print("需要更新" if cur != text else "已是最新")
        return 0 if cur == text else 1
    outp.write_text(text, encoding="utf-8")
    print("手册 → %s（%d 个控件）" % (args.out, n_rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
