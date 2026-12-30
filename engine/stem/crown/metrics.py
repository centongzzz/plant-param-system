# -*- coding: utf-8 -*-
"""冠形指纹（metrics）：把「像不像一棵该形态的树」变成可测数字。

补的正是现有判据的缺口（docs/209 层 A3；docs/158 P-14）：
    · silhouette_rmse  —— **剪影形状**误差（r(y) 实测 vs 目标包络 r_env(y)）
    · profile_corr     —— 剖面相关性（1 = 形状完全一致；0 = 毫无关系）
    · band_coverage    —— 冠层连续覆盖（「不串珠」）
    · fill_rate        —— 包络填充率（冠内空膛与否）
    · out_of_env_rate  —— 越界率（枝梢挑出与否）
    · crown_depth_ratio—— 冠深/株高（伞形 vs 塔形，冠幅测不出）
    · azimuth_max_gap  —— 方位最大间隙（冠是否单边偏斜）

口径（与引擎一致）：株高 = ptp(Y)；冠幅 = max(ptp(X), ptp(Z))（engine/stem/stem.py:1604-1609）。

剪影口径说明：r_meas(y) 用**滑动窗最大值**（窗宽 = profile_window_ratio × 冠高），
与包络 r_env(y) 逐点比 —— 避免「固定分箱」在包络快速收窄段造成的假差。
"""
from __future__ import annotations

import math

import numpy as np

from .attractors import PointGrid
from .envelope import CrownEnvelope


def _silhouette(points, env: CrownEnvelope, samples: int, window_ratio: float):
    """→ (y_grid, r_meas, r_env)：剪影半径曲线（滑动窗最大）。"""
    p = np.asarray(points, float).reshape(-1, 3)
    y = np.linspace(env.y_base, env.y_top, int(samples))
    win = float(window_ratio) * env.crown_span
    r_env = np.asarray(env.radius_at(y), float)
    r_meas = np.zeros_like(r_env)
    if len(p):
        rr = np.hypot(p[:, 0], p[:, 2])
        order = np.argsort(p[:, 1])
        ys = p[order, 1]
        rs = rr[order]
        for i, yi in enumerate(y):
            lo = np.searchsorted(ys, yi - win, side="left")
            hi = np.searchsorted(ys, yi + win, side="right")
            if hi > lo:
                r_meas[i] = float(rs[lo:hi].max())
    return y, r_meas, r_env


def crown_metrics(points, env: CrownEnvelope, cfg: dict, branch_tips=None,
                  trunk_points=None) -> dict:
    """冠形指纹。points = 骨架点云（基线 = 引擎网格顶点；crownlab = 轴线点）。"""
    p = np.asarray(points, float).reshape(-1, 3)
    mcfg = cfg["metrics"]
    H = float(np.ptp(p[:, 1])) if len(p) else 0.0
    C = float(max(np.ptp(p[:, 0]), np.ptp(p[:, 2]))) if len(p) else 0.0
    ratio = (C / H) if H > 1e-9 else 0.0

    y, r_m, r_e = _silhouette(p, env, int(mcfg["profile_bins"]),
                              float(mcfg["profile_window_ratio"]))
    R = max(env.r_max, 1e-9)
    diff = (r_m - r_e) / R
    live = (r_m > 0.0) | (r_e > 0.0)
    if live.any():
        sil_rmse = float(np.sqrt(np.mean(diff[live] ** 2)))
        over = float(np.mean(np.maximum(diff[live], 0.0)))
        under = float(np.mean(np.maximum(-diff[live], 0.0)))
        band_cov = float(np.mean(r_m[live] >= 0.85 * r_e[live]))
        if r_m[live].std() > 1e-9 and r_e[live].std() > 1e-9:
            corr = float(np.corrcoef(r_m[live], r_e[live])[0, 1])
        else:
            corr = 0.0
        if not np.isfinite(corr):
            corr = 0.0
        widest_t = float((y[int(np.argmax(r_m))] - env.y_base) / env.crown_span)
    else:
        sil_rmse = over = under = band_cov = corr = 1.0
        widest_t = 0.0

    tol = float(mcfg["out_of_envelope_tol_ratio"]) * env.height_mm
    r_all = np.hypot(p[:, 0], p[:, 2])
    lim = np.asarray(env.radius_at(p[:, 1]), float) + tol
    out_rate = float(np.mean(r_all > lim)) if len(p) else 1.0

    # 填充率：包络内均匀采样 → 距骨架点 ≤ fill_radius 的比例
    fill_r = float(mcfg["fill_radius_ratio"]) * env.height_mm
    rng = np.random.default_rng(20240501)
    samples = env.sample_interior(int(mcfg["fill_sample_count"]), rng)
    if len(samples) and len(p):
        grid = PointGrid(p, cell=max(fill_r, 1e-6))
        hit = 0
        for q in samples:
            if grid.query(q, fill_r).size:
                hit += 1
        fill_rate = hit / len(samples)
    else:
        fill_rate = 0.0

    # 俯视覆盖率：冠幅足迹格子里有骨架的比例
    cells = int(mcfg["top_view_cells"])
    cov = tot = 0
    if len(p) and R > 0:
        gi = np.floor((p[:, 0] + R) / (2.0 * R) * cells).astype(int)
        gj = np.floor((p[:, 2] + R) / (2.0 * R) * cells).astype(int)
        occupied = set(zip(gi.tolist(), gj.tolist()))
        y_mid = env.y_base + 0.5 * env.crown_span
        r_mid = float(env.radius_at(y_mid))
        for a in range(cells):
            x = -R + (a + 0.5) * (2.0 * R / cells)
            for b in range(cells):
                z = -R + (b + 0.5) * (2.0 * R / cells)
                if math.hypot(x, z) > r_mid:
                    continue
                tot += 1
                if (a, b) in occupied:
                    cov += 1
        top_cov = (cov / tot) if tot else 0.0
    else:
        top_cov = 0.0

    # 方位最大间隙（枝梢方位）：冠是否单边偏斜
    gap = 360.0
    src = branch_tips if branch_tips is not None and len(branch_tips) else p
    if len(src):
        az = np.degrees(np.arctan2(np.asarray(src)[:, 2], np.asarray(src)[:, 0])) % 360.0
        az = np.sort(az)
        if len(az) > 1:
            gap = float(max(np.diff(az).max(), 360.0 - az[-1] + az[0]))
        else:
            gap = 360.0

    # 裸干段：最低枝点高度 / 株高（冠起点）
    if trunk_points is not None and len(trunk_points):
        tp = np.asarray(trunk_points, float).reshape(-1, 3)
        mask = np.ones(len(p), bool)
        for i in range(min(len(tp), len(p))):
            if np.allclose(p[i], tp[i]):
                mask[i] = False
        bp = p[mask]
    else:
        bp = p
    bare = float(np.min(bp[:, 1])) / H if len(bp) and H > 1e-9 else 0.0
    crown_depth = float(np.max(bp[:, 1]) - np.min(bp[:, 1])) if len(bp) else 0.0

    return {
        "height_mm": round(H, 1),
        "crown_mm": round(C, 1),
        "crown_ratio": round(ratio, 4),
        "target_ratio": round(float(env.crown_ratio), 4),
        "ratio_rel_err": round(abs(ratio - env.crown_ratio) / max(env.crown_ratio, 1e-9), 4),
        "silhouette_rmse": round(sil_rmse, 4),
        "silhouette_over": round(over, 4),
        "silhouette_under": round(under, 4),
        "profile_corr": round(corr, 4),
        "band_coverage": round(band_cov, 4),
        "fill_rate": round(fill_rate, 4),
        "top_coverage": round(top_cov, 4),
        "out_of_envelope_rate": round(out_rate, 4),
        "widest_t": round(widest_t, 3),
        "azimuth_max_gap_deg": round(gap, 1),
        "bare_ratio": round(bare, 4),
        "crown_depth_mm": round(crown_depth, 1),
        "crown_depth_ratio": round(crown_depth / H, 4) if H > 1e-9 else 0.0,
        "n_points": int(len(p)),
        "profile_measured": [round(float(x), 4) for x in r_m],
        "profile_target": [round(float(x), 4) for x in r_e],
    }
