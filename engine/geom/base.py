# -*- coding: utf-8 -*-
"""几何层基类与公共工具。

依据：docs/70 §3.2 生成器接口 + docs/00 §2.1 坐标系。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..resolve import ResolvedProfile

__all__ = ["MeshData", "TextureSet", "MaterialSpec", "OrganGenerator",
           "outline_shapes", "smoothstep", "lerp"]


@dataclass
class MeshData:
    """纯 numpy 网格数据，不依赖 Blender。"""
    verts: np.ndarray            # (N, 3) float32
    faces: np.ndarray            # (M, k) int32
    uvs: np.ndarray              # (N, 2) float32
    normals: np.ndarray | None = None


@dataclass
class TextureSet:
    """贴图图层集合，全部为 (H, W, C) float32，值域 [0,1]。"""
    albedo: np.ndarray | None = None
    mask: np.ndarray | None = None
    normal: np.ndarray | None = None
    roughness: np.ndarray | None = None
    sss: np.ndarray | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class MaterialSpec:
    """PBR 材质参数（与渲染器无关）。"""
    base_color: tuple[float, float, float] = (0.8, 0.8, 0.8)  # 结构常数：dataclass 占位
    roughness: float = 0.5
    metallic: float = 0.0
    clearcoat: float = 0.0
    sss_strength: float = 0.0
    sss_tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    sheen: float = 0.0
    anisotropy: float = 0.0
    translucency: float = 0.0


class OrganGenerator(ABC):
    """所有器官生成器的统一接口（docs/70 §3.2）。"""

    @property
    @abstractmethod
    def organ_codes(self) -> tuple[str, ...]:
        """本生成器负责的器官 code。"""

    @property
    def primitive(self) -> str:
        """几何原语名（sheet/sweep/revolute/composite/special）。"""
        return "unknown"

    def build_mesh(self, rp: ResolvedProfile) -> MeshData | None:
        return None

    def build_texture(self, rp: ResolvedProfile) -> TextureSet | None:
        return None

    def build_material(self, rp: ResolvedProfile) -> MaterialSpec:
        return MaterialSpec()


# ---------------- 公共工具 ----------------

def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x):
    """标准 smoothstep，支持数组。"""
    x = np.asarray(x, dtype=np.float64)
    if abs(e1 - e0) < 1e-12:
        return (x >= e1).astype(np.float64)
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# 宽度包络基准曲线：给定轮廓形 code 返回 (widest_point 默认, 包络指数)
OUTLINE_PROFILES: dict[str, tuple[float, float]] = {
    "ovate":         (0.35, 0.75),
    "obovate":       (0.65, 0.75),
    "lanceolate":    (0.40, 1.30),
    "oblanceolate":  (0.60, 1.30),
    "elliptic":      (0.50, 1.00),
    "orbicular":     (0.50, 0.55),
    "spatulate":     (0.70, 0.60),
    "ligulate":      (0.55, 1.60),
    "cordate":       (0.55, 0.80),
    "oblique":       (0.50, 0.85),
    "linear":        (0.50, 1.90),
    "oblong":        (0.50, 1.10),
    "reniform":      (0.45, 0.65),
    "hastate":       (0.35, 0.80),
    "sagittate":     (0.35, 0.80),
    "peltate":       (0.50, 0.60),
    "truncate":      (0.55, 0.90),
}


def outline_shapes() -> list[str]:
    return sorted(OUTLINE_PROFILES.keys())


def width_envelope(t: np.ndarray, widest_point: float = 0.5,
                   exponent: float = 1.0,
                   base_taper: float = 1.0,
                   apex_taper: float = 1.0) -> np.ndarray:
    """宽度包络 w(t)，t ∈ [0,1]，归一化半宽 ∈ [0,1]。

    经典「超椭圆」构造，C^∞ 光滑、端点自然闭合：

        w(t) = [ 1 - |2g-1|^n ]^(1/n)

    n=2 为椭圆，n>2 更饱满（近矩形），n<2 更尖。
    端点处导数有限，不会产生阶跃或尖刺。

    参数：
        widest_point: 最宽处位置 ∈ [0.10, 0.90]
        exponent: 超椭圆指数 n = 2 * exponent
    """
    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    wp = float(np.clip(widest_point, 0.10, 0.90))
    # exponent<1 → n→2（椭圆，圆润）；exponent>1 → n→5（近矩形，饱满）
    n = float(np.clip(2.0 + 3.0 * (max(0.35, float(exponent)) - 0.5) / 0.7, 2.0, 5.5))

    g = np.where(t <= wp, 0.5 * (t / wp), 0.5 + 0.5 * ((t - wp) / (1.0 - wp)))
    g = np.clip(g, 0.0, 1.0)
    s_ = np.abs(2.0 * g - 1.0)
    w = np.clip(1.0 - s_ ** n, 0.0, 1.0) ** (1.0 / n)
    if not np.all(np.isfinite(w)):
        return np.zeros_like(t)
    return np.clip(w, 0.0, 1.0)


