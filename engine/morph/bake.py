# -*- coding: utf-8 -*-
"""高模 → 低模 烘焙：法线 / albedo / 厚度。

**为什么可以解析烘焙**：
    本系统的曲面是参数化的 P(u,v)，UV 就是 ((u+1)/2, v) 的规则网格。
    因此贴图在 UV 空间的内容 = 场在 (u,v) 上的采样，不需要光线投射。

**三张图**：
    normal_tex   切线空间法线（高模细节相对低模的偏差）
    albedo_tex   漫反射色（高模顶点色）
    thickness_tex 厚度（驱动 SSS）

**切线空间约定**：OpenGL（+Y 向上，绿通道向上），与 glTF 一致。
"""
from __future__ import annotations

import numpy as np

from .sources import Sources
from .fields import build_fields
from .pigment import build_vertex_shading

__all__ = ["bake_maps", "HIGH_POLY"]


HIGH_POLY = dict(nu=400, nv=600)


def _surface(s: Sources, nu: int, nv: int):
    """在 (u,v) 网格上求曲面 P 与法线 N。"""
    f = build_fields(s, nv=nv, nu=nu)
    v = f.V[:, 0]
    u = f.U[0, :]

    half_1d = 0.5 * (f.half + f.half_r)
    X = f.U * half_1d[:, None]
    Y = f.V * s.length_mm
    Z = f.z

    dY = max(s.length_mm / max(nv - 1, 1), 1e-9)
    dX = max((half_1d.max() * 2.0) / max(nu - 1, 1), 1e-9)
    dZdv = np.gradient(Z, axis=0) / dY
    dZdu = np.gradient(Z, axis=1) / dX

    # 位置与切向
    P = np.stack([X, Y, Z], axis=-1)
    Tu = np.stack([np.gradient(X, axis=1), np.zeros_like(X), np.gradient(Z, axis=1)], -1)
    Tv = np.stack([np.zeros_like(Y), np.gradient(Y, axis=0), np.gradient(Z, axis=0)], -1)
    Tu /= np.maximum(np.linalg.norm(Tu, axis=-1, keepdims=True), 1e-12)
    Tv /= np.maximum(np.linalg.norm(Tv, axis=-1, keepdims=True), 1e-12)
    N = np.cross(Tv, Tu)
    N /= np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-12)
    # 保证朝 +Z
    flip = N[..., 2] < 0
    N[flip] *= -1.0
    return f, P, Tu, Tv, N


def _interp_lowpoly(s: Sources, nu_low: int, nv_low: int,
                    tgt_v: np.ndarray, tgt_u: np.ndarray, key: str):
    """在低模网格上求值，再双线性插值到目标 (u,v) 采样点。

    key: 'P' | 'Tu' | 'Tv' | 'N'
    """
    f_lo, P, Tu, Tv, N = _surface(s, nu_low, nv_low)
    src = {"P": P, "Tu": Tu, "Tv": Tv, "N": N}[key]
    vs, us = f_lo.V[:, 0], f_lo.U[0, :]

    nv_t, nu_t = len(tgt_v), tgt_u.size
    out = np.empty((nv_t, nu_t, 3), dtype=np.float64)
    for c in range(3):
        tmp = np.empty((len(vs), nu_t))
        for i in range(len(vs)):
            tmp[i] = np.interp(tgt_u, us, src[i, :, c])
        for j in range(nu_t):
            out[:, j, c] = np.interp(tgt_v, vs, tmp[:, j])
    return out


def bake_maps(s: Sources, size: int = 1024, nu_low: int = 18, nv_low: int = 28,
              hi: dict = None) -> dict:
    """烘焙三张贴图。

    Args:
        s: 源参数（高模用完整细节）
        size: 贴图边长
        nu_low, nv_low: 低模分辨率
        hi: 高模分辨率 dict(nu,nv)

    Returns:
        dict:
          "normal"    (H,W,3) uint8 切线空间法线（OpenGL）
          "albedo"    (H,W,3) uint8 漫反射（sRGB）
          "thickness" (H,W)   uint8 厚度
          "normal_f"  (H,W,3) float 0-1
    """
    hi = hi or HIGH_POLY
    H = W = int(size)

    # ---- 高模：(u,v) 采样点（贴图纹素 → 参数）----
    xs = np.arange(W, dtype=np.float64)
    ys = np.arange(H, dtype=np.float64)
    u_t = (xs / max(W - 1, 1)) * 2.0 - 1.0            # x → u ∈ [-1,1]
    v_t = 1.0 - ys / max(H - 1, 1)                     # 行 0 → v=1（先端）
    Vt, Ut = np.meshgrid(v_t, u_t, indexing="ij")

    # ---- 高模曲面 ----
    f_hi = build_fields(s, nv=hi["nv"], nu=hi["nu"])
    vs, us = f_hi.V[:, 0], f_hi.U[0, :]

    def rs(F):
        tmp = np.empty((F.shape[0], W), dtype=np.float64)
        for i in range(F.shape[0]):
            tmp[i] = np.interp(u_t, us, F[i])
        out = np.empty((H, W), dtype=np.float64)
        for j in range(W):
            out[:, j] = np.interp(v_t, vs, tmp[:, j])
        return out

    half_1d = 0.5 * (f_hi.half + f_hi.half_r)
    Z_hi = rs(f_hi.z)
    thick_hi = rs(f_hi.thickness)
    half_hi = np.interp(v_t, vs, half_1d)
    X_hi = Ut * half_hi[:, None]
    Y_hi = Vt * s.length_mm

    # 高模法线（解析）
    dY = max(s.length_mm / max(hi["nv"] - 1, 1), 1e-9)
    dX = max((half_1d.max() * 2.0) / max(hi["nu"] - 1, 1), 1e-9)
    # 在贴图像素空间重算梯度（更贴近最终采样密度）
    dZdv_t = np.gradient(Z_hi, axis=0) / max(s.length_mm / max(H - 1, 1), 1e-9)
    dZdu_t = np.gradient(Z_hi, axis=1) / max((half_hi.max() * 2.0) / max(W - 1, 1), 1e-9)
    Nhi = np.stack([-dZdu_t, -dZdv_t, np.ones_like(Z_hi)], -1)
    Nhi /= np.maximum(np.linalg.norm(Nhi, axis=-1, keepdims=True), 1e-12)

    # ---- 低模切线基 ----
    P_lo = _interp_lowpoly(s, nu_low, nv_low, v_t, u_t, "P")
    Tu_lo = _interp_lowpoly(s, nu_low, nv_low, v_t, u_t, "Tu")
    Tv_lo = _interp_lowpoly(s, nu_low, nv_low, v_t, u_t, "Tv")
    N_lo = _interp_lowpoly(s, nu_low, nv_low, v_t, u_t, "N")

    Tn = Tu_lo / np.maximum(np.linalg.norm(Tu_lo, axis=-1, keepdims=True), 1e-12)
    Bn = np.cross(N_lo, Tn)
    Bn /= np.maximum(np.linalg.norm(Bn, axis=-1, keepdims=True), 1e-12)
    Nn = np.cross(Tn, Bn)
    Nn /= np.maximum(np.linalg.norm(Nn, axis=-1, keepdims=True), 1e-12)

    # ---- 高模法线投影到低模切空间 ----
    tx = np.sum(Nhi * Tn, axis=-1)
    ty = np.sum(Nhi * Bn, axis=-1)
    tz = np.sum(Nhi * Nn, axis=-1)
    nl = np.maximum(np.sqrt(tx ** 2 + ty ** 2 + tz ** 2), 1e-9)
    tx, ty, tz = tx / nl, ty / nl, tz / nl
    # 退化处（切向基数值异常）回落为平坦法线 (0,0,1)
    bad = nl < 1e-6
    tx[bad] = 0.0; ty[bad] = 0.0; tz[bad] = 1.0
    normal_f = np.stack([tx * 0.5 + 0.5, ty * 0.5 + 0.5, tz * 0.5 + 0.5], -1)

    # ---- albedo：在 (u,v) 上直接求色素 ----
    class _F:
        pass
    fw = _F()
    fw.V, fw.U = Vt, Ut
    fw.thickness = thick_hi
    fw.vein = rs(f_hi.vein)
    fw.z = Z_hi
    sh = build_vertex_shading(s, fw, "adaxial")
    srgb = _lin2srgb(sh["albedo"])

    # ---- 厚度图 ----
    tmax = max(float(thick_hi.max()), 1e-9)
    thick_u8 = np.clip(thick_hi / tmax, 0.0, 1.0)

    return {
        "normal_f": normal_f.astype(np.float32),
        "normal": (np.clip(normal_f, 0, 1) * 255).astype(np.uint8),
        "albedo": (np.clip(srgb, 0, 1) * 255).astype(np.uint8),
        "thickness": (thick_u8 * 255).astype(np.uint8),
        "thickness_mm": thick_hi.astype(np.float32),
        "thickness_max_mm": tmax,
    }


def _lin2srgb(x):
    x = np.clip(x, 0.0, 1.0)
    # sRGB 传递函数；常数来自 IEC 61966-2-1，属色彩空间标准而非观感系数
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)   # 结构常数：sRGB 标准常数
