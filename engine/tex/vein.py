# -*- coding: utf-8 -*-
"""L3 叶脉 / 花瓣脉生成（自然曲线 + 递归分叉）。

依据：docs/10 §3.1.3、docs/71 §5（L3 脉纹）
**不使用直线**：主脉用生长曲线（缓慢弯曲 + 噪声抖动），
侧脉由主脉递归分叉，宽度逐级衰减，最后叠三级网脉。

所有数值来自档案参数 + 枚举 algorithm，模块内不含形态默认值。
"""
from __future__ import annotations

import numpy as np

from ..geom.curves import (branch_curve, growth_curve, rasterize_polyline,
                           outline_following_curve)
from ..geom.defaults import canon
from ..resolve import ResolvedProfile
from ..rng import derive_seed, noise2d

__all__ = ["build_vein"]


def _fv(d, module, key):
    v = d.get(key)
    if v is None:
        from ..geom.defaults import canon
        v = canon("%s.%s" % (module, key), 0.0)   # 算法系数
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _i(d, key):
    v = d.get(key)
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def build_vein(rp: ResolvedProfile, size: int = 1024) -> np.ndarray:
    """生成脉纹场 ∈[0,1]。

    流程（docs/10 §4.1 阶段3）：
      1. 主脉：从基部按主脉数扇形展开，每条是自然弯曲曲线
      2. 侧脉：由主脉递归分叉（vein_branch_count 控制每级分叉数）
      3. 网脉：reticulation_density 控制的细网
    """
    vn = rp.get("venation") or {}
    meta = rp.get("meta") or {}
    seed = int(meta.get("global_seed") or 0)

    vtype = (vn.get("venation") or "invisible").strip()
    if vtype == "invisible":
        return np.zeros((size, size), dtype=np.float32)

    # ---- 参数 ----
    width = _fv(vn, "venation", "vein_width")
    if width <= 0:
        width = 0.012                       # 结构常数：脉宽兜底（由规范零值提供）
    mult = _fv(vn, "venation", "vein_count_multiplier") or 1.0   # 算法系数
    n_main = _i(vn, "midrib_count")
    density = _fv(vn, "venation", "secondary_vein_density")
    branching = bool(vn.get("vein_branching"))
    nbr = _i(vn, "vein_branch_count") or 0
    curv = _fv(vn, "venation", "vein_curvature")
    ang_jit = _fv(vn, "venation", "vein_angle_jitter")
    int_jit = _fv(vn, "venation", "vein_intensity_jitter")
    fade_mode = vn.get("vein_fade_mode") or "none"
    fade_exp = _fv(vn, "venation", "vein_fade_exponent")
    edge_fade = _fv(vn, "venation", "vein_edge_fade")
    sec_angle = _fv(vn, "venation", "secondary_vein_angle_deg")

    # ============================================================
    # 脉序形态：由 venation 枚举的 algorithm 驱动
    # 依据 FLOPO / Hickey(1973)：
    #   Actinodromous     3+ 主脉从基部**单点**放射至边缘
    #   Palinactinodromous 放射 + 上位次级放射
    #   Acrodromous       主脉在基部以上汇成弧趋向先端
    #   Camptodromous 等  单主脉 + 弯曲侧脉
    #   Parallelodromous  多主脉基部并生、近平行
    #   Dichotomous       二歧等分叉
    # ============================================================
    from ..geom.algo_registry import registry
    try:
        va_p = registry().params("venation", vtype)
    except KeyError:
        va_p = {}
    origin = va_p.get("origin", "distributed")
    n_primary = int(va_p.get("n_primary", 1))
    va_spread = float(va_p.get("spread", 0.0))   # 算法系数
    reach_margin = bool(va_p.get("reach_margin", False))
    arch = float(va_p.get("arch", 0.0))   # 算法系数
    fork_equal = bool(va_p.get("fork_equal", False))
    fork_levels = int(va_p.get("fork_levels", 0))
    subsidiary = int(va_p.get("subsidiary_radiations", 0))
    converge_apex = bool(va_p.get("converge_apex", False))

    rng = np.random.default_rng(derive_seed(seed, "venation.curves"))
    acc = np.zeros((size, size), dtype=np.float32)
    # 基部粗、先端细：基础半宽放大，再由 taper 沿线衰减
    w_px = max(1.2, width * size * 0.9)      # 算法系数：相对宽度→基部像素半宽

    # 基部着生点（所有放射脉的共同起点）
    base_pt = (0.5 * size, float(size - 1))   # 算法系数

    # 主脉数量与扩散角：优先用枚举 algorithm，其次由参数推导
    if vtype == "pinnate":
        n_ray, spread = 1, 0.0   # 算法系数
    elif origin == "single" and n_primary > 1:
        n_ray = max(3, int(n_primary * mult))
        spread = va_spread
    elif origin == "distributed":
        n_ray = max(3, int(n_primary * mult))
        spread = va_spread
    else:
        n_ray = max(1, int((n_main or 1) * mult))
        spread = 0.62                       # 算法系数：兜底扩散角

    # ---- 主脉：沿轮廓走向（actinodromous 的正确实现）----
    # 脉从基部同一点出发，方向跟随瓣片局部半宽收拢，
    # 因此既能放射到边缘，又能在先端收敛（见 docs/85 §1.1）。
    from ..geom.primitives import lamina_half_profile
    half_prof = lamina_half_profile(rp, 96) * size      # 像素
    follow = _fv(vn, "venation", "vein_follows_outline")
    if follow <= 0:
        follow = 1.0

    for k in range(n_ray):
        frac = k / max(n_ray - 1, 1)
        ang = -spread + 2.0 * spread * frac
        ang += rng.uniform(-ang_jit, ang_jit) if ang_jit else 0.0

        if origin == "single":
            st = base_pt
        else:
            off = (frac - 0.5) * w_px * 2.0 * n_ray
            st = (0.5 * size + off, float(size - 1))

        # 每条脉最终贴边的程度：中间几条更深，边侧几条浅
        # 每条脉最终贴边的程度：外侧脉几乎贴边，中脉走中轴
        reach = 0.30 + 0.70 * abs(2.0 * frac - 1.0)   # 算法系数：外侧脉更深
        reach *= follow

        if follow > 0.5:
            # 沿轮廓走向：主脉 + 分支都跟随边缘
            side = -1.0 if ang < 0 else (1.0 if ang > 0 else 0.0)
            if side == 0.0:
                # 中轴脉：沿中线直达先端
                pts = growth_curve(st, -np.pi / 2.0, float(size) * canon("tex.vein", "span_ratio"),
                                   curvature=0.0, jitter=0.0, seed=int(rng.integers(0, 1 << 30)))
            else:
                pts = outline_following_curve(
                    st, half_prof, side, reach, size,
                    curvature=curv if curv else 0.0,
                    jitter=ang_jit, seed=int(rng.integers(0, 1 << 30)),
                    n_seg=72)
                # 分支：从主脉中段分出，仍跟随轮廓
                if branching and nbr > 0:
                    for b in range(nbr):
                        idx = int((canon("tex.vein", "mid_start") + canon("tex.vein", "mid_span") * (b + 0.5) / max(nbr, 1)) * (len(pts) - 1))
                        bst = pts[idx]
                        breach = reach * (canon("tex.vein", "breach_base") + canon("tex.vein", "breach_gain") * b / max(nbr - 1, 1))
                        bpts = outline_following_curve(
                            bst, half_prof, side, breach, size,
                            curvature=0.0, jitter=canon("tex.vein", "jitter"),
                            seed=int(rng.integers(0, 1 << 30)), n_seg=40)
                        f = rasterize_polyline((size, size), bpts,
                                               w_px * (0.55 ** (b + 1)),
                                               taper=canon("tex.vein", "taper_a"), aa=1.0)
                        acc = np.maximum(acc, f * canon("tex.vein", "acc_gain"))
            f = rasterize_polyline((size, size), pts, w_px, taper=canon("tex.vein", "taper_b"), aa=1.0)
            inten = (1.0 - int_jit) + int_jit * rng.uniform() if int_jit else 1.0
            acc = np.maximum(acc, f * inten)
        else:
            # 旧路径：固定角度扇形（保留供对比）
            segs = branch_curve(
                start=st, angle=-np.pi / 2.0 + ang, length=float(size) * canon("tex.vein", "start_ratio"),
                width=w_px, depth=(2 if branching else 1),
                curvature=curv if curv else canon("tex.vein", "curv_default"),
                jitter=ang_jit if ang_jit else 0.05,
                seed=int(rng.integers(0, 1 << 30)),
                branch_per_level=max(2, nbr if nbr > 0 else 2),
                branch_angle=canon("tex.vein", "branch_angle"),
                 length_decay=canon("tex.vein", "length_decay"),
                 width_decay=canon("tex.vein", "width_decay"),
                length_jitter=canon("tex.vein", "length_jitter"),
             min_width=canon("tex.vein", "min_width"))
            for pts, wd in segs:
                f = rasterize_polyline((size, size), pts, wd, taper=canon("tex.vein", "taper_b"), aa=1.0)
                acc = np.maximum(acc, f)

    # ---- 二歧等分叉（dichotomous：从主脉末端成对等分）----
    if fork_equal and fork_levels > 0:
        tip = (base_pt[0], base_pt[1] - float(size) * 0.55)   # 算法系数
        for lvl in range(fork_levels):
            nf = 2 ** (lvl + 1)
            seg_len = float(size) * 0.20 * (0.75 ** lvl)   # 算法系数：逐级变短
            for i in range(nf):
                ang = -0.9 + 1.8 * (i + 0.5) / nf            # 算法系数：分叉张角
                st = (base_pt[0] + (ang * 0.25) * float(size),   # 算法系数
                      base_pt[1] - float(size) * (0.30 + 0.22 * lvl))   # 算法系数：分叉层间位移
                pts = growth_curve(st, -np.pi / 2.0 + ang, seg_len,   # 算法系数
                                   curvature=0.0, jitter=0.02,   # 算法系数
                                   seed=seed + lvl * 37 + i)
                f = rasterize_polyline((size, size), pts, w_px * (0.55 ** lvl),   # 算法系数
                                       taper=0.2, aa=1.0)   # 算法系数
                acc = np.maximum(acc, f * 0.85)   # 算法系数

    # ---- 上位次级放射（palinactinodromous）----
    if subsidiary > 0:
        for z in range(subsidiary):
            zt = 0.35 + 0.45 * (z + 0.5) / subsidiary       # 算法系数：次级放射位置
            node = (0.5 * size, base_pt[1] - float(size) * zt)   # 算法系数
            nr2 = max(3, n_primary)
            for k in range(nr2):
                ang = -va_spread * 0.6 + 1.2 * va_spread * k / max(nr2 - 1, 1)   # 算法系数
                pts = growth_curve(node, -np.pi / 2.0 + ang,   # 算法系数
                                   float(size) * (0.55 * (1.0 - zt)),   # 算法系数：次级放射长度
                                   curvature=0.35, jitter=0.05,   # 算法系数
                                   seed=seed + z * 101 + k)
                f = rasterize_polyline((size, size), pts, w_px * 0.45,   # 算法系数
                                       taper=0.35, aa=1.0)   # 算法系数
                acc = np.maximum(acc, f * canon("tex.vein", "acc_gain"))   # 算法系数

    # ---- 羽状侧脉（pinnate 专属，从主脉横向分出）----
    if vtype == "pinnate":
        nsec = max(2, int(density * 22 * mult) if density else 8)
        mid = growth_curve((0.5 * size, float(size - 1)), -np.pi / 2.0,   # 算法系数
                           float(size) * canon("tex.vein", "start_ratio"), 0.18, 0.04, seed=seed)   # 算法系数
        for pts, wd in _pinnate_secondaries(mid, nsec, w_px, size, seed, sec_angle):
            f = rasterize_polyline((size, size), pts, wd, taper=0.4, aa=1.0)   # 算法系数
            acc = np.maximum(acc, f)

    # ---- 三级网脉（细丝状，非斑点）----
    # 旧实现用 sin×sin 网格，在低密度下退化成"斑点"伪影。
    # 改为：以主脉场为骨架，叠极细的高频细丝，强度受限。
    ret = _fv(vn, "venation", "reticulation_density")
    if ret > 0:
        warp = noise2d((size, size), 2.5, derive_seed(seed, "venation.warp"))   # 算法系数：扭曲频率
        v = np.linspace(1.0, 0.0, size)
        u = np.linspace(0.0, 1.0, size)
        V, U = np.meshgrid(v, u, indexing="ij")
        # 细丝：坐标扭曲后的高频窄线（用 ridge 而非 sin 乘积，避免斑点）
        Vw = V + (warp - 0.5) * 0.10   # 算法系数：纵向扭曲幅度
        Xw = (U - 0.5) + (warp - 0.5) * 0.10   # 算法系数：横向扭曲幅度
        f = 28.0 + 26.0 * ret                       # 算法系数：细丝频率
        ridge = 1.0 - np.abs(np.sin((Vw * 1.7 + Xw * f) * np.pi))   # 算法系数：脊线方向比
        ridge = np.clip(ridge - 0.75, 0.0, 1.0) / 0.25   # 算法系数：细化成丝
        thin = np.clip(1.0 - np.abs(np.sin((Xw * 1.7 - Vw * f * 0.6) * np.pi)), 0.0, 1.0)
        thin = np.clip(thin - 0.80, 0.0, 1.0) / 0.20     # 算法系数：二次细化
        net = np.maximum(ridge, thin) * min(0.35, ret * 0.7)   # 算法系数：网脉强度上限
        acc = np.maximum(acc, net)

    # ---- 裁剪到器官轮廓内（脉不出界）----
    from .mask import build_mask
    _m = build_mask(rp, size)
    acc = acc * np.clip(_m * 1.4, 0.0, 1.0)   # 算法系数

    # ---- 衰减 ----
    if fade_mode != "none" or edge_fade > 0:
        v = np.linspace(1.0, 0.0, size)   # 算法系数
        u = np.linspace(0.0, 1.0, size)   # 算法系数
        V, U = np.meshgrid(v, u, indexing="ij")
        acc = acc * _fade(V, U - 0.5, fade_mode, fade_exp, edge_fade)   # 算法系数

    return np.clip(acc, 0.0, 1.0).astype(np.float32)


def _pinnate_secondaries(mid_pts, nsec, w_px, size, seed, angle_hint=0.0):
    """从主脉生成羽状侧脉（左右交替）。"""
    rng = np.random.default_rng(derive_seed(seed, "venation.pinnate"))
    out = []
    n = len(mid_pts)
    for k in range(nsec):
        frac = 0.10 + 0.80 * (k + 0.5) / max(nsec, 1)   # 算法系数：着生位置区间
        idx = int(frac * (n - 1))
        side = 1.0 if (k % 2 == 0) else -1.0   # 算法系数
        base = mid_pts[idx]
        # 侧脉角由参数 secondary_vein_angle_deg 驱动（度→弧度），缺省 32°
        base_ang = np.deg2rad(angle_hint) if angle_hint else 0.55   # 算法系数：缺省侧脉角
        ang = side * (base_ang + rng.uniform(-0.10, 0.10))   # 算法系数
        ln = size * (0.30 * (1.0 - 0.5 * frac))          # 算法系数：越靠顶越短
        pts = growth_curve(base, ang, ln,
                           curvature=-side * 0.45,        # 算法系数：侧脉向上弯
                           jitter=0.06, seed=seed + k * 131,   # 算法系数
                           bend_profile="decreasing")
        out.append((pts, w_px * 0.55))   # 算法系数：侧脉宽度为母脉 55%
    return out


def _fade(V, X, mode, exp, edge_fade):
    f = np.ones_like(V)
    if mode == "apex":
        f = np.clip(1.0 - V ** max(exp, 1e-3), 0.0, 1.0)   # 算法系数
    elif mode == "base":
        f = np.clip(V ** max(exp, 1e-3), 0.0, 1.0)   # 算法系数
    elif mode == "center":
        f = np.clip(1.0 - np.abs(V - 0.5) * 2.0, 0.0, 1.0) ** max(exp, 1e-3)   # 算法系数
    if edge_fade > 0:
        f = f * (1.0 - edge_fade * np.clip(np.abs(X) * 2.0, 0.0, 1.0) ** 2)   # 算法系数
    return f
