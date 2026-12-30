# -*- coding: utf-8 -*-
"""瓣片类 3D 网格（形态发生模型 · 双层壳）。

**依据 docs/84-petal-morphogenesis.md：**

花瓣在解剖上是**四层夹心薄板**（上表皮 / 上叶肉 / 下叶肉 / 下表皮 + 维管束），
不是一张曲面。这个结构同时决定 3D 形态与光学行为：

  3D 形态 ← 上下表皮**生长速率差** → 组织冲突 → 曲率
           ← 边缘生长**多余弧长** → 屈曲 → 波纹（a ∝ w(L−w)）
  光学     ← 厚度场驱动 SSS（薄处透光强）
           ← 上表皮锥形细胞 → sheen；下面少色素 → 浅色

网格输出：**双层壳**（adaxial 面 + abaxial 面 + 边缘封边），
每层独立顶点色与厚度，供 Blender / glTF 使用。
"""
from __future__ import annotations

import numpy as np

from ..geom.algo_registry import registry
from ..geom.defaults import fv, canon
from ..resolve import ResolvedProfile
from ..rng import derive_seed

__all__ = ["build_lamina_shell", "LaminaShell"]


class LaminaShell:
    """双层壳网格容器。"""

    def __init__(self, positions, faces, uvs, colors, thickness, vparam, uparam, side):
        self.positions = np.asarray(positions, dtype=np.float64)
        self.faces = np.asarray(faces, dtype=np.int32)
        self.uvs = np.asarray(uvs, dtype=np.float64)
        self.colors = np.asarray(colors, dtype=np.float64)
        self.thickness = np.asarray(thickness, dtype=np.float64)   # 每顶点 mm
        self.vparam = np.asarray(vparam, dtype=np.float64)
        self.uparam = np.asarray(uparam, dtype=np.float64)
        self.side = np.asarray(side, dtype=np.int8)                # 0=上 1=下

    @property
    def n_verts(self):
        return len(self.positions)

    @property
    def n_faces(self):
        return len(self.faces)

    def bbox(self):
        p = self.positions
        return p.min(axis=0), p.max(axis=0)

    def summary(self) -> str:
        lo, hi = self.bbox()
        return ("双层壳 %d 顶点 / %d 三角面  bbox X[%.1f,%.1f] Y[%.1f,%.1f] Z[%.2f,%.2f]  "
                "厚度 %.3f~%.3fmm"
                % (self.n_verts, self.n_faces, lo[0], hi[0], lo[1], hi[1],
                   lo[2], hi[2], self.thickness.min(), self.thickness.max()))

    def to_dict(self) -> dict:
        return {
            "positions": self.positions.tolist(),
            "faces": self.faces.tolist(),
            "uvs": self.uvs.tolist(),
            "colors": self.colors.tolist(),
            "thickness": self.thickness.tolist(),
            "side": self.side.tolist(),
        }


def _hann(x):
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(x, 0.0, 1.0))


def build_lamina_shell(rp: ResolvedProfile, nu: int = 72, nv: int = 112,
                       length_mm: float | None = None) -> LaminaShell:
    """按形态发生模型生成花瓣双层壳。

    Args:
        rp: 解析后的档案
        nu: 横向分段（建议 64–128）
        nv: 纵向分段（建议 96–192）
        length_mm: 瓣片长度（毫米）
    """
    # 缺省长度只写在数据层（AGENTS.md 铁律 3）
    if length_mm is None:
        length_mm = canon("mesh.lamina", "length_mm")
    g = rp.get("geometry") or {}
    df = rp.get("deformation") or {}
    vn = rp.get("venation") or {}
    srf = rp.get("surface") or {}
    meta = rp.get("meta") or {}
    seed = int(meta.get("global_seed") or 0)
    reg = registry()

    # ============ 1. 轮廓（共享剖面：mesh 与 vein 用同一来源）============
    from ..geom.primitives import lamina_half_profile
    half = lamina_half_profile(rp, nv)
    v = np.linspace(0.0, 1.0, nv)
    u = np.linspace(-1.0, 1.0, nu)
    V, U = np.meshgrid(v, u, indexing="ij")

    half = np.maximum(half, 1e-5)
    half_mm = half * length_mm

    # ============ 2. 生长场（决定 3D 形态的来源）============
    # ε(v) = ε_base + (ε_tip − ε_base)·v^p     实测 0.2 → 0.5
    e_base = fv(df, "mesh.lamina", "growth_edge_strain_base")
    e_tip = fv(df, "mesh.lamina", "growth_edge_strain_tip")
    p_exp = fv(df, "mesh.lamina", "growth_edge_exponent")
    m_exp = fv(df, "mesh.lamina", "growth_edge_weight_exponent")
    eps_v = e_base + (e_tip - e_base) * np.power(np.clip(v, 0, 1), p_exp)
    edge_w = np.power(np.abs(u), m_exp)                    # 边缘加权
    growth = 1.0 + eps_v[:, None] * edge_w[None, :]        # g(u,v)

    # 边缘累积多余弧长（沿 v 积分，相对量）
    seg = np.diff(v)
    excess = np.concatenate([[0.0], np.cumsum(eps_v[:-1] * np.sqrt(1.0 + (np.diff(half_mm) / max(length_mm / nv, 1e-9)) ** 2) * seg)])
    excess = excess / max(excess.max(), 1e-9)

    # ============ 3. 屈曲波纹（a ∝ w(L−w)）============
    w_base = fv(df, "mesh.lamina", "buckle_wavelength_ratio")       # 相对瓣长
    w_shrink = fv(df, "mesh.lamina", "buckle_wavelength_shrink")
    a_gain = fv(df, "mesh.lamina", "buckle_amplitude_gain")
    lam = max(fv(df, "mesh.lamina", "buckle_decay_depth"), 1e-3)

    w_mm = w_base * length_mm * (1.0 - w_shrink * np.clip(v, 0, 1))
    w_mm = np.maximum(w_mm, length_mm * 0.02)
    amp = a_gain * w_mm * excess                            # 振幅 mm（a ∝ w·ε）
    amp = np.minimum(amp, length_mm * 0.035)                # 算法系数：限幅，真实花瓣波纹 ~1mm/30mm

    # 沿边缘弧长参数（近似用 v，因边缘基本沿长轴）
    phase = 2.0 * np.pi * (V * length_mm) / w_mm[:, None]
    edge_decay = np.exp(-(1.0 - np.abs(U)) / lam)           # 向内的衰减
    z_ripple = amp[:, None] * np.sin(phase) * edge_decay

    # 第二代细波纹（自相似，振幅小一个量级）
    phase2 = 2.0 * np.pi * (V * length_mm) / np.maximum(w_mm[:, None] * canon("mesh.lamina", "buckle_phase_ratio"), 1e-6)
    z_ripple += amp[:, None] * 0.10 * np.sin(phase2 + 1.1) * edge_decay ** 2.2

    # ============ 4. 曲率（组织冲突：上下表皮生长差）============
    # dr>0（下表皮长得快）→ 向上卷（杯状）；dr<0 → 向下卷（反卷）
    dr = fv(df, "mesh.lamina", "growth_adaxial_abaxial_diff")
    cup_gain = fv(df, "mesh.lamina", "cup_from_growth_gain")
    z_cup = (cup_gain * dr * length_mm * 0.35) * (1.0 - U ** 2) * (0.35 + 0.65 * V)

    # 纵向弓形
    lc = fv(df, "mesh.lamina", "longitudinal_curve")
    z_long = lc * length_mm * canon("mesh.lamina", "longitudinal_sag_ratio") * np.sin(np.pi * V)

    # ============ 5. 脉束：刚性肋（凸脊）============
    vein_w = _p(vn, "vein_bump_strength", 0.0)
    vfield = np.zeros((nv, nu))
    if vein_w > 0:
        from ..tex.vein import build_vein
        vm = build_vein(rp, max(nv, nu))
        yi = np.clip((V * (vm.shape[0] - 1)).astype(int), 0, vm.shape[0] - 1)
        xi = np.clip(((U + 1) * 0.5 * (vm.shape[1] - 1)).astype(int), 0, vm.shape[1] - 1)
        vfield = vm[yi, xi]
        # 位移只用主脉：抑制网脉细密带来的"瓦楞"感
        vfield = np.where(vfield > canon("mesh.lamina", "wrinkle_clip"), vfield, 0.0)
        # 只有脉中心锐脊抬升（不是整个 field）
        ridge = np.clip((vfield - 0.35) / 0.65, 0.0, 1.0) ** 1.5
        z_vein = ridge * (vein_w * length_mm * 0.012)   # 算法系数：脉脊高度
        # 脉间微凹
        sag = fv(df, "mesh.lamina", "wrinkle_amount") * canon("mesh.lamina", "wrinkle_sag_gain")
        z_vein -= (1.0 - ridge) * (sag * length_mm * canon("mesh.lamina", "vein_ridge_sag"))
    else:
        z_vein = np.zeros((nv, nu))

    # ============ 6. 揉皱（高频，来自剩余张力的释放）============
    wa = fv(df, "mesh.lamina", "wrinkle_amount")
    if wa > 0:
        from ..tex.wrinkle import wrinkle_field
        kind = (df.get("wrinkle_kind") or "vein_between")
        wf = fv(df, "mesh.lamina", "wrinkle_frequency")
        z_wr = wrinkle_field((nv, nu), kind=kind, amount=1.0, freq=wf,
                             seed=seed, V=V, U=U) * (wa * length_mm * canon("mesh.lamina", "wrinkle_amp_ratio"))
    else:
        z_wr = np.zeros((nv, nu))

    # ============ 7. 厚度场 t = t0(1−|u|^n)(1−ν·v) + 中脉加厚 ============
    # ⚠ 2026-11-09 接线：档案 `deformation.thickness` 是**相对 ref_length 的比例**
    #   （schema default 0.015），本内核用绝对值 thickness_center_mm（mm）。
    #   按「相对默认值的倍数」映射 ⇒ thickness == 默认时倍数为 1.0（几何不变）。
    t_center = fv(df, "mesh.lamina", "thickness_center_mm")
    _th = df.get("thickness") if isinstance(df, dict) else None
    if _th is not None:
        try:
            t_center = t_center * min(max(float(_th) / 0.015, 0.05), 20.0)
        except (TypeError, ValueError):
            pass
    t_exp = fv(df, "mesh.lamina", "thickness_exponent")
    t_vdecay = fv(df, "mesh.lamina", "thickness_tip_decay")
    thick = t_center * (1.0 - np.power(np.abs(U), t_exp)) * (1.0 - t_vdecay * V)
    thick = thick + np.clip(vfield - 0.5, 0.0, 1.0) * t_center * 0.45   # 中脉加厚
    thick = np.maximum(thick, t_center * canon("mesh.lamina", "thickness_floor_ratio"))

    # ============ 8. 中面坐标 ============
    Xmid = U * half_mm[:, None]
    Ymid = V * length_mm
    Zmid = z_cup + z_long + z_ripple + z_vein + z_wr

    # ============ 9. 上下表面（沿近似法线偏移 ±t/2）============
    # 法线由中面梯度近似
    gy, gx = np.gradient(Zmid, Ymid[:, 0], Xmid[0, :], axis=(0, 1)) if False else (0, 0)
    dZ_dv = np.gradient(Zmid, axis=0) / max(length_mm / max(nv - 1, 1), 1e-9)
    dZ_du = np.gradient(Zmid, axis=1) / max(1e-9, (Xmid[0, -1] - Xmid[0, 0]) / max(nu - 1, 1))
    nx = -dZ_du
    ny = -dZ_dv
    nz = np.ones_like(Zmid)
    nl = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
    nx, ny, nz = nx / nl, ny / nl, nz / nl

    off = thick * 0.5
    Xtop = Xmid - nx * off
    Ytop = Ymid - ny * off
    Ztop = Zmid + nz * off
    Xbot = Xmid + nx * off
    Ybot = Ymid + ny * off
    Zbot = Zmid - nz * off

    # ============ 10. 顶点色：上表面含色素、下表面浅 ============
    c_top = _vertex_colors(rp, V.reshape(-1))
    # 下表面：去饱和 + 提亮（下表皮少色素）
    lm = c_top.max(axis=1, keepdims=True)

    def _lin2s(x):
        return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.clip(x, 0, None), 1 / 2.4) - 0.055)

    def _s2lin(x):
        return np.where(x <= 0.04045, x / 12.92, np.power((np.clip(x, 0, None) + 0.055) / 1.055, 2.4))

    st = _lin2s(c_top)
    gray = st.mean(axis=1, keepdims=True)
    sb = np.clip(st * 0.45 + gray * 0.55, 0, 1)          # 去饱和
    sb = np.clip(sb + (1.0 - sb) * 0.42, 0, 1)           # 提亮
    c_bot = _s2lin(sb)

    # ============ 11. 装配顶点 ============
    top_pos = np.stack([Xtop, Ytop, Ztop], -1).reshape(-1, 3)
    bot_pos = np.stack([Xbot, Ybot, Zbot], -1).reshape(-1, 3)
    positions = np.concatenate([top_pos, bot_pos], axis=0)

    uvs_t = np.stack([(U + 1) * 0.5, V], -1).reshape(-1, 2)
    uvs_b = np.stack([(U + 1) * 0.5, 1.0 - V], -1).reshape(-1, 2)   # 背面 UV 翻转
    uvs = np.concatenate([uvs_t, uvs_b], axis=0)

    colors = np.concatenate([c_top, c_bot], axis=0)
    thick_flat = thick.reshape(-1)
    thickness = np.concatenate([thick_flat, thick_flat], axis=0)
    vparam = np.concatenate([V.reshape(-1), V.reshape(-1)])
    uparam = np.concatenate([U.reshape(-1), U.reshape(-1)])
    side = np.concatenate([np.zeros(nv * nu, dtype=np.int8), np.ones(nv * nu, dtype=np.int8)])

    # 面
    idx = np.arange(nv * nu).reshape(nv, nu)
    a = idx[:-1, :-1].reshape(-1); b = idx[:-1, 1:].reshape(-1)
    c = idx[1:, :-1].reshape(-1);  d = idx[1:, 1:].reshape(-1)
    top_f = np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)], 0)
    bot_f = top_f + nv * nu
    bot_f = np.concatenate([bot_f[:, [0, 2, 1]]], 0)                 # 反向绕组
    faces = np.concatenate([top_f, bot_f], 0)

    return LaminaShell(positions, faces, uvs, colors, thickness, vparam, uparam, side)


def _p(d, key, default):
    """读参数（缺失走 default，default 只是结构常数兜底）。"""
    v = d.get(key)
    return float(default) if v is None else float(v)


def _vertex_colors(rp, vt):
    """多段色标 → 线性 RGB。"""
    c = rp.get("color") or {}
    stops = c.get("gradient_stops")
    from ..tex.color import hsl_to_rgb
    if isinstance(stops, list) and len(stops) >= 2:
        ts = np.array([float(x.get("t", 0.0)) for x in stops])
        hs = np.array([float(x.get("h", canon("mesh.lamina", "stop_hue_default"))) for x in stops])
        ss = np.array([float(x.get("s", canon("mesh.lamina", "stop_sat_default"))) for x in stops])
        ls = np.array([float(x.get("l", canon("mesh.lamina", "stop_lig_default"))) for x in stops])
        for i in range(1, len(hs)):
            while hs[i] - hs[i - 1] > 180.0:   # 数学常数：色相环半周
                hs[i] -= 360.0
            while hs[i] - hs[i - 1] < -180.0:  # 数学常数：色相环半周
                hs[i] += 360.0
        h = np.interp(vt, ts, hs)
        s = np.clip(np.interp(vt, ts, ss), 0, 1)
        l = np.clip(np.interp(vt, ts, ls), 0, 1)
    else:
        from ..tex.color import _hsl
        bb = _hsl(c.get("base_color")) or (canon("mesh.lamina", "base_color_h"),
                                  canon("mesh.lamina", "base_color_s"),
                                  canon("mesh.lamina", "base_color_l"))
        h = np.full_like(vt, bb[0]); s = np.full_like(vt, bb[1]); l = np.full_like(vt, bb[2])
    rgb = hsl_to_rgb(h, s, l)
    return np.clip(np.where(rgb <= 0.04045, rgb / 12.92,
                            np.power((rgb + 0.055) / 1.055, 2.4)), 0.0, 1.0)  # 结构常数：sRGB 传递函数（IEC 61966-2-1）
