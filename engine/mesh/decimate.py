#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**智能减面**（拓扑安全的 QEM 边折叠）。

参考实现（按成熟度排序，本模块取其核心规则）：
1. **Garland & Heckbert 1997** *Surface Simplification Using Quadric Error Metrics* ——
   每个顶点维护 4×4 二次型 Q（到相邻面平面距离平方和），按折叠误差排优先级。
2. **Lindstrom 1998 / Hoppe 1996** —— 边折叠必须做**拓扑合法性判定**（link condition），
   否则会产生非流形边、重复面（表现为"漏面 / 表面变厚"）。
3. **meshoptimizer（zeux）`meshopt_simplify`**（Python 绑定 `fast_simplification`）——
   现代工业实现：四元数…不，是 **position+attribute 误差**、**边界锁定**（默认不塌轮廓边）、
   拒绝翻面/退化。本模块与它的行为对齐：`lock_boundary=True`、翻面拒绝、link condition。
4. **Blender Decimate（COLLAPSE）** —— 同样基于 QEM，默认保留边界、拒绝法线翻转（>90°）。
5. 本模块的"误差预算"模式：折叠到下一次折叠误差超过预算为止（面数由形状复杂度决定）。

三条硬规则（缺一条就会出现振东报过的"漏面/加厚度"）：
* **R-A 边界锁定**：只折叠恰好被 **2 个面**共享的边；边界边（1 面）/非流形边（>2 面）不动。
* **R-B link condition**：边 (a,b) 两端点的公共邻接点必须**恰好**是相邻两面的对顶点
  —— 保证折叠后不产生非流形/重复面。
* **R-C 翻面拒绝**：折叠后所有受影响的三角形法线与原法线夹角必须 < 90°（点积 > 0）
  且面积 > 0，否则放弃该折叠。
"""
from __future__ import annotations

import heapq
import io
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

__all__ = ["decimate_arrays", "decimate_mesh"]

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = json.load(io.open(_ROOT / "schemas/_param_defaults.json", encoding="utf-8"))


def _coef(key: str, fallback: float) -> float:
    try:
        return float(_DEFAULTS[key])
    except Exception:
        return float(fallback)


# 边界约束面权重（现在边界边直接锁定，这个权重仅用于非边界"折痕"处加强平面约束；
# 保留为数据层系数以便以后调）
_BND_W = _coef("mesh.decimate.boundary_weight", 10.0)  # 结构常数：边界约束面权重兜底
# 翻面拒绝阈值：折叠后法线与原法线点积下限（结构常数：>0 即不翻面；0.2 ≈ 78°）
_FLIP_MIN_DOT = 0.2   # 结构常数：折叠后法线点积下限（≈78°，小于即视为翻面）
# 折叠后三角形最小面积（相对 bbox 对角线平方；数值容差）
_AREA_EPS_REL = 1e-12


@dataclass
class _Result:
    positions: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    attrs: dict
    n_before: int
    n_after: int


def _vertex_normals(P, F):
    n = np.zeros_like(P)
    cr = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    for k in range(3):
        np.add.at(n, F[:, k], cr)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    out = n / np.maximum(ln, 1e-12)
    bad = ln.ravel() < 1e-12
    if bad.any():
        good = out[~bad]
        fb = good.mean(0) if len(good) else np.array([0.0, 0.0, 1.0])
        fl = np.linalg.norm(fb)
        fb = fb / fl if fl > 1e-12 else np.array([0.0, 0.0, 1.0])
        out[bad] = fb
    return out


def _weld_vertices(P, F, attrs, eps_rel=1e-7, guard_manifold=True):
    """合并位置重合的重复顶点（极坐标接缝末列==首列、极区极点、部件接缝）。

    焊点后再检查**流形性**：如果合并会让某条边被 >2 个面共享（例如把两个独立部件
    贴在一起），则**放弃这次焊点**（宁可留重复顶点，也不破坏拓扑）。
    """
    if len(P) == 0 or len(F) == 0:
        return P, F, attrs
    diag = float(np.linalg.norm(np.ptp(P, axis=0)))
    eps = max(diag * eps_rel, 1e-12)
    key = np.round(P / eps).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    if len(first) == len(P):
        return P, F, attrs
    rep = first[inv]
    remap = -np.ones(len(P), np.int64)
    remap[first] = np.arange(len(first))
    F2 = remap[rep[F]]
    good = (F2[:, 0] != F2[:, 1]) & (F2[:, 1] != F2[:, 2]) & (F2[:, 0] != F2[:, 2])
    F2 = F2[good]
    if guard_manifold:
        cnt = {}
        for tri in F2:
            for i in range(3):
                a, b = int(tri[i]), int(tri[(i + 1) % 3])
                k = (a, b) if a < b else (b, a)
                cnt[k] = cnt.get(k, 0) + 1
        if any(v > 2 for v in cnt.values()):
            return P, F, attrs          # 会破坏流形 ⇒ 不焊
    # 属性按组内均值合并
    new_attrs = {}
    n_grp = len(first)
    cntv = np.maximum(np.bincount(inv, minlength=n_grp), 1).astype(np.float64)
    for name, arr in attrs.items():
        a2 = np.asarray(arr, np.float64).reshape(len(P), -1)
        acc = np.zeros((n_grp, a2.shape[1]), np.float64)
        np.add.at(acc, inv, a2)
        new_attrs[name] = acc / cntv[:, None]
    P2 = P[first]
    return P2, F2, new_attrs


def _build_edge_faces(F):
    ef = {}
    for k, tri in enumerate(F):
        for i in range(3):
            a, b = int(tri[i]), int(tri[(i + 1) % 3])
            key = (a, b) if a < b else (b, a)
            ef.setdefault(key, []).append(k)
    return ef


def decimate_arrays(P, F, attrs=None, ratio=0.5, attr_kinds=None, error_budget=None,
                    lock_boundary=True):
    """拓扑安全 QEM 边折叠。

    Parameters
    ----------
    P : (nv,3) ; F : (nf,3)
    ratio : 目标面数比例 (0,1]
    error_budget : 可选，允许的几何误差（模型单位）。给定时忽略 ratio，
        折叠到下一次折叠的 QEM 误差超过预算即停（面数由形状复杂度决定）。
    lock_boundary : 默认 True —— 轮廓/边界边不折叠（保形；meshoptimizer 的 LockBorder 同义）。
    """
    P = np.asarray(P, np.float64).copy()
    F = np.asarray(F, np.int64).copy()
    attrs = {k: np.asarray(v, np.float64).copy() for k, v in (attrs or {}).items()}

    P, F, attrs = _weld_vertices(P, F, attrs)
    nv, nf = len(P), len(F)
    nf_target = max(4, int(round(nf * float(np.clip(ratio, 0.0, 1.0)))))
    if nf <= nf_target and error_budget is None:
        return _Result(P, F, _vertex_normals(P, F), attrs, nf, nf)

    diag = float(np.linalg.norm(np.ptp(P, axis=0)))
    area_eps = (diag ** 2) * _AREA_EPS_REL

    # ---- 二次型 ----
    Q = np.zeros((nv, 4, 4), np.float64)
    tri = P[F]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    fl = np.linalg.norm(fn, axis=1, keepdims=True)
    face_n = fn / np.maximum(fl, 1e-12)
    d = -np.einsum("ij,ij->i", face_n, tri[:, 0])
    v4 = np.concatenate([face_n, d[:, None]], axis=1)
    qi = v4[:, :, None] * v4[:, None, :]
    for i in range(3):
        np.add.at(Q, F[:, i], qi)

    # ---- 邻接 ----
    ef = _build_edge_faces(F)
    # 边界顶点集合：任何"只被 1 个面共享"的边的端点。
    # R-A 升级版：**只锁边不够**——边界顶点还可以沿内部边被合并掉（实测叶缘会缩、面积 -3.5%），
    # 所以 b 是边界顶点时一律拒绝（meshoptimizer LockBorder / Blender 保留边界的同义做法）。
    is_bnd_v = np.zeros(nv, bool)
    for (a, b), fl_ in ef.items():
        if len(fl_) == 1:
            is_bnd_v[a] = True
            is_bnd_v[b] = True
    nb = [set() for _ in range(nv)]
    for (a, b) in ef.keys():
        nb[a].add(b)
        nb[b].add(a)
    # 顶点 → 面
    vf = [[] for _ in range(nv)]
    for k in range(nf):
        for v in F[k]:
            vf[int(v)].append(k)

    alive = np.ones(nv, bool)
    fdead = np.zeros(nf, bool)
    n_alive = nf
    ver = np.zeros(nv, np.int64)

    def qerr_at(a, xyz):
        q = Q[a]
        x, y, z = xyz
        return (q[0, 0]*x*x + q[1, 1]*y*y + q[2, 2]*z*z + 2.0*q[0, 1]*x*y
                + 2.0*q[0, 2]*x*z + 2.0*q[1, 2]*y*z
                + 2.0*q[0, 3]*x + 2.0*q[1, 3]*y + 2.0*q[2, 3]*z + q[3, 3])

    def edge_cost(a, b):
        return max(qerr_at(a, P[a]), qerr_at(b, P[b]))

    heap = []
    for (a, b), fl_ in ef.items():
        if lock_boundary and len(fl_) != 2:
            continue
        heapq.heappush(heap, (edge_cost(a, b), a, b, 0, 0))

    def collapsible(a, b):
        """拓扑合法性（link condition）+ 翻面/退化拒绝 + 边界顶点锁定。"""
        if not (alive[a] and alive[b]):
            return False
        if lock_boundary and is_bnd_v[b]:
            return False
        fs = ef.get((a, b) if a < b else (b, a))
        if fs is None or len(fs) != 2:
            return False
        f1, f2 = int(fs[0]), int(fs[1])
        # 两面共享 (a,b)；对顶点 c1,c2
        opp = []
        for fk in (f1, f2):
            t = list(F[fk])
            t.remove(a) if a in t else None
            t.remove(b) if b in t else None
            opp.append(int(t[0]))
        common = (nb[a] & nb[b]) - {a, b}
        if common != set(opp):
            return False          # link condition 失败 ⇒ 会产生非流形/重复面
        # 翻面/退化检查：b 的所有相邻面（除 f1,f2）
        for fk in vf[b]:
            if fk == f1 or fk == f2 or fdead[fk]:
                continue
            t = F[fk]
            nv_tri = []
            for v in t:
                nv_tri.append(a if int(v) == b else int(v))
            if len(set(nv_tri)) < 3:
                return False
            q0 = P[nv_tri[0]]; q1 = P[nv_tri[1]]; q2 = P[nv_tri[2]]
            cr = np.cross(q1 - q0, q2 - q0)
            ar = 0.5 * float(np.linalg.norm(cr))
            if ar <= area_eps:
                return False
            n_new = cr / max(float(np.linalg.norm(cr)), 1e-12)
            cr_old = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])
            n_old = cr_old / max(float(np.linalg.norm(cr_old)), 1e-12)
            if float(np.dot(n_new, n_old)) < _FLIP_MIN_DOT:
                return False      # 折叠会翻面
        return True

    budget2 = None if error_budget is None else float(error_budget) ** 2
    guard = 0
    while n_alive > (nf_target if budget2 is None else 4) and heap and guard < 128 * nv:
        guard += 1
        cost, a, b, va, vb = heapq.heappop(heap)
        if not (alive[a] and alive[b]) or ver[a] != va or ver[b] != vb:
            continue
        if budget2 is not None and cost > budget2:
            break
        if not collapsible(a, b):
            continue
        fs = ef[(a, b) if a < b else (b, a)]
        # 属性合并（平滑场：取均值即可）。法线例外：折叠 b→a 后取保留顶点 a 的
        # 方向，不做线性平均——径向相反的两法线相加会互相抵消，归一化后变成杂乱
        # 方向（杠杆 3 理想圆管法线在折叠处失真，枝干显棱角）。
        for name, arr in attrs.items():
            if name == "normals":
                continue
            arr[a] = 0.5 * (arr[a] + arr[b])
        if "normals" in attrs:
            nrm_arr = attrs["normals"]
            # ⚠ 变量名不能叫 nb：下面折叠循环里 nb 是顶点邻接表，重名会把邻接表覆盖成 3 维向量，
            # 折叠进行到 b≥3 时 nb[b] 直接 IndexError，减面被静默吞掉（面数几乎不变）。
            nrm_a, nrm_b = nrm_arr[a], nrm_arr[b]
            # 共面/同向才保留平均方向；方向明显相反则取 a，避免抵消
            if float(np.dot(nrm_a, nrm_b)) >= 0.0:
                nrm_arr[a] = 0.5 * (nrm_a + nrm_b)
        Q[a] = Q[a] + Q[b]

        # 受影响面 = a 与 b 的所有相邻面（旧状态）；先把它们的边表项整体摘掉，
        # 改完拓扑后按新三角形重建 —— 避免对全局边表做 O(E) 扫描（原实现的瓶颈/易错点）。
        affected = set(vf[b]) | set(vf[a])
        old_edges = set()
        for fk in affected:
            if fdead[fk]:
                continue
            t = F[fk]
            for i in range(3):
                x, y = int(t[i]), int(t[(i + 1) % 3])
                old_edges.add((x, y) if x < y else (y, x))
        for key in old_edges:
            ef.pop(key, None)

        # 面重映射 b→a；与 (a,b) 共边的两面直接死掉
        for fk in affected:
            if fdead[fk]:
                continue
            if fk in fs:
                fdead[fk] = True
                n_alive -= 1
                continue
            t = F[fk].copy()
            t[t == b] = a
            if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                fdead[fk] = True
                n_alive -= 1
                continue
            F[fk] = t
            vf[a].append(fk)
        for fk in fs:
            if not fdead[fk]:
                fdead[fk] = True
                n_alive -= 1
        # 邻接表
        for x in list(nb[b]):
            nb[x].discard(b)
            if x != a:
                nb[x].add(a)
                nb[a].add(x)
        nb[a].discard(b)
        nb[b].clear()
        alive[b] = False
        ver[a] += 1
        # 重建受影响面的边表
        for fk in affected:
            if fdead[fk]:
                continue
            t = F[fk]
            for i in range(3):
                x, y = int(t[i]), int(t[(i + 1) % 3])
                key = (x, y) if x < y else (y, x)
                ef.setdefault(key, []).append(fk)
        # a 的新边重新入堆（只推可折叠的流形边）
        for x in nb[a]:
            if not alive[x]:
                continue
            key = (a, x) if a < x else (x, a)
            if lock_boundary and len(ef.get(key, ())) != 2:
                continue
            heapq.heappush(heap, (edge_cost(a, x), a, x, ver[a], ver[x]))

    # ---- 压缩：删除死面/死顶点 ----
    faces = F[~fdead]
    used = np.unique(faces)
    remap = -np.ones(nv, np.int64)
    remap[used] = np.arange(len(used))
    faces = remap[faces]
    Pos = P[used]
    # 法线随顶点压缩保留，不重算：枝干 `_sweep` 的理想圆管法线（杠杆 3）不能被
    # 面叉积退化成多边形折线；输入法线缺失/长度不符才兜底面叉积加权。
    _nraw = attrs.pop("normals", None)
    if _nraw is not None and len(_nraw) == nv:
        nrm = np.asarray(_nraw, np.float64).reshape(nv, -1)[used]
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = nrm / np.maximum(ln, 1e-12)
    else:
        nrm = _vertex_normals(Pos, faces)
    out_attrs = {}
    for k, v in attrs.items():
        a2 = np.asarray(v, np.float64).reshape(nv, -1)
        out_attrs[k] = a2[used]
    return _Result(Pos, faces, nrm, out_attrs, nf, len(faces))


def decimate_mesh(mesh, ratio=0.5, error_budget=None):
    """对 `engine.flower.organs.OrganMesh` 减面（返回**新** mesh）。"""
    from engine.flower.organs import OrganMesh
    attrs = {}
    for name in ("albedo", "rough", "trans", "sheen", "spec", "tint", "thickness", "uvs", "flex"):
        arr = getattr(mesh, name, None)
        if arr is None:
            continue
        arr = np.asarray(arr, np.float64)
        if arr.ndim == 1:
            arr = arr[:, None]
        attrs[name] = arr
    _n = getattr(mesh, "normals", None)
    if _n is not None and len(_n) == mesh.n_verts:
        attrs["normals"] = np.asarray(_n, np.float64)
    res = decimate_arrays(np.asarray(mesh.positions, np.float64),
                          np.asarray(mesh.faces, np.int64),
                          attrs, ratio=ratio, error_budget=error_budget)
    out = OrganMesh(res.positions, res.faces, res.normals, res.attrs["albedo"],
                    rough=res.attrs.get("rough", np.full((len(res.positions), 1), 0.5)).reshape(-1),
                    trans=res.attrs.get("trans", np.zeros((len(res.positions), 1))).reshape(-1),
                    sheen=res.attrs.get("sheen", np.zeros((len(res.positions), 1))).reshape(-1),
                    spec=res.attrs.get("spec", np.full((len(res.positions), 1), 0.5)).reshape(-1),
                    tint=res.attrs.get("tint", np.ones((len(res.positions), 3))),
                    thickness=res.attrs.get("thickness", np.zeros((len(res.positions), 1))).reshape(-1),
                    flex=res.attrs.get("flex", np.zeros((len(res.positions), 1))).reshape(-1),
                    kind=getattr(mesh, "kind", "organ"))
    out.n_verts = len(res.positions)
    out.n_faces = len(res.faces)
    if "uvs" in res.attrs:
        out.uvs = res.attrs["uvs"].reshape(len(res.positions), 2)
    return out
