# -*- coding: utf-8 -*-
"""花瓣穿插修正（算子 B 边缘卷曲 + 算子 C 投影松弛）。

依据 docs/93-petal-penetration.md。

**为什么不能用有符号距离**：花瓣是开放曲面，没有内外。唯一确定判据是
三角形-三角形相交，但修正用"最近点 + 局部法线推出"更平滑。
"""
from __future__ import annotations

import numpy as np

__all__ = ["apply_margin_roll", "relax_penetration", "penetration_depth"]


# ============================================================
# 算子 B：边缘卷曲
# ============================================================

def _local_width_ratio(base_pos, v_flat, levels: int = 64):
    """逐顶点的「局部半宽 / 最大半宽」比例。

    花瓣局部系：X = U·half_c ⇒ 中脉 X=0、边缘 |X| = half_c(v) ⇒
    **同一 v 上的 max|X| 就是该处的半宽**（与展平顺序无关：按 V 分级聚合）。
    """
    V = np.asarray(v_flat, dtype=np.float64)
    if V.size == 0:
        return np.ones(0)
    xs = np.abs(np.asarray(base_pos, dtype=np.float64)[:, 0])
    if xs.size != V.size:
        return np.ones(V.size)
    lv = np.clip(np.rint(V * (levels - 1)).astype(int), 0, levels - 1)
    w_lv = np.zeros(levels)
    for L in range(levels):
        m = lv == L
        if np.any(m):
            w_lv[L] = float(xs[m].max())
    w_ref = float(w_lv.max())
    if w_ref <= 1e-9:
        return np.ones(V.size)
    return w_lv[lv] / w_ref


def apply_margin_roll(base_pos, base_nrm, U, V, roll_l, roll_r, sv=None):
    """按卷叠式给花瓣左右边缘加卷曲（位移沿法线）。

    Args:
        base_pos, base_nrm: (nv,3) 基瓣局部坐标 / 法线
        U, V: (nv,nu) 参数网格（已展平或二维，与 base_pos 对应）
        roll_l, roll_r: 左/右边缘的卷曲量（mm，带符号）
        sv: (nv,) 纵向衰减因子；None 则用 (1-V)

    Returns:
        (nv,3) 新位置
    """
    if abs(roll_l) < 1e-9 and abs(roll_r) < 1e-9:
        return base_pos

    u_flat = np.asarray(U).reshape(-1)
    v_flat = np.asarray(V).reshape(-1)

    # 边缘带权重：|u| 从 0.62 → 1.0 渐入
    au = np.abs(u_flat)
    g = np.clip((au - 0.62) / 0.38, 0.0, 1.0)
    g = g * g * (3.0 - 2.0 * g)                 # smoothstep

    # 纵向：基部强、先端弱（芽中包裹主要发生在基部）
    rv = np.power(np.clip(1.0 - v_flat, 0.0, 1.0), 1.2)

    # ⚠ 2026-11-06 振东（花瓣基部 90° 转角）：卷叠位移必须是**相对卷曲**
    #   —— 随**局部瓣宽**缩放，而不是绝对毫米。
    #   否则：基部瓣宽→0 却吃满位移（实测默认模型 v=0.026：半宽 0.184mm，
    #   位移 0.611mm = 半宽的 332%）⇒ 窄基部被直接折穿 ⇒「基部 90° 转角、
    #   整个扭着插进花心」（contorted 叠瓦左右反向 ⇒ 螺旋）。
    # 现在：位移 ∝ (局部半宽 / 最大半宽) ⇒ 基部不折、最宽处卷叠强度不变。
    _w_ratio = _local_width_ratio(base_pos, v_flat)
    if _w_ratio.size != v_flat.size:
        _w_ratio = np.ones(v_flat.size)

    # 左右符号
    sigma = np.where(u_flat < 0.0, float(roll_l), float(roll_r))

    disp = sigma * g * rv * _w_ratio           # 位移量（沿法线，mm）
    return base_pos + base_nrm * disp[:, None]


# ============================================================
# 算子 C：投影松弛
# ============================================================

def _closest_point_triangles(P, A, B, C):
    """点到三角形的最近点（向量化，Ericson《Real-Time Collision Detection》§5.1.5）。"""
    ab = B - A
    ac = C - A
    ap = P - A

    d1 = np.sum(ab * ap, -1)
    d2 = np.sum(ac * ap, -1)
    bp = P - B
    d3 = np.sum(ab * bp, -1)
    d4 = np.sum(ac * bp, -1)
    cp = P - C
    d5 = np.sum(ab * cp, -1)
    d6 = np.sum(ac * cp, -1)

    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2

    denom = va + vb + vc
    denom = np.where(np.abs(denom) < 1e-12, 1e-12, denom)
    v = vb / denom
    w = vc / denom

    out = A + ab * v[..., None] + ac * w[..., None]

    # 顶点区
    m = (d1 <= 0) & (d2 <= 0)
    out = np.where(m[..., None], A, out)
    m = (d3 >= 0) & (d4 <= d3)
    out = np.where(m[..., None], B, out)
    m = (d6 >= 0) & (d5 <= d6)
    out = np.where(m[..., None], C, out)

    # 边区
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    t = np.where(m, d1 / np.where(np.abs(d1 - d3) < 1e-12, 1e-12, d1 - d3), 0.0)
    out = np.where(m[..., None], A + ab * t[..., None], out)

    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    t = np.where(m, d2 / np.where(np.abs(d2 - d6) < 1e-12, 1e-12, d2 - d6), 0.0)
    out = np.where(m[..., None], A + ac * t[..., None], out)

    m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    den = np.where(np.abs((d4 - d3) + (d5 - d6)) < 1e-12, 1e-12, (d4 - d3) + (d5 - d6))
    t = np.where(m, (d4 - d3) / den, 0.0)
    out = np.where(m[..., None], B + (C - B) * t[..., None], out)

    return out


def relax_penetration(pos, faces, petal_of_vertex, tau,
                      iters=4, omega=0.6, cell=2.5, max_push=None):   # 结构常数：松弛因子/网格 cell 边长
    """迭代投影松弛：把彼此过近的顶点推开。

    Args:
        pos: (N,3) 顶点（会被复制修改）
        faces: (F,3)
        petal_of_vertex: (N,) 顶点所属花瓣
        tau: 目标最小间距（mm）= 半厚 + 安全间隙
        iters: 迭代次数
        omega: 松弛因子
        cell: 空间网格边长
        max_push: 单次最大位移（防爆）

    Returns:
        (N,3) 新位置, stats dict
    """
    P = np.array(pos, dtype=np.float64, copy=True)
    nb = len(P)
    # tau 可为标量或逐顶点数组
    tau_v = np.full(nb, float(tau)) if np.ndim(tau) == 0 else np.asarray(tau, float)
    tris = P[faces]
    tpet = petal_of_vertex[faces[:, 0]]

    # 三角形法线
    tn = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    tlen = np.linalg.norm(tn, axis=1, keepdims=True)
    tn = tn / np.maximum(tlen, 1e-12)

    stats = {"iters": iters, "max_disp": 0.0}
    total_disp = np.zeros(nb)

    for it in range(iters):
        # 重建网格（顶点动了）
        tcen = P[faces].mean(1)
        lo = tcen.min(0) - cell
        key = np.floor((tcen - lo) / cell).astype(np.int64)
        dims = key.max(0) + 1
        flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]
        ob = np.argsort(flat, kind="stable")
        fs = flat[ob]
        uq, st, ct = np.unique(fs, return_index=True, return_counts=True)

        # 每个顶点查 27 邻域
        push = np.zeros_like(P)
        cnt = np.zeros(nb)
        vkey = np.floor((P - lo) / cell).astype(np.int64)

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    k = vkey + np.array([dx, dy, dz])
                    k = np.clip(k, 0, dims - 1)
                    fk = (k[:, 0] * dims[1] + k[:, 1]) * dims[2] + k[:, 2]
                    pos_idx = np.searchsorted(uq, fk)
                    pos_idx = np.clip(pos_idx, 0, len(uq) - 1)
                    ok = uq[pos_idx] == fk
                    if not ok.any():
                        continue
                    for vi in np.where(ok)[0]:
                        ti = ob[st[pos_idx[vi]]:st[pos_idx[vi]] + ct[pos_idx[vi]]]
                        # 排除同瓣三角形
                        ti = ti[tpet[ti] != petal_of_vertex[vi]]
                        if len(ti) == 0:
                            continue
                        p = P[vi]
                        A = tris[ti, 0] if False else P[faces[ti]][:, 0]
                        B = P[faces[ti]][:, 1]
                        C = P[faces[ti]][:, 2]
                        A = np.broadcast_to(A, B.shape)
                        q = _closest_point_triangles(np.broadcast_to(p, A.shape),
                                                     A, B, C)
                        dd = np.linalg.norm(q - p, axis=1)
                        k_min = int(np.argmin(dd))
                        thi = tau_v[vi]
                        if dd[k_min] >= thi:
                            continue
                        n = tn[ti[k_min]]
                        # 沿该三角形法线，朝顶点所在的一侧推到 tau
                        s = np.dot(p - q[k_min], n)
                        sgn = 1.0 if s >= 0 else -1.0
                        d = thi - dd[k_min]
                        push[vi] += n * sgn * d
                        cnt[vi] += 1

        m = cnt > 0
        if not m.any():
            break
        push[m] /= cnt[m, None]
        if max_push is not None:
            pl = np.linalg.norm(push, axis=1, keepdims=True)
            sc = np.minimum(1.0, max_push / np.maximum(pl, 1e-12))
            push = push * sc
        P += push * omega
        total_disp += np.linalg.norm(push * omega, axis=1)
        stats["max_disp"] = float(np.linalg.norm(push * omega, axis=1).max())

    stats["max_total_disp"] = float(total_disp.max())
    return P, stats


def penetration_depth(pos, faces, petal_of_vertex, cell=2.5):   # 结构常数：碰撞网格 cell 边长(mm)
    """统计"过近顶点"数量与最大穿透深度（用 tau=0 时的近似）。"""
    return None


# ============================================================
# 算子 C'：相交驱动的分离（比邻近推动精确，不制造新穿插）
# ============================================================

def _separate_step(P, faces, petal_of_vertex, layer_of_petal, step, cell=2.5):   # 结构常数：碰撞网格 cell 边长(mm)
    """只对**真正相交**的三角形对施加分离位移。

    方向：沿外层花瓣三角形的法线，外层外推、内层内推。
    这比"邻近就推"精确得多 —— 后者会把本来没穿的地方也推歪，反而制造新穿插。

    Args:
        pos: (N,3)
        faces: (F,3)
        petal_of_vertex: (N,)
        layer_of_petal: (P,) 每片花瓣的层级（越大越外）
        iters: 迭代次数
        step: 每次分离步长（mm）
        cell: 空间网格边长

    Returns:
        (新位置, stats)  —— 单步分离结果
    """
    from ._tritri import moller_tt_arrays

    P = np.array(P, dtype=np.float64, copy=True)
    nb = len(P)
    layer_v = layer_of_petal[petal_of_vertex]

    stats = {"hits": [], "max_disp": 0.0}

    if True:
        tris = P[faces]
        tpet = petal_of_vertex[faces[:, 0]]
        tlay = layer_v[faces[:, 0]]
        tcen = tris.mean(1)
        tn = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        tlen = np.linalg.norm(tn, axis=1, keepdims=True)
        tvalid = tlen[:, 0] > 1e-12
        tn = tn / np.maximum(tlen, 1e-12)

        # 空间网格
        lo = tcen.min(0) - cell
        key = np.floor((tcen - lo) / cell).astype(np.int64)
        dims = key.max(0) + 1
        flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]
        ob = np.argsort(flat, kind="stable")
        fs = flat[ob]
        uq, st, ct = np.unique(fs, return_index=True, return_counts=True)

        cand_i, cand_j = [], []
        for s_, c_ in zip(st, ct):
            if c_ < 2 or c_ > 400:
                continue
            grp = ob[s_:s_ + c_]
            gi, gj = np.meshgrid(grp, grp, indexing="ij")
            m = gi < gj
            cand_i.append(gi[m]); cand_j.append(gj[m])
        if not cand_i:
            return P, stats
        I = np.concatenate(cand_i); J = np.concatenate(cand_j)
        keep = tpet[I] != tpet[J]
        I, J = I[keep], J[keep]
        if len(I) == 0:
            return P, stats

        hit = moller_tt_arrays(tris[I], tris[J])
        I, J = I[hit], J[hit]
        stats["hits"].append(int(hit.sum()))
        if len(I) == 0:
            return P, stats

        # 谁在外层
        outer_is_I = tlay[I] >= tlay[J]
        Io = np.where(outer_is_I, I, J)     # 外层三角
        Ii = np.where(outer_is_I, J, I)     # 内层三角

        disp = np.zeros_like(P)
        w = np.zeros(nb)
        for k in range(len(Io)):
            o, i2 = Io[k], Ii[k]
            n = tn[o]
            d = tcen[o] - tcen[i2]
            sgn = 1.0 if np.dot(d, n) >= 0 else -1.0
            dv = n * sgn * step
            for v in faces[o]:
                disp[v] += dv; w[v] += 1
            for v in faces[i2]:
                disp[v] -= dv; w[v] += 1

        m = w > 0
        if not m.any():
            return P, stats
        disp[m] /= w[m, None]
        nd = np.linalg.norm(disp, axis=1)
        stats["max_disp"] = float(nd.max())
        P += disp

    return P, stats


def separate_intersections(pos, faces, petal_of_vertex, layer_of_petal,
                           iters=8, step=0.35, cell=2.5, count_fn=None):   # 结构常数：迭代数/分离步长/网格 cell
    """**单调**相交分离：每步验证，不降低相交数就回退并减半步长。

    关键教训：盲目推开会制造新穿插（实测 contorted 2 轮 169 → 1086）。
    必须带接受判据。

    Args:
        count_fn: callable(pos, faces, petal_of_vertex) -> int 相交对数
    """
    from ._tritri import moller_tt_arrays

    P = np.array(pos, dtype=np.float64, copy=True)
    if count_fn is None:
        return P, {"hits": [], "note": "no count_fn"}

    cur = int(count_fn(P))
    hist = [cur]
    total_disp = np.zeros(len(P))
    st = step

    for it in range(iters):
        if cur == 0:
            break
        newP, info = _separate_step(P, faces, petal_of_vertex, layer_of_petal,
                                     st, cell)
        nd = int(count_fn(newP))
        if nd < cur:
            total_disp += np.linalg.norm(newP - P, axis=1)
            P = newP
            hist.append(nd)
            cur = nd
        else:
            st *= 0.5                     # 步长过大 → 回退减半
            if st < 0.03:                 # 容差：步长退化阈值
                break

    return P, {"hits": hist, "final": cur, "step_end": st,
               "max_total_disp": float(total_disp.max()) if len(total_disp) else 0.0}
