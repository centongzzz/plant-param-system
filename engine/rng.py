# -*- coding: utf-8 -*-
"""确定性随机源。

设计依据：docs/00 §6.1 种子体系 + §6.5 随机性作用域。

核心约束：
  - 禁止使用 random 模块的全局状态
  - 同一 (global_seed, field_path) 永远产出同一子种子
  - 改一个参数的种子不影响任何其他参数
"""
from __future__ import annotations

import hashlib
from typing import Sequence

import numpy as np

__all__ = ["derive_seed", "sub_rng", "rng_for", "noise2d"]


def derive_seed(global_seed: int, path: str) -> int:
    """从 (全局种子, 字段路径) 派生稳定子种子。

    >>> derive_seed(42, "geometry.outline_noise") == derive_seed(42, "geometry.outline_noise")
    True
    >>> derive_seed(42, "a") == derive_seed(43, "a")
    False
    """
    payload = f"{int(global_seed)}:{path}".encode("utf-8")
    digest = hashlib.blake2b(payload, digest_size=8).digest()
    return int.from_bytes(digest, "big")


def sub_rng(global_seed: int, path: str) -> np.random.Generator:
    """返回该路径专属的 numpy Generator（独立，不受其他路径影响）。"""
    return np.random.default_rng(derive_seed(global_seed, path))


# 别名，保持 API 可读性
rng_for = sub_rng


def noise2d(shape: Sequence[int], frequency: float, seed: int,
            octaves: int = 1, lacunarity: float = 2.0,
            gain: float = 0.5) -> np.ndarray:
    """值噪声（分形叠加），输出归一到 [0, 1]。

    纯 numpy 实现，不依赖第三方噪声库，保证跨平台确定性。

    Args:
        shape: 输出网格尺寸，如 (H, W)
        frequency: 基准周期数（沿较长边）
        seed: 随机种子
        octaves: 叠加层数
        lacunarity: 每层频率倍数
        gain: 每层振幅衰减

    Returns:
        shape 形状的 float32 数组，值域 [0, 1]
    """
    h, w = int(shape[0]), int(shape[1])
    rng = np.random.default_rng(int(seed) & 0xFFFFFFFFFFFFFFFF)
    acc = np.zeros((h, w), dtype=np.float64)
    amp = 1.0
    total_amp = 0.0
    freq = max(1.0, float(frequency))

    for _ in range(max(1, int(octaves))):
        gh = max(2, int(np.ceil(freq * h / max(h, w))) + 2)
        gw = max(2, int(np.ceil(freq * w / max(h, w))) + 2)
        lattice = rng.random((gh, gw))
        # 用 numpy 的线性插值做上采样（确定性、无外部依赖）
        yi = np.linspace(0, gh - 1, h)
        xi = np.linspace(0, gw - 1, w)
        y0 = np.floor(yi).astype(int).clip(0, gh - 2)
        x0 = np.floor(xi).astype(int).clip(0, gw - 2)
        ty = (yi - y0)[:, None]
        tx = (xi - x0)[None, :]
        # 平滑插值权重（smoothstep）
        sy = ty * ty * (3 - 2 * ty)
        sx = tx * tx * (3 - 2 * tx)
        v00 = lattice[np.ix_(y0, x0)]
        v01 = lattice[np.ix_(y0, x0 + 1)]
        v10 = lattice[np.ix_(y0 + 1, x0)]
        v11 = lattice[np.ix_(y0 + 1, x0 + 1)]
        layer = (v00 * (1 - sx) * (1 - sy) + v01 * sx * (1 - sy) +
                 v10 * (1 - sx) * sy + v11 * sx * sy)
        acc += amp * layer
        total_amp += amp
        amp *= gain
        freq *= lacunarity

    acc /= total_amp
    lo, hi = float(acc.min()), float(acc.max())
    if hi - lo < 1e-12:
        return np.zeros((h, w), dtype=np.float32)
    return ((acc - lo) / (hi - lo)).astype(np.float32)
