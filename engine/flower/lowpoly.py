# -*- coding: utf-8 -*-
"""低模工作流（实验分支）：圆盘瓣/萼 + 减面花托 + 六边花药 + 条带花丝。

由 `apply_patches()` 把引擎命名空间里的标准生成器替换为本模块的低模版本；
`restore_patches()` 还原。开关状态见 `ENABLED`，进入装配缓存键时必须带上。
"""
from __future__ import annotations

import numpy as np

from ..morph.build import PetalMesh
from ..morph.fields import build_fields
from ..morph.pigment import build_vertex_shading
from . import organs as _og

ENABLED = False
_patched = False
_orig: dict = {}

# ---------- 圆盘花瓣拓扑参数 ----------
_RING = 3
_SEG = 16
_R_EXP = 0.8


def _sample2d(F, v, u, v_src, u_src):
    tmp = np.array([np.interp(u, u_src, row) for row in F])
    return float(np.interp(v, v_src, tmp))


def build_disk_petal(s, single_sided=True, field_nu=60, field_nv=40):
    # 与标准 build_petal_mesh 保持同一调用契约；叶片/其它调用方显式传
    # field_nu/field_nv 时也不能因低模开关而报 unexpected keyword。
    f_hi = build_fields(s, nv=field_nv, nu=field_nu)
    v_src = f_hi.V[:, 0]
    u_src = f_hi.U[0, :]
    half_1d = 0.5 * (np.interp(np.linspace(0, 1, 60), v_src, f_hi.half)
                     + np.interp(np.linspace(0, 1, 60), v_src, f_hi.half_r))
    vv = np.linspace(0, 1, 60)
    radii = [(k / _RING) ** _R_EXP for k in range(1, _RING + 1)]

    verts = [(0.0, 0.5)]
    ring_idx = []
    for k, r in enumerate(radii):
        off = (np.pi / _SEG) if (k % 2) else 0.0
        idxs = []
        for j in range(_SEG):
            th = 2 * np.pi * j / _SEG + off
            u = float(np.clip(r * np.cos(th), -1.0, 1.0))
            v = float(np.clip(0.5 + 0.5 * r * np.sin(th), 0.02, 0.98))
            idxs.append(len(verts))
            verts.append((u, v))
        ring_idx.append(idxs)

    verts = np.array(verts, dtype=np.float64)
    U, V = verts[:, 0], verts[:, 1]
    n = len(verts)
    half_v = np.interp(V, vv, half_1d)
    L = float(s.length_mm)
    if hasattr(f_hi, "x"):
        X = np.array([_sample2d(f_hi.x, v, u, v_src, u_src) for u, v in zip(U, V)])
    else:
        X = U * half_v
    Y = V * L
    Z = np.array([_sample2d(f_hi.z, v, u, v_src, u_src) for u, v in zip(U, V)])
    thick = np.array([_sample2d(f_hi.thickness, v, u, v_src, u_src) for u, v in zip(U, V)])
    vein = (np.array([_sample2d(f_hi.vein, v, u, v_src, u_src) for u, v in zip(U, V)])
            if f_hi.vein is not None else np.zeros(n))
    midrib = (np.array([_sample2d(f_hi.midrib, v, u, v_src, u_src) for u, v in zip(U, V)])
              if getattr(f_hi, "midrib", None) is not None else np.zeros(n))

    faces = []
    r0 = ring_idx[0]
    for j in range(_SEG):
        faces.append((0, r0[j], r0[(j + 1) % _SEG]))
    for k in range(_RING - 1):
        a, b = ring_idx[k], ring_idx[k + 1]
        for j in range(_SEG):
            j1 = (j + 1) % _SEG
            faces.append((a[j], b[j], b[j1]))
            faces.append((a[j], b[j1], a[j1]))
    faces = np.array(faces, dtype=np.int32)

    P = np.stack([X, Y, Z], -1)
    fn = np.cross(P[faces[:, 1]] - P[faces[:, 0]],
                  P[faces[:, 2]] - P[faces[:, 0]])
    nl = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = fn / np.maximum(nl, 1e-12)
    nrm = np.zeros_like(P)
    for fi, f in enumerate(faces):
        nrm[f] += fn[fi]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    if nrm[:, 2].mean() < 0:
        faces = faces[:, [0, 2, 1]]
        nrm = -nrm

    class _F: pass
    fw = _F()
    fw.V = V; fw.U = U; fw.thickness = thick; fw.vein = vein
    fw.midrib = midrib; fw.half = None; fw.length_mm = L; fw.z = Z
    ad = build_vertex_shading(s, fw, "adaxial")

    def _flat(a, ch=False):
        a = np.asarray(a, dtype=np.float32)
        return a.reshape(n, 3) if ch else a.reshape(n)

    uvs = np.stack([(U + 1) * 0.5, V], -1)
    m = PetalMesh(
        positions=P.astype(np.float64), faces=faces, uvs=uvs.astype(np.float64),
        normals=nrm.astype(np.float32), albedo=_flat(ad["albedo"], True),
        rough=_flat(ad["rough"]), trans=_flat(ad["trans"]),
        tint=_flat(ad["tint"], True), sheen=_flat(ad["sheen"]),
        spec=_flat(ad["spec"]), thickness=thick.astype(np.float32),
        side=np.zeros(n, dtype=np.int8), fields=f_hi, sources=s)
    m.n_verts = n
    m.n_faces = len(faces)
    return m


def low_receptacle(**kw):
    """花托：8 段 ×3 环（32 F），沿用原梯度法线补偿。"""
    kw["n_theta"] = 8
    kw["n_h"] = 3
    return _orig["organs.build_receptacle"](**kw)


def _anther_hex(center, direction, length_mm, width_mm, color_hsl):
    d = np.asarray(direction, np.float64)
    d /= max(np.linalg.norm(d), 1e-12)
    ref = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    U = np.cross(d, ref); U /= max(np.linalg.norm(U), 1e-12)
    V = np.cross(d, U)
    ctr = np.asarray(center, np.float64)
    S = 6
    th = np.linspace(0, 2 * np.pi, S, endpoint=False)
    ring = ctr + (U[None, :] * (width_mm * 0.5 * np.cos(th))[:, None]
                  + V[None, :] * (width_mm * 0.5 * np.sin(th))[:, None])
    top = ctr + d * length_mm * 0.5
    bot = ctr - d * length_mm * 0.5
    pos = np.vstack([top[None, :], bot[None, :], ring])
    f = []
    for j in range(S):
        j1 = (j + 1) % S
        f.append((0, 2 + j, 2 + j1))
        f.append((1, 2 + j1, 2 + j))
    f = np.array(f, dtype=np.int32)
    nrm = np.zeros_like(pos)
    nrm[0] = d; nrm[1] = -d
    nrm[2:] = U[None, :] * np.cos(th)[:, None] + V[None, :] * np.sin(th)[:, None]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    col = _og._hsl_lin(*color_hsl)
    return _og.OrganMesh(pos, f, nrm.astype(np.float32),
                         np.tile(col, (len(pos), 1)), kind="anther")


def _ribbon(pts, half_w, col, side):
    P = np.asarray(pts, np.float64)
    n = len(P)
    T = np.zeros((n, 3))
    T[1:-1] = P[2:] - P[:-2]; T[0] = P[1] - P[0]; T[-1] = P[-1] - P[-2]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    U = np.broadcast_to(np.asarray(side, np.float64), (n, 3)).copy()
    U -= T * np.einsum("ij,ij->i", U, T)[:, None]
    U /= np.maximum(np.linalg.norm(U, axis=1, keepdims=True), 1e-12)
    pos = np.empty((n * 2, 3)); nrm = np.empty((n * 2, 3))
    for i in range(n):
        pos[2 * i] = P[i] + U[i] * half_w
        pos[2 * i + 1] = P[i] - U[i] * half_w
        nrm[2 * i] = U[i]; nrm[2 * i + 1] = -U[i]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    f = []
    for i in range(n - 1):
        a0, a1 = 2 * i, 2 * i + 1
        b0, b1 = 2 * (i + 1), 2 * (i + 1) + 1
        f.append((a0, b0, b1)); f.append((a0, b1, a1))
    f = np.array(f, dtype=np.int32)
    return _og.OrganMesh(pos, f, nrm.astype(np.float32),
                         np.tile(col, (len(pos), 1)), kind="filament")


def low_stamens(count=5, whorls=1, arrangement="whorl",
                filament_length_mm=10.0, filament_curve=0.25,
                filament_radius_mm=0.15, anther_length_mm=2.0,
                anther_width_mm=1.0, anther_attach="dorsifixed",
                insertion_ratio=0.3, y_base=0.0, receptacle_radius_mm=2.0,
                anther_color_hsl=None, filament_color_hsl=None,
                seed=None):
    # 2026-12-12：颜色缺省不再写死卡其色，改读数据层/预设 coef——
    # 卷丹花药是紫黑，低模雄蕊却一直渲成浅黄（花层里认不出是百合）。
    if anther_color_hsl is None:
        anther_color_hsl = tuple(_og._d("flower.coef.anther_color_hsl"))
    if filament_color_hsl is None:
        filament_color_hsl = tuple(_og._d("flower.coef.filament_color_hsl"))
    if seed is None:
        seed = 20261102
    rng = np.random.default_rng(seed)
    n = max(1, int(count)); wh = max(1, int(whorls))
    parts = []
    fcol = _og._hsl_lin(*filament_color_hsl)
    for w in range(wh):
        for k in range(n):
            if arrangement == "spiral":
                ang = np.deg2rad((k + w * n) * _og._d("flower.coef.stamen_spiral_angle_deg"))
            else:
                ang = np.deg2rad((k / n) * 360.0 + w * (180.0 / n))
            r0 = receptacle_radius_mm * insertion_ratio * (1.0 + _og._d("flower.coef.stamen_radial_wobble") * w)
            y0 = y_base + _og._d("flower.coef.stamen_whorl_height_frac") * w * filament_length_mm * _og._d("flower.coef.stamen_whorl_height_scale")
            m = 5
            tt = np.linspace(0, 1, m)
            rad = filament_length_mm * tt
            bend = filament_curve * filament_length_mm * (tt ** 2) * 0.5
            px = (r0 + bend) * np.cos(ang); pz = (r0 + bend) * np.sin(ang)
            pts = np.stack([px, y0 + rad, pz], -1)
            side = np.array([np.cos(ang), 0.0, np.sin(ang)])
            parts.append(_ribbon(pts, filament_radius_mm * float(
                _og._d("flower.coef.stamen_filament_width_factor")), fcol, side))
            tip = pts[-1]; tang = pts[-1] - pts[-2]
            tang /= max(np.linalg.norm(tang), 1e-12)
            if anther_attach == "basifixed":
                ctr = tip + tang * anther_length_mm * 0.5
            elif anther_attach == "versatile":
                ctr = tip
            else:
                ctr = tip + tang * anther_length_mm * _og._d("flower.coef.anther_dorsifixed_offset")
            parts.append(_anther_hex(ctr, tang, anther_length_mm, anther_width_mm, anther_color_hsl))
    return _og.merge(parts)


def blade_stamens(count=5, whorls=1, arrangement="whorl",
                  filament_length_mm=None, filament_curve=None,
                  filament_radius_mm=None, anther_length_mm=None,
                  anther_width_mm=None, anther_attach="dorsifixed",
                  insertion_ratio=None, y_base=None, receptacle_radius_mm=None,
                  anther_color_hsl=None, filament_color_hsl=None,
                  seed=None):
    """**片状花专用雄蕊**（blade 工作流）：每枚 6 三角。

    与 `low_stamens`（每枚 20 三角：5 点条带 8 三角 + 六棱药 12 三角）相比，
    只改**分辨率**，枚数/角度/长度/颜色语义完全不变（玉兰 108 枚 ≈ 108×6 三角，
    而不再吃掉整朵花 70% 的三角面）：
        · 花丝：2 点条带（1 段 × 2 三角），末端不再细分
        · 花药：正交双片（2 片 × 2 三角），侧看仍成立体，不再用六棱柱
    """
    if seed is None:
        seed = 20261102
    # 缺省全部走数据层（AGENTS 铁律 3），不在这里写死观感数值
    filament_length_mm = float(filament_length_mm if filament_length_mm is not None
                               else _og._d("flower.coef.filament_length_mm"))
    filament_curve = float(filament_curve if filament_curve is not None
                           else _og._d("flower.coef.filament_curve"))
    filament_radius_mm = float(filament_radius_mm if filament_radius_mm is not None
                               else _og._d("flower.coef.filament_radius_mm"))
    anther_length_mm = float(anther_length_mm if anther_length_mm is not None
                             else _og._d("flower.coef.anther_length_mm"))
    anther_width_mm = float(anther_width_mm if anther_width_mm is not None
                            else _og._d("flower.coef.anther_width_mm"))
    insertion_ratio = float(insertion_ratio if insertion_ratio is not None
                            else _og._d("flower.coef.stamen_insertion_ratio"))
    receptacle_radius_mm = float(receptacle_radius_mm if receptacle_radius_mm is not None
                                else _og._d("flower.coef.receptacle_radius_mm"))
    y_base = float(y_base if y_base is not None else 0.0)
    anther_color_hsl = anther_color_hsl or _og._d("flower.coef.anther_color_hsl")
    filament_color_hsl = filament_color_hsl or _og._d("flower.coef.filament_color_hsl")
    rng = np.random.default_rng(seed)
    n = max(1, int(count)); wh = max(1, int(whorls))
    parts = []
    fcol = _og._hsl_lin(*filament_color_hsl)
    acol = _og._hsl_lin(*anther_color_hsl)
    _wf = float(_og._d("flower.coef.stamen_filament_width_factor"))
    _ref_th = float(_og._d("flower.coef.stamen_ref_axis_threshold"))
    for w in range(wh):
        for k in range(n):
            if arrangement == "spiral":
                ang = np.deg2rad((k + w * n) * _og._d("flower.coef.stamen_spiral_angle_deg"))
            else:
                ang = np.deg2rad((k / n) * 360.0 + w * (180.0 / n))
            r0 = receptacle_radius_mm * insertion_ratio * (1.0 + _og._d("flower.coef.stamen_radial_wobble") * w)
            y0 = y_base + _og._d("flower.coef.stamen_whorl_height_frac") * w * filament_length_mm * _og._d("flower.coef.stamen_whorl_height_scale")
            tt = np.array([0.0, 1.0])
            bend = filament_curve * filament_length_mm * (tt ** 2) * 0.5
            pts = np.stack([(r0 + bend) * np.cos(ang),
                            y0 + filament_length_mm * tt,
                            (r0 + bend) * np.sin(ang)], -1)
            side = np.array([np.cos(ang), 0.0, np.sin(ang)])
            parts.append(_ribbon(pts, filament_radius_mm * _wf, fcol, side))

            tip = pts[-1]; tang = pts[-1] - pts[0]
            tang /= max(np.linalg.norm(tang), 1e-12)
            if anther_attach == "basifixed":
                ctr = tip + tang * anther_length_mm * 0.5
            elif anther_attach == "versatile":
                ctr = tip
            else:
                ctr = tip + tang * anther_length_mm * _og._d("flower.coef.anther_dorsifixed_offset")
            half = anther_length_mm * 0.5
            a0 = ctr - tang * half; a1 = ctr + tang * half
            ref = (np.array([0.0, 1.0, 0.0]) if abs(tang[1]) < _ref_th
                   else np.array([1.0, 0.0, 0.0]))
            u1 = np.cross(tang, ref); u1 /= max(np.linalg.norm(u1), 1e-12)
            u2 = np.cross(tang, u1)
            for u in (u1, u2):
                parts.append(_ribbon(np.stack([a0, a1], 0), anther_width_mm * 0.5, acol, u))
    return _og.merge(parts)


def low_pistil(carpel_count=1,
               ovary_length_mm=None, ovary_width_mm=None,
               style_length_mm=None, style_curve=0.0,
               stigma_type="capitate", stigma_size_mm=None,
               ovary_position="superior", y_base=0.0,
               ovary_color_hsl=None, style_color_hsl=None,
               stigma_color_hsl=None, n_theta=20,
               **_kw):
    """**低模雌蕊**：子房 + 花柱 + 柱头，与雄蕊同口径（各部件降到几段扫掠/回转）。

    与高模 `organs.build_pistil` 的差别只在**分辨率**，不改参数语义、不改位置骨架：
        · 子房：14 环 × 20 边 椭球 → 5 环 × 8 边 胶囊（−95% 面）
        · 花柱：8 环 × 12 边 管   → 3 环 × 6 边 细管
        · 柱头：10 环 × 20 边 / 12 边羽状 → 4 环 × 8 边 小盘（羽状只留 6 根 3 环）
    参数缺省值仍读数据层 `flower.coef.*`，不写死。
    """
    ovl = float(ovary_length_mm if ovary_length_mm is not None
                else _og._d("flower.coef.ovary_length_mm"))
    ovw = float(ovary_width_mm if ovary_width_mm is not None
                else _og._d("flower.coef.ovary_width_mm"))
    stl = float(style_length_mm if style_length_mm is not None
                else _og._d("flower.coef.style_length_mm"))
    stm = float(stigma_size_mm if stigma_size_mm is not None
                else _og._d("flower.coef.stigma_size_mm"))
    oc = _og._hsl_lin(*(ovary_color_hsl or _og._d("flower.coef.ovary_color_hsl")))
    sc = _og._hsl_lin(*(style_color_hsl or _og._d("flower.coef.style_color_hsl")))
    gc = _og._hsl_lin(*(stigma_color_hsl or _og._d("flower.coef.stigma_color_hsl")))
    parts = []

    # ---------- 子房：低环数胶囊 ----------
    t = np.linspace(-1, 1, 5)
    r_o = ovw * 0.5 * np.sqrt(np.clip(1 - t ** 2, 0, 1)) ** 0.75
    y_o = y_base + ovl * (t * 0.5 + 0.5)
    pos, f, nrm = _og._revolve(r_o, y_o, 8)
    parts.append(_og.OrganMesh(pos, f, nrm, np.tile(oc, (len(pos), 1)), kind="ovary"))
    y_top = y_base + ovl
    x_top = 0.0

    # ---------- 花柱：3 环 6 边 ----------
    if stl > 0.05:
        m = 3
        tt = np.linspace(0, 1, m)
        bend = style_curve * stl * (tt ** 2) * 0.5
        pts = np.stack([bend, y_top + stl * tt, np.zeros_like(tt)], -1)
        rs = np.full(m, max(_og._d("flower.coef.style_min_radius_mm"),
                            ovw * _og._d("flower.coef.style_radius_ratio")))
        pos_s, f_s, nrm_s = _og._tube(pts, rs, 6)
        parts.append(_og.OrganMesh(pos_s, f_s, nrm_s, np.tile(sc, (len(pos_s), 1)), kind="style"))
        y_top = y_top + stl
        x_top = float(bend[-1])

    # ---------- 柱头：4 环 8 边 ----------
    if stigma_type == "plumose":
        nb = min(6, max(2, int(carpel_count) * 2))
        for i in range(nb):
            a = 2 * np.pi * i / nb
            m = 3
            tt = np.linspace(0, 1, m)
            rr = stm * tt
            pts = np.stack([x_top + rr * np.cos(a),
                            y_top + stm * _og._d("flower.coef.stigma_plumose_height") * tt,
                            rr * np.sin(a)], -1)
            pos_s, f_s, nrm_s = _og._tube(pts, np.full(
                m, max(_og._d("flower.coef.stigma_hair_min_radius_mm"),
                       stm * _og._d("flower.coef.stigma_hair_radius_ratio"))), 4)
            parts.append(_og.OrganMesh(pos_s, f_s, nrm_s, np.tile(gc, (len(pos_s), 1)), kind="stigma"))
    elif stigma_type == "lobed":
        nl = max(2, min(6, int(carpel_count)))
        for i in range(nl):
            a = 2 * np.pi * i / nl
            t = np.linspace(-1, 1, 3)
            r = stm * _og._d("flower.coef.stigma_lobe_radius") * np.sqrt(np.clip(1 - t ** 2, 0, 1))
            y = y_top + stm * _og._d("flower.coef.stigma_lobed_height") * (t * 0.5 + 0.5)
            pos, f, nrm = _og._revolve(r, y, 5)
            pos[:, 0] += x_top + stm * _og._d("flower.coef.stigma_lobe_offset") * np.cos(a)
            pos[:, 2] += stm * _og._d("flower.coef.stigma_lobe_offset") * np.sin(a)
            parts.append(_og.OrganMesh(pos, f, nrm, np.tile(gc, (len(pos), 1)), kind="stigma"))
    else:  # capitate / discoid 同口径
        t = np.linspace(-1, 1, 4)
        r = stm * 0.5 * np.sqrt(np.clip(1 - t ** 2, 0, 1))
        y = y_top + stm * (t * 0.5 + 0.5)
        pos, f, nrm = _og._revolve(r, y, 8)
        pos[:, 0] += x_top
        parts.append(_og.OrganMesh(pos, f, nrm, np.tile(gc, (len(pos), 1)), kind="stigma"))

    return _og.merge(parts)


def apply_patches():
    global _patched
    if _patched:
        return
    from ..flower import build_flower as bf
    from . import full, organs
    # 只补丁花朵专用入口。engine/morph/build.py 同时被叶片装配调用，
    # 替换它会把叶片也变成圆盘瓣，并造成 field_nu/field_nv 契约冲突。
    _orig["bf.build_petal_mesh"] = bf.build_petal_mesh
    _orig["organs.build_receptacle"] = organs.build_receptacle
    _orig["full.build_receptacle"] = full.build_receptacle
    _orig["organs.build_stamens"] = organs.build_stamens
    _orig["full.build_stamens"] = full.build_stamens
    # 雌蕊同样降到低模口径（振东 2026-11-14：雌蕊各部件没简化）
    _orig["organs.build_pistil"] = organs.build_pistil
    _orig["full.build_pistil"] = getattr(full, "build_pistil", None)
    bf.build_petal_mesh = build_disk_petal
    organs.build_receptacle = low_receptacle
    full.build_receptacle = low_receptacle
    organs.build_stamens = low_stamens
    full.build_stamens = low_stamens
    organs.build_pistil = low_pistil
    if _orig.get("full.build_pistil") is not None:
        full.build_pistil = low_pistil
    _patched = True


def restore_patches():
    global _patched
    if not _patched:
        return
    from ..morph import build as mb
    from ..flower import build_flower as bf
    from . import full, organs
    # 兼容旧进程曾补丁过通用入口的状态；新流程不会再写 mb。
    if "mb.build_petal_mesh" in _orig:
        mb.build_petal_mesh = _orig["mb.build_petal_mesh"]
    bf.build_petal_mesh = _orig["bf.build_petal_mesh"]
    organs.build_receptacle = _orig["organs.build_receptacle"]
    full.build_receptacle = _orig["full.build_receptacle"]
    organs.build_stamens = _orig["organs.build_stamens"]
    full.build_stamens = _orig["full.build_stamens"]
    organs.build_pistil = _orig["organs.build_pistil"]
    if _orig.get("full.build_pistil") is not None:
        full.build_pistil = _orig["full.build_pistil"]
    _patched = False


# ---------------------------------------------------------------- 器官独立档（2026-12-12）
# 花瓣走 blade（薄网格 + α 卡）时，set_workflow 会把花托/雄蕊/雌蕊一起降到低模，
# 结果花心里只剩 6 三角的花药方片、颜色还被写死成卡其——花看起来"没有器官"。
# 这个开关让器官单独留在高模（约 1,230 三角/朵），与花瓣产线解耦。
_ORGAN_HIGH = False


def _apply_organ_low():
    from ..flower import build_flower as bf
    from . import full, organs
    organs.build_stamens = low_stamens
    full.build_stamens = low_stamens
    organs.build_pistil = low_pistil
    if _orig.get("full.build_pistil") is not None:
        full.build_pistil = low_pistil
    organs.build_receptacle = low_receptacle
    full.build_receptacle = low_receptacle


def _apply_organ_high():
    from ..flower import build_flower as bf
    from . import full, organs
    if "organs.build_stamens" in _orig:
        organs.build_stamens = _orig["organs.build_stamens"]
    if "full.build_stamens" in _orig:
        full.build_stamens = _orig["full.build_stamens"]
    if "organs.build_pistil" in _orig:
        organs.build_pistil = _orig["organs.build_pistil"]
    if _orig.get("full.build_pistil") is not None:
        full.build_pistil = _orig["full.build_pistil"]
    if "organs.build_receptacle" in _orig:
        organs.build_receptacle = _orig["organs.build_receptacle"]
    if "full.build_receptacle" in _orig:
        full.build_receptacle = _orig["full.build_receptacle"]


def set_organ_high(on: bool):
    """器官是否脱离花瓣产线保持高模（须在 set_workflow 之后调用）。"""
    global _ORGAN_HIGH
    _ORGAN_HIGH = bool(on)
    if ENABLED:
        (_apply_organ_high if _ORGAN_HIGH else _apply_organ_low)()
    return _ORGAN_HIGH


def set_enabled(on: bool):
    global ENABLED
    on = bool(on)
    if on == ENABLED:
        return
    ENABLED = on
    if on:
        apply_patches()
    else:
        restore_patches()

# ---------------------------------------------------------------- 工作流三态（docs/216）
# lowpoly = 旧极坐标盘（49v/80f，保留复现能力）
# blade   = 低模片状（12v/12f / 20v/24f + α 卡；四参数解析曲面）
_BLADE_PAR = None
WORKFLOW = "high"


def set_blade_params(par: dict | None):
    """注入 blade 花瓣的四参数（None = 走数据层缺省）。"""
    global _BLADE_PAR
    _BLADE_PAR = dict(par) if par else None


def _blade_petal_patch(s, single_sided: bool = True,
                       field_nu: int = 400, field_nv: int = 600):
    """替代 `bf.build_petal_mesh` 的 blade 单片花瓣（签名与高模完全一致）。"""
    from ..leaf.blade import build_blade_petal, resolve_blade
    par = resolve_blade({"lowpoly": _BLADE_PAR or {}}, "flower")
    # 花瓣卡路径不在 resolve_blade 的形变键里（它只认四参数 + 拓扑），单独透传
    if (_BLADE_PAR or {}).get("petal_quad_tex"):
        par["petal_quad_tex"] = str(_BLADE_PAR["petal_quad_tex"])
    if str(par.get("topology", "")).strip().lower() == "disk":
        # 方案 A：blade 内 disk 拓扑 = 旧圆盘瓣（49v/80f 极坐标扇面），
        # 花器官仍跟随 blade 档（blade_stamens），与叶片侧 disk 分流同构。
        return build_disk_petal(s, single_sided=single_sided)
    return build_blade_petal(s, single_sided=single_sided, par=par)


def is_blade() -> bool:
    """当前花瓣是否是片状低模（12/24 三角）。"""
    return bool(ENABLED) and WORKFLOW == "blade"


def fingerprint() -> str:
    """缓存指纹：区分 high / lowpoly / blade（含 blade 四参数）。

    旧实现只把 `int(ENABLED)` 进缓存键 ⇒ lowpoly 与 blade 同为 True 会互相串味：
    先跑 lowpoly 再切 blade，花瓣仍是圆盘（实测 480 tri 卡在 80 面盘上）。
    """
    if not ENABLED:
        return "high"
    if WORKFLOW == "blade":
        p = _BLADE_PAR or {}
        keys = ("topology", "nu", "nv", "fold_deg", "curl_ratio", "cup_ratio",
                "twist_deg", "derive", "single_sided", "petal_quad_tex", "blade_surface")
        return ("blade:" + ",".join("%s=%s" % (k, p.get(k, "d")) for k in keys)
                + ("|organ=high" if _ORGAN_HIGH else "|organ=low"))
    return "lowpoly"


def set_workflow(mode: str) -> str:
    """花瓣工作流分流：`high` / `lowpoly` / `blade`。

    装配/器官补丁只在低模两态开启；切回 high 会完整还原（含 blade 覆盖）。
    """
    global WORKFLOW
    mode = str(mode or "").strip().lower()
    mode = "blade" if mode == "blade" else ("lowpoly" if mode == "lowpoly" else "high")

    if mode == "high":
        set_enabled(False)
        WORKFLOW = mode
        return WORKFLOW

    set_enabled(True)          # 花托/雄蕊/雌蕊都走低模（与旧 lowpoly 一致）
    from ..flower import build_flower as bf
    from . import full, organs
    bf.build_petal_mesh = _blade_petal_patch if mode == "blade" else build_disk_petal
    # 片状工作流把雄蕊再降到每枚 6 三角（玉兰 108 枚是单花最大面源）；
    # 切回 lowpoly/high 时还原成 low_stamens / 原生成器（见 set_workflow 高模分支）。
    _st = blade_stamens if mode == "blade" else low_stamens
    organs.build_stamens = _st
    full.build_stamens = _st
    if _ORGAN_HIGH:
        _apply_organ_high()
    WORKFLOW = mode
    return WORKFLOW
