# -*- coding: utf-8 -*-
"""L4 斑纹层。依据：docs/71 §6 + docs/00 §8 图案类型。"""
from __future__ import annotations
import numpy as np
from ..resolve import ResolvedProfile
from ..rng import derive_seed

__all__ = ["build_pattern"]

def _i(d, key):
    """取整型参数；未填返回 None（由调用方决定是否必需）。"""
    x = d.get(key)
    if x is None:
        return None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None




def build_pattern(rp: ResolvedProfile, size: int = 1024,
                  mask: np.ndarray | None = None) -> np.ndarray:
    pt = rp.get("pattern") or {}
    ptype = pt.get("pattern_type") or "none"
    if ptype == "none":
        return np.zeros((size, size), dtype=np.float32)
    meta = rp.get("meta") or {}
    pseed = pt.get("pattern_seed")
    seed = int(pseed) if pseed is not None else derive_seed(int(meta.get("global_seed") or 0), "pattern")
    # 朝向：行 0 = 顶部 = 先端（V=1）
    v = np.linspace(1.0, 0.0, size); u = np.linspace(0.0, 1.0, size)
    V, U = np.meshgrid(v, u, indexing="ij"); X = U - 0.5
    out = np.zeros((size, size), dtype=np.float32)
    rng = np.random.default_rng(seed)
    pos = pt.get("pattern_position") or "whole"

    if ptype in ("spots", "speckle", "cluster"):
        n = min(max(_i(pt, "spot_count"), 0), 200)
        sz = pt.get("spot_size")
        smin = float(sz.get("min")) if isinstance(sz, dict) else 0.01      # 算法系数
        smax = float(sz.get("max")) if isinstance(sz, dict) else 0.03      # 算法系数
        for _ in range(n):
            cx = rng.uniform(-0.35, 0.35)
            if pos == "base": cy = rng.uniform(0.0, 0.3)
            elif pos == "apex": cy = rng.uniform(0.7, 1.0)
            elif pos == "middle": cy = rng.uniform(0.3, 0.7)
            else: cy = rng.uniform(0.05, 0.95)
            r = rng.uniform(smin, smax)
            d = np.sqrt((X - cx) ** 2 + (V - cy) ** 2)
            out = np.maximum(out, np.clip(1.0 - d / max(r, 1e-4), 0.0, 1.0))
    elif ptype == "stripes":
        w = float(pt.get("stripe_width"))
        sp = max(float(pt.get("stripe_spacing")), 1e-3)
        d = pt.get("stripe_direction") or "parallel"
        if d == "radial": phase = np.arctan2(X, V) / (2 * np.pi)
        elif d == "diagonal": phase = (X + V) / sp
        else: phase = X / sp
        out = (np.abs(np.sin(phase * np.pi)) < w / sp).astype(np.float32)
    elif ptype == "radial_lines":
        n = max(4, _i(pt, "spot_count"))
        ang = np.arctan2(X, V)
        out = (np.abs(np.sin(ang * n / 2.0)) > 0.92).astype(np.float32) * V   # 算法系数：射线阈值
    elif ptype in ("blotch", "bullseye"):
        cy = 0.15 if ptype == "blotch" else 0.5   # 算法系数：斑块中心位置
        r = np.sqrt((X / 0.5) ** 2 + ((V - cy) / 0.35) ** 2)
        out = np.clip(1.0 - r, 0.0, 1.0) ** 0.7
    elif ptype == "band":
        out = np.clip(1.0 - np.abs(V - 0.5) * 6.0, 0.0, 1.0)

    fe = float(pt.get("pattern_feather"))
    for _ in range(max(1, int(fe * 8))):
        out = (out + np.roll(out, 1, 0) + np.roll(out, -1, 0) +
               np.roll(out, 1, 1) + np.roll(out, -1, 1)) / 5.0
    return np.clip(out, 0.0, 1.0).astype(np.float32)
