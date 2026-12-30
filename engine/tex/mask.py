# -*- coding: utf-8 -*-
"""L0 轮廓 Mask 生成（完全由 algo_registry + primitives 驱动）。

依据：docs/10 §4.1 阶段1-2、docs/71 §2、docs/00 §2.5/§2.6.1

坐标：t ∈ [0,1] 长轴，x ∈ [-0.5,0.5]，UV u = x + 0.5
朝向：apex_up（瓣尖朝上）；图像行 0 = 顶部 = t=1
"""
from __future__ import annotations

import numpy as np

from ..geom.algo_registry import registry
from ..geom.defaults import canon, fv
from ..geom.primitives import apex_shape, base_shape, width_envelope as prim_envelope
from ..resolve import ResolvedProfile
from ..rng import derive_seed, noise2d

__all__ = ["build_mask"]


def build_mask(rp: ResolvedProfile, size: int = 1024,
               margin_override: str | None = None) -> np.ndarray:
    """生成 L0 轮廓 Mask（抗锯齿 alpha，写出时二值化）。"""
    g = rp.get("geometry") or {}
    mg = rp.get("margin") or {}
    meta = rp.get("meta") or {}
    seed = int(meta.get("global_seed") or 0)
    reg = registry()

    # ---------- 1. 参数 ----------
    env_p = reg.params("outline_shape", g.get("outline_shape") or "ovate")
    wp = g.get("widest_point")
    wp = float(wp) if wp is not None else float(env_p_("widest_point", env_p, 0.5))

    lwr = g.get("length_width_ratio")
    lwr = float(lwr) if lwr is not None else 1.0
    lwr = float(np.clip(lwr, 0.05, 20.0))

    ap = reg.params("apex", g.get("apex") or "obtuse")
    bp = reg.params("base", g.get("base") or "rounded")

    # 硬约束 H-1（docs/00 §2.5.3）：上下顶格，垂直跨度 ≥98%
    fill = canon("meta", "frame_fill", 1.0)   # H-1：完全顶格，不留缝隙

    # ---------- 2. 网格（H-2/H-3：行 0=顶部=先端 t=1；行末=底部=基部 t=0）----------
    # H-1：内容垂直跨度 = fill（默认 0.98），上下各留 (1-fill)/2 仅用于抗锯齿。
    lo = (1.0 - fill) * 0.5
    hi = lo + fill
    row = np.linspace(0.0, 1.0, size)          # 图像行归一化位置（0=顶）
    t_row = (1.0 - (row - lo) / fill)          # 行 → t（顶部 t=1，底部 t=0）
    in_frame = (row >= lo) & (row <= hi)
    t_row = np.clip(t_row, 0.0, 1.0)

    # ---------- 2b. 顶格归一化（H-1）----------
    # 尖端是亚像素宽，直接映射会留下 ~3% 缝隙。
    # 先数值求「可见 t 范围」，再把该范围重映射到画幅 fill 区间 → 真正顶格。
    _tt = np.linspace(0.0, 1.0, 2001)
    _envp = dict(env_p)
    _envp["widest_point"] = wp
    _envp["apex_curve"] = ap.get("curvature", 1.0)
    _envp["base_curve"] = bp.get("curvature", 1.0)
    _envp["flat_top"] = bool(ap.get("flat_top"))
    if ap.get("flat_top"):
        _envp["apex_curve"] = 0.10      # 算法系数：平截端先端不收口
    _xs = float(env_p_("x_scale", env_p, 1.0))
    _hwmax = (fill * 0.5) / max(lwr, 1e-6) if lwr >= 1.0 else fill * 0.5
    _wprof = prim_envelope(_tt, _envp) * _hwmax * _xs * float(size)
    # 可见判据：半宽 >= 0.5 像素
    _vis = np.where(_wprof >= 0.5)[0]
    if len(_vis) > 1:
        t_lo = float(_tt[_vis[0]])      # 基部端可见起点
        t_hi = float(_tt[_vis[-1]])     # 先端端可见终点
    else:
        t_lo, t_hi = 0.0, 1.0
    t_lo = min(t_lo, 0.5)
    t_hi = max(t_hi, 0.5)
    vspan = max(t_hi - t_lo, 1e-3)

    # 把 [t_lo, t_hi] 拉伸到画幅 [lo, hi]
    t_row = np.clip((t_row - t_lo) / vspan, 0.0, 1.0)

    # 重映射后再建网格
    u = np.linspace(0.0, 1.0, size)
    V, U = np.meshgrid(t_row, u, indexing="ij")
    X = U - 0.5
    V = np.where(in_frame[:, None], V, -1.0)

    # ---------- 3. 包络（两侧独立指数，apex 只影响先端、base 只影响基部）----------
    env_params = dict(env_p)
    env_params["widest_point"] = wp
    env_params["apex_curve"] = ap.get("curvature", 1.0)
    env_params["base_curve"] = bp.get("curvature", 1.0)
    env_params["flat_top"] = bool(ap.get("flat_top"))
    if ap.get("flat_top"):
        # 平截端：q 极小，宽度保持到最后
        env_params["apex_curve"] = 0.10      # 算法系数：平截端先端不收口

    x_scale = float(env_p_("x_scale", env_p, 1.0))
    Vc = np.clip(np.where(V < -0.5, 0.0, V), 0.0, 1.0)

    # H-4/H-5：长轴恒垂直并顶格。lwr≥1 时高度决定宽度；lwr<1 时宽度决定、高度仍顶格约束在画幅内
    if lwr >= 1.0:
        half_w_max = (fill * 0.5) / lwr
    else:
        half_w_max = fill * 0.5      # 阔圆形：占满宽度，高度仍由包络顶格
    half_w = prim_envelope(Vc, env_params) * half_w_max * x_scale
    half_w = np.maximum(half_w, 1e-6)

    # ---------- 4. 端部局部特征 ----------
    shape_k = apex_shape(V, X, half_w, ap) * base_shape(V, X, half_w, bp)
    w_eff = np.maximum(half_w * shape_k, 1e-6)

    # ---------- 5. SDF -> alpha ----------
    sd = np.abs(X) - w_eff
    aa = 1.5 / float(size)      # 像素常数：抗锯齿带宽
    mask = np.clip(0.5 - sd / aa, 0.0, 1.0)
    # 画帧外强制为 0（V=-1 的标记行）
    mask = np.where(V < -0.5, 0.0, mask)

    # ---------- 6. 对称性 ----------
    sym = g.get("symmetry") or "symmetric"
    asym = float(g.get("asymmetry_amount") or 0.0)
    axis_x = float(g.get("symmetry_axis_x") or 0.0)
    if sym != "symmetric" and asym > 0:
        left = float(np.clip(1.0 - asym, 0.05, 1.0))
        right = float(np.clip(1.0 + asym, 0.05, 2.0))
        w_adj = w_eff * np.where(X < axis_x, left, right)
        sd = np.abs(X - axis_x) - w_adj
        mask = np.clip(0.5 - sd / aa, 0.0, 1.0)
    elif axis_x != 0.0:
        sd = np.abs(X - axis_x) - w_eff
        mask = np.clip(0.5 - sd / aa, 0.0, 1.0)

    # ---------- 7. 边缘（margin）----------
    xn = X / w_eff
    mtype = margin_override if margin_override else (mg.get("margin_type") or "entire")
    if mtype not in (None, "entire"):
        depth = fv(mg, "margin", "margin_depth")
        freq = fv(mg, "margin", "margin_frequency")
        irr = fv(mg, "margin", "margin_irregularity")
        if depth <= 0:
            algo = registry().get("margin_type", mtype)
            amp = float(algo["params"].get("amplitude", 0.0))
            depth = min(0.12, amp * 0.08)   # 算法系数：振幅到归一化深度换算
        if depth > 0:
            mask = _apply_margin(mask, V, xn, mtype, depth, freq, irr,
                                 derive_seed(seed, "margin.type"))

    # ---------- 8. 轮廓噪声 ----------
    ns = g.get("outline_noise")
    if isinstance(ns, dict):
        amp = ns.get("amplitude")
        amp = canon("geometry", "outline_noise.amplitude") if amp is None else float(amp)
        freq = ns.get("frequency")
        freq = canon("geometry", "outline_noise.frequency") if freq is None else float(freq)
        nseed = ns.get("seed")
        nseed = int(nseed) if nseed is not None else derive_seed(seed, "geometry.outline_noise")
        if amp > 0:
            nf = max(8.0, freq * 3.0)      # 算法系数：细碎起伏下限
            n = noise2d((size, size), nf, nseed) - 0.5
            band = np.clip(1.0 - np.abs(mask - 0.5) * 2.0, 0.0, 1.0)
            mask = np.clip(mask + n * amp * 2.0 * band * 3.0, 0.0, 1.0)

    # ---------- 9. 强制顶格（H-1 最终保证）----------
    mask = _force_fill(mask)

    return mask.astype(np.float32)


def _force_fill(mask: np.ndarray, thresh: float = 0.5) -> np.ndarray:
    """把内容的垂直包围盒线性拉伸到整幅，保证 H-1（垂直跨度 100%）。

    为什么需要：尖端是亚像素宽，抗锯齿后最末几行宽度趋 0，
    实测包围盒会比画幅小 2–3%，违反「上下顶格」。
    这里按实测 bbox 做一次行重采样，把可见范围铺满整幅。
    """
    size = mask.shape[0]
    prof = mask.max(axis=1)
    rows = np.where(prof >= thresh)[0]
    if len(rows) < 2:
        return mask

    r0, r1 = int(rows[0]), int(rows[-1])
    if r0 == 0 and r1 == size - 1:
        return mask

    span = r1 - r0
    if span < 2:
        return mask

    # 目标：把 [r0, r1] 映射到 [0, size-1]
    src = np.linspace(r0, r1, size)
    i0 = np.floor(src).astype(np.int32).clip(0, size - 2)
    w = (src - i0).astype(np.float32)[:, None]
    out = mask[i0] * (1.0 - w) + mask[i0 + 1] * w
    return out.astype(np.float32)


def env_p_(key, params, default):
    v = params.get(key, default)
    return default if v is None else v


def _apply_margin(mask, V, xn, mtype, depth, freq, irregularity, seed):
    """边缘齿/波（docs/10 §3.1.2），参数由 margin_type 的 algorithm 给出。"""
    if depth <= 0:
        return mask
    reg = registry()
    algo = reg.get("margin_type", mtype)
    fam = algo["params"].get("family", "sine")

    rng = np.random.default_rng(seed)
    k = int(np.clip(freq, 1, 7))
    jitter = 1.0 + irregularity * (rng.random(max(k, 1)) - 0.5).mean() * 0.6   # 算法系数：齿抖动幅度

    if fam in ("none",):
        return mask

    phase = V * freq * 2.0 * np.pi
    if fam == "triangle":
        wave = 2.0 * np.abs(((phase / (2 * np.pi)) % 1.0) - 0.5) - 0.5
    elif fam == "low_sine":
        wave = np.sin(phase * 0.35)      # 算法系数：低频
    elif fam == "mid_sine":
        wave = np.sin(phase * 0.5)       # 算法系数：中频
    elif fam == "high_sine":
        wave = np.sin(phase * 3.0) * 0.8  # 算法系数：高频
    else:
        wave = np.sin(phase)

    edge_zone = np.clip((np.abs(xn) - 0.75) / 0.25, 0.0, 1.0)   # 算法系数：齿作用带
    return np.clip(mask * (1.0 - np.clip(depth * wave * edge_zone * jitter, 0.0, 1.0)), 0.0, 1.0)
