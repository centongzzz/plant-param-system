# -*- coding: utf-8 -*-
"""顶点着色：由源参数派生每顶点颜色与表面参数。

**无贴图** —— 一切落在顶点上。

数据流（docs/88 §5）：
    pigment_class（化学类别，约束色相范围）
    + pigment_pattern（组织特异性分布）
    + pigment_concentration（浓度 → 饱和度）
    + throat_color（喉部/蜜导异色）
    + ad_ab_color_ratio（正反面色差）
    + vein_color_delta（脉色）
    → C_albedo

    thickness → a_trans（薄处透光强，与几何自动耦合）
    cuticle_waxiness → a_rough / a_spec
    polarity_ad_ab + sheen_distribution → a_sheen
"""
from __future__ import annotations

import numpy as np

from .sources import Sources, MIDRIB_PIGMENTS, _d
from .fields import FieldSet

__all__ = ["build_vertex_shading"]


# 色素类别 → 允许色相区间（度）
# 色素类别 → 允许色相区间（可**跨零度**，如花青素 250°→360°→20°）
#   花青素苷元：pelargonidin 橙红(~15°) / cyanidin 洋红(~335°) / delphinidin 蓝紫(~265°)
PIGMENT_HUE = {
    "anthocyanin": (250.0, 380.0),   # 250→360→20（跨零度）
    "carotenoid": (18.0, 62.0),
    "flavonoid": (28.0, 78.0),
    "betalain": (315.0, 375.0),      # 跨零度
    "chlorophyll": (88.0, 152.0),
    "achromatic": (0.0, 360.0),
}


def _circ_dist(a, b):
    d = abs((float(a) - float(b)) % 360.0)
    return min(d, 360.0 - d)


def _in_hue_range(h, lo, hi):
    """色相 h 是否落在 **[lo, hi] 弧**内（hi > 360 ⇒ 跨零度的弧，如 250→380）。

    ⚠ 旧实现按普通区间比较 ⇒ 花青素弧 (250, 380) 里的猩红 352 被判"越界"
      ⇒ 就近吸附到端点 20 ⇒ 花瓣变橙红（2026-11-05 振东：石榴花不红）。
    """
    h = float(h) % 360.0
    lo = float(lo)
    hi = float(hi)
    if hi > 360.0:
        return (lo <= h < 360.0) or (h <= (hi - 360.0))
    return lo <= h <= hi


def _hue_arc_ends(lo, hi):
    """跨零度弧的两个端点（度）。"""
    lo = float(lo) % 360.0
    hi = float(hi) % 360.0
    return lo, hi




def hsl_to_rgb(h, s, l):
    """HSL(度, 0-1, 0-1) → sRGB 0-1（支持数组）。"""
    h = np.asarray(h, dtype=np.float64) % 360.0
    s = np.clip(np.asarray(s, dtype=np.float64), 0.0, 1.0)
    l = np.clip(np.asarray(l, dtype=np.float64), 0.0, 1.0)
    c = (1.0 - np.abs(2.0 * l - 1.0)) * s
    hp = h / 60.0                                   # 结构常数：HSL 每 60° 一个扇区（单位换算）
    x = c * (1.0 - np.abs(hp % 2.0 - 1.0))
    z = np.zeros_like(hp)
    one = np.ones_like(hp)
    r = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, True],
                  [c, x, z, z, x, c], default=c)
    g = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, True],
                  [x, c, c, x, z, z], default=z)
    b = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, True],
                  [z, z, x, c, c, x], default=x)
    m = l - c / 2.0
    return np.stack([r + m, g + m, b + m], axis=-1)


def srgb_to_linear(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


# 中脉色素类型 → (色相, 饱和度, 明度) 偏移规则
# 依据：色素化学决定可及色相（B 环羟化 / 液泡 pH / 共色作用）
def _midrib_target_hsl(s: Sources, h_base: float):
    """按中脉色素类型推出目标 HSL（植物学依据见 docs/91）。"""
    kind = s.midrib_pigment
    if kind == "anthocyanin_vein":
        # VENOSA 类 MYB：脉部花青素富集 → 更饱和、更暗，色相随主色
        lo, hi = PIGMENT_HUE["anthocyanin"]
        if _in_hue_range(h_base, lo, hi):
            h = h_base % 360.0
        else:
            h = lo % 360.0
        sl = _d("morph.coef.midrib_anthocyanin_sl")
        return (h, float(sl[0]), float(sl[1]))
    if kind == "carotenoid_guide":
        # 类胡萝卜素型蜜导 → 黄/橙（20–60°）
        hh, ss, ll = _d("morph.coef.midrib_carotenoid_hsl")
        return (float(hh), float(ss), float(ll))
    if kind == "chlorophyll_retained":
        # 叶绿体保留 → 绿（90–150°）
        hh, ss, ll = _d("morph.coef.midrib_chlorophyll_hsl")
        return (float(hh), float(ss), float(ll))
    if kind == "depigmented":
        # 色素合成受抑制 → 近白
        sl = _d("morph.coef.midrib_depigmented_sl")
        return (h_base, float(sl[0]), float(sl[1]))
    return None


def _depig_front(s: Sources, V, U, half_mm=None, length_mm=None):
    """基部去色素区的**前沿形状**（不是水平线）。

    **植物学依据**：
      花瓣基部的白色/淡色区（throat）不是一条水平分界，而是
      ① 成熟信号与色素前体**自基部向先端扩散**，前沿近似**椭圆等值线**
         —— 必须在**物理坐标(mm)**里算，因为参数 u 恒为 ±1 但物理宽度在变
      ② 沿**中脉/维管束**方向前沿推进更远（维管组织成熟早）→ 中央 V 形上凸
      ③ 前沿有**过渡带**（细胞成熟不同步）
      ④ 轻微生物不规则（组织生长噪声）

    返回 0..1（1 = 完全去色素）。
    """
    L = float(length_mm) if length_mm else float(s.length_mm)
    # 物理坐标
    if half_mm is not None:
        x = U * np.asarray(half_mm, dtype=np.float64)[:, None] if np.ndim(half_mm) == 1 else U * half_mm
    else:
        # 兜底：按长宽比反推近似半宽
        x = U * (0.5 * L / max(s.growth_anisotropy, 0.6))   # 结构常数：各向异性下限夹取
    y = V * L

    # ---- ① 椭圆半轴（mm）----
    a_y = float(np.clip(getattr(s, "throat_radius", 0.26), 0.05, 0.70)) * L
    a_y = max(a_y, float(_d("morph.coef.throat_radius_min_ratio")) * L)
    a_x = a_y * 0.55 * float(np.clip(s.growth_anisotropy, 0.6, 3.0))

    # ---- ② 中脉延长：|u| 越小前沿越高（V 形）----
    w_mid = float(np.clip(getattr(s, "midrib_groove_width", 0.06) * 3.2, 0.08, 0.55))
    mid_ext = 1.0 + 0.50 * np.exp(-(U / w_mid) ** 2)

    # ---- ③ 椭圆归一化距离 ----
    d = np.sqrt((x / max(a_x, 1e-6)) ** 2 + (y / (a_y * mid_ext)) ** 2)

    # ---- ④ 过渡带：由细胞成熟同步程度决定锐度 ----
    #      sharp    几乎同步 → 锐利边界
    #      soft     中等不同步
    #      graded   高度不同步 → 长渐变
    #      diffused 弥散
    _soft_vals = _d("morph.coef.throat_softness")
    SOFT = dict(zip(("sharp", "soft", "graded", "diffused"), _soft_vals))
    sharp = getattr(s, "throat_sharpness", "soft")
    soft = float(SOFT.get(sharp, _soft_vals[1]))

    # 前沿**径向位移**（不是数值乘法）——这样不规则才真正改变边界位置
    d = d * (1.0 + _front_wobble(s, x, y, a_x, a_y))

    depig = np.clip((1.0 - d) / soft, 0.0, 1.0)
    depig = depig * depig * (3.0 - 2.0 * depig)      # smoothstep

    # 不规则已在上方以径向位移应用
    return depig


def _front_wobble(s: Sources, x, y, a_x, a_y):
    """前沿不规则位移量（0 附近的正负扰动）。

    按**成因类别**选择噪声频谱：
      none         完美椭圆（人工选育／高度整齐品种）
      subtle       轻微低频波动（自然生长噪声）
      lobed        与花瓣裂片同频的波状（裂片／齿裂花）
      erose        高频齿状／腐蚀状（边缘分生组织活性不均）
      vein_banded  与维管束间距同频（脉间组织生长不均）
    """
    ang = np.arctan2(x / max(a_x, 1e-6), y / max(a_y, 1e-6))
    kind = getattr(s, "throat_irregularity", "subtle")
    nv_ = int(getattr(s, "vein_primary_count", 7))

    # 频谱在数据层：每项 = [幅值, 频率系数, 是否以 base_n 为基频(1/0), 相位]
    spectrum = _d("morph.coef.throat_wobble_spectrum")
    if kind == "none":
        wob = np.zeros_like(ang)
    else:
        # base_n：谐波型不规则用「裂片数」或「脉带数」做基频（subtle/erose 全为绝对频率）
        n_lobe = max(3, int(round(float(s.apex_arrest_length) * 18)))
        n_band = max(3, int(round(nv_ / 3.0)))
        base_n = n_band if kind == "vein_banded" else n_lobe
        wob = np.zeros_like(ang)
        for amp_, k_, use_base_, ph_ in spectrum.get(kind, spectrum["subtle"]):
            freq = base_n * k_ if use_base_ else k_
            wob = wob + amp_ * np.sin(freq * ang + ph_)

    amp = float(np.clip(getattr(s, "throat_wobble", 1.0), 0.0, 2.5))
    return wob * amp


def _pattern_weight(s: Sources, V, U, vein):
    """色素分布权重 ∈[0,1]（1 = 色素最浓）。"""
    pat = s.pigment_pattern
    if pat == "uniform":
        return np.ones_like(V)
    if pat == "base_heavy":
        return np.clip(1.0 - 0.85 * V, 0.15, 1.0)
    if pat == "tip_heavy":
        return np.clip(0.02 + 0.98 * np.power(np.clip(V, 0, 1), 0.85), 0.02, 1.0)
    if pat == "margin_heavy":
        return np.clip(0.25 + 0.75 * np.abs(U) ** 1.8, 0.0, 1.0)
    if pat == "vein_heavy":
        return np.clip(0.25 + 0.75 * vein, 0.0, 1.0)
    if pat == "throat_distinct":
        # 基部一圈异色（蜜导）—— 前沿同去色素区（椭圆，非水平线）
        return np.clip(1.0 - 0.78 * _depig_front(s, V, U), 0.20, 1.0)
    return np.ones_like(V)


def build_vertex_shading(s: Sources, f: FieldSet, side: str = "adaxial"):
    """产出每顶点通道。

    Args:
        side: "adaxial"（上表面，色素富集）或 "abaxial"（下表面，浅色）

    Returns:
        dict: albedo(linear RGB), rough, trans, tint, sheen, spec
    """
    V, U = f.V, f.U
    vein = f.vein

    # ---------- ① 主色的色相受色素类别约束 ----------
    h0, s0, l0 = s.base_color_hsl
    lo, hi = PIGMENT_HUE.get(s.pigment_class, (0.0, 360.0))
    if s.pigment_class == "achromatic":
        s0 = s0 * float(_d("morph.coef.achromatic_sat_scale"))   # 无色素 → 近白
    elif not _in_hue_range(h0, lo, hi):
        # 越界→按**圆周距离**就近吸附到**弧端点**（保留信息，不取中点）
        _lo_e, _hi_e = _hue_arc_ends(lo, hi)
        d_lo, d_hi = _circ_dist(h0, _lo_e), _circ_dist(h0, _hi_e)
        h0 = (_lo_e if d_lo <= d_hi else _hi_e) % 360.0

    # ---------- ② 分布 → 饱和度/明度调制 ----------
    pw = _pattern_weight(s, V, U, vein)
    conc = float(np.clip(s.pigment_concentration, 0.0, 1.0))

    # 色素越浓 → 饱和度越高、明度越低
    sat = np.clip(s0 * (0.35 + 0.65 * pw) * (0.55 + 0.9 * conc), 0.0, 1.0)
    lit = np.clip(l0 - (pw - 0.5) * 0.10 * conc, 0.0, 1.0)

    # ---------- ③ 喉部/蜜导异色（基部一小圈）----------
    if s.pigment_pattern == "throat_distinct":
        th, ts, tl = s.throat_color_hsl
        r_throat = float(_d("morph.coef.throat_distinct_radius"))
        w = np.clip(1.0 - V / r_throat, 0.0, 1.0) ** 1.5
        hh = h0 + (th - h0) * w
        mix = _d("morph.coef.throat_sat_mix")
        sat = sat + (ts * (float(mix[0]) + float(mix[1]) * pw) - sat) * w
        lit = lit + (tl - lit) * w
    else:
        hh = np.full_like(V, h0)

    # ---------- ④ 脉色（维管束周围色素富集 + 维管组织偏白）----------
    vd = float(np.clip(s.vein_color_delta, 0.0, 1.0))
    lit = lit - vd * float(_d("morph.coef.vein_darken_gain")) * vein
    sat = np.clip(sat + vd * 0.30 * vein, 0.0, 1.0)

    # ---------- ④b 基部去色素区（瓣爪/喉部不着色 → 白色）----------
    # 植物学：花瓣基部（claw / throat）花青素合成受抑制，呈现白色或淡绿。
    depig = _depig_front(s, V, U, getattr(f, "half", None),
                          getattr(f, "length_mm", s.length_mm))
    # 强度可调：萼片等叶绿素器官不应有白喉 → 设 0
    depig = depig * float(np.clip(getattr(s, "throat_depig_strength", 1.0), 0.0, 1.0))
    sat = sat * (1.0 - float(_d("morph.coef.depig_sat_suppress")) * depig)
    lit = lit + (float(_d("morph.coef.depig_light_target")) - lit) * depig * float(_d("morph.coef.depig_light_gain"))
    # 基部带一点点绿意（真实花瓣喉部微绿）
    hh = hh + (float(_d("morph.coef.depig_throat_hue_target")) - hh) * depig * float(_d("morph.coef.depig_throat_hue_weight"))

    # ---------- ④c 中脉（纵沟）色素 —— 在去色素区**之后**应用，
    #     使蜜导/脉部色素不被喉部白色区覆盖 ----------
    # 植物学：脉部色素由 R2R3-MYB（如 Antirrhinum 的 VENOSA）调控，
    # 使花青素沿维管束累积；类胡萝卜素型则形成基部蜜导；部分种中脉保留叶绿体。
    mid = getattr(f, "midrib", None)
    if mid is not None and s.midrib_pigment != "none":
        tgt = _midrib_target_hsl(s, h0)
        if tgt is not None:
            th, ts_, tl = tgt
            k = float(np.clip(s.midrib_pigment_strength, 0.0, 1.0)) * np.clip(mid, 0.0, 1.0)
            # 色相按最短弧插值
            dh = ((th - hh + 180.0) % 360.0) - 180.0      # 结构常数：色相最短弧（半周 = 180°）
            hh = hh + dh * k
            sat = sat + (ts_ - sat) * k
            lit = lit + (tl - lit) * k

    # ---------- ⑤ 正反面差异 ----------
    if side == "abaxial":
        r = float(np.clip(s.ad_ab_color_ratio, 0.0, 1.0))
        sat = sat * (1.0 - float(_d("morph.coef.abaxial_sat_suppress")) * r)   # 背面少色素
        lit = np.clip(lit + 0.30 * r, 0.0, 1.0)         # 背面更亮

    # ---------- ⑥ 出 sRGB → 线性 ----------
    rgb_srgb = np.clip(hsl_to_rgb(hh, sat, lit), 0.0, 1.0)
    albedo = srgb_to_linear(rgb_srgb).astype(np.float32)

    # ---------- ⑦ 表面参数通道 ----------
    wax = float(np.clip(s.cuticle_waxiness, 0.0, 1.0))
    # 粗糙度：蜡质越厚越光滑；脉处略粗（木质化）
    rough = np.clip(0.62 - 0.42 * wax + 0.18 * vein, 0.05, 1.0).astype(np.float32)
    # 高光：蜡质 → 强
    spec = (np.clip(0.12 + 0.55 * wax, 0.0, 1.0) * (1.0 - 0.35 * vein)).astype(np.float32)

    # 透光强度：厚度派生（薄处透），并整体受极性/细胞层数影响
    t_norm = f.thickness / max(s.thickness_center_mm, 1e-6)
    trans = np.clip((1.0 - 0.75 * t_norm) * 0.85, 0.0, 1.0).astype(np.float32)
    if side == "abaxial":
        trans = np.clip(trans * 1.15, 0.0, 1.0)

    # 透光色（线性）—— 展开到每顶点，薄处偏向透光色、厚处偏向本色
    th, ts, tl = s.translucency_tint_hsl
    tint_base = srgb_to_linear(hsl_to_rgb(th, ts, tl)).astype(np.float32)      # (3,)
    tint = np.broadcast_to(tint_base, V.shape + (3,)).copy().astype(np.float32)

    # 绒光：锥形细胞只在上表皮；分布由 sheen_distribution 控制
    if side == "abaxial" or s.sheen_distribution == "none":
        sheen = np.zeros_like(V, np.float32)
    else:
        amp = 0.25 + 0.55 * float(np.clip(s.polarity_ad_ab, 0.0, 1.0))
        if s.sheen_distribution == "uniform":
            w = np.ones_like(V)
        elif s.sheen_distribution == "base":
            w = np.clip(1.0 - V * 1.2, 0.0, 1.0)
        elif s.sheen_distribution == "margin":
            w = np.clip(np.abs(U) ** 1.5, 0.0, 1.0)
        else:  # center
            w = np.clip(1.0 - np.abs(U) ** 1.2, 0.0, 1.0)
        sheen = (amp * w).astype(np.float32)

    return {
        "albedo": albedo,
        "rough": rough,
        "trans": trans,
        "tint": tint,
        "sheen": sheen,
        "spec": spec,
    }
