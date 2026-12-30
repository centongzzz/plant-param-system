# -*- coding: utf-8 -*-
"""生长场 → 形态（纯 numpy，不依赖 Blender）。

**数据流（docs/87）**：
    sources
      → auxin 场
      → 生长张量 F = diag(G_pd, G_ml)
      → 轮廓 / 厚度 / 层间差
      → 脉格局 / 刚度场
      → 曲率 κ = 6Δε/t
      → 屈曲波纹 (a, w)
      → 最终中面 z(u,v)

所有"效果参数"都不在这里 —— 它们由上述链条**算出**。
"""
from __future__ import annotations

import numpy as np

from .sources import Sources, _d
from .shape_curve import parse_curve, parse_curve_slopes, eval_curve

__all__ = ["FieldSet", "build_fields"]


# ============================================================
# 端部抑制前沿（决定先端/基部形态）
# ============================================================

def _apex_arrest(v, shape, L, indent):
    """先端边缘分生组织活性 ∈[0,1]，v=1 为先端。"""
    t = np.clip((1.0 - v) / max(L, 1e-4), 0.0, 1.0)     # 0=先端, 1=前沿起点
    a = np.ones_like(v)

    if shape in ("obtuse", "rounded"):
        # 椭圆式抑制 → 钝圆端（宽度保持到接近顶端才快速收口）
        a = np.sqrt(np.clip(1.0 - (1.0 - t) ** 2, 0.0, 1.0))
        if shape == "output" if False else shape == "rounded":
            a = np.clip(1.0 - (1.0 - t) ** 1.6, 0.0, 1.0) ** 0.5
    elif shape == "acute":
        a = np.clip(t, 0.0, 1.0)
    elif shape == "acuminate":
        a = np.clip(t, 0.0, 1.0) ** 1.8
    elif shape == "caudate":
        a = np.clip(t, 0.0, 1.0) ** 2.6
        a = np.maximum(a, float(_d("morph.coef.apex_tip_min_ratio")))
    elif shape == "cuspidate":
        a = np.clip(t, 0.0, 1.0) ** 0.45
    elif shape == "mucronate":
        a = np.clip(1.0 - (1.0 - t) ** 6, 0.0, 1.0)
    elif shape in ("emarginate", "retuse", "obcordate"):
        depth = _d("morph.coef.apex_notch_depth")[shape]
        a = np.clip(1.0 - (1.0 - t) ** 2, 0.0, 1.0)
        # 凹陷在 pigment/几何层用 u 相关处理；这里标记一个近顶端衰减
        a = a * (1.0 - depth * np.clip((v - (1.0 - L)) / max(L, 1e-4), 0.0, 1.0) ** 2)
    elif shape == "truncate":
        a = np.where(v < 0.975, 1.0, np.clip((1.0 - v) / 0.025, 0.0, 1.0))
    elif shape in ("tridentate", "bifid", "fimbriate", "erose"):
        # 齿/裂先端：v 方向差异化剖面（旧实现 4 值同形，全部退化为圆端）
        _d_teeth = _d("morph.coef.apex_teeth_depth")
        base = np.clip(1.0 - (1.0 - t) ** 2, 0.0, 1.0)
        z = np.clip(t, 0.0, 1.0)                    # 0=先端 → 1=前沿起点
        if shape == "bifid":
            cut = np.clip(1.0 - z, 0.0, 1.0) ** 1.2  # 深 V 裂
            a = base * (1.0 - float(_d_teeth["bifid"]) *
                        float(_d("morph.coef.apex_bifid_cut_gain")) * cut)
        elif shape == "tridentate":
            cut = np.clip(1.0 - z, 0.0, 1.0) ** 2.0
            a = base * (1.0 - float(_d_teeth["tridentate"]) *
                        float(_d("morph.coef.apex_tridentate_cut_gain")) * cut)
        elif shape == "fimbriate":
            cfg = _d("morph.coef.apex_fimbriate_shape")
            cut = np.clip(1.0 - z, 0.0, 1.0)
            a = base * (1.0 - float(_d_teeth["fimbriate"]) *
                        (float(cfg["base"]) + float(cfg["amp"]) *
                         np.cos(z * float(cfg["freq"]) * np.pi)))
        else:  # erose：不规则啮蚀
            cfg = _d("morph.coef.apex_erose_shape")
            a = base * (1.0 - float(_d_teeth["erose"]) *
                        (float(cfg["base"]) + float(cfg["amp"]) *
                         np.sin(z * float(cfg["freq"]) * np.pi)))
    else:
        a = np.clip(1.0 - (1.0 - t) ** 2, 0.0, 1.0)

    if indent > 0:
        a = a * (1.0 - indent * np.clip((v - (1.0 - 2.0 * L)) / max(2.0 * L, 1e-4), 0.0, 1.0))
    return np.clip(a, 0.0, 1.0)


def _base_arrest(v, shape, floor=0.0):
    """基部边缘分生组织活性 ∈[0,1]，v=0 为基部。

    floor = 基部宽度下限（/最大宽）。萼片是叶状器官，基部着生在花托上，
    必须有实际宽度才"有支撑"；纯生长模型在 v=0 处必然收到 0。

    用 `a*(1-floor)+floor` 抬底而不是直接 clamp —— 这样**形状差异仍然保留**，
    只是整体抬高（正交于 shape 曲线）。
    """
    a = _base_arrest_raw(v, shape)
    fl = float(np.clip(floor, 0.0, 0.95))
    if fl <= 1e-6:
        return a
    return a * (1.0 - fl) + fl


def _base_arrest_raw(v, shape):
    """纯形状曲线（不含支撑下限）。v=0 基部 → 1 先端。"""
    if shape == "cuneate":
        return np.clip(v / 0.45, 0.0, 1.0)
    if shape == "rounded":
        return np.sqrt(np.clip(v / 0.22, 0.0, 1.0))
    if shape == "attenuate":
        a = np.clip((v / 0.60) ** 1.4, 0.0, 1.0)
        return _base_floor(a, v)
    if shape == "acuminate":
        a = np.clip((v / 0.55) ** 1.6, 0.0, 1.0)
        return _base_floor(a, v)
    if shape == "clawed":
        # 具爪：爪段**细但有宽**（不是零宽线）；爪长数据层 claw_start
        claw = float(_d("morph.coef.claw_start"))
        a = np.clip((v - claw) / 0.30, 0.0, 1.0)
        _min = float(_d("morph.coef.claw_min_width_ratio"))
        a = np.maximum(a, _min * np.clip(v / 0.02, 0.0, 1.0))
        return a
    if shape == "truncate":
        return np.where(v > 0.02, 1.0, np.clip(v / 0.02, 0.0, 1.0))
    if shape == "cordate":
        return np.clip((v / 0.28) ** 0.55, 0.0, 1.0)
    if shape == "auriculate":
        # 耳状：基部先窄后向外鼓出耳状叶基
        a = np.clip(v / 0.34, 0.0, 1.0)
        a = a * (1.0 + 0.30 * np.exp(-((v - 0.22) / 0.09) ** 2))
        return np.clip(a, 0.0, 1.0)
    if shape == "hastate":
        # 戟形：基部延迟展开（先窄后抽长）
        return _base_floor(np.clip((v / 0.42) ** 1.6, 0.0, 1.0), v)
    if shape == "sagittate":
        # 箭形：比 cordate 更缓的线性展开
        return np.clip((v / 0.40) ** 1.05, 0.0, 1.0)
    if shape == "oblique":
        return np.clip(v / 0.40, 0.0, 1.0)
    if shape == "peltate":
        return np.clip((v / 0.18) ** 0.5, 0.0, 1.0)
    if shape == "cucullate":
        return np.clip((v / 0.25) ** 0.7, 0.0, 1.0)
    return np.clip(v / 0.35, 0.0, 1.0)


def _base_floor(a, v):
    """细微基部宽度下限（防止零面积面；v=0 仍为着生点）。"""
    _min = float(_d("morph.coef.base_min_width_ratio"))
    if _min <= 0.0:
        return a
    return np.maximum(a, _min * np.clip(v / 0.02, 0.0, 1.0))


# ============================================================
# 场容器
# ============================================================

class FieldSet:
    """所有中间场。全部按 (nv, nu) 网格，v=0 基部 → 1 先端。"""

    def __init__(self, V, U):
        self.V = V
        self.U = U
        self.auxin = None
        self.G_ml = None
        self.G_pd = None
        self.half = None          # 半宽（mm），左
        self.half_r = None        # 半宽（mm），右
        self.thickness = None     # mm
        self.vein = None          # 0..1
        self.stiffness = None     # 相对值
        self.kappa_t = None       # 横向曲率 1/mm
        self.kappa_l = None       # 纵向曲率 1/mm
        self.kappa_lat = None     # 横向（沿宽）曲率 1/mm —— z 随 x 变化
        self.z = None             # 中面 z（mm）
        self.excess = None        # 边缘多余长度（归一）
        self.edge_ripple = None   # 边缘多余长度 → 面外波皱振幅（0..1）
        self.edge_wave_mm = None  # 波皱波长 mm
        self.wavelength = None    # mm
        self.state = {}


def build_fields(s: Sources, nv: int = None, nu: int = None) -> FieldSet:
    """按植物学顺序计算全部场。"""
    nv = int(nv) if nv else s.nv
    nu = int(nu) if nu else s.nu
    v = np.linspace(0.0, 1.0, nv)
    u = np.linspace(-1.0, 1.0, nu)
    V, U = np.meshgrid(v, u, indexing="ij")
    f = FieldSet(V, U)

    # ---------- ① 生长素场（沿长轴高斯峰 + 边缘增强）----------
    peak, sig = s.auxin_peak_pos, s.auxin_spread
    aux_v = np.exp(-((v - peak) ** 2) / (2.0 * sig ** 2))
    aux_v = aux_v / max(aux_v.max(), 1e-9)
    # 边缘分生组织：|u| 越靠边活性越高
    edge_w = np.abs(u) ** float(getattr(s, "edge_weight_exponent", 1.6))
    f.auxin = aux_v[:, None] * (1.0 + s.margin_activity * edge_w[None, :])

    # ---------- ② 端部抑制 → 边缘活性 ----------
    ap = _apex_arrest(v, s.apex_arrest_shape, s.apex_arrest_length, s.arrest_indent)
    bs = _base_arrest(v, s.base_arrest_shape,
                      getattr(s, "base_arrest_width", 0.0))
    arrest = ap * bs

    # ---------- ③ 生长张量 ----------
    # 横向生长（边缘活性由 auxin 的 edge 项体现）
    # ⚠ 2026-11-09：`edge_weight_exponent` 不能在这里接 —— G_ml 只是「归一化后的
    #   中间量」，下游并未把它当形状驱动（GAP-GEO-EDGEWEIGHT-001）。硬接会改变
    #   所有花瓣几何 ⇒ 保持原样，等形态决策。
    f.G_ml = aux_v * arrest
    # ---------- ③b 边缘弧长加权（edge_weight_exponent）----------
    #   植物学：边缘分生组织活性 > 中央 ⇒ 边缘"更长"，平面装不下 ⇒ 卷边/波皱/裙边。
    #   m = 权重指数：小 ⇒ 宽而缓的隆起；大 ⇒ 只在最外缘起皱（细密荷叶边）。
    #   margin_activity=0 ⇒ edge_boost 恒 0 ⇒ 几何逐位不变。
    _m = float(getattr(s, "edge_weight_exponent", 1.6))
    _extra = float(s.margin_activity) * float(_d("morph.coef.edge_growth_gain"))
    # 振幅：|u|^m 越靠边越集中；m 大 ⇒ 只在最外缘起皱
    f.edge_ripple = _extra * (np.abs(U) ** _m)
    # 波长：m 大 ⇒ 波更短更密（m=1.6 约 L/3.6，m=10 约 L/12）
    #   波长下限 = 6 个轴向采样点（波密于网格会挤出退化面 ⇒ 拓扑变化）
    _wl = max(s.length_mm / (2.0 + _m), 0.5, 6.0 * s.length_mm / max(int(nv), 1))
    f.edge_wave_mm = np.full_like(v, _wl)
    f.G_pd = aux_v * s.growth_anisotropy          # 纵向生长
    gmax = max(f.G_ml.max(), 1e-9)

    # ---------- ④ 轮廓（mm）：形状 = 生长积分结果 ----------
    # 半宽 ∝ G_ml 归一化；长宽比由各向异性控制
    base_half = 0.5 * s.length_mm / max(s.growth_anisotropy, 1e-6)
    half_c = base_half * (f.G_ml / gmax)

    # 左右不对称（两侧边缘分生组织活性不等）
    bias = s.lateral_growth_bias
    f.half = half_c * (1.0 + 0.5 * bias)
    f.half_r = half_c * (1.0 - 0.5 * bias)

    # ---------- ⑤ 厚度场 t(u,v) ----------
    n_t = float(_d("morph.coef.thickness_u_exponent"))
    t_core = (1.0 - np.abs(U) ** n_t)
    tip_k = s.thickness_tip_ratio
    t_v = tip_k + (1.0 - tip_k) * (1.0 - V)
    f.thickness = s.thickness_center_mm * np.clip(t_core, 1e-3, 1.0) * t_v
    f.thickness = np.maximum(f.thickness, s.thickness_center_mm * 0.03)   # 结构常数：厚度下限（避免零厚度导致后续除零）

    # ---------- ⑥ 脉格局（参数空间，跟随轮廓）----------
    f.vein = _vein_field(s, V, U)

    # 叶脉**不再参与 3D 几何**（改由 UV 贴图表达，见 vein_texture.py）
    # 仅保留力学意义：脉处刚度高，抑制屈曲波纹（这是物理必然，不影响外形轮廓）
    f.stiffness = 1.0 + (s.lignin_ratio - 1.0) * f.vein

    # ---------- ⑦ 曲率 κ = 6Δε·C_mat / t_ref ----------
    # 双金属片公式 κ=6Δε/t 中的 t 必须是**片材总厚度**，
    # 不能代入局部厚度（边缘 t→0 会让 κ 发散到 1e2/mm，物理上不可能）。
    # C_mat 是软组织的力学顺应因子：细胞伸长差大部分被细胞壁松弛吸收，
    # 只有小部分转成弹性曲率（薄壁组织 C_mat ≈ 0.05）。
    d_eps = s.polarity_ad_ab * float(_d("morph.coef.polarity_strain_gain"))
    d_eps_l = s.longitudinal_growth_bias * float(_d("morph.coef.longitudinal_strain_gain"))
    C_mat = 0.05
    t_ref = max(s.thickness_center_mm, 1e-4)
    f.kappa_t = np.clip(6.0 * d_eps * C_mat / t_ref, 0.0, 2.0)
    f.kappa_l = np.clip(6.0 * d_eps_l * C_mat / t_ref, -2.0, 2.0)
    # 左右生长差 → **横向（沿宽）弯折**：像一张纸横向对折 —— z 随 x 变化。
    # 与 `kappa_l`（纵向生长差 → 沿长的弓形/反折）是**同一张纸的两个正交弯折模式**：
    #   · 纵向弯曲：曲率轴垂直于长轴 → z 随 y 变（沿长卷/拱）
    #   · 横向弯曲：曲率轴平行于长轴 → z 随 x 变（横向兜/卷）
    # ⚠ 此前 `lateral_growth_bias` 只写进 `half`/`half_r`（左右半宽），
    #   而 `build.py` 里 `half_c = 0.5*(half + half_r)` 把左右差异**平均掉了**，
    #   所以它在几何上**完全不起作用**（Web 端表现为"滑杆拖了没反应"）。
    #   （第一版实现曾做成"尖端侧移 = 歪向一边"，方向错了：用户要的是**形态自身
    #     的弯折**，不是歪。）
    d_eps_lat = s.lateral_growth_bias * float(_d("morph.coef.lateral_strain_gain"))
    # **左右生长差的弯折强度放大**（数据层 lateral_bend_gain）
    # 曲率上限也提到数据层（lateral_kappa_max），让用户自己定义弯曲程度
    _lg = float(_d("morph.coef.lateral_bend_gain"))
    _kmax = float(_d("morph.coef.lateral_kappa_max"))
    f.kappa_lat = np.clip(_lg * 6.0 * d_eps_lat * C_mat / t_ref, -_kmax, _kmax)

    # ---------- ⑧ 屈曲：边缘多余长度 → 波长/振幅 ----------
    # 边缘累积多余长度 → 应变 ε = ΔL / L（**不归一化到 1**，
    # 否则 margin_activity 会被约掉，振幅就不再受它控制）
    dhalf = np.gradient(half_c, v, edge_order=1)
    ds_edge = np.sqrt((np.diff(v) * s.length_mm) ** 2 + np.diff(half_c) ** 2)
    arc_len = np.concatenate([[0.0], np.cumsum(ds_edge)])
    # dhalf 是 d(半宽)/dv（mm 每单位 v）；除以瓣长得到无量纲斜率
    excess_rate = s.margin_activity * np.sqrt(
        1.0 + (dhalf / max(s.length_mm, 1e-9)) ** 2)
    exc_raw = np.concatenate([[0.0], np.cumsum(excess_rate[:-1] * np.diff(v))])
    # 应变：多余长度 / 当前边缘长度
    f.excess = exc_raw / np.maximum(arc_len / max(arc_len[-1], 1e-9), 1e-6)
    f.excess = np.clip(f.excess, 0.0, 0.8)

    # 波长 ∝ 厚度（w ∝ sqrt(B/S), B∝t³, S∝t → w∝t）
    t_typ = np.maximum(np.mean(f.thickness, axis=1), 1e-4)
    wl = np.clip(t_typ * 18.0, s.length_mm * 0.06, s.length_mm * 0.30)
    f.wavelength = wl

    # 振幅 a = C·w·ε
    amp = float(_d("morph.coef.buckle_amplitude_gain")) * wl * f.excess
    amp = np.minimum(amp, s.length_mm * float(_d("morph.coef.buckle_amplitude_max_ratio")))

    # ---------- ⑨ 中面 z ----------
    X = U * half_c[:, None]
    Y = V * s.length_mm

    # 横向曲率（杯状）：z = ½κx²
    z_cup = 0.5 * f.kappa_t * (X ** 2)
    # ---------- 纵向弯折（弓形/反折）：**变曲率**，峰值位置可调 ----------
    # `longitudinal_bend_pos`：0=基部曲率最大，0.5=均匀（圆弧），1=先端最大。
    #   曲率分布 w(v)：两端线性过渡，p=0.5 时恒为 1（= 原来的圆弧，零回归）。
    #
    # 用**梁弯曲**积分出位移与轴线（弧长守恒 ⇒ 只卷曲、**不拉伸**）：
    #   θ(s) = ∫κ ds（切角）→ z = ∫sinθ ds，y = ∫cosθ ds
    # 且**基部完全固定**：z(0)=0、θ(0)=0、y(0)=0 ⇒ 着生点不漂移。
    _pb = float(np.clip(getattr(s, "longitudinal_bend_pos", 0.5), 0.0, 1.0))
    _vax = V[:, 0]
    _w = (1.0 - _pb) * (1.0 - _vax) + _pb * _vax          # 线性过渡的曲率分布
    # ⚠ 归一必须按**均值**（∫w dv ≡ 1），不能按最大值：
    #   按最大值归一时，总曲率 ∫κ ds 随峰位 p 变化 —— p=0.5 时 w≡1，
    #   p=0/1 时 ∫w dv 只有 0.5 → **总转角减半，弯曲程度被砍掉一半**
    #   （2026-11-03 振东反馈：「我无法让花瓣变得很弯了，你把弯曲程度降低很多」）。
    #   按均值归一 ⇒ **总曲率与峰位无关**：峰位只改"最弯的地方在哪"，
    #   不改"弯多少"。
    _wmean = float(np.mean(_w)) if abs(np.mean(_w)) > 1e-9 else 1.0
    _w = _w / _wmean
    # ---------- 纵向弯折：**只用滑杆模式**（纵向生长差 + 弯折峰位）----------
    # ⚠ 2026-11-06 振东：「去掉曲线逻辑，还原纵向生长差和左右生长差」。
    #   原先的"自定义曲线模式"（longitudinal_curve 取代滑杆）已**移除**：
    #   它把滑杆判成"不适用"（曲线模式优先级），并且曲线的基部段会形成折角
    #   （郁金香：v∈[0,0.0615] 从 0 掉到 −0.708 ⇒ 基部 ~70° 转角）。
    # 现在：纵向形状 = **纵向生长差**（kappa_l × 曲率分布 w(v)，梁弯曲积分）
    #   ⇒ **基部完全固定**（z(0)=0、θ(0)=0 ⇒ 切线水平 ⇒ 花瓣平放插进花托）。
    _kv = f.kappa_l * _w                                # 逐行曲率 1/mm
    _ds = np.diff(_vax) * s.length_mm                   # 每行弧长
    _th = np.concatenate([[0.0], np.cumsum(0.5 * (_kv[:-1] + _kv[1:]) * _ds)])
    z_long = np.concatenate([[0.0], np.cumsum(
        0.5 * (np.sin(_th[:-1]) + np.sin(_th[1:])) * _ds)])[:, None]

    # 横向弯折（左右生长差）**不在这里做**：高度场 z=f(x) 会把平截面变成
    # 抛物线，截面**弧长变长 = 材料被拉伸**（用户：「不应该让花瓣拉伸，只是卷曲」）。
    # 改为在 `build_petal_mesh` 里做**圆弧弯**（给切线加曲率后重新积分，
    # 弧长严格守恒）。这里只保留曲率 κlat。

    # 屈曲波纹：沿边缘弧长的正弦，向内的指数衰减
    s_edge = np.concatenate([[0.0], np.cumsum(np.sqrt(
        np.diff(v * s.length_mm) ** 2 + np.diff(half_c) ** 2))])
    phase = 2.0 * np.pi * s_edge / np.maximum(wl, 1e-6)
    # 衰减深度 λ：波只在边缘带（厚处衰减更快 → λ 更小）
    lam = np.clip(0.05 + 0.10 * (t_typ / max(s.thickness_center_mm, 1e-6)), 0.04, 0.16)
    decay = np.exp(-(1.0 - np.abs(U)) / lam[:, None])
    # 脉处抑制波纹（刚性肋的力学效应；不是几何脉凸起）
    ripple = amp[:, None] * np.sin(phase)[:, None] * decay * (
        1.0 - float(_d("morph.coef.vein_ripple_suppress")) * f.vein)

    # ---------- 瓣中线纵沟（midrib channel）----------
    # 植物学：瓣中线是主维管束（中脉）所在，两侧叶肉隆起 → 中央形成纵向凹槽。
    # 基部中脉最粗 → 沟最深；向上维管束变细 → 沟渐浅。
    # ⚠ 这里必须用 `V`（网格形状），**不能用 `f.z`** —— 此刻 `f.z` 还是 None
    #（字段类里初始化为 None），`np.zeros_like(None)` 会得到 **object 数组**，
    # 后面 `f.z = z_cup + ... + z_mid` 就全程变成 object，最后在
    # `build_petal_mesh` 的 `_resample` 里报
    # "Cannot cast array data from dtype('O')"。
    # 只有当 `midrib_groove_ratio > 0` 时下面会把它覆盖成数值数组，才侥幸不炸 ——
    # 所以「中脉凹槽 = 0」这个**合法取值**会直接崩溃（2026-11-03 做郁金香时暴露）。
    z_mid = np.zeros_like(V)
    f.midrib = np.zeros_like(V)
    g_mid = float(s.midrib_groove_ratio) * float(s.thickness_center_mm)
    if g_mid > 0:
        w_mid = max(float(s.midrib_groove_width), 1e-3)
        prof_u = np.exp(-(U / w_mid) ** 2)                  # 横向高斯剖面
        # 纵向：基部 1.0 → 先端 ~0.12（不是 0，中脉仍存）
        prof_v = 0.12 + 0.88 * np.power(np.clip(1.0 - V, 0.0, 1.0), 1.35)
        z_mid = -g_mid * prof_u * prof_v
        f.midrib = prof_u * prof_v        # 中脉区域掩膜（0..1），供着色使用

    # ---------- 脉沟：**向内凹**（z 减小），替代旧的凸脊 ----------
    # 植物学：维管束位于表皮之下，其两侧叶肉隆起 → 脉处形成浅沟。
    # 沟深与局部厚度成正比（薄处沟浅、厚处沟深）。
    groove_depth = s.vein_groove_ratio * s.thickness_center_mm
    if groove_depth <= 0.0:
        z_groove = np.zeros_like(z_cup)
    else:
        groove = np.power(f.vein, float(_d("morph.coef.vein_groove_exponent")))
        edge_fade = np.clip((1.0 - np.abs(U)) / 0.10, 0.0, 1.0)
        groove = groove * edge_fade
        z_groove = -groove * groove_depth * (
            float(_d("morph.coef.vein_groove_depth_base"))
            + float(_d("morph.coef.vein_groove_depth_gain"))
            * (f.thickness / max(s.thickness_center_mm, 1e-6)))

    f.z_long = z_long + np.zeros_like(z_cup)   # 纵向弓形分量（卷曲启用时由 build 抑制）
    f.z = z_cup + z_long + ripple + z_groove + z_mid
    if getattr(f, "base_tilt_deg", None) is None:
        f.base_tilt_deg = 0.0

    # 扭转（螺旋生长）
    if abs(s.twist_gradient) > 1e-9:
        ang = s.twist_gradient * np.pi * 0.5 * V
        Xr = X * np.cos(ang) - f.z * np.sin(ang)
        f.z = X * np.sin(ang) + f.z * np.cos(ang)
        X = Xr

    # ---------- ⑩ 端部齿/裂（几何级）----------
    # 保存扭转后的实际横坐标，供网格/低模装配套用同一几何。
    # 仅扭转 f.z 而丢弃 X 会让截面角饱和，且左右点不再构成真实旋转。
    f.x = X
    f.z = f.z + _apex_teeth(s, V, U, half_c)

    f.state = {
        "gmax": float(gmax),
        "t_mean_mm": float(np.mean(f.thickness)),
        "kappa_t_max": float(np.max(np.abs(f.kappa_t))),
        "wavelength_mm": float(np.mean(wl)),
        "amp_max_mm": float(np.max(amp)),
        "vein_cov": float((f.vein > 0.4).mean()),
        "groove_depth_mm": float(groove_depth),
        "midrib_depth_mm": float(g_mid),
    }
    return f


def _vein_field(s: Sources, V, U):
    """脉场：由**分支树**光栅化得到（连续曲线，无断裂）。

    与 vein_texture.build_vein_tree 共用同一棵树，保证
    几何脉与贴图脉（若以后需要）形态一致。
    """
    # 叶脉完全关闭时跳过整个光栅化（显著提速）
    if float(s.vein_groove_ratio) <= 0.0 and float(s.vein_color_delta) <= 0.0:
        return np.zeros_like(V)

    from .vein_texture import build_vein_tree, rasterize_veins

    tree = build_vein_tree(s)
    # **直接在网格分辨率上光栅化**（不经中间贴图，避免采样丢宽度）
    # 注意：rasterize_veins 的行 0 = v=1（先端），本网格的行 0 = v=0（基部）
    # → 必须翻转，否则叶脉上下颠倒
    # ⚠ 必须按**传入的场网格**（U/V 的形状）光栅化，不能用 `s.nu/s.nv`。
    # `s.nu/s.nv` 是**花瓣目标网格**分辨率（如 64×48），而本函数据以计算的
    # V/U 是**场分辨率**（`build_petal_mesh` 默认 field_nu=400 × field_nv=600）。
    # 两者不等时下面的 `np.maximum(vein, net*...)` 会广播失败 —— 这个潜伏 bug
    # 只在「脉没被完全关闭」（vein_groove_ratio>0 或 vein_color_delta>0）时触发，
    # 2026-11-03 做郁金香（要弱中脉+淡脉）时才暴露。
    vein = rasterize_veins(tree, int(U.shape[1]), H=int(V.shape[0]))[::-1, :]

    # 网脉：脉之间的细网
    if s.vein_density > 0:
        fa = float(_d("morph.coef.reticulum_freq_a"))
        fb = float(_d("morph.coef.reticulum_freq_b"))
        net = (np.abs(np.sin((V * fa + U * fb) * np.pi)) *
               np.abs(np.sin((V * fb - U * fa) * np.pi)))
        net = np.clip(net - 0.55, 0.0, 1.0) / 0.45
        gap = np.clip((1.0 - vein) * 1.5 - 0.35, 0.0, 1.0)
        vein = np.maximum(vein, net * s.vein_density * float(_d("morph.coef.reticulum_strength")) * gap)

    # 底部实、上方浅（与贴图同一策略）
    fade = np.clip(1.0 - 0.55 * np.power(np.clip(V, 0.0, 1.0), 1.2), 0.35, 1.0)
    return np.clip(vein * fade, 0.0, 1.0)


def _apex_teeth(s: Sources, V, U, half_c):
    """先端齿/裂（tridentate/bifid/fimbriate/erose）——参数空间的横向周期调制。"""
    shape = s.apex_arrest_shape
    tooth_depth = _d("morph.coef.apex_teeth_depth")
    conf = {"tridentate": (3, tooth_depth["tridentate"]),
            "bifid": (2, tooth_depth["bifid"]),
            "fimbriate": (9, tooth_depth["fimbriate"]),
            "erose": (7, tooth_depth["erose"])}
    if shape not in conf:
        return np.zeros_like(V)
    n, depth = conf[shape]
    zone = np.clip((V - (1.0 - s.apex_arrest_length)) / max(s.apex_arrest_length, 1e-4), 0.0, 1.0)
    wave = 0.5 + 0.5 * np.cos(U * np.pi * n)
    return -(depth * s.length_mm * float(_d("morph.coef.apex_teeth_depth_ratio"))) * zone * wave
