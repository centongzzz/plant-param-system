#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**网格清理**（对外网格在输出 / 导出前统一调用；标准见 docs/148-mesh-standard.md）。

规则：
* **R1 焊接重复顶点** —— 位置重合的重复索引（极坐标接缝末列/首列、极区极点、
  各器官部件接缝）合并成一个；顶点属性（色/粗糙/厚度/UV/tint）按**组内均值**合并。
  不焊的代价：GPU 顶点数虚高、PLY 体积虚高、而且 QEM 减面会把接缝当边界把网格撕开。
* **R2 剔除退化面** —— 三点重合 / 面积为 0 的三角形删除（花瓣/花朵实测占 1.4–3.0%）。
* 剔除后删除**未被引用**的顶点并重映射索引。

只合并「位置完全重合（相对 1e-7）」的顶点 ⇒ 不改变几何形状，可在 payload/导出前无脑调用。
"""
from __future__ import annotations

import numpy as np

__all__ = ["weld_and_clean"]


def weld_and_clean(mesh, eps_rel: float = 1e-7):
    """返回**新** OrganMesh：焊点 + 去退化面 + 去孤立顶点（形状不变）。"""
    from engine.flower.organs import OrganMesh

    P = np.asarray(mesh.positions, np.float64).copy()
    F = np.asarray(mesh.faces, np.int64).copy()
    if len(P) == 0 or len(F) == 0:
        return mesh
    diag = float(np.linalg.norm(np.ptp(P, axis=0)))
    eps = max(diag * eps_rel, 1e-12)

    # ---- R1 焊点 ----
    # **UV 缝不可焊**（docs/217 §9.2 N1）：位置重合但 UV 不同的顶点是贴图接缝，
    # 焊掉会把两片面的角合成一个、UV 取均值 ⇒ 贴图整体错位（实测 SDF 盒 24 顶点
    # 焊成 8、UV 24→8，六个面各剩 1/3 的贴图）。有 UV 时把 UV 一起进焊点键。
    _uv0 = getattr(mesh, "uvs", None)
    if _uv0 is not None:
        _uv0 = np.asarray(_uv0, np.float64).reshape(-1, 2)
        if len(_uv0) == len(P):
            key = np.concatenate([np.round(P / eps).astype(np.int64),
                                  np.round(_uv0 / 1e-6).astype(np.int64)], axis=1)
        else:
            key = np.round(P / eps).astype(np.int64)
    else:
        key = np.round(P / eps).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    rep = first[inv]                                    # 原索引 → 代表点(原索引)
    remap_rep = -np.ones(len(P), np.int64)              # 原索引 → 代表点(新索引)
    remap_rep[first] = np.arange(len(first))
    Fw = remap_rep[rep[F]]
    good = (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2])
    Fw = Fw[good]

    def _merge_attr(name, ncomp):
        arr = getattr(mesh, name, None)
        if arr is None:
            return None
        a = np.asarray(arr, np.float64)
        a2 = a.reshape(len(a), -1)
        if a2.shape[0] != len(P):
            return None
        acc = np.zeros((len(first), a2.shape[1]), np.float64)
        np.add.at(acc, inv, a2)
        cnt = np.maximum(np.bincount(inv, minlength=len(first)), 1).astype(np.float64)
        merged = acc / cnt[:, None]
        return merged, a.shape

    attrs = {}
    shapes = {}
    for name in ("albedo", "rough", "trans", "sheen", "spec", "tint", "thickness", "uvs", "flex"):
        got = _merge_attr(name, 0)
        if got is not None:
            attrs[name], shapes[name] = got
    # 法线随焊点按组内均值合并，不重算：保留枝干 `_sweep` 的理想圆管法线（杠杆 3），
    # 低截面下不被面叉积退化成多边形折线。
    got_n = _merge_attr("normals", 3)
    Pw = P[first]

    # ---- R2 去退化面 ----
    e1 = Pw[Fw[:, 1]] - Pw[Fw[:, 0]]
    e2 = Pw[Fw[:, 2]] - Pw[Fw[:, 0]]
    area = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    _area_ok = area > 1e-8 * max(diag, 1e-9) ** 2   # 结构常数：退化面面积阈值（相对 bbox²）
    # **存活面的原始序号**（mat_ranges 重映射必须按"两道筛选之后"的口径，
    # 只按第一道 `good` 会多算面积过滤掉的面 ⇒ 段覆盖大于面数，贴图段错位）
    _surv = np.flatnonzero(good)[_area_ok]
    Fw = Fw[_area_ok]

    # ---- 去孤立顶点 ----
    used = np.unique(Fw)
    remap_used = -np.ones(len(Pw), np.int64)
    remap_used[used] = np.arange(len(used))
    Pout = Pw[used]
    Fout = remap_used[Fw]

    # ---- 法线：优先保留输入理想法线（焊点组内均值）；缺失/长度不符才面叉积加权 ----
    if got_n is not None:
        nrm = got_n[0].reshape(-1, 3)[used]
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(ln, 1e-12)
    else:
        cr = np.cross(Pout[Fout[:, 1]] - Pout[Fout[:, 0]],
                      Pout[Fout[:, 2]] - Pout[Fout[:, 0]])
        nrm = np.zeros_like(Pout)
        for k in range(3):
            np.add.at(nrm, Fout[:, k], cr)
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(ln, 1e-12)

    def _fin(name, default):
        if name not in attrs:
            return default
        v = attrs[name][used]
        return v

    albedo = _fin("albedo", np.ones((len(Pout), 3)))
    out = OrganMesh(Pout, Fout, nrm, albedo,
                    rough=_fin("rough", np.full((len(Pout), 1), 0.5)).reshape(-1),
                    trans=_fin("trans", np.zeros((len(Pout), 1))).reshape(-1),
                    sheen=_fin("sheen", np.zeros((len(Pout), 1))).reshape(-1),
                    spec=_fin("spec", np.full((len(Pout), 1), 0.5)).reshape(-1),
                    tint=_fin("tint", np.ones((len(Pout), 3))),
                    thickness=_fin("thickness", np.zeros((len(Pout), 1))).reshape(-1),
                    flex=_fin("flex", np.zeros((len(Pout), 1))).reshape(-1),
                    kind=getattr(mesh, "kind", "organ"))
    out.n_verts = len(Pout)
    out.n_faces = len(Fout)
    if "uvs" in attrs:
        out.uvs = attrs["uvs"][used].reshape(len(Pout), 2)
    # **部件 → 材质段要跟着面走**（docs/217 §9.3）：焊接会剔除退化面，
    # 段边界必须按存活面重映射，否则预览端贴图组错位。
    _rgs = getattr(mesh, "mat_ranges", None)
    if _rgs:
        _keep = _surv
        _nr = []
        for (_a, _b, _mn) in _rgs:
            _a2 = int(np.searchsorted(_keep, int(_a)))
            _b2 = int(np.searchsorted(_keep, int(_b)))
            if _b2 > _a2:
                _nr.append((_a2, _b2, str(_mn)))
        if _nr:
            out.mat_ranges = _nr
    # 卡属性：贴图信息要留着（导出/预览都要按它挂图）；`petal_quad` 的
    # `face_mask` 是按面索引的，面删过就失效 ⇒ 只保留与面无关的字段。
    for _k in ("organ_quad", "leaf_quad", "flower_quad"):
        if hasattr(mesh, _k):
            setattr(out, _k, getattr(mesh, _k))
    _pq = getattr(mesh, "petal_quad", None)
    if _pq is not None:
        out.petal_quad = dict((k, v) for k, v in _pq.items() if k != "face_mask")
    return out
