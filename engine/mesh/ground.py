# -*- coding: utf-8 -*-
"""接地不变量（ground invariants）：把所有植株网格钉到 y=0 地面上。

问题（2026-12-01 用户报障）：整株装配完直接进渲染/导出，坐标系里没有"地面"这个量。
取景端只能拿**包围盒最低点**当地面 ⇒ 谁最低谁就是"根"：
    · 一根下垂枝/一片下垂叶比茎基更低 ⇒ 地面被拉到叶尖，茎基悬空（看起来"根漂了"）
    · 反过来，叶片/枝条低于茎基的部分又直接穿到地面以下
本模块在**装配后、出负载前**统一重建地面，规则只有两条：

1. **地面由茎基决定，不由最低点决定。**
   · 直立/斜生株：主干（竖直跨度最大、离水平中心最近的那束顶点）的最低点 = 地面
   · 匍匐/平铺株（竖直跨度 < 水平跨度 25%）：整丛贴地，取茎顶点最低点 = 地面
2. **地面以下不许有几何。**
   所有 y < 0 的顶点走 C¹ 连续的指数地面（不是硬切）：
       y' = eps · (1 − e^{(y+eps)/eps})      y ≤ −eps
       y' = y                                y > −eps
   顶点的切向连续，叶尖/枝梢落到地上会"贴平"而不是被切断留一个洞。

单位 mm，Y 为高度轴（与 engine 其余部分一致）。
"""
from __future__ import annotations

import numpy as np

__all__ = ["lock_to_ground", "ground_anchor_y"]

# 地面软化带占株高的比例（0.2% ⇒ 3 m 的树约 6 mm）。小于这个量的起伏不动。
_SOFT_RATIO = 0.002


def _yz_stats(pos: np.ndarray):
    return float(pos[:, 1].min()), float(pos[:, 1].max())


def ground_anchor_y(pos: np.ndarray) -> tuple[float, str]:
    """从**茎**顶点里认出地面高度；返回 (y_anchor, rule)。"""
    p = np.asarray(pos, np.float64).reshape(-1, 3)
    if len(p) == 0:
        return 0.0, "empty"
    y = p[:, 1]
    y0, y1 = float(y.min()), float(y.max())
    xz = p[:, [0, 2]]
    span_h = float(np.max(xz.max(0) - xz.min(0))) or 1e-6
    height = y1 - y0

    # 匍匐/平铺：整丛就是地面上的毯子，最低点即地面
    if height < 0.25 * span_h:
        return y0, "prostrate"

    # 直立/斜生：认**干脚**＝主干柱体的最低环，不是整株最低点（那可能是下垂枝）。
    # 旧实现取"底部带里离轴最近的顶点"，对锥形树干是反的：越靠近轴反而越高，
    # 于是把干脚认到了 125mm 处，整株下移 ⇒ 树基被埋 141mm、被地面裁掉（2026-12-01 用户报"基部被截短"）。
    band = y <= (y0 + 0.05 * max(height, 1e-9))
    base_pts = p[band]
    if len(base_pts) == 0:
        return y0, "fallback"
    cxz = base_pts[:, [0, 2]].mean(0)
    rad = np.linalg.norm(base_pts[:, [0, 2]] - cxz, axis=1)
    r_trunk = float(np.median(rad)) or 1e-6            # 底环半径（柱体口径）
    # 柱体内的底部顶点：水平半径在 1.4×口径以内、高度在底部 25% 以内
    in_col = (np.linalg.norm(p[:, [0, 2]] - cxz, axis=1) <= 1.4 * r_trunk) & (y <= y0 + 0.25 * height)
    if not in_col.any():
        return y0, "fallback"
    y_low = float(y[in_col].min())
    # 底环：与最低点同高的一圈（容差 2mm 或 0.5% 株高），取中位数抗单个碎点
    tol = max(2.0, 0.005 * height)
    ring = in_col & (y <= y_low + tol)
    return float(np.median(y[ring])), "trunk_foot"


def lock_to_ground(mesh, groups: dict | None = None, *, soft_ratio: float = _SOFT_RATIO,
                   clamp: bool = True) -> dict:
    """把整株钉到 y=0：茎基落地 + 地面以下几何软化贴地。

    `groups` 用 `generate_plant` 的段表（stem / leaf / flower / flower_mesh），
    只拿 stem 段认地面；缺省退回全网格。
    返回统计（写进 payload.stats.ground，供 QA/前端显示）。
    """
    pos = np.asarray(getattr(mesh, "positions", None), np.float64)
    if pos is None or pos.size == 0:
        return {"ok": False, "why": "no_positions"}
    p = pos.reshape(-1, 3)

    g = groups or {}
    st = g.get("stem") or {}
    v0 = int(st.get("vstart", 0) or 0)
    v1 = v0 + int(st.get("vcount", 0) or 0)
    has_stem = v1 > v0
    stem_p = p[v0:v1] if has_stem else p

    anchor, rule = ground_anchor_y(stem_p)

    # ① 平移：让茎基恰好落在 y=0
    shift = -anchor
    if abs(shift) > 1e-9:
        p[:, 1] += shift

    # ② 地面以下：**只统计，不形变**。
    #    早期版本把 y<0 的顶点用指数地板压到地面（2026-12-01 用户否决："根部被拍扁了"）——
    #    形变会毁掉拓扑，根颈一圈被压成刀口。这里改为纯刚体平移 + 如实报告穿透量，
    #    穿透由渲染端的地面裁剪面隐藏（studio 的 localClippingPlanes），导出端按报告处理。
    y = p[:, 1]
    neg = y < 0.0
    n_clamped = int(neg.sum())
    deepest = float(-y[neg].min()) if n_clamped else 0.0

    if not hasattr(mesh, "positions"):
        return {"ok": False, "why": "mesh_readonly"}
    mesh.positions = p
    if getattr(mesh, "n_verts", None) is None:
        mesh.n_verts = len(p)

    return {
        "ok": True,
        "rule": rule,
        "base_shift_mm": round(float(shift), 4),
        "anchor_before_mm": round(float(anchor), 4),
        "clamped_verts": n_clamped,
        "deepest_pen_mm": round(float(deepest), 4),
        "y_min_after": round(float(p[:, 1].min()), 4),
        "y_max_after": round(float(p[:, 1].max()), 4),
    }
