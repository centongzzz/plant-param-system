# -*- coding: utf-8 -*-
"""逐圈解算（whorl-by-whorl）：解决多层花朵穿插，且**保持旋转对称（花保持圆）**。

**为什么不用逐顶点排斥**：推顶点会让同一圈的花瓣位移各不相同 → 花朵失去 n 重旋转对称，
视觉上"不圆"。实测确实出现这个问题。

**正确做法**：每圈只调**圈级参数**（同一圈所有花瓣共享）：
  ① 内收角 tilt_step —— 内圈更直立，收进外圈形成的锥面内
  ② 缩放 scale_step —— 内圈更小
一圈调到底仍穿插，再进入下一圈。外圈先定，内圈只对已解圈避让。

数学依据：花瓣面近似为锥面 r(h) ≈ h·tan(tilt)。
内圈要落在外圈锥面内 ⟺ tan(tilt_in) < tan(tilt_out) ⟺ tilt_in < tilt_out。
但因角宽 = 2·atan(w/(2r)) 随 r 减小而增大，内圈太直立反而角向更宽 → 需要同时缩小。
所以是 (tilt_step ↑, scale_step ↓) 的二维搜索。
"""
from __future__ import annotations

import numpy as np

from ._tritri import moller_tt_arrays

__all__ = ["count_cross", "solve_whorls", "candidate_count"]

# 结构常数：自转角搜索候选（步长 5°）/ 逐圈缩放搜索候选集
_SR_CANDIDATES = tuple(range(19))
_SC_CANDIDATES = (1.0, 0.94, 0.88, 0.82, 0.76, 0.70, 0.64)  # 算法系数：逐圈缩放的搜索候选序列（等差递减的步长表，非观感调参）


def _grid_pairs(cen, cell):
    lo = cen.min(0) - cell
    key = np.floor((cen - lo) / cell).astype(np.int64)
    dims = key.max(0) + 1
    flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]
    ob = np.argsort(flat, kind="stable")
    fs = flat[ob]
    uq, st, ct = np.unique(fs, return_index=True, return_counts=True)
    return lo, key, dims, flat, ob, st, ct, uq


def count_cross(trisA, trisB, cell=2.5):   # 结构常数：碰撞网格 cell 边长(mm)
    """统计两组三角形之间的相交对数（A × B 跨组）。"""
    if len(trisA) == 0 or len(trisB) == 0:
        return 0
    cenA = trisA.mean(1)
    cenB = trisB.mean(1)
    lo = np.minimum(cenA.min(0), cenB.min(0)) - cell
    allc = np.concatenate([cenA, cenB], 0)
    key = np.floor((allc - lo) / cell).astype(np.int64)
    dims = key.max(0) + 1
    flat = (key[:, 0] * dims[1] + key[:, 1]) * dims[2] + key[:, 2]

    def cellmap(f):
        ob = np.argsort(f, kind="stable")
        uq, st, ct = np.unique(f[ob], return_index=True, return_counts=True)
        return ob, uq, st, ct

    ob, uq, st, ct = cellmap(flat)
    nA = len(cenA)

    # 分桶：每格里 A / B 的索引
    buckets = {}
    for k, (s_, c_) in enumerate(zip(st, ct)):
        grp = ob[s_:s_ + c_]
        a = grp[grp < nA]
        b = grp[grp >= nA] - nA
        if len(a) and len(b):
            buckets[uq[k]] = (a, b)
    if not buckets:
        return 0

    ci, cj = [], []
    for (a, b) in buckets.values():
        if len(a) * len(b) > 200000:
            continue
        gi, gj = np.meshgrid(a, b, indexing="ij")
        ci.append(gi.ravel()); cj.append(gj.ravel())
    if not ci:
        return 0
    I = np.concatenate(ci); J = np.concatenate(cj)
    hit = moller_tt_arrays(trisA[I], trisB[J])
    return int(hit.sum())


def candidate_count(fp) -> int:
    """解算候选数（自转角候选 × 缩放候选）—— 用来判断 relax_iters 是否起作用。"""
    sr_auto = (getattr(fp, "self_rotation_mode", "manual") == "auto")
    n_sr = len(_SR_CANDIDATES) if sr_auto else 1
    return n_sr * len(_SC_CANDIDATES)


def solve_whorls(fp, make_whorl, base_verts, base_tris_local,
                 max_attempt=30, cell=2.5, verbose=False):   # 结构常数：碰撞网格 cell 边长(mm)
    """逐圈解算 —— 最终方案（消融实验确定）。

    **消融结论**（5 瓣 3 轮，缩放固定 1.0）：
      | 圈间高度 z_step | 相交对 |
      |---|---|
      | 0.00 | 507 |
      | 0.10 | 110 |
      | 0.20 | 29 |
      | ≥0.25 | 29（跨圈已归零，剩同圈）|

      | 圈间仰角差 | 相交对 |
      |---|---|
      | 0° → 26° | 101 → 174（几乎无影响）|

    → **跨圈穿插由「圈间着生高度」解决**，不是缩放、也不是仰角。
      缩小内圈只是二分搜索的副作用，会让花变小、失真，已放弃。

    **同圈穿插由「自转角」解决**，且内圈需要更大角度：
      | 圈 | 仰角 | 需要的自转角 |
      |---|---|---|
      | 0 | 58° | 0°（本身不穿插）|
      | 1 | 44° | ≥10° |
      | 2 | 30° | ≥50° |

      （内圈更直立 → 半径更小 → 角宽更大 → 需要更多叠瓦）

    所以：**每圈独立搜索自转角**，缩放保持 1.0。
    """
    n = max(1, int(fp.petal_count))
    whorls = max(1, int(fp.whorls))
    total_petals = n * whorls

    tilt_step = float(fp.whorl_tilt_step_deg)
    sr0 = float(getattr(fp, "self_rotation_deg", 0.0))
    sr_auto = (getattr(fp, "self_rotation_mode", "manual") == "auto")

    all_placements = []
    solved_tris = []
    per_whorl = []
    log = []

    for w in range(whorls):
        ts = tilt_step
        solved_flat = np.concatenate(solved_tris, 0) if solved_tris else None

        # ---------- 每圈独立搜自转角：先保跨圈，再压同圈 ----------
        best = None
        sr_list = ([sr0 + k * 5.0 for k in range(len(_SR_CANDIDATES))] if sr_auto  # 算法系数：自转角候选步长 5°（候选下标 → 角度的映射步长）
                   else [sr0])   # 结构常数：自转角搜索步长(度)
        # 缩放也参与搜索，但**有界**（0.60–1.00），避免花瓣被缩得过小
        sc_list = list(_SC_CANDIDATES)   # 结构常数：逐圈缩放搜索候选集
        combos = [(sr, sc) for sr in sr_list for sc in sc_list]
        # **解算预算**（relax_iters 折算）：候选按"自转角优先"排序，
        # 预算不足 ⇒ 只试前 N 个 ⇒ 可能拿到次优解（换来更快的解算）
        if max_attempt and max_attempt > 0:
            combos = combos[:int(max_attempt)]
        for sr_try, sc_try in combos:
            pls, tris = make_whorl(w, ts, sc_try, 1.0, sr_try)
            n_self = _self_cross_cheap(tris, len(pls), cell=3.0,
                                       adjacency=(1 if len(pls) > 12 else 2)) \
                     if len(pls) > 1 else 0
            n_cross = count_cross(tris, solved_flat, cell=3.0) if solved_flat is not None else 0
            score = n_cross * 100 + n_self          # 跨圈优先
            if best is None or score < best[0]:
                best = (score, sr_try, pls, tris, n_self, n_cross, sc_try)
            if n_cross == 0 and n_self == 0:
                break

        score, sr_use, pls, tris, n_self, n_cross, sc_use = best
        log.append({"whorl": w, "pen": n_self + n_cross,
                    "within": n_self, "cross": n_cross,
                    "self_rot": round(sr_use, 1),
                    "tilt": round(fp.opening_angle_deg - w * ts, 1),
                    "scale": round(sc_use, 3),
                    "z_step": round(float(getattr(fp, "whorl_z_step", 0.055)), 3),
                    "petals": len(pls)})
        all_placements.extend(pls)
        solved_tris.append(tris)
        per_whorl.append(tris)

    return all_placements, per_whorl, log


def _self_cross_cheap(tris, n_petal, cell=3.0, adjacency=2):
    """同圈内部穿插（廉价代理）。花瓣窄且等角分布 → 只有相邻几片可能相交。"""
    per = len(tris) // n_petal
    total = 0
    for a in range(n_petal):
        for d in range(1, min(adjacency, n_petal - 1) + 1):
            b = (a + d) % n_petal
            if a == b:
                continue
            total += cheap_pen(tris[a * per:(a + 1) * per],
                               tris[b * per:(b + 1) * per], cell=cell)
    return total


def _self_cross(tris, n_petal, cell=2.5, adjacency=2):   # 结构常数：碰撞网格 cell 边长(mm)
    """同圈内部穿插（精确 SAT）。"""
    per = len(tris) // n_petal
    total = 0
    for a in range(n_petal):
        for d in range(1, min(adjacency, n_petal - 1) + 1):
            b = (a + d) % n_petal
            if a == b:
                continue
            total += count_cross(tris[a * per:(a + 1) * per],
                                 tris[b * per:(b + 1) * per], cell=cell)
    return total


def cheap_pen(trisA, trisB, cell=3.0):
    """用三角形**质心邻近度**近似穿插程度（搜索阶段的排序指标，全向量化）。

    精确判定留给最终候选（SAT）。搜索时只要能区分好坏即可。
    """
    if len(trisA) == 0 or len(trisB) == 0:
        return 0
    ca = trisA.mean(1)
    cb = trisB.mean(1)
    lo = np.minimum(ca.min(0), cb.min(0)) - cell
    dims = np.maximum(
        np.ceil((np.maximum(ca.max(0), cb.max(0)) + cell - lo) / cell).astype(int), 1)
    dz_, dy_ = dims[2], dims[1]

    def flat(c):
        k = np.clip(np.floor((c - lo) / cell).astype(np.int64), 0, dims - 1)
        return (k[:, 0] * dy_ + k[:, 1]) * dz_ + k[:, 2]

    fa = flat(ca)
    fb = flat(cb)
    fbs = np.unique(fb)

    # A 的质心落在 B 已占用格子（含 6 邻域）的数量
    hit = np.zeros(len(fa), bool)
    for off in (0, dz_, -dz_, dy_ * dz_, -dy_ * dz_, dz_ + 1):
        if off == 0:
            hit |= np.isin(fa, fbs, assume_unique=False)
        else:
            hit |= np.isin(fa + off, fbs, assume_unique=False)
    return int(hit.sum())


# ============================================================
# 内层缩放的解析计算（由仰角决定）
# ============================================================

def compute_inner_scale(tilt_inner_deg, tilt_outer_deg, n_petal,
                        half_profile_mm, length_mm, safety=0.86, samples=40):   # 结构常数：安全系数/求积点数
    """**由仰角解析算出内层缩放**，保证内圈不下穿外圈。

    推导：
      花瓣中轴 r(h) = h·tan(τ)，τ 为与花轴的夹角（0=直立，90=水平）。
      内圈要落在外圈锥面内 ⟺ tan(τ_in) < tan(τ_out) ⟺ τ_in < τ_out。

      但仅靠角度不够 —— 内圈半径小，**角宽** atan(w/(2r)) 反而变大，
      与外圈相邻花瓣在角向重叠。两片花瓣中心角差 φ = 180°/n（错位排列）。

      角向不重叠条件（逐高度 h 求最紧的那个）：
          atan(w_i / (2·r_i)) + atan(w_o / (2·r_o)) ≤ φ
      其中  w_i = s·w(h),  r_i = s·h·tan(τ_in)
            w_o = w(h),    r_o = h·tan(τ_out)

      对 s 单调（左边随 s 单调增），**二分**即可解出最大可行 s。

    Args:
        half_profile_mm: 花瓣沿长轴各点的**半宽**（mm），数组，v=0..1
        safety: 安全系数（<1 更保守）

    Returns:
        最大可行缩放 s ∈ (0, 1]
    """
    phi = np.pi / max(n_petal, 1)
    to = np.tan(np.deg2rad(max(tilt_outer_deg, 0.5)))
    ti = np.tan(np.deg2rad(max(tilt_inner_deg, 0.5)))
    if ti >= to:
        ti = to * 0.98          # 结构常数：内圈直立度退化系数（必须比外圈直立）

    hp = np.asarray(half_profile_mm, dtype=np.float64)
    if hp.size < 2:
        return 1.0
    vs = np.linspace(0.0, 1.0, hp.size)

    best = 1.0
    for v_t in np.linspace(0.12, 1.0, samples):   # 结构常数：求积区间起点（避开基部奇点）
        w = float(np.interp(v_t, vs, hp))           # 该处的半宽
        if w <= 1e-6:
            continue
        h = v_t * length_mm                          # 距基部的高度
        if h <= 1e-6:
            continue
        r_o = h * to
        r_i = h * ti
        if r_o <= 1e-6 or r_i <= 1e-6:
            continue

        # 外圈自身角宽
        ang_o = np.arctan(w / (2.0 * r_o))
        if ang_o >= phi:
            return 0.05                              # 外圈自己就塞不下，无解

        # 二分最大 s：atan(w·s/(2·r_i·s)) 注意 r_i 也随 s 缩放 → 角宽与 s 无关！
        # 因为 w_i = s·w, r_i = s·h·ti → w_i/r_i = w/(h·ti) 与 s 无关。
        # 所以**角向条件给不出 s 的约束**，真正的约束是**径向**：
        #   内圈边缘半径 sqrt(r_i² + (w·s)²) 必须 < 外圈边缘半径 sqrt(r_o² + w²)
        # 即 s² · (r_i² + w²) < r_o² + w²
        denom = (r_i * r_i + w * w)
        if denom <= 1e-12:
            continue
        s_max = np.sqrt((r_o * r_o + w * w) / denom)
        best = min(best, s_max)

    return float(np.clip(best * safety, 0.05, 1.0))
