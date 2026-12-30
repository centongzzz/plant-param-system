# -*- coding: utf-8 -*-
"""花苞包络壳：萼片构成的花苞外壳。

植物学依据（docs/96 §2）：

花苞期萼片**贴合成一个连续外壳**把内部器官包住 —— 所以花苞外形 = 萼片壳外形。
萼片不是几片各自独立的叶子，而是**同一个包络面上的扇区**：

    包络面（旋转体） + 每片萼片占据一个扇区 → 闭合时扇区边缘相接 → 无缝外壳

开放时萼片从**尖端先剥离**（基部始终连着），逐渐外张反折。

关键设计（保证不穿模）：
    萼片始终位于包络面**之外或之上** → 内部器官怎么重叠都不可能穿出萼片。
    内部的花瓣允许互相穿插（花苞期本来就是压缩折叠的）。
"""
from __future__ import annotations

import numpy as np

from ._defaults import _d
from .organs import OrganMesh, _hsl_lin

__all__ = ["BUD_PROFILES", "build_sepal_shell", "envelope_from_petals"]

# 形状 → (宽高比, 轮廓控制点)
#   **基部半径（r/R @ u=0）必须够大**：萼片基部是宽阔的，不是细脖子。
#   之前用 sin(πu) 导致 u=0 处半径=0，只能硬塞 0.16R 下限 → 细脖子。
BUD_PROFILES = {
    #           宽高比   控制点 r/R
    "ovoid":   (1.45, [0.55, 0.82, 0.99, 0.84, 0.44, 0.04]),
    "globose": (1.00, [0.64, 0.86, 1.00, 0.90, 0.54, 0.04]),
    "conical": (1.85, [0.84, 1.00, 0.90, 0.62, 0.26, 0.04]),
    "spindle": (2.10, [0.40, 0.76, 0.97, 0.87, 0.46, 0.04]),
}
_BUD_U_CTRL = np.array(_d("flower.coef.bud_u_ctrl"))


def _profile(shape, R, H, n=32, tip_frac=_d("flower.coef.bud_tip_frac")):
    """花苞轮廓 r(h)：**基部宽阔**、中部最宽、顶端收尖。

    用控制点 + 单调三次插值（PCHIP），而不是 sin(πu) 那种两端都归零的曲线。
    理由：萼片基部着生在花托上、是**宽阔**的；细脖子是错的。
    """
    _k, ctrl = BUD_PROFILES.get(shape, BUD_PROFILES["ovoid"])
    u = np.linspace(0.0, 1.0, n)
    try:
        from scipy.interpolate import PchipInterpolator
        r = PchipInterpolator(_BUD_U_CTRL, np.asarray(ctrl))(
            np.clip(u, 0, 1))
    except Exception:
        r = np.interp(u, _BUD_U_CTRL, np.asarray(ctrl))
    r = np.maximum(r, 0.0) * R
    h = H * u
    # 顶端收尖但留一点（否则萼片尖挤在一点互相穿刺）
    r[-1] = max(r[-1], R * tip_frac)
    return r, h, u


def envelope_from_petals(petal_positions, y_attach=0.0, shape="ovoid",
                         slenderness=1.0,
                         margin=_d("flower.coef.bud_envelope_margin")):
    """**由花瓣实际范围反推包络尺寸** —— 保证花苞一定包得住内部。

    Args:
        petal_positions: (n,3) 花瓣顶点（已含各自变换）
        y_attach: 着生面高度
        margin: 包络相对花瓣范围的余量

    Returns:
        (R, H)  包络半径、包络高度
    """
    P = np.asarray(petal_positions, np.float64)
    z = P[:, 1] - y_attach
    r = np.sqrt(P[:, 0] ** 2 + P[:, 2] ** 2)
    R = float(r.max()) * margin / max(slenderness, 1e-6) ** 0.35
    H = float(z.max()) * 1.30 * slenderness ** 0.45
    aspect, _ctrl = BUD_PROFILES.get(shape, BUD_PROFILES["ovoid"])
    # 形状给一个最小宽高比约束
    R = max(R, H / (aspect * _d("flower.coef.bud_min_aspect_factor")))
    return R, H


def build_sepal_shell(shape="ovoid",
                      R=_d("flower.coef.sepal_shell_radius_mm"),
                      H=_d("flower.coef.sepal_shell_height_mm"), n_sepal=5,
                      openness=0.0, wrap=1.0,
                      bulge=_d("flower.coef.sepal_shell_bulge"),
                      tip_frac=_d("flower.coef.bud_tip_frac"),
                      gap_frac=_d("flower.coef.bud_gap_frac"),
                      y_base=0.0, twist_deg=0.0,
                      color_hsl=tuple(_d("flower.coef.sepal_shell_color_hsl")),
                      n_u=26, n_v=7):
    """构建萼片包络壳。

    Args:
        openness: 0=完全闭合（扇区边缘相接）→ 1=完全外张反折
        wrap:     包裹度（萼片沿包络延伸的比例）
        bulge:    萼片自身鼓起（相对包络半径）

    Returns:
        OrganMesh
    """
    r_prof, h_prof, u_prof = _profile(shape, R, H, n=n_u, tip_frac=tip_frac)
    u_max = float(np.clip(wrap, 0.3, 1.0))
    # 只用到 u_max 为止（包裹度控制萼片延伸到多高）
    sel = u_prof <= u_max + 1e-9
    ru = np.interp(np.linspace(0, u_max, n_u), u_prof, r_prof)
    hu = np.linspace(0, (h_prof[-1] - h_prof[0]) * u_max + h_prof[0], n_u)
    uu = np.linspace(0, 1, n_u)

    dphi = 2.0 * np.pi / max(1, int(n_sepal))
    parts = []
    col = _hsl_lin(*color_hsl)

    for k in range(int(n_sepal)):
        phi0 = dphi * k + np.deg2rad(twist_deg) * uu

        # ---- 尖端剥离量：基部 0，向上增加（开放时）----
        lift = R * openness * (uu ** 1.5) * 1.35
        # ---- 扇区半宽：闭合时相邻相接（半宽 = dphi/2）----
        half = 0.5 * dphi * (1.0 - gap_frac)     # 留缝（不重叠 → 萼片互不穿插）
        # ---- 萼片自身鼓起（中部最厚）----
        b = bulge * R * np.sin(np.pi * np.clip(uu, 0, 1)) ** 0.8

        vs = np.linspace(-1.0, 1.0, n_v)
        V, U = np.meshgrid(vs, uu, indexing="ij")     # (n_v, n_u)
        phi = phi0[None, :] + V * half                # 方位角随 v 展宽
        # 萼片边缘微收 → 片间可见缝隙（真实花苞的萼片缝）
        edge = 1.0 - 0.10 * np.abs(V) ** 8
        rad = (ru[None, :] * (1.0 + b[None, :] / max(R, 1e-6)) * edge
               + lift[None, :])                       # 尖端外张
        X = rad * np.cos(phi)
        Z = rad * np.sin(phi)
        yy = np.broadcast_to(hu[None, :] + y_base, X.shape)
        pos = np.stack([X, yy, Z], -1).reshape(-1, 3)

        # ---- 面 ----
        idx = np.arange(n_v * n_u).reshape(n_v, n_u)
        a = idx[:-1, :-1].ravel(); bb = idx[:-1, 1:].ravel()
        c = idx[1:, :-1].ravel(); dd = idx[1:, 1:].ravel()
        f = np.concatenate([np.stack([a, c, bb], 1), np.stack([bb, c, dd], 1)], 0)

        # ---- 法线（朝外）----
        P3 = pos.reshape(n_v, n_u, 3)
        dv = np.gradient(P3, axis=0)
        du_ = np.gradient(P3, axis=1)
        nrm = np.cross(dv, du_).reshape(-1, 3)
        nl = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(nl, 1e-12)
        cen = np.stack([np.zeros(n_v * n_u), np.asarray(yy).ravel(), np.zeros(n_v * n_u)], -1)
        outward = pos - cen
        flip = np.sum(nrm * outward, -1) < 0
        nrm[flip] *= -1

        # 萼片色：越靠尖越深（叶绿素集中）
        shade = (_d("flower.coef.sepal_shell_shade_base")
                 + _d("flower.coef.sepal_shell_shade_gain")
                 * (1.0 - U.ravel())).astype(np.float32)[:, None]
        alb = np.clip(col[None, :] * shade, 0, 1)

        parts.append(OrganMesh(pos, f.astype(np.int32), nrm.astype(np.float32),
                               alb, kind="sepal"))

    from .organs import merge as _merge
    return _merge(parts)


def build_sepal_shell_from_calyx(base_sepal, R, H, n_sepal, shape="ovoid",
                                 openness=0.0, wrap=1.0, y_base=0.0,
                                 tip_frac=_d("flower.coef.bud_tip_frac"),
                                 gap_frac=_d("flower.coef.sepal_gap_frac"),
                                 coverage=1.0, n_u=22, n_v=9):
    """**继承萼片设计的包络壳**。

    不再用光滑旋转体，而是：
      ① 用**花瓣生成器**（叶绿素参数）生成一片真萼片 → 带叶脉、尖端、边缘形状、颜色
      ② 读它的 UV 与半宽轮廓 w(u)
      ③ 把每个顶点映射到包络面：高度 = H·u，方位 = 中心角 + v·Φ(u)
         其中 Φ(u) = (π/N) · w(u)/w_max —— **萼片自身形状决定角宽**

    这样萼片既是"真萼片"（有形态有颜色），又贴合包络面（不穿模、能包住内部）。

    Args:
        base_sepal: PetalMesh 单萼片（含 uvs / positions / albedo / normals）
    """
    from .organs import OrganMesh, merge as _merge

    r_prof, h_prof, u_prof = _profile(shape, R, H, n=n_u, tip_frac=tip_frac)
    dphi = 2.0 * np.pi / max(1, int(n_sepal))
    # **覆盖度**：萼片最宽处占扇区的比例。
    # coverage=1 → 相邻相接（闭合）；<1 → 有缝（能看见里面）；>1 → 交叠
    half_base = 0.5 * dphi * float(np.clip(coverage, 0.25, 1.05)) * (1.0 - gap_frac)

    # ---- 从真萼片提取 (u, v) 网格与半宽轮廓 ----
    uv = np.asarray(base_sepal.uvs, np.float64)
    uu_raw = uv[:, 1]                      # 0=基部 1=尖端
    vv_raw = uv[:, 0] * 2.0 - 1.0          # -1..1
    x_raw = np.asarray(base_sepal.positions[:, 0], np.float64)
    # 按 u 分箱求半宽
    nb = 26
    bin_ = np.clip((uu_raw * (nb - 1)).astype(int), 0, nb - 1)
    w_prof = np.zeros(nb)
    for i in range(nb):
        m = bin_ == i
        if m.any():
            w_prof[i] = np.abs(x_raw[m]).max()
    # 轻平滑（**不能用 maximum.accumulate**：那会让角宽只增不减，
    # 萼片尖端反而不收窄 → 看起来上下颠倒）
    kk = np.hanning(7); kk /= kk.sum()
    w_sm = np.convolve(w_prof, kk, mode="same")
    # 端点保持原值（conv 在边界会衰减）
    w_sm[0] = w_prof[0]; w_sm[-1] = w_prof[-1]
    w_prof = w_sm / max(w_sm.max(), 1e-9)
    # 尖端必须收窄：强制最后 15% 单调下降
    tail = np.linspace(1.0, _d("flower.coef.bud_shell_tail_min_width"),
                       int(nb * _d("flower.coef.bud_shell_tail_frac")))
    w_prof[-len(tail):] = np.minimum(w_prof[-len(tail):], tail)
    w_prof = np.maximum(w_prof, _d("flower.coef.bud_shell_min_width"))

    # ---- 颜色：沿 v 的平均色剖面（避免索引硬取导致取到错误位置）----
    col_all = np.asarray(base_sepal.albedo, np.float32)
    nc_b = 40
    cbin = np.clip((uu_raw * (nc_b - 1)).astype(int), 0, nc_b - 1)
    col_prof = np.zeros((nc_b, 3), np.float32)
    for i in range(nc_b):
        mm = cbin == i
        if mm.any():
            col_prof[i] = col_all[mm].mean(0)
    # 空箱用邻近填充
    for i in range(nc_b):
        if col_prof[i].sum() == 0:
            j = i - 1 if i > 0 else i + 1
            col_prof[i] = col_prof[max(0, min(nc_b - 1, j))]
    parts = []
    for k in range(int(n_sepal)):
        phi0 = dphi * k
        vs = np.linspace(-1.0, 1.0, n_v)
        us = np.linspace(0.0, 1.0, n_u)
        V, U = np.meshgrid(vs, us, indexing="ij")     # (n_v, n_u)
        # 角宽：由真萼片的半宽轮廓决定
        wv = np.interp(U, np.linspace(0, 1, nb), w_prof)
        half = half_base * wv                          # (n_v,n_u)
        phi = phi0 + V * half
        # 包络面：高度/半径
        hh = np.interp(U, u_prof, h_prof)
        rr = np.interp(U, u_prof, r_prof)
        # 尖端剥离（开放时萼片先端离开包络）
        lift = R * openness * (U ** 1.5) * 1.35
        rad = rr + lift
        yy = hh + y_base
        X = rad * np.cos(phi); Z = rad * np.sin(phi)
        pos = np.stack([X, yy, Z], -1).reshape(-1, 3)

        idx = np.arange(n_v * n_u).reshape(n_v, n_u)
        a = idx[:-1, :-1].ravel(); b = idx[:-1, 1:].ravel()
        c = idx[1:, :-1].ravel(); d = idx[1:, 1:].ravel()
        f = np.concatenate([np.stack([a, c, b], 1), np.stack([b, c, d], 1)], 0)

        P3 = pos.reshape(n_v, n_u, 3)
        dv = np.gradient(P3, axis=0); du_ = np.gradient(P3, axis=1)
        nrm = np.cross(dv, du_).reshape(-1, 3)
        nl = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(nl, 1e-12)
        cen = np.stack([np.zeros(n_v * n_u), yy.ravel(), np.zeros(n_v * n_u)], -1)
        flip = np.sum(nrm * (pos - cen), -1) < 0
        nrm[flip] *= -1

        # 颜色：从真萼片重采样（保留叶脉/梯度）
        # U=0 ↔ u=0（基部）
        sidx = np.clip((U.ravel() * (nc_b - 1)).astype(int), 0, nc_b - 1)
        alb = col_prof[sidx].copy()
        shade = (_d("flower.coef.sepal_calyx_shade_base")
                 + _d("flower.coef.sepal_calyx_shade_gain")
                 * (1.0 - U.ravel()))[:, None]
        alb = np.clip(alb * shade, 0, 1).astype(np.float32)

        parts.append(OrganMesh(pos, f.astype(np.int32), nrm.astype(np.float32),
                               alb, kind="sepal"))
    return _merge(parts)


def build_sepal_shell_from_leaf(base_sepal, R, H, n_sepal, shape="ovoid",
                                openness=0.0, wrap=1.0, y_base=0.0,
                                coverage=1.0,
                                relief=_d("flower.coef.sepal_shell_relief"),
                                tip_frac=_d("flower.coef.bud_tip_frac"),
                                gap_frac=_d("flower.coef.sepal_leaf_gap_frac")):
    """**把真萼片叶子包到花苞包络面上**（保留叶片本身的形状）。

    关键：**不重新生成网格**，而是直接用萼片网格自己的顶点/面/UV/颜色，
    只做一次几何映射：

        u = UV.v          （0=基部 → 1=尖端）
        v = UV.u*2-1      （-1..1，横向）

        高度   = H · u
        方位   = 中心角 + v · Φ(u)
        半径   = r_env(高度) + relief · z_leaf

    其中 Φ(u) = 半扇区 · coverage · w(u)/w_max，
    **w(u) 取自叶片自身在该高度的半宽** → 叶片的轮廓（基部宽窄、尖端形状）
    原样搬到包络面上。

    这样花朵 tab 与花苞 tab 里是**同一片叶子**：一个摊开，一个裹起来。
    """
    from .organs import OrganMesh, merge as _merge

    uv = np.asarray(base_sepal.uvs, np.float64)
    P0 = np.asarray(base_sepal.positions, np.float64)
    u = np.clip(uv[:, 1], 0.0, 1.0)
    v = np.clip(uv[:, 0] * 2.0 - 1.0, -1.0, 1.0)

    # ---- 叶片自身的半宽剖面 w(u)：由顶点 X 按 u 分箱取最大 ----
    nb = 48
    b = np.clip((u * (nb - 1)).astype(int), 0, nb - 1)
    w = np.zeros(nb)
    for i in range(nb):
        m = b == i
        if m.any():
            w[i] = np.abs(P0[m, 0]).max()
    # 平滑（保留两端真实值）
    kk = np.hanning(5); kk /= kk.sum()
    w_s = np.convolve(w, kk, mode="same")
    w_s[0], w_s[-1] = w[0], w[-1]
    wmax = max(w_s.max(), 1e-9)
    w_n = np.clip(w_s / wmax, 0.0, 1.0)
    u_of_bin = np.linspace(0.0, 1.0, nb)

    # ---- 包络剖面 ----
    r_prof, h_prof, u_prof = _profile(shape, R, H, n=96, tip_frac=tip_frac)
    hh_v = np.interp(u, u_prof, h_prof)
    rr_v = np.interp(u, u_prof, r_prof)
    w_v = np.interp(u, u_of_bin, w_n)

    dphi = 2.0 * np.pi / max(1, int(n_sepal))
    half_base = 0.5 * dphi * float(np.clip(coverage, 0.25, 1.05)) * (1.0 - gap_frac)

    # 叶片自身起伏（中脉纵沟 / 边缘卷曲）→ 沿法向加到包络半径上
    z_leaf = P0[:, 2]
    z_scale = float(np.ptp(z_leaf)) if np.ptp(z_leaf) > 1e-9 else 1.0
    relief_v = (z_leaf / z_scale) * relief * (R * _d("flower.coef.sepal_shell_relief_frac"))

    lift = R * openness * (u ** 1.5) * 1.35

    parts = []
    for k in range(int(n_sepal)):
        phi0 = dphi * k
        ang = phi0 + v * half_base * w_v
        rad = rr_v + relief_v + lift
        pos = np.stack([rad * np.cos(ang), hh_v + y_base, rad * np.sin(ang)], -1)

        # 法线：由面片重算（拓扑不变）
        F = np.asarray(base_sepal.faces, np.int32)
        tri = pos[F]
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nv = len(pos)
        N = np.zeros((nv, 3), np.float64)
        for c in range(3):
            np.add.at(N, F[:, c], nrm)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        # 保证朝外（相对花轴）
        cen = np.stack([np.zeros(nv), hh_v + y_base, np.zeros(nv)], -1)
        flip = np.sum(N * (pos - cen), -1) < 0
        N[flip] *= -1

        parts.append(OrganMesh(pos, F, N.astype(np.float32),
                               np.asarray(base_sepal.albedo, np.float32),
                               kind="sepal"))
    return _merge(parts)
