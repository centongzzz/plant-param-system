# -*- coding: utf-8 -*-
"""跨器官几何相容（**契约 A-08**）与异速生长派生（docs/117 P0-3 / P0-4）。

为什么需要：
    每个器官单独看都"合法"，但彼此没有约束 => 叶柄比茎粗、叶宽超过叶序弧长、
    花头相对茎径过大（现实会倒伏）或过小（像一粒芝麻）。
    本模块把**器官之间的尺寸**变成派生量/夹取量（纯函数，C-09）。

植物学依据：
    · **Corner 法则**（Corner 1949）：叶片大小受小枝直径约束 —— 叶面积 ∝ 枝径^b；
    · **弹性相似 / 屈曲**（Greenhill 1881；McMahon 1973）：茎径 ∝ 株高^1.5，
      粗高比决定能否支撑花头 ⇒ 头径 ∝ 茎径（承载约束）；
    · **叶序（phyllotaxis）**：同一节上叶的周向占位 = 2πr/n，
      叶宽超过它就无法避免自遮阴；
    · 节间长度必须容纳叶柄+叶身，否则相邻叶互相穿插。
"""
from __future__ import annotations

import numpy as np

try:
    from ..flower._defaults import _d
except ImportError:                                    # pragma: no cover
    from engine.flower._defaults import _d

__all__ = ["head_radius_mm", "clamp_leaf_scale", "check_cross_organ"]


def head_radius_mm(stem_base_diameter_mm: float, preset_radius_mm: float) -> float:
    """花头半径：**由茎基径派生**并夹在生理区间内（承载约束）。

    头径 = head_stem_ratio × 茎基径，比值夹在 [min, max]；
    预设给的半径只在区间内被采纳，越界则被纠正。
    """
    lo = float(_d("plant.coef.head_stem_ratio_min"))
    hi = float(_d("plant.coef.head_stem_ratio_max"))
    d_stem = max(float(stem_base_diameter_mm), 1e-6)
    d_preset = 2.0 * max(float(preset_radius_mm), 0.0)
    if d_preset <= 1e-9:
        return 0.0
    ratio = float(np.clip(d_preset / d_stem, lo, hi))
    return 0.5 * ratio * d_stem


def clamp_leaf_scale(leaf_width_mm: float, leaf_total_mm: float,
                     arc_mm: float, internode_mm: float,
                     petiole_r_mm: float, stem_r_local_mm: float) -> float:
    """返回叶的**缩放系数**（≤1），把越界的叶缩到相容范围内。

    四条约束取最严者：
      ① 叶宽 ≤ 周向弧长 × leaf_arc_ratio_max
      ② 叶总长 ≤ 节间 × leaf_internode_ratio_max
      ③ 叶柄半径 ≤ 茎局部半径 × petiole_stem_ratio_max
    """
    k = 1.0
    wmax = float(_d("plant.coef.leaf_arc_ratio_max")) * max(float(arc_mm), 1e-9)
    if leaf_width_mm > wmax > 0:
        k = min(k, wmax / leaf_width_mm)
    lmax = float(_d("plant.coef.leaf_internode_ratio_max")) * max(float(internode_mm), 1e-9)
    if leaf_total_mm > lmax > 0:
        k = min(k, lmax / leaf_total_mm)
    rmax = float(_d("plant.coef.petiole_stem_ratio_max")) * max(float(stem_r_local_mm), 1e-9)
    if petiole_r_mm > rmax > 0:
        k = min(k, rmax / petiole_r_mm)
    return float(np.clip(k, 0.02, 1.0))


def check_cross_organ(*, petiole_r_mm, stem_r_local_mm, leaf_width_mm, arc_mm,
                      leaf_total_mm, internode_mm, head_d_mm, stem_base_d_mm,
                      branch_tip_y=None, apex_y=None, clearance_mm=0.0):
    """A-08 契约判定：返回 [(规则, 实测, 阈值, 是否通过)]。"""
    lo = float(_d("plant.coef.head_stem_ratio_min"))
    hi = float(_d("plant.coef.head_stem_ratio_max"))
    out = []
    def add(rid, val, thr, ok):
        out.append((rid, float(val), float(thr), bool(ok)))
    add("A-08-1 叶柄r ≤ 茎局部r ×0.55", petiole_r_mm,
        float(_d("plant.coef.petiole_stem_ratio_max")) * stem_r_local_mm,
        petiole_r_mm <= float(_d("plant.coef.petiole_stem_ratio_max")) * stem_r_local_mm + 1e-6)
    add("A-08-2 叶宽 ≤ 弧长 ×leaf_arc_ratio_max（数据层=1.2）", leaf_width_mm,
        float(_d("plant.coef.leaf_arc_ratio_max")) * arc_mm,
        leaf_width_mm <= float(_d("plant.coef.leaf_arc_ratio_max")) * arc_mm + 1e-6)
    add("A-08-3 叶总长 ≤ 节间 ×2.6", leaf_total_mm,
        float(_d("plant.coef.leaf_internode_ratio_max")) * internode_mm,
        leaf_total_mm <= float(_d("plant.coef.leaf_internode_ratio_max")) * internode_mm + 1e-6)
    ratio = head_d_mm / max(stem_base_d_mm, 1e-9)
    add("A-08-4 7 ≤ 头径/茎基径 ≤ 20", ratio, hi, lo - 1e-6 <= ratio <= hi + 1e-6)
    if branch_tip_y is not None and apex_y is not None:
        add("A-08-5 枝尖 ≤ 茎尖 − 净空", branch_tip_y, apex_y - clearance_mm,
            branch_tip_y <= apex_y - clearance_mm + 1e-6)
    return out


# ------------------------------------------------------------------ P3 自重静力学

def stem_sag_deg(stem_diameter_mm: float, head_diameter_mm: float,
                 height_mm: float) -> float:
    """花头重量把茎压弯的角度（悬臂梁，Greenhill/弹性相似口径）。

    M = W_head × L（力臂取株高），I = π r^4 / 4，
    曲率 θ ≈ M·L /(E·I) ⇒ 角度 = atan(...)，按数据层上限夹取。
    """
    import math
    r = max(0.5 * float(stem_diameter_mm), 1e-3)
    D = max(float(head_diameter_mm), 0.0)
    if D <= 0:
        return 0.0
    area = math.pi * (0.5 * D) ** 2                    # mm^2
    mass_g = area * float(_d("plant.coef.head_specific_mass_g_cm2")) / 100.0  # g
    w = mass_g * 9.81e-3                               # N
    L = max(float(height_mm), 1e-3)
    E = float(_d("plant.coef.stem_e_mpa"))
    I = math.pi * r ** 4 / 4.0
    theta = w * L * L / max(3.0 * E * I, 1e-9)
    return float(min(math.degrees(math.atan(theta)) * float(_d("plant.coef.stem_sag_gain")),
                     float(_d("plant.coef.stem_sag_max_deg"))))


def leaf_setpoint_deg() -> float:
    """叶片的**重力设定角 GSA**（叶面法线与竖直的设定角，度）。"""
    return float(_d("leaf.coef.gravitropic_setpoint_deg"))


# ------------------------------------------------------------------ P3-3 / P3-5

def allometry_mode() -> str:
    """`clamp`（默认，越界才纠正）或 `derive`（完全由幂律派生、忽略预设值）。"""
    return str(_d("plant.coef.allometry_mode"))


def acropetal_scale(u: float) -> float:
    """**异形叶梯度**（P3-5）：同一株上，越靠上的叶越小。

    依据：叶原基随顶端生长而渐小（heterophylly / acropetal size gradient），
    向日葵、蒲公英、菊均如此。返回顶部叶相对基部叶的尺寸比（线性插值）。
    """
    k = float(_d("leaf.coef.acropetal_size_ratio"))
    u = float(np.clip(u, 0.0, 1.0))
    return float(1.0 - (1.0 - k) * u)


def phototropic_tilt_bias(leaf_azimuth_deg: float) -> float:
    """**向光性倾角偏置**（P3-3）：叶朝向光源的一侧更平展，背光侧更下倾。

    返回度（叠加到 tilt）。依据：叶片的向光性（phototropism）与
    避荫反应（shade avoidance, phytochrome 介导）。
    """
    import math
    az_l = math.radians(float(leaf_azimuth_deg))
    az_s = math.radians(float(_d("plant.light.direction_azimuth_deg")))
    gain = float(_d("plant.coef.phototropic_azimuth_gain"))
    # 光照方向与叶方位夹角余弦：+1 = 正对光，-1 = 背光
    bias_max = float(_d('plant.coef.phototropic_bias_max_deg'))
    return float(gain * bias_max * math.cos(az_l - az_s))


def light_vector():
    """光源单位向量（P3-3）：方位角 + 仰角。"""
    import math
    az = math.radians(float(_d("plant.light.direction_azimuth_deg")))
    el = math.radians(float(_d("plant.light.direction_elevation_deg")))
    return np.array([math.cos(el) * math.sin(az), math.sin(el),
                     math.cos(el) * math.cos(az)])
