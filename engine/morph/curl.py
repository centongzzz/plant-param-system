# -*- coding: utf-8 -*-
"""**瓣尖卷曲（卷尺式）** —— 「纵向生长差」的新实现（docs/10 §3.1.8）。

振东 2026-11-06：
    「把纵向生长差改成从花瓣尖端像卷尺一样卷起来，当然不穿插；
      1、可以设置卷曲半径，最大数值是 0.9 个花瓣长度；
      2、可以设置卷曲程度（滑动条最大值至少可以卷 2 周）」

几何模型（三维、弧长守恒、**构造上**不穿插）：
    把瓣片看成一条不可伸长的带子（材料坐标 s = v·L 沿长轴）。瓣尖那一段被卷成
    一条平面螺旋（在花瓣 Y–Z 平面内，卷轴 = 花瓣宽度方向 X）——就是卷尺收进壳里
    形成的螺旋。硬性质：

    1. **弧长守恒**：脊线按弧长积分（dy=cosθ·ds, dz=sinθ·ds），脊线总长 == 被卷
       进去的材料长度 ⇒ 只卷曲、不拉伸。
    2. **基部固定**：未卷段曲率 0 ⇒ θ(0)=0、y(0)=0、z(0)=0 ⇒ 花瓣仍**平放**插进花托。
    3. **不穿插**：
       · 相邻两圈的径向间距 == 螺距 p = 瓣厚×(1+gap) ≥ 瓣厚 ⇒ 层与层不重叠；
       · 最内圈半径 r_core = R − p·N ≥ 最小内芯半径（=1.5×瓣厚）⇒ 内芯不夹死；
       · 螺旋自切点单侧向内卷 ⇒ 卷**永不穿过**那根切线（= 基部平直段）。

参数（全部来自档案 / 数据层；本文件零魔法数字）：
    curl_radius_ratio  卷曲半径 / 瓣长（0…0.9，上限由用户指定）
    curl_turns         圈数（0…2.5；**符号 = 卷向**：正=向近轴面 +Z，负=向远轴面 −Z）
    curl_start_ratio   基部平直段占比（0 = 自动）
    curl_gap_ratio     圈间净间隙 / 瓣厚（≥0 ⇒ 不穿插）

求解顺序（**圈数优先；半径是会被自动收紧的上限**）：
    ① 螺距 p、内芯下限 r_min
    ② 卷区可用弧长 S = 瓣长×(1−start)×capacity
    ③ 给定 N 圈所需弧长 S_need = πN(2R−pN)；S_need > S ⇒ 收紧 R（保证圈数）
    ④ r_core < r_min ⇒ 二分反解最大可行圈数
    ⑤ 曲率渐入过渡段会吃掉一点转角 ⇒ 迭代补偿，**实际圈数达标**
"""
from __future__ import annotations

import numpy as np

from .sources import Sources, _d

__all__ = ["plan_curl", "curl_active"]


def curl_active(s: Sources) -> bool:
    """是否启用瓣尖卷曲（|圈数| > 阈值 且 半径 > 0）。"""
    try:
        turns = abs(float(getattr(s, "curl_turns", 0.0) or 0.0))
        ratio = float(getattr(s, "curl_radius_ratio", 0.0) or 0.0)
    except (TypeError, ValueError):
        return False
    return (turns > float(_d("morph.coef.curl_min_turns")) and ratio > 1e-6)


def _integrate(R, pitch, S_used, sign, r_min, entry, n_int=2048):
    """按弧长积分脊线（含曲率渐入过渡）。返回 (theta, y, z) 采样数组。"""
    ds = S_used / n_int
    th = 0.0
    cy = np.zeros(n_int + 1)
    cz = np.zeros(n_int + 1)
    ths = np.zeros(n_int + 1)
    for i in range(n_int):
        r = max(R - pitch * th / (2.0 * np.pi), r_min)
        w = min(1.0, max(0.0, (i * ds) / entry))
        w = w * w * (3.0 - 2.0 * w)                     # smoothstep：曲率渐入，无折角
        th_new = th + (w / r) * ds
        th_mid = 0.5 * (th + th_new)
        cy[i + 1] = cy[i] + np.cos(th_mid) * ds
        cz[i + 1] = cz[i] + sign * np.sin(th_mid) * ds
        th = th_new
        ths[i + 1] = th
    return ths, cy, cz


def plan_curl(s: Sources, nv: int = None, relief_mm: float = 0.0) -> dict:
    """算卷曲脊线：θ(v)、脊线 (y,z)、生效半径/圈数/卷起长度（mm）。

    θ/y/z 都在**材料坐标 v∈[0,1]** 上（未卷段 θ=0、y=v·L、z=0）。

    Args:
        relief_mm: 卷区**横截面径向起伏**（mm，由 build 从实际场量测后传入）。
            卷区会被压平 curl_flatten_ratio，所以生效起伏 = relief×(1−flatten)；
            螺距与内芯下限都按它抬高 ⇒ 相邻圈的卷边不碰。
    """
    nv = int(nv or getattr(s, "nv", 240))
    v = np.linspace(0.0, 1.0, nv)
    L = float(s.length_mm)
    out = dict(active=False, theta=np.zeros(nv), y=v * L, z=np.zeros(nv),
               radius_mm=0.0, turns=0.0, pitch_mm=0.0, coil_mm=0.0,
               straight_mm=L, core_mm=0.0, sign=1.0)
    if not curl_active(s) or L <= 1e-9:
        return out

    t = max(float(s.thickness_center_mm), 1e-4)          # 瓣厚 mm
    gap = float(np.clip(getattr(s, "curl_gap_ratio", 0.0), 0.0, 1.0))
    flatten = float(_d("morph.coef.curl_flatten_ratio"))
    relief_eff = max(float(relief_mm), 0.0) * (1.0 - min(max(flatten, 0.0), 1.0))
    pitch = t * (1.0 + gap) + relief_eff                # 螺距：≥ 瓣厚 + 截面起伏
    r_min = max(float(_d("morph.coef.curl_min_radius_ratio")) * t,
                0.5 * relief_eff + 0.5 * t)
    cap = float(_d("morph.coef.curl_capacity"))
    start = float(np.clip(getattr(s, "curl_start_ratio", 0.0), 0.0, 0.9))
    entry_k = float(_d("morph.coef.curl_entry_ratio"))
    min_turns = float(_d("morph.coef.curl_min_turns"))

    R_req = float(np.clip(getattr(s, "curl_radius_ratio", 0.0), 0.0, 0.9)) * L
    _tt = float(np.clip(getattr(s, "curl_turns", 0.0), -2.5, 2.5))
    N_req = abs(_tt)
    sign = 1.0 if _tt >= 0.0 else -1.0
    if R_req <= 1e-9 or N_req <= min_turns:
        return out

    S_avail = max(L * (1.0 - start) * cap, 1e-6)          # 卷区可用弧长

    def solve(N):
        """给定圈数 → (R_eff, S_used, N)。半径按容量收紧；内芯约束降圈。"""
        R = min((S_avail + np.pi * pitch * N * N) / (2.0 * np.pi * N), R_req)
        if R - pitch * N < r_min:
            lo, hi = 1e-9, N
            for _ in range(64):
                mid = 0.5 * (lo + hi)
                Rm = min((S_avail + np.pi * pitch * mid * mid)
                         / (2.0 * np.pi * mid), R_req)
                if Rm - pitch * mid >= r_min:
                    lo = mid
                else:
                    hi = mid
            N = max(lo, 1e-9)
            R = min((S_avail + np.pi * pitch * N * N) / (2.0 * np.pi * N), R_req)
        S = float(np.pi * N * (2.0 * R - pitch * N))
        S = float(np.clip(S, 1e-9, S_avail))
        return R, S, N

    R, S, N = solve(N_req)
    if R <= 1e-9:
        return out

    # ⑤ 补偿「曲率渐入」吃掉的转角：让实际圈数 = 用户要的圈数
    ths = cy = cz = None
    for _ in range(8):
        entry = max(entry_k * R, 1e-6)
        ths, cy, cz = _integrate(R, pitch, S, sign, r_min, entry)
        ach = ths[-1] / (2.0 * np.pi)
        if abs(ach - N_req) <= 1e-3 * max(N_req, 1e-9):
            break
        N = min(N + (N_req - ach),
                N_req * float(_d("morph.coef.curl_turns_cap_ratio")))
        R, S, N = solve(N)
        if R <= 1e-9:
            return out
    entry = max(entry_k * R, 1e-6)
    ths, cy, cz = _integrate(R, pitch, S, sign, r_min, entry)

    # 材料坐标 → 卷区弧长 → 脊线
    s_mat = v * L
    s0 = L - S
    S_m = np.clip(s_mat - s0, 0.0, S)
    grid = np.linspace(0.0, S, len(cy))
    Yc = np.interp(S_m, grid, cy) + np.minimum(s_mat, s0)
    Zc = np.interp(S_m, grid, cz)
    TH = np.interp(S_m, grid, ths)

    out.update(active=True, theta=TH, y=Yc, z=Zc,
               radius_mm=float(R),
               turns=float(sign * ths[-1] / (2.0 * np.pi)),
               pitch_mm=float(pitch), coil_mm=float(S),
               straight_mm=float(s0), core_mm=float(R - pitch * N),
               sign=float(sign))
    return out
