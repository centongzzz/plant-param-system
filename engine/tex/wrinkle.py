# -*- coding: utf-8 -*-
"""褶皱函数库：花瓣 / 叶片的表面与边缘皱褶。

**为什么需要专门一层**：
真实花瓣不是光滑薄片——在脉之间会凹陷（脉间皱褶），
边缘会因生长应力产生波状 / 撕裂 / 卷曲，整片还会有揉皱。
这些不是单一噪声能表达的，需要多种「褶皱基元」。

参数来源（全部可追）：
  deformation.wrinkle_amount    皱褶总强度 [0,1]
  deformation.wrinkle_frequency 皱褶频率 [1,40]
  margin.margin_type            边缘褶皱类型（枚举）
  margin.margin_depth           边缘皱褶深度
  margin.margin_frequency       边缘皱褶频率
  margin.margin_curl_angle_deg  边缘卷曲角

用法：
    H = wrinkle_field(shape, kind="crumple", amount=0.4, freq=8, seed=1)   # 算法系数
    H = edge_ruffle_mask(mask, kind="crimped", depth=0.12, freq=9, seed=1)   # 算法系数
"""
from __future__ import annotations

import numpy as np

from ..rng import noise2d

__all__ = [
    "WRINKLE_KINDS", "wrinkle_field", "edge_ruffle", "vein_parallel_fold",
    "apply_wrinkle_to_normal",
]


# ============================================================
# 褶皱基元注册表
# ============================================================

def _w_crumple(shape, amount, freq, seed, V, U):
    """揉皱：多尺度噪声叠加，像揉过的纸。"""
    n1 = noise2d(shape, max(1.0, freq * 0.6), seed)   # 算法系数
    n2 = noise2d(shape, max(1.0, freq * 1.7), seed + 1)   # 算法系数
    n3 = noise2d(shape, max(1.0, freq * 4.2), seed + 2)   # 算法系数
    h = n1 * 0.55 + n2 * 0.30 + n3 * 0.15          # 算法系数：多尺度权重
    return (h - 0.5) * 2.0 * amount


def _w_fold(shape, amount, freq, seed, V, U):
    """定向折叠：沿某方向周期性起伏，像布料折痕。"""
    ph = V * freq * 2.0 * np.pi   # 算法系数
    h = np.sin(ph)
    # 用低频噪声扰动相位 → 折痕不规则
    warp = noise2d(shape, max(1.0, freq * 0.5), seed) - 0.5   # 算法系数
    h = np.sin(ph + warp * 3.0)                    # 算法系数：相位扭曲
    return h * amount


def _w_ripple(shape, amount, freq, seed, V, U):
    """涟漪：以某点为圆心的同心波。"""
    r = np.hypot(U - 0.5, V - 0.5)   # 算法系数
    return np.sin(r * freq * 2.0 * np.pi) * amount


def _w_radial_ruffle(shape, amount, freq, seed, V, U):
    """径向皱褶：从中心向外的扇状褶皱（花瓣边缘最常见）。"""
    # 以基部为原点的角度
    ang = np.arctan2(U - 0.5, V)   # 算法系数
    h = np.sin(ang * freq)
    # 越靠外越强
    r = np.hypot(U - 0.5, V - 0.5) * 2.0   # 算法系数
    return h * r * amount


def _w_concentric(shape, amount, freq, seed, V, U):
    """同心褶皱：像洋葱层。"""
    r = np.hypot(U - 0.5, V - 0.5)   # 算法系数
    return np.sin(r * freq * 2.0 * np.pi) * amount * (1.0 - r)


def _w_chevron(shape, amount, freq, seed, V, U):
    """人字纹：叶面常见的 V 形折。"""
    h = np.abs(np.sin((V * freq - np.abs(U - 0.5) * freq * 0.8) * np.pi))   # 算法系数
    return (h - 0.5) * 2.0 * amount


def _w_vein_between(shape, amount, freq, seed, V, U):
    """脉间凹陷：横向（U 轴）脉间距起伏，而非横带。

    真实花瓣的主脉沿长轴走，脉间凹陷应在**横向**有周期，
    所以用 U 而不是 V（原来用 V 会产生难看的横带）。
    """
    h = np.sin(U * freq * 2.0 * np.pi + (V - 0.5) * 1.2)   # 算法系数：相位随长轴略变
    return -np.abs(h) * amount                     # 算法系数：负号=凹陷


def _w_turbulent(shape, amount, freq, seed, V, U):
    """湍流状：高频细小皱褶，像薄膜。"""
    n = noise2d(shape, max(1.0, freq * 3.0), seed)   # 算法系数
    ridge = 1.0 - np.abs(n - 0.5) * 2.0            # 脊状
    return (ridge - 0.5) * 2.0 * amount


WRINKLE_KINDS = {
    "crumple": _w_crumple,
    "fold": _w_fold,
    "ripple": _w_ripple,
    "radial_ruffle": _w_radial_ruffle,
    "concentric": _w_concentric,
    "chevron": _w_chevron,
    "vein_between": _w_vein_between,
    "turbulent": _w_turbulent,
}


def wrinkle_field(shape, kind="crumple", amount=0.0, freq=8.0, seed=0,   # 算法系数：缺省频率
                  V=None, U=None):
    """生成褶皱高度场。

    Args:
        shape: (h,w)
        kind: 褶皱基元名（见 WRINKLE_KINDS）
        amount: 强度 [0,1]
        freq: 频率 [1,40]
        seed: 随机种子
        V/U: 可选归一化坐标网格（行 0 = 顶部 = 先端，V∈[0,1]）

    Returns:
        (h,w) float32 高度场，均值 0，范围约 [-amount, amount]
    """
    if amount <= 0:
        return np.zeros(shape, dtype=np.float32)
    h, w = shape
    if V is None or U is None:
        v = np.linspace(1.0, 0.0, h)   # 算法系数
        u = np.linspace(0.0, 1.0, w)   # 算法系数
        V, U = np.meshgrid(v, u, indexing="ij")
    fn = WRINKLE_KINDS.get(kind)
    if fn is None:
        raise KeyError("未知褶皱类型 %r。可选: %s" % (kind, sorted(WRINKLE_KINDS)))
    return fn(shape, float(amount), float(freq), int(seed), V, U).astype(np.float32)


# ============================================================
# 边缘褶皱（改变 Mask，不是只改法线）
# ============================================================

# margin_type → 边缘褶皱基元的映射（数据来自 enums/margin_type.json 的 algorithm）
_MARGIN_KIND = {
    "undulate": "wave",
    "ruffled": "wave_strong",
    "crisped": "crimp",
    "crenate": "scallop",
    "crenulate": "scallop_small",
    "serrate": "saw",
    "serrulate": "saw_small",
    "dentate": "saw_deep",
    "lobed": "lobe",
    "cleft": "lobe_deep",
    "parted": "lobe_very_deep",
    "lacerate": "tear",
    "fimbriate": "tear_fine",
    "sinuolate": "wave_small",
    "involute": "curl",
    "revolute": "curl_out",
}


def edge_ruffle(mask, kind="wave", depth=0.1, freq=8.0, irregularity=0.2,   # 算法系数：缺省深度/频率/不规则度
                seed=0, curl_deg=0.0):   # 算法系数
    """边缘褶皱：沿轮廓外法线方向按褶皱函数位移。

    与旧做法的区别：旧实现是「mask 乘系数」，会让边缘整体变暗；
    这里是**真正的几何位移**，褶皱处向内/向外移动，形态正确。

    Args:
        mask: (h,w) 轮廓
        kind: 褶皱基元（wave / crimp / scallop / saw / lobe / tear / curl）
        depth: 位移深度（相对画幅）
        freq: 沿轮廓的频率
        irregularity: 不规则度
        seed: 种子
        curl_deg: 卷曲角（度），用于 involute/revolute

    Returns:
        (h,w) float32 新 mask
    """
    if depth <= 0 and curl_deg == 0:
        return mask.astype(np.float32)

    from .extras import _edge_dist
    h, w = mask.shape
    m = mask.astype(np.float32)

    # 到边缘的距离与方向（用梯度找外法线）
    gy, gx = np.gradient(m)
    gn = np.hypot(gx, gy)
    nx = gx / np.maximum(gn, 1e-9)
    ny = gy / np.maximum(gn, 1e-9)

    # 沿轮廓的弧长参数：用 y 方向 + 噪声近似（简化且稳定）
    V, U = np.meshgrid(np.linspace(1.0, 0.0, h), np.linspace(0.0, 1.0, w),   # 算法系数
                       indexing="ij")

    jitter = noise2d((h, w), max(2.0, freq * 0.4), seed) - 0.5   # 算法系数
    phase = (V * freq * 2.0 * np.pi) + jitter * irregularity * 8.0   # 算法系数：不规则度

    if kind == "wave":
        disp = np.sin(phase)
    elif kind == "wave_strong":
        disp = np.sin(phase) ** 3                                       # 算法系数：更陡
    elif kind == "wave_small":
        disp = np.sin(phase * 1.6)   # 算法系数
    elif kind == "crimp":
        disp = np.sin(phase * 2.2) * (0.6 + 0.4 * np.sin(phase * 0.7))  # 算法系数：复合波
    elif kind == "scallop":
        disp = np.abs(np.sin(phase * 0.5)) * 2.0 - 1.0                  # 算法系数：圆齿
    elif kind == "scallop_small":
        disp = np.abs(np.sin(phase * 0.8)) * 2.0 - 1.0   # 算法系数
    elif kind == "saw":
        ph = (phase / (2 * np.pi)) % 1.0   # 算法系数
        disp = 2.0 * np.abs(ph - 0.5) - 0.5                            # 算法系数：锯齿
    elif kind == "saw_small":
        ph = (phase * 1.6 / (2 * np.pi)) % 1.0   # 算法系数
        disp = 2.0 * np.abs(ph - 0.5) - 0.5   # 算法系数
    elif kind == "saw_deep":
        ph = (phase / (2 * np.pi)) % 1.0   # 算法系数
        disp = (2.0 * np.abs(ph - 0.5) - 0.5) * 1.5   # 算法系数
    elif kind == "lobe":
        disp = np.sin(phase * 0.35)   # 算法系数
    elif kind == "lobe_deep":
        disp = np.sin(phase * 0.25) * 1.4   # 算法系数
    elif kind == "lobe_very_deep":
        disp = np.sin(phase * 0.18) * 1.8   # 算法系数
    elif kind == "tear":
        disp = np.sin(phase * 2.6) * np.abs(np.sin(phase * 5.2))   # 算法系数
    elif kind == "tear_fine":
        disp = np.sin(phase * 4.5) * np.abs(np.sin(phase * 9.0))   # 算法系数
    elif kind in ("curl", "curl_out"):
        disp = np.zeros_like(m)
    else:
        disp = np.sin(phase)

    # 只在边缘带生效（用距离场控制）
    edge = np.clip(1.0 - _edge_dist(m) * 1.6, 0.0, 1.0)                 # 算法系数：作用带宽
    amt = disp * depth * edge

    # 位移 mask：向内收（保持轮廓形状，避免向外长刺）
    shifted = m - np.abs(amt) * np.clip(edge, 0.0, 1.0)   # 算法系数
    out = np.clip(shifted, 0.0, 1.0)   # 算法系数

    # 卷曲：边缘整体向内/外推
    if curl_deg != 0.0:   # 算法系数
        c = np.tan(np.deg2rad(np.clip(curl_deg, -60.0, 60.0))) * depth   # 算法系数
        out = np.clip(out + c * edge, 0.0, 1.0)   # 算法系数

    return out.astype(np.float32)


# ============================================================
# 脉间褶皱 / 法线叠加
# ============================================================

def vein_parallel_fold(shape, vein_field, amount, freq, seed, V=None, U=None):
    """脉间褶皱：主脉处凸起、脉间凹陷（真实花瓣核心特征）。

    Args:
        vein_field: (h,w) 脉纹场 ∈[0,1]
        amount: 凹陷强度
        freq: 频率
    """
    if amount <= 0:
        return np.zeros(shape, dtype=np.float32)
    h, w = shape
    if V is None or U is None:
        v = np.linspace(1.0, 0.0, h)   # 算法系数
        u = np.linspace(0.0, 1.0, w)   # 算法系数
        V, U = np.meshgrid(v, u, indexing="ij")
    # 脉处隆起 + 脉间距的周期凹陷
    cross = np.cos(V * freq * 2.0 * np.pi)   # 算法系数
    h_field = (vein_field * 0.8) + (cross * (1.0 - vein_field) * 0.5)  # 算法系数：脉与脉间权重
    return ((h_field - 0.5) * 2.0 * amount).astype(np.float32)


def apply_wrinkle_to_normal(normal, height, strength):
    """把褶皱高度场叠加到法线（perturb normal by height gradient）。"""
    if strength <= 0:
        return normal
    gy, gx = np.gradient(height.astype(np.float64))
    n = normal.astype(np.float64).copy()
    n[..., 0] -= gx * strength
    n[..., 1] -= gy * strength
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    return (n / np.maximum(ln, 1e-9)).astype(np.float32)
