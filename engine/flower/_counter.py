# -*- coding: utf-8 -*-
"""快速相交计数（供分离迭代的接受判据用）。"""
import numpy as np
from ._tritri import moller_tt_arrays

__all__ = ["count_pairs"]


def count_pairs(pos, faces, petal_of_vertex, cell=2.5):   # 结构常数：碰撞网格 cell 边长(mm)
    tris = pos[faces]
    tpet = petal_of_vertex[faces[:, 0]]
    tcen = tris.mean(1)
    if len(tcen) == 0:
        return 0
    lo = tcen.min(0) - cell
    key = np.floor((tcen - lo) / cell).astype(np.int64)
    dims = key.max(0) + 1
    flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]
    ob = np.argsort(flat, kind="stable")
    fs = flat[ob]
    uq, st, ct = np.unique(fs, return_index=True, return_counts=True)
    ci, cj = [], []
    for s_, c_ in zip(st, ct):
        if c_ < 2 or c_ > 1200:
            continue
        grp = ob[s_:s_ + c_]
        gi, gj = np.meshgrid(grp, grp, indexing="ij")
        m = gi < gj
        ci.append(gi[m]); cj.append(gj[m])
    if not ci:
        return 0
    I = np.concatenate(ci); J = np.concatenate(cj)
    keep = tpet[I] != tpet[J]
    I, J = I[keep], J[keep]
    if len(I) == 0:
        return 0
    hit = moller_tt_arrays(tris[I], tris[J])
    return int(hit.sum())
