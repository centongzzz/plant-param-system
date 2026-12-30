# -*- coding: utf-8 -*-
"""L5 微观法线 + L6 粗糙度（完全参数驱动）。

参数：micro_noise_frequency / micro_noise_amplitude / micro_octaves /
      micro_lacunarity / micro_gain / bump_scale / normal_strength /
      roughness / surface_noise_on_roughness
"""
from __future__ import annotations

import numpy as np

from ..resolve import ResolvedProfile
from ..rng import derive_seed, noise2d

__all__ = ["build_normal", "build_roughness"]

# surface_quality → roughness 基准 —— 算法系数（材质学定义，docs/00 §6）
SURFACE_ROUGH = {  # 算法系数：材质学定义的粗糙度基准
    "waxy": 0.15,     "glossy": 0.30, "velvety": 0.75, "succulent": 0.40,
                 "thin_membranous": 0.55, "translucent": 0.35, "wrinkled": 0.65}


_CANON = None


def _canon(mod, key, default=0.0):
    global _CANON
    if _CANON is None:
        try:
            import json as _json
            from ..loader import SCHEMA_DIR as _SD
            fp = _SD / "_param_defaults.json"
            _CANON = _json.load(open(fp, encoding="utf-8")) if fp.exists() else {}
        except Exception:
            _CANON = {}
    return _CANON.get(mod + "." + key, default)


def _fv(d, mod, key, default=0.0):
    x = d.get(key) if isinstance(d, dict) else None
    if x is None:
        x = _canon(mod, key, default)
    return float(x)


def _v(d, k, default):
    x = d.get(k)
    return default if x is None else float(x)



def _i(d, key):
    """取整型参数；未填返回 None（由调用方决定是否必需）。"""
    x = d.get(key)
    if x is None:
        return None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def build_normal(rp: ResolvedProfile, size: int = 1024,
                 vein: np.ndarray | None = None,
                 mask: np.ndarray | None = None) -> np.ndarray:
    """法线贴图：微观起伏 + 脉纹凸起。

    依据 docs/71 §5：「vein_bump_strength 同时写入 L5 法线」。

    微观高度按 epidermal_cell 走不同结构（docs/10 §3.1.4）：
      conical       锥形乳头细胞 → 正交点阵（半球凸起）
      flat_striated 扁平条纹细胞 → 平行条带
      trichome      表皮毛       → 细长条纹（沿 striation_direction）
      smooth        光滑         → 无微观高度
    amplitude 直接作为微观高度幅度（不做归一化，否则幅度参数失效）。

    混合后统一归一化，再乘 normal_strength。
    """
    srf = rp.get("surface") or {}
    mat = rp.get("material") or {}
    vn = rp.get("venation") or {}
    meta = rp.get("meta") or {}
    seed = derive_seed(int(meta.get("global_seed") or 0), "surface.micro")

    cell = (srf.get("epidermal_cell") or "smooth").strip()
    freq = _fv(srf, "surface", "micro_noise_frequency")
    amp = float(np.clip(_fv(srf, "surface", "micro_noise_amplitude"), 0.0, 1.0))
    octaves = _i(srf, "micro_octaves") or 1
    lac = _fv(srf, "surface", "micro_lacunarity")
    gain = _fv(srf, "surface", "micro_gain")
    bump = _fv(srf, "surface", "bump_scale")
    ns = _fv(mat, "material", "normal_strength")
    w_bump = float(np.clip(_fv(vn, "venation", "vein_bump_strength"), 0.0, 1.0))
    stri = srf.get("striation_direction") or "none"

    flat = np.zeros((size, size, 3), dtype=np.float32)
    flat[..., 2] = 1.0

    # 朝向：行 0 = 顶部 = 先端（V=1）
    v = np.linspace(1.0, 0.0, size)
    V, U = np.meshgrid(v, v, indexing="ij")

    # ---------- 微观高度（按 cell 类型生成不同结构）----------
    h_micro = np.zeros((size, size), dtype=np.float64)
    if amp > 0 and cell != "smooth":
        if cell == "conical":
            # 锥形乳头：正交点阵，每个细胞一个半球凸起
            n_cell = max(3, int(freq / 8.0))        # 算法系数：细胞密度映射
            cell_x = np.sin(U * np.pi * n_cell) ** 2
            cell_y = np.sin(V * np.pi * n_cell) ** 2
            h_micro = cell_x * cell_y
            # 加细胞大小随机（真实细胞不等大）
            jit = noise2d((size, size), max(2.0, n_cell * 0.5), seed) - 0.5
            h_micro = h_micro * (1.0 + jit * 0.4)   # 算法系数：细胞随机幅度
        elif cell == "flat_striated":
            # 扁平条纹：沿 striation_direction 的条带
            if stri == "radiate":
                ang = np.arctan2(U - 0.5, V)
                h_micro = 0.5 + 0.5 * np.sin(ang * max(3, freq / 6.0) * np.pi)   # 算法系数：条纹频率映射
            elif stri == "random":
                h_micro = noise2d((size, size), max(4.0, freq / 3.0), seed)   # 算法系数：随机条纹频率
            else:
                h_micro = 0.5 + 0.5 * np.sin(V * max(3, freq / 6.0) * np.pi)   # 算法系数：条纹频率映射
        elif cell == "trichome":
            # 发丝：高频细长条纹
            base = 0.5 + 0.5 * np.sin(V * max(6, freq / 2.0) * np.pi)
            mod = noise2d((size, size), max(8.0, freq), seed)   # 算法系数：发丝调制频率
            h_micro = base * (0.6 + 0.4 * mod)   # 算法系数：发丝调制权重
        else:
            h_micro = noise2d((size, size), max(1.0, freq), seed,
                              octaves=max(1, octaves),
                              lacunarity=max(1.0, lac),
                              gain=float(np.clip(gain, 0, 1)))
        # amplitude 直接缩放（不归一化，否则幅度参数被吞掉）
        h_micro = h_micro * amp

    # ---------- 脉纹高度 ----------
    h_vein = np.zeros((size, size), dtype=np.float64)
    if vein is not None and w_bump > 0:
        vf = np.asarray(vein, dtype=np.float64)
        mv = float(vf.max())
        if mv > 1e-9:
            vf = vf / mv
        h_vein = vf * w_bump

    # ---------- 合成 ----------
    h = h_micro + h_vein
    if h.max() <= 1e-9 or ns <= 0:
        return flat

    # 统一归一化到 [0,1]（保留相对比例）
    h = h / float(h.max())
    h = h * ns

    gy, gx = np.gradient(h)
    n = np.stack([-gx * bump, -gy * bump, np.ones_like(h)], axis=-1).astype(np.float32)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    n = n / np.maximum(ln, 1e-9)

    if mask is not None:
        m = mask[..., None].astype(np.float32)
        n = n * m + flat * (1.0 - m)

    return n.astype(np.float32)


def build_roughness(rp: ResolvedProfile, size: int = 1024,
                    mask: np.ndarray | None = None) -> np.ndarray:
    mat = rp.get("material") or {}
    srf = rp.get("surface") or {}
    meta = rp.get("meta") or {}

    rv = mat.get("roughness")
    if rv is None:
        rv = SURFACE_ROUGH.get(srf.get("surface_quality") or "glossy", 0.5)
    r = np.full((size, size), float(rv), dtype=np.float32)

    snr = _fv(mat, "material", "surface_noise_on_roughness")
    if snr > 0:
        seed = derive_seed(int(meta.get("global_seed") or 0), "material.roughness")
        freq = _fv(srf, "surface", "micro_noise_frequency")
        nz = noise2d((size, size), max(1.0, freq), seed) - 0.5
        r = np.clip(r + nz * snr, 0.0, 1.0)

    if mask is not None:
        r = r * mask
    return r[..., None].astype(np.float32)
