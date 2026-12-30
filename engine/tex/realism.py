# -*- coding: utf-8 -*-
"""真实感场函数库（纯几何/数学，不含任何视觉调参）。

本模块只提供「场」，所有强度由调用方从档案参数传入。
禁止在这里写死任何影响观感的常数。
"""
from __future__ import annotations

import numpy as np

__all__ = ["edge_band_field", "distance_to_edge"]


def distance_to_edge(mask: np.ndarray, iterations: int = 12) -> np.ndarray:
    """用多尺度模糊估计到边缘的归一化距离 ∈ [0,1]（1=中心，0=边缘）。

    iterations 是数值近似精度，不是视觉参数。
    """
    m = mask.astype(np.float32)
    acc = m.copy()
    cur = m
    for _ in range(max(1, int(iterations))):
        cur = (cur + np.roll(cur, 1, 0) + np.roll(cur, -1, 0) +
               np.roll(cur, 1, 1) + np.roll(cur, -1, 1)) / 5.0
        acc += cur
    acc /= (iterations + 1)
    # 归一化：中心接近 mask 值，边缘接近 0
    peak = float(acc.max())
    if peak < 1e-9:
        return np.zeros_like(m)
    return np.clip(acc / peak, 0.0, 1.0).astype(np.float32)


def edge_band_field(mask: np.ndarray, width: float) -> np.ndarray:
    """边缘带场 ∈ [0,1]（1=紧贴边缘，0=超出 width 之外）。

    width 由调用方从参数传入（如 material.edge_attenuation_width）。
    """
    d = distance_to_edge(mask)            # 1=中心, 0=边缘
    if width <= 1e-6:
        return (d < 1.0).astype(np.float32)
    # 距边缘的归一化距离
    d_edge = 1.0 - d
    f = np.clip(1.0 - d_edge / width, 0.0, 1.0)
    return (f * f * (3 - 2 * f)).astype(np.float32)
