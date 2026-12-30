# -*- coding: utf-8 -*-
"""曲线库：为叶脉 / 褶皱提供「自然曲线」而非直线。

设计原则（docs/10 §3.1.2、真实花瓣形态）：
  真实叶脉不是 `x = tan(θ)·t` 的直线，而是**缓慢弯曲 + 递归分叉**的曲线。
  本库把曲线拆成：
    1. 折线生成（带曲率与噪声扰动）
    2. 递归分叉
    3. 光栅化（距离场）
  所有数值由调用方传入，库内不含形态默认值。

用法：
    pts = growth_curve((0.5, 0.0), angle=0.0, length=0.5,   # 算法系数
                       curvature=0.35, jitter=0.08, seed=42)   # 算法系数
    field = rasterize_polyline((h, w), pts, width=0.006, taper=0.6)   # 算法系数
"""
from __future__ import annotations

import numpy as np

from .defaults import canon

__all__ = [
    "growth_curve", "branch_curve", "rasterize_polyline",
    "bezier", "catmull_rom", "noise_displace",
    "outline_following_curve",
]


def growth_curve(start, angle, length, curvature=0.0, jitter=0.0,
                 n_seg=48, seed=0, bend_profile="smooth"):
    """生成一条「生长曲线」：方向随弧长缓慢偏转 + 噪声抖动。

    这是叶脉、褶皱脊线的基本单元。

    Args:
        start: 起点 (x, y)
        angle: 初始方向角（弧度，0 = +x）
        length: 总弧长（单位与坐标一致）
        curvature: 单位弧长的方向偏转量（正=逆时针弯曲）
        jitter: 方向随机抖动幅度
        n_seg: 折线段数
        seed: 随机种子
        bend_profile: 弯曲分布曲线
            smooth     恒定曲率（圆弧）
            increasing 越远弯得越狠（叶脉典型）
            decreasing 越远越直
            s_curve    S 形

    Returns:
        (n_seg+1, 2) float64 折线点集
    """
    rng = np.random.default_rng(seed)
    s = np.linspace(0.0, 1.0, n_seg + 1)   # 算法系数
    if bend_profile == "increasing":
        w = s ** 1.6   # 算法系数
    elif bend_profile == "decreasing":
        w = 1.0 - (1.0 - s) ** 1.6   # 算法系数
    elif bend_profile == "s_curve":
        w = 0.5 - 0.5 * np.cos(s * np.pi)     # 算法系数：S 形分布
    else:
        w = s

    # 累积方向：曲率按 bend_profile 加权
    dang = curvature * np.diff(w)
    if jitter > 0:
        dang = dang + rng.normal(0.0, jitter / max(n_seg, 1) ** 0.5, n_seg)   # 算法系数
    ang = angle + np.concatenate([[0.0], np.cumsum(dang)])   # 算法系数

    seg_len = length / n_seg
    dx = np.cos(ang) * seg_len
    dy = np.sin(ang) * seg_len
    pts = np.column_stack([start[0] + np.concatenate([[0.0], np.cumsum(dx)]),   # 算法系数
                           start[1] + np.concatenate([[0.0], np.cumsum(dy)])])
    return pts


def branch_curve(start, angle, length, width, depth,
                 curvature=0.0, jitter=0.0, seed=0,   # 算法系数
                 branch_per_level=2, branch_angle=0.55,   # 算法系数
                 length_decay=0.55, width_decay=0.5,   # 算法系数
                 length_jitter=0.2, min_width=1e-4):   # 算法系数
    """递归生成分叉脉络树。

    真实叶脉的特征：主脉分出侧脉，侧脉再分细脉，宽度逐级衰减。

    Args:
        start: 起点
        angle: 初始方向
        length: 主脉长度
        width: 主脉宽度
        depth: 递归层数（1 = 只有主脉）
        curvature/jitter/seed: 见 growth_curve
        branch_per_level: 每级分出几条
        branch_angle: 分支夹角（弧度）
        length_decay: 每级长度衰减
        width_decay: 每级宽度衰减

    Returns:
        list of (pts, width) —— 每条线段及其宽度
    """
    out: list[tuple[np.ndarray, float]] = []
    counter = {"i": 0}

    def rec(st, ang, ln, wd, lvl, sd):
        if lvl <= 0 or ln <= 0 or wd < min_width:
            return
        pts = growth_curve(st, ang, ln, curvature, jitter, seed=sd,
                           bend_profile="increasing" if lvl % 2 else "smooth")
        out.append((pts, wd))
        if lvl <= 1:
            return
        # 在脉干的后半段分叉
        for b in range(branch_per_level):
            frac = 0.35 + 0.55 * (b + 0.5) / branch_per_level      # 算法系数：分叉位置区间
            idx = int(frac * (len(pts) - 1))
            side = 1.0 if (b % 2 == 0) else -1.0   # 算法系数
            counter["i"] += 1
            njit = 1.0 + (rng_jitter(sd + counter["i"], length_jitter))   # 算法系数
            rec(pts[idx],
                ang + side * branch_angle * (1.0 + 0.18 * b),   # 算法系数：分支角递增
                ln * length_decay * njit,
                wd * width_decay,
                lvl - 1,
                sd + counter["i"] * 997)

    rec(start, angle, length, width, depth, seed)
    return out


def rng_jitter(seed, amount):
    return float(np.random.default_rng(seed).uniform(-amount, amount))


def rasterize_polyline(shape, pts, width, taper=0.0, aa=1.0):
    """把折线光栅化成抗锯齿的距离场。

    Args:
        shape: (h, w)
        pts: (n,2) 折线点集（图像坐标：x 沿列，y 沿行）
        width: 线半宽（像素）
        taper: 沿线宽衰减比例（0=等宽，1=末端归零）
        aa: 抗锯齿带宽（像素）

    Returns:
        (h,w) float32 ∈[0,1]
    """
    h, w = shape
    n = len(pts)
    if n < 2:
        return np.zeros(shape, dtype=np.float32)

    # 每个点一个宽度
    ws = width * (1.0 - taper * np.linspace(0.0, 1.0, n)) if taper > 0 else np.full(n, width)   # 算法系数

    # 包围盒裁剪，避免全图画
    x0 = int(max(0, np.floor(min(pts[:, 0].min() - ws.max() - aa, w - 1))))
    x1 = int(min(w, np.ceil(pts[:, 0].max() + ws.max() + aa) + 1))
    y0 = int(max(0, np.floor(min(pts[:, 1].min() - ws.max() - aa, h - 1))))
    y1 = int(min(h, np.ceil(pts[:, 1].max() + ws.max() + aa) + 1))
    if x1 <= x0 or y1 <= y0:
        return np.zeros(shape, dtype=np.float32)

    ys, xs = np.mgrid[y0:y1, x0:x1]
    best = np.full(ys.shape, np.inf, dtype=np.float64)

    # 逐段求点到线段的距离，取最小值
    for i in range(n - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy
        if L2 < 1e-12:
            continue
        t = ((xs - ax) * vx + (ys - ay) * vy) / L2
        t = np.clip(t, 0.0, 1.0)   # 算法系数
        px = ax + t * vx
        py = ay + t * vy
        d = np.hypot(xs - px, ys - py) - (ws[i] + (ws[i + 1] - ws[i]) * t)
        np.minimum(best, d, out=best)

    field = np.clip(1.0 - best / max(aa, 1e-6), 0.0, 1.0)   # 算法系数
    out = np.zeros(shape, dtype=np.float32)
    out[y0:y1, x0:x1] = field.astype(np.float32)
    return out


def bezier(p0, p1, p2, n=32):
    """二次贝塞尔曲线点集。"""
    t = np.linspace(0.0, 1.0, n)[:, None]   # 算法系数
    p0 = np.asarray(p0, dtype=np.float64); p1 = np.asarray(p1, dtype=np.float64)
    p2 = np.asarray(p2, dtype=np.float64)
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2


def catmull_rom(points, n_per_seg=16):
    """Catmull-Rom 样条：过控制点的光滑曲线。"""
    P = np.asarray(points, dtype=np.float64)
    if len(P) < 2:
        return P
    if len(P) == 2:
        return np.linspace(P[0], P[1], n_per_seg)
    ext = np.vstack([P[0] - (P[1] - P[0]), P, P[-1] + (P[-1] - P[-2])])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t = np.linspace(0.0, 1.0, n_per_seg, endpoint=False)[:, None]   # 算法系数
        out.append(0.5 * ((2 * p1) + (-p0 + p2) * t +
                          (2 * p0 - 5 * p1 + 4 * p2 - p3) * t ** 2 +
                          (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(P[-1][None, :])
    return np.vstack(out)


def noise_displace(pts, noise_fn, amp):
    """用法线方向噪声位移折线，制造自然不规则。"""
    P = np.asarray(pts, dtype=np.float64)
    if amp <= 0 or len(P) < 2:
        return P
    d = np.gradient(P, axis=0)
    ln = np.linalg.norm(d, axis=1, keepdims=True)
    normal = np.column_stack([-d[:, 1], d[:, 0]]) / np.maximum(ln, 1e-9)
    n = np.asarray([noise_fn(float(x), float(y)) for x, y in P], dtype=np.float64)
    return P + normal * (n * amp)[:, None]


def outline_following_curve(base_xy, half_profile, side, reach, size,
                            curvature=0.0, jitter=0.0, seed=0, n_seg=64):
    """沿轮廓走向的脉线：从基部一点出发，**跟随瓣片边缘**收拢。

    为什么必须这样做（docs/85 §1.1 实测）：
    固定扩散角的扇形脉，弧长预算会被横向铺开吃掉 —— 实测 spread=1.15 时
    要让脉到达先端需要 1600px 弧长（画幅仅 512px），因此脉只能覆盖下方 67%，
    先端区完全没有脉。真实花瓣的脉能放射又到先端，是因为**瓣片在先端收窄，
    脉的方向必须跟着轮廓一起收拢**。

    Args:
        base_xy: 起点 (x, y)，图像坐标
        half_profile: 局部半宽序列（长度 n_seg+，从基部到先端）
        side: -1 左 / +1 右
        reach: 该脉最终到达边缘的比例 [0,1]（0=沿中轴，1=贴边缘）
        size: 画幅边长
        curvature: 附加弯曲
        jitter: 位置抖动
        seed: 随机种子
        n_seg: 段数

    Returns:
        (n_seg+1, 2) 折线点集
    """
    rng = np.random.default_rng(seed)
    hp = np.asarray(half_profile, dtype=np.float64)
    if hp.size < 2:
        return np.array([base_xy], dtype=np.float64)
    # 重采样到 n_seg+1，保证与段数对齐
    if hp.size != n_seg + 1:
        hp = np.interp(np.linspace(0.0, 1.0, n_seg + 1),
                       np.linspace(0.0, 1.0, hp.size), hp)

    # 目标横向位置：从基部中线 → 逐渐贴向边缘（reach 控制最终贴边程度）
    ts = np.linspace(0.0, 1.0, n_seg + 1)
    # 用 ts^0.6 让脉较早离开中线（toward 边缘），末端完全贴边
    ease = np.power(np.clip(ts, 0.0, 1.0), 0.6)
    target_x = side * hp * reach * ease

    # 起点在基部中线附近
    x0 = base_xy[0]
    y0 = base_xy[1]
    y1 = 0.0
    y = y0 + (y1 - y0) * ts

    # 沿 y 方向推进，同时跟随 target_x
    x = x0 + (target_x - x0) * ts
    if jitter > 0:
        x = x + rng.normal(0.0, jitter * size * canon("geom.coef", "curve_jitter_ratio"),
                               n_seg + 1) * (1.0 - ease * 0.5)   # 形态系数：曲线抖动幅度

    # 附加弯曲（与轮廓走向叠加）
    if curvature != 0.0:
        x = x + side * curvature * np.sin(np.pi * ts) * size * 0.05

    return np.column_stack([x, y])
