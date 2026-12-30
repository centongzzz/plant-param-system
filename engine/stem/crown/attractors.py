# -*- coding: utf-8 -*-
"""包络内确定性蓝噪声吸引点（SCA 的点云层；Runions et al. 2007）。

为什么是点云（docs/209 §3）：
    空间殖民算法把「长成什么形状」交给包络内的目标点云，把「怎么分枝」交给
    局部植物学规则（叶序方位、分枝角、顶端优势、管径）——两层解耦。

确定性：同 seed ⇒ 同点集（docs/209 §6 前置条件）。
"""
from __future__ import annotations

import math

import numpy as np

from .envelope import CrownEnvelope


class PointGrid:
    """均匀网格空间索引（最近邻 / 半径内查询）。"""

    def __init__(self, pts, cell: float):
        self.cell = float(cell)
        self.pts = np.asarray(pts, float).reshape(-1, 3)
        self.cells = {}
        for i, p in enumerate(self.pts):
            self.cells.setdefault(self._key(p), []).append(i)

    def _key(self, p):
        c = self.cell
        return (int(math.floor(p[0] / c)), int(math.floor(p[1] / c)), int(math.floor(p[2] / c)))

    def query(self, p, radius: float, mask=None):
        """半径内的点索引（mask=None 表示全部；否则只取 mask 为真的）。"""
        c = self.cell
        k = self._key(p)
        n = int(math.ceil(radius / c))
        out = []
        for dx in range(-n, n + 1):
            for dy in range(-n, n + 1):
                for dz in range(-n, n + 1):
                    idx = self.cells.get((k[0] + dx, k[1] + dy, k[2] + dz))
                    if not idx:
                        continue
                    if mask is None:
                        out.extend(idx)
                    else:
                        out.extend([i for i in idx if mask[i]])
        if not out:
            return np.zeros(0, dtype=int)
        arr = np.asarray(out, dtype=int)
        d = np.linalg.norm(self.pts[arr] - np.asarray(p, float)[None, :], axis=1)
        return arr[d <= radius]

    def nearest(self, p, radius: float, mask=None):
        """→ (index, distance)；无命中返回 (-1, inf)。"""
        idx = self.query(p, radius, mask)
        if len(idx) == 0:
            return -1, float("inf")
        d = np.linalg.norm(self.pts[idx] - np.asarray(p, float)[None, :], axis=1)
        k = int(np.argmin(d))
        return int(idx[k]), float(d[k])


def target_count(env: CrownEnvelope, spacing_mm: float) -> int:
    """目标吸引点数 ≈ 包络体积 / 间距³（各向同性体素化口径）。"""
    v = env.shell_volume()
    n = int(round(v / max(spacing_mm ** 3, 1e-9)))
    return int(max(24, n))


def _band_sample(env: CrownEnvelope, rng, spacing_mm: float, lo_fn, hi_fn,
                 target: int, max_attempts: int, grid=None):
    """在「随高度变化的半径带」[lo(y), hi(y)] 内做 dart-throwing 泊松盘采样。

    grid 跨带共享 ⇒ **全局最小间距**成立（壳层点会挡住贴边的内部点）。
    """
    if grid is None:
        grid = PointGrid(np.zeros((0, 3)), cell=max(spacing_mm, 1e-6))
    accepted = []
    attempts = 0
    while len(accepted) < target and attempts < max_attempts:
        attempts += 1
        m = max(8, target // 2)
        y = rng.uniform(env.y_base, env.y_top, m)
        lo = np.asarray(lo_fn(y), float)
        hi = np.asarray(hi_fn(y), float)
        ok_band = hi > lo
        u = rng.random(len(y))
        r = np.where(ok_band, np.sqrt(lo * lo + (hi * hi - lo * lo) * u), 0.0)
        th = rng.uniform(0.0, 2.0 * np.pi, len(y))
        cand = np.stack([r * np.cos(th), y, r * np.sin(th)], axis=1)
        for q in cand[ok_band]:
            if len(accepted) >= target:
                break
            if grid.query(q, spacing_mm).size:
                continue
            grid = PointGrid(np.vstack([grid.pts, q[None, :]]), cell=max(spacing_mm, 1e-6))
            accepted.append(q)
    return accepted, grid


def sample_attractors(env: CrownEnvelope, seed: int, spacing_mm: float,
                      margin_mm: float = 0.0, oversample: int = 26,
                      max_count: int = 4000, shell_ratio: float = 0.25,
                      interior_frac: float = 0.25, trunk_clear_mm: float = 0.0,
                      min_count: int = 64):
    """在包络内做 dart-throwing 泊松盘采样（最小间距 spacing_mm）。

    两带（乔木学合理：木质骨架在冠缘，冠内空膛由叶填满）：
      · 壳层 r ∈ [(1−shell)·r_env, r_env − margin]  —— 决定**剪影**
      · 内部 r ∈ [trunk_clear, (1−shell)·r_env]      —— 给冠内次级枝（占 interior_frac）

    两带**分别采样**（各带内部保证最小间距；跨带的间距约束放宽，边界处可能更近），
    这样两带的**数量比例**由参数直接控制，不受采样密度差异干扰。

    返回 (n,3) 数组，顺序确定；同 seed 必得同结果。
    """
    rng = np.random.default_rng(int(seed))
    n_t = min(target_count(env, spacing_mm), int(max_count))
    # **窄冠补偿**：体积小的冠（锥形）按体积算出来的点数太少（实测 19 个 ⇒ 冠太稀），
    # 这里给一个下限，并按体积反算实际间距（spacing_eff ≤ 名义间距 ⇒ 最小间距仍成立）。
    n_t = max(int(min_count), n_t)
    vol = env.shell_volume()
    spacing_eff = min(float(spacing_mm), (vol / max(n_t, 1)) ** (1.0 / 3.0))
    n_shell = int(round(n_t * (1.0 - float(interior_frac))))
    n_inner = max(0, n_t - n_shell)
    max_attempts = max(64, int(oversample))

    def shell_lo(y):
        return np.asarray(env.radius_at(y), float) * (1.0 - float(shell_ratio))

    def shell_hi(y):
        lim = np.asarray(env.radius_at(y), float)
        # 内缩量按**局部半径**封顶：窄冠（锥形）时固定 margin 会把壳层带压成空集
        m = np.minimum(margin_mm, 0.5 * float(shell_ratio) * lim)
        return np.maximum(lim - m, 0.0)

    def inner_lo(y):
        return np.full(len(np.atleast_1d(y)), float(trunk_clear_mm))

    def inner_hi(y):
        return shell_lo(y)

    shell, grid = _band_sample(env, rng, spacing_eff, shell_lo, shell_hi, n_shell,
                              max_attempts, None)
    inner, _grid = _band_sample(env, rng, spacing_eff, inner_lo, inner_hi, n_inner,
                                max_attempts, grid)
    out = shell + inner
    if not out:
        return np.zeros((0, 3), float)
    return np.asarray(out, float)
