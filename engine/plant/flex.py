# -*- coding: utf-8 -*-
"""flex 摆幅权重（风动顶点动画）逐顶点赋值。

flex: 0 = 锚定不动，1 = 最大摆动。按「器官类型 × 分枝层级 × 段内轴向」渐变：
  · 茎/枝：段基锚定在母枝/根颈，段梢放开；层级（order）越高越柔。
  · 叶片：叶基留一点柔度，叶尖/叶缘最柔。
  · 花/果：跟随所在枝梢，自身不摆（固定 0）。

这是纯派生渲染参数，不进几何缓存指纹；缺轴向信息时退化为类型基准常量，
保证逐顶点都有值、不出现 NaN。
"""
from __future__ import annotations

import numpy as np

try:
    from ..flower._defaults import _d
except ImportError:  # 包外直跑兜底
    from engine.flower._defaults import _d


def _clamp01(a) -> np.ndarray:
    return np.clip(np.asarray(a, np.float64), 0.0, 1.0)


def _axial_u(mesh) -> np.ndarray:
    """段内归一化轴向 u：0(基) → 1(梢)。

    优先枝段自带的 `_u`/`_uu`；都缺或退化为常量时，按包围盒最长轴归一化。
    """
    n = mesh.n_verts
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    for attr in ("_u", "_uu"):
        arr = getattr(mesh, attr, None)
        if arr is not None and len(arr) == n:
            u = _clamp01(np.asarray(arr, np.float64))
            if u.max() - u.min() > 1e-6:
                return u
    P = np.asarray(mesh.positions, np.float64).reshape(-1, 3)
    lo, hi = P.min(0), P.max(0)
    ax = int(np.argmax(hi - lo))
    span = max(hi[ax] - lo[ax], 1e-9)
    return _clamp01((P[:, ax] - lo[ax]) / span)


def flex_stem(mesh, order: int = 0, f_base: float = 0.0):
    """茎/枝段：层级越高越柔；段内从继承基部 f_base 累积到段梢目标。

    f_base 为该枝根部继承自母枝着生点的柔度（主干根颈为 0）。段内不再
    从 0 起步，而是 ``f_base + (tier - f_base)·u^curve``，使柔度沿枝树
    连续累积、末梢最大；不传 f_base 时退化为旧的段内自基部 0 起步。
    """
    if mesh is None:
        return mesh
    n = mesh.n_verts
    if n == 0:
        mesh.flex = np.zeros(0, np.float32)
        return mesh
    base = float(_d("plant.coef.flex_base_stem", 0.12))
    order_gain = float(_d("plant.coef.flex_order_gain", 0.10))
    curve = float(_d("plant.coef.flex_curve_stem", 1.6))
    tier = min(1.0, base + order_gain * max(0, int(order)))
    f_base = float(np.clip(f_base, 0.0, tier))
    u = _axial_u(mesh)
    mesh.flex = _clamp01(f_base + (tier - f_base) * np.power(u, curve)).astype(np.float32)
    return mesh


def flex_at(parent_mesh, u_target: float) -> float:
    """母枝在轴向 u_target 处的柔度（供子枝根部继承）。

    按母枝自带的 `_u` 轴向通道线性插值；缺轴向通道时退回母枝基部柔度
    （flex 最小值），不臆造中间值。

    **u_target=None 视为母枝梢部（u=1）**：调用方拿不到明确着生点时确实会传 None
    （包络生长路径只记 parent 索引、不记 parent_u）。旧实现把 None 直接丢进
    np.interp ⇒ 结果 NaN ⇒ flex_stem 的 f_base=NaN ⇒ 整枝 flex 全 NaN ⇒
    顶点色 alpha 变 NaN ⇒ 整段茎在画面上直接空缺（不是透明）。
    """
    if parent_mesh is None:
        return 0.0
    fl = np.asarray(getattr(parent_mesh, "flex", None), np.float64)
    if fl.size == 0:
        return 0.0
    uu = getattr(parent_mesh, "_u", None)
    if uu is None or len(uu) != fl.size:
        return float(fl.min())
    uu = _clamp01(np.asarray(uu, np.float64))
    o = np.argsort(uu)
    u_t = 1.0 if u_target is None else float(u_target)
    return float(np.interp(_clamp01(np.asarray(u_t)), uu[o], fl[o]))


def flex_leaf(mesh):
    """叶片：叶基留一点柔度，叶尖/叶缘最柔；轴向取 uv.v，缺 uv 退化为段内轴向。"""
    n = mesh.n_verts
    if n == 0:
        mesh.flex = np.zeros(0, np.float32)
        return mesh
    base = float(_d("plant.coef.flex_base_leaf", 0.35))
    tip = float(_d("plant.coef.flex_tip_leaf", 0.90))
    curve = float(_d("plant.coef.flex_curve_leaf", 1.1))
    uv = getattr(mesh, "uvs", None)
    if uv is not None and len(uv) == n:
        v = _clamp01(np.asarray(uv, np.float64).reshape(n, -1)[:, 1])
    else:
        v = _axial_u(mesh)
    flex = base + (tip - base) * np.power(v, curve)
    mesh.flex = _clamp01(flex).astype(np.float32)
    return mesh


def flex_fixed(mesh, value: float = 0.0):
    """花/果等跟随部件：自身不摆，整段固定柔度值。"""
    mesh.flex = np.full(mesh.n_verts, float(value), np.float32)
    return mesh
