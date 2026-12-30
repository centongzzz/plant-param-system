# -*- coding: utf-8 -*-
"""把 crownlab 骨架扫成管状网格（预览/体量核算用；不参与交付链）。

独立实现（不调 engine 的私有 _sweep）：平行传输标架 + 逐环四边形。
输出 (positions, faces)，单位 mm，Y 为高度轴。
"""
from __future__ import annotations

import numpy as np


def _frames(points: np.ndarray):
    """平行传输标架（避免扭转翻转）：→ (tangent, U, V)。"""
    p = np.asarray(points, float)
    n = len(p)
    t = np.zeros_like(p)
    t[1:-1] = p[2:] - p[:-2]
    t[0] = p[1] - p[0]
    t[-1] = p[-1] - p[-2]
    ln = np.linalg.norm(t, axis=1, keepdims=True)
    ln[ln < 1e-12] = 1.0
    t = t / ln
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(t[0], ref))) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, t[0])
    nu = np.linalg.norm(u)
    u = u / nu if nu > 1e-9 else np.array([1.0, 0.0, 0.0])
    U = np.zeros_like(p)
    V = np.zeros_like(p)
    for i in range(n):
        if i > 0:
            # 把上一帧的 U 投影到当前法平面（平行传输）
            u = u - t[i] * float(np.dot(u, t[i]))
            nu = np.linalg.norm(u)
            if nu < 1e-9:
                alt = np.array([0.0, 0.0, 1.0])
                if abs(float(np.dot(t[i], alt))) > 0.9:
                    alt = np.array([1.0, 0.0, 0.0])
                u = np.cross(alt, t[i])
                nu = np.linalg.norm(u)
            u = u / nu
        U[i] = u
        V[i] = np.cross(t[i], u)
    return t, U, V


def skeleton_to_mesh(sk, n_theta: int = 8, include_trunk: bool = True):
    """→ (positions[n,3], faces[m,3])：每根枝一条管（末端封口）。"""
    P = []
    F = []
    n_theta = max(3, int(n_theta))

    def add_tube(points, radii):
        pts = np.asarray(points, float)
        if len(pts) < 2:
            return
        _t, U, V = _frames(pts)
        base = len(P)
        n = len(pts)
        th = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)
        for i in range(n):
            r = float(radii[i]) if radii is not None and len(radii) > i else 0.0
            for k in range(n_theta):
                a = th[k]
                P.append(pts[i] + r * (np.cos(a) * U[i] + np.sin(a) * V[i]))
        for i in range(n - 1):
            for k in range(n_theta):
                k2 = (k + 1) % n_theta
                a = base + i * n_theta + k
                b = base + i * n_theta + k2
                c = base + (i + 1) * n_theta + k2
                d = base + (i + 1) * n_theta + k
                F.append([a, b, c])
                F.append([a, c, d])
        # 末端封口（扇形）
        tip_c = len(P)
        P.append(pts[-1])
        for k in range(n_theta):
            k2 = (k + 1) % n_theta
            F.append([base + (n - 1) * n_theta + k, base + (n - 1) * n_theta + k2, tip_c])

    if include_trunk:
        add_tube(sk.trunk_points, sk.trunk_radii)
    for b in sk.branches:
        add_tube(b.points, b.radii)
    if not P:
        return np.zeros((0, 3), float), np.zeros((0, 3), int)
    return np.asarray(P, float), np.asarray(F, int)


def mesh_stats(positions, faces) -> dict:
    """几何自检（数字口径，替代「看起来没问题」）。"""
    P = np.asarray(positions, float)
    F = np.asarray(faces, int)
    if not len(P) or not len(F):
        return {"n_verts": 0, "n_faces": 0}
    e = np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], axis=0), axis=1)
    _u, cnt = np.unique(e, axis=0, return_counts=True)
    tri = P[F[:, 0]] - P[F[:, 1]]
    tri2 = P[F[:, 2]] - P[F[:, 1]]
    area = 0.5 * np.linalg.norm(np.cross(tri, tri2), axis=1)
    bbox = P.max(axis=0) - P.min(axis=0)
    return {
        "n_verts": int(len(P)),
        "n_faces": int(len(F)),
        "nonmanifold_edges": int(np.sum(cnt > 2)),
        "boundary_edges": int(np.sum(cnt == 1)),
        "zero_area_faces": int(np.sum(area <= 1e-12)),
        "bbox_mm": [round(float(x), 1) for x in bbox],
        "tris_per_vert": round(len(F) / max(len(P), 1), 3),
    }
