# -*- coding: utf-8 -*-
"""三角形-三角形相交：分离轴定理（SAT）。

**为什么换掉 Möller**：Möller 的区间法在**近共面**时退化（交线方向 D → 0），
我原来的实现直接把它判为相交 → 相邻花瓣大量近平行三角形被误判，
假阳性高达 60 倍（实测 16320 vs 真实 257）。

SAT 是精确判据：两个凸多面体不相交 ⟺ 存在一条分离轴。
三角形需要检查 11 条轴：
  2 条 = 两个面法线
  9 条 = 两边边向量叉积（3×3）
"""
from __future__ import annotations

import numpy as np

__all__ = ["moller_tt_arrays", "sat_tri_tri"]


def _sphere_prefilter(A, B):
    """球体预筛：包围球不相交的直接排除（省掉 11 轴投影）。"""
    cenA = A.mean(1)
    cenB = B.mean(1)
    rA = np.linalg.norm(A - cenA[:, None, :], axis=-1).max(-1)
    rB = np.linalg.norm(B - cenB[:, None, :], axis=-1).max(-1)
    d = np.linalg.norm(cenA - cenB, axis=-1)
    return d <= (rA + rB)


def sat_tri_tri(A, B, eps=1e-9):
    """向量化分离轴三角形相交测试。

    Args:
        A, B: (m,3,3) 三角形集（逐对）
    Returns:
        (m,) bool
    """
    a0, a1, a2 = A[:, 0], A[:, 1], A[:, 2]
    b0, b1, b2 = B[:, 0], B[:, 1], B[:, 2]

    # A/B 的边
    ae = [a1 - a0, a2 - a1, a0 - a2]
    be = [b1 - b0, b2 - b1, b0 - b2]

    # 面法线
    nA = np.cross(a1 - a0, a2 - a0)
    nB = np.cross(b1 - b0, b2 - b0)

    axes = [nA, nB]
    for u in ae:
        for v in be:
            axes.append(np.cross(u, v))

    # 球体预筛：大概率不相交的直接置 False
    alive = _sphere_prefilter(A, B)
    for ax in axes:
        # 归一化（避免量级差）
        ln = np.linalg.norm(ax, axis=-1, keepdims=True)
        ok = ln[:, 0] > 1e-12
        axn = np.divide(ax, np.maximum(ln, 1e-12))

        pa = np.stack([np.sum(a * axn, -1) for a in (a0, a1, a2)], -1)
        pb = np.stack([np.sum(b * axn, -1) for b in (b0, b1, b2)], -1)
        a_min, a_max = pa.min(-1), pa.max(-1)
        b_min, b_max = pb.min(-1), pb.max(-1)

        sep = (a_max < b_min - eps) | (b_max < a_min - eps)
        # 退化轴（平行边叉积为零）不构成分离轴
        alive &= ~(sep & ok)
    return alive


def sat_tri_tri_depth(A, B, eps=1e-9):
    """同 sat_tri_tri，但额外给出**最小穿透深度**（各分离轴上的最小重叠区间）。

    用途：区分「真穿过」与「相切/擦过」——
    相切时重叠深度 ≈ 0，真穿插时 > 0。
    docs/94 原则④：廉价代理不能用于验收 → 验收仍用 SAT，
    但用深度阈值把数值噪声挡掉。

    Args:
        A, B: (m,3,3) 三角形集（逐对）
    Returns:
        (m,) bool 是否相交, (m,) float 穿透深度（mm）
    """
    a0, a1, a2 = A[:, 0], A[:, 1], A[:, 2]
    b0, b1, b2 = B[:, 0], B[:, 1], B[:, 2]
    ae = [a1 - a0, a2 - a1, a0 - a2]
    be = [b1 - b0, b2 - b1, b0 - b2]
    nA = np.cross(a1 - a0, a2 - a0)
    nB = np.cross(b1 - b0, b2 - b0)
    axes = [nA, nB]
    for u in ae:
        for v in be:
            axes.append(np.cross(u, v))
    alive = _sphere_prefilter(A, B)
    depth = np.full(len(A), np.inf)
    for ax in axes:
        ln = np.linalg.norm(ax, axis=-1, keepdims=True)
        ok = ln[:, 0] > 1e-12
        axn = np.divide(ax, np.maximum(ln, 1e-12))
        pa = np.stack([np.sum(a * axn, -1) for a in (a0, a1, a2)], -1)
        pb = np.stack([np.sum(b * axn, -1) for b in (b0, b1, b2)], -1)
        ov = np.minimum(pa.max(-1), pb.max(-1)) - np.maximum(pa.min(-1), pb.min(-1))
        sep = ov < -eps
        alive &= ~(sep & ok)
        depth = np.minimum(depth, np.where(ok, np.maximum(ov, 0.0), np.inf))
    depth[~alive] = 0.0
    return alive, depth


# 兼容旧名
def moller_tt_arrays(A, B):
    return sat_tri_tri(A, B)
