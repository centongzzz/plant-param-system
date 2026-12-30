#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**低模叶（圆盘拓扑）** —— 与花瓣低模同一套拓扑（`engine/flower/lowpoly.py::build_disk_petal`）。

振东 2026-11-14：「他的低模模型使用和花瓣一样的低模模型（圆形的）」。
圆盘 = 1 个中心点 + `_RING` 圈 × `_SEG` 边的极坐标扇面（80 面 / 49 顶点），
轮廓按叶自身的宽长比与最大宽位置收放，所以是「圆形但像这片叶」的低模。

为什么不是直接降 `nu/nv`：矩形网格叶在低分辨率下叶尖/叶基会被拉成方头，
圆盘拓扑是从中心发散，叶尖/叶基天然收成三角形，和花瓣低模同一手感。

接口与 `build_leaf_lamina` 同构：入参 LeafParams，出 OrganMesh（kind="lamina"）。
"""
from __future__ import annotations

import numpy as np

_SEG = 16          # 周向段数（与花瓣低模一致）
_RING = 3          # 环数（与花瓣低模一致）
_R_EXP = 0.8       # 环半径分布（内圈疏、外圈密，同花瓣）
_REF_NU = 24       # 参考网格横向（只为取轮廓 + 通道，不是输出面数）
_REF_NV = 32       # 参考网格纵向



# ── **法线平滑参数**（2026-11-14 振东：把可调项放 web 端）───────────────────
#   算法口径（外网查证后归纳，见 docs/193 §2.11）：
#     · 权重模式：Unreal/Unity 的 Normals 面板口径 —— Uniform / Area / Angle /
#       Area+Angle；低面数模型用 Angle（面积权重大三角形会压掉小面，实测法线偏 ~12°）。
#     · 折角门限：Blender「Auto Smooth」与 Source「-smooth 角度」同一套语义 ——
#       相邻面夹角 ≤ 门限才平滑，超过保留硬边。
#     · 迭代扩散：对顶点法线做 1-ring 拉普拉斯（Taubin 低通思想，λ<1 防过冲），
#       迭代越多越"圆"，代价是叶缘细节被抹。
#     · 平滑强度：raw ↔ 扩散结果的线性混合（0=只用加权原始法线，1=完全扩散）。
_NORM_OPTS: dict = {}     # web/query 覆盖：mode / crease_deg / iters / blend / lambda


def set_normal_opts(mode=None, crease_deg=None, iters=None, blend=None, lambda_=None):
    """web 端覆盖法线平滑参数；传 None 的项回落数据层 `leaf.coef.normal_*`。"""
    if mode is not None:
        _NORM_OPTS["mode"] = int(mode)
    if crease_deg is not None:
        _NORM_OPTS["crease_deg"] = float(crease_deg)
    if iters is not None:
        _NORM_OPTS["iters"] = int(iters)
    if blend is not None:
        _NORM_OPTS["blend"] = float(blend)
    if lambda_ is not None:
        _NORM_OPTS["lambda"] = float(lambda_)


def reset_normal_opts():
    _NORM_OPTS.clear()


def _norm_opt(key, data_key):
    if key in _NORM_OPTS:
        return _NORM_OPTS[key]
    from ..flower._defaults import _d
    return _d(data_key)


def _smooth_vertex_normals(Pos, faces, mode=None, crease_deg=None,
                           iters=None, blend=None, lambda_=None):
    """角度/面积加权 + 折角门限 + 可选 1-ring 扩散的顶点法线平滑。

    mode: 0 角度加权 / 1 面积加权 / 2 面积+角度 / 3 均匀
    crease_deg: 相邻面夹角门限（超过保留硬边）
    iters: 法线 1-ring 拉普拉斯扩散次数（0 = 不扩散）
    blend: raw ↔ 扩散 混合比（0–1）
    """
    if mode is None:
        mode = int(_norm_opt("mode", "leaf.coef.normal_weight_mode"))
    if crease_deg is None:
        crease_deg = float(_norm_opt("crease_deg", "leaf.coef.normal_crease_deg"))
    if iters is None:
        iters = int(_norm_opt("iters", "leaf.coef.normal_iters"))
    if blend is None:
        blend = float(_norm_opt("blend", "leaf.coef.normal_blend"))
    if lambda_ is None:
        lambda_ = float(_norm_opt("lambda", "leaf.coef.normal_lambda"))

    P = np.asarray(Pos, np.float64).reshape(-1, 3)
    F = np.asarray(faces, np.int64).reshape(-1, 3)
    if len(F) == 0:
        return np.zeros_like(P, dtype=np.float32)
    e1 = P[F[:, 1]] - P[F[:, 0]]
    e2 = P[F[:, 2]] - P[F[:, 0]]
    fn = np.cross(e1, e2)
    farea = 0.5 * np.linalg.norm(fn, axis=1)
    fn = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)

    # ---- 每角权重 ----
    ang = np.zeros((len(F), 3), np.float64)
    for c, (i0, i1) in enumerate(((0, 1), (1, 2), (2, 0))):
        a = P[F[:, i1]] - P[F[:, i0]]
        b = P[F[:, (i1 + 1) % 3]] - P[F[:, i0]]
        cosang = np.einsum("ij,ij->i", a, b) / np.maximum(
            np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-12)
        ang[:, c] = np.arccos(np.clip(cosang, -1.0, 1.0))
    if mode == 1:
        w = np.repeat(farea[:, None], 3, axis=1)
    elif mode == 2:
        w = ang * np.repeat(farea[:, None], 3, axis=1)
    elif mode == 3:
        w = np.ones_like(ang)
    else:
        w = ang
    w = np.maximum(w, 1e-9)

    # ---- ① 纯加权平均当参考方向 ----
    ref = np.zeros_like(P)
    for c in range(3):
        np.add.at(ref, F[:, c], fn * w[:, c:c + 1])
    ref /= np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-12)

    # ---- ② 折角门限内累积 ----
    raw = np.zeros_like(P)
    for c in range(3):
        cosang = np.einsum("ij,ij->i", fn, ref[F[:, c]])
        keep = cosang >= np.cos(np.deg2rad(crease_deg))
        np.add.at(raw, F[keep, c], (fn * w[:, c:c + 1])[keep])
    ln = np.linalg.norm(raw, axis=1, keepdims=True)
    raw = np.where(ln > 1e-9, raw / np.maximum(ln, 1e-12), ref)

    # ---- ③ 1-ring 法线扩散 ----
    out = raw.copy()
    if iters > 0:
        # 邻接：每个面贡献三条无向边
        e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], axis=0)
        e = np.concatenate([e, e[:, [1, 0]]], axis=0)
        deg = np.bincount(e[:, 0], minlength=len(P)).astype(np.float64)
        deg[deg == 0] = 1.0
        for _ in range(iters):
            acc = np.zeros_like(out)
            np.add.at(acc, e[:, 0], out[e[:, 1]])
            avg = acc / deg[:, None]
            out = (1.0 - lambda_) * out + lambda_ * avg
            out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    # ---- ④ 混合 ----
    b = float(np.clip(blend, 0.0, 1.0))
    out = (1.0 - b) * raw + b * out
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    return out.astype(np.float32)


def build_leaf_lowpoly(p, seg: int = _SEG, rings: int = _RING) -> "OrganMesh":
    """圆盘低模叶。"""
    from engine.leaf.lamina import build_leaf_lamina
    from engine.flower.organs import OrganMesh

    ref = build_leaf_lamina(p, nu=_REF_NU, nv=_REF_NV)
    P = np.asarray(ref.positions, np.float64).reshape(_REF_NV, _REF_NU, 3)

    # 每行（纵向位置）的宽度与中心：叶缘卷曲会让 X 有偏移，用 min/max 取实际宽度
    row_min = P[:, :, 0].min(axis=1)
    row_max = P[:, :, 0].max(axis=1)
    row_mid = 0.5 * (row_min + row_max)
    row_half = 0.5 * (row_max - row_min)
    row_y = P[:, :, 1].mean(axis=1)

    radii = [(k / rings) ** _R_EXP for k in range(1, rings + 1)]
    verts = [(0.0, 0.5)]
    ring_idx = []
    for k, r in enumerate(radii):
        off = (np.pi / seg) if (k % 2) else 0.0
        idxs = []
        for j in range(seg):
            th = 2 * np.pi * j / seg + off
            u = float(np.clip(r * np.cos(th), -1.0, 1.0))
            v = float(np.clip(0.5 + 0.5 * r * np.sin(th), 0.02, 0.98))
            idxs.append(len(verts))
            verts.append((u, v))
        ring_idx.append(idxs)
    UV = np.array(verts, np.float64)
    U, V = UV[:, 0], UV[:, 1]

    # 圆盘 → 叶坐标（按行插值宽度/中心/长轴）
    vs = np.linspace(0.0, 1.0, _REF_NV)
    half = np.interp(V, vs, row_half)
    mid = np.interp(V, vs, row_mid)
    Y = np.interp(V, vs, row_y)
    X = mid + U * half

    # 通道与高度：最近邻取样（低模只有 49 个点，插值收益为零）
    ri = np.clip(np.round(V * (_REF_NV - 1)).astype(np.int64), 0, _REF_NV - 1)
    ci = np.clip(np.round((U + 1.0) * 0.5 * (_REF_NU - 1)).astype(np.int64), 0, _REF_NU - 1)
    idx = ri * _REF_NU + ci
    Z = P[ri, ci, 2]
    n = len(UV)
    faces = []
    r0 = ring_idx[0]
    for j in range(seg):
        faces.append((0, r0[j], r0[(j + 1) % seg]))
    for k in range(rings - 1):
        a, b = ring_idx[k], ring_idx[k + 1]
        for j in range(seg):
            j1 = (j + 1) % seg
            faces.append((a[j], b[j], b[j1]))
            faces.append((a[j], b[j1], a[j1]))
    faces = np.array(faces, np.int32)

    Pos = np.stack([X, Y, Z], -1)
    # ── 顶点法线平滑（2026-11-14 振东：低模叶做完要做法线平滑）──────────────
    #   旧实现把共用该点的面法线**等权相加** ⇒ 三角形数量/面积大的区域把法线拉偏，
    #   叶面出现明暗条纹（低模叶只有 80 面，权重误差肉眼可见）。
    #   改为**角度加权 + 折角门限**：按该面在该顶点处的夹角加权（等价于面积权重），
    #   且只累积与「首轮平均法线」夹角 ≤ `_CREASE_DEG` 的面 ⇒ 叶缘卷边/叶尖硬边
    #   不会被抹平（>门限的保留硬边，符合叶缘折角的实际形态）。
    nrm = _smooth_vertex_normals(Pos, faces)
    if nrm[:, 2].mean() < 0:
        faces = faces[:, [0, 2, 1]]
        nrm = -nrm

    def _take(ch, is_col=False):
        arr = getattr(ref, ch)
        if arr is None:
            return None
        arr = np.asarray(arr).reshape(_REF_NV, _REF_NU, -1) if is_col else \
            np.asarray(arr).reshape(_REF_NV, _REF_NU)
        return arr[ri, ci].reshape(n, -1) if is_col else arr[ri, ci]

    m = OrganMesh(Pos, faces, nrm,
                  albedo=_take("albedo", True),
                  rough=_take("rough"), trans=_take("trans"),
                  sheen=_take("sheen"), spec=_take("spec"),
                  tint=_take("tint", True), thickness=_take("thickness"),
                  kind="lamina")
    m._leaf_lowpoly = True
    m._seg = int(seg)
    m._rings = int(rings)
    return m
