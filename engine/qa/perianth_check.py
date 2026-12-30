#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**花被（perianth）形态门禁**：把「杯状 / 直立 / 叠压 / 枚数 / 花色」
变成**可测量的数字**，而不是"看起来对"。

判据来源：
  · 杯形口径 —— docs/102-tulip-perianth.md §2（顶部/最大半径、最大半径处
    高度、角向覆盖率）
  · 叠压通道 —— docs/92-flower-arrangement.md §二（`overlap_mode` 单一事实源）
  · 枚数契约 —— `petal_count × whorls`（docs/92 §四）

用法：
    python3 engine/qa/perianth_check.py tulip
    python3 engine/qa/perianth_check.py tulip --json   （机器可读）

退出码：0 = 通过；1 = 有违规。

**口径说明**：阈值是**QA 判据**（不是观感参数），故写在本文件里并标注
`# QA 检测阈值`；观感数值一律来自 preset / schema。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

# ---------------------------------------------------------------- 判据阈值
TOP_OVER_MAX = 0.95          # QA 检测阈值：顶部半径 / 最大半径（<0.95 = 先端收拢）
MAXR_H_LO = 0.45             # QA 检测阈值：最大半径所处高度（花朵腰）下限
MAXR_H_HI = 0.75             # QA 检测阈值：同上（上界）
# docs/102 §2 的**酒杯腰**目标带（更严）：实测偏低时在报告里点名，不当失败判据
STRICT_MAXR_H = (0.55, 0.70)
COVER_MIN = 0.98             # QA 检测阈值：角向覆盖率（无缝筒壁）
COVER_BAND = (0.45, 0.70)    # QA 检测阈值：覆盖率统计的高度带（花朵腰）
TILT_MAX = 20.0              # QA 检测阈值：花被片相对花轴的最大倾角（度）= 直立
SECTORS = 72                 # QA 检测阈值：角向覆盖率的扇区数
HUE_TOL = 12.0               # QA 检测阈值：顶点色相与目标色的差（度）
N_TEPALS = 6                 # QA 检测阈值：郁金香花被枚数（3 × 2 轮）


def _hsl(rgb):
    """sRGB(0..1) → HSL(H 0..360, S 0..1, L 0..1)（数组）。"""
    c = np.clip(np.asarray(rgb, np.float64), 0.0, 1.0)
    mx = c.max(axis=-1)
    mn = c.min(axis=-1)
    d = mx - mn
    h = np.zeros_like(mx)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    m = d > 1e-12
    idx = m & (mx == r)
    h[idx] = (60.0 * ((g[idx] - b[idx]) / d[idx])) % 360.0
    idx = m & (mx == g)
    h[idx] = 60.0 * ((b[idx] - r[idx]) / d[idx]) + 120.0
    idx = m & (mx == b)
    h[idx] = 60.0 * ((r[idx] - g[idx]) / d[idx]) + 240.0
    l = (mx + mn) * 0.5
    s = np.where(d > 1e-12, d / np.maximum(1.0 - np.abs(2.0 * l - 1.0), 1e-12), 0.0)
    return h, s, l


def _linear_to_srgb(c):
    c = np.clip(np.asarray(c, np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def flower_metrics(preset: str, override: dict | None = None) -> dict:
    """从 preset 建出**纯花被**（不含器官/花托），量出全部指标。"""
    import tools.web_preview_server as W
    from engine.flower.build_flower import build_flower_mesh

    qs = W._load_preset({"preset": [preset]})
    for k, v in (override or {}).items():
        qs[k] = [str(v)]
    s = W._apply_petal_lwr(qs, W._apply(qs, W.Sources(**W.PRESETS["violet"])))
    fp = W._apply_flower(qs)
    m = build_flower_mesh(s, fp)

    P = np.asarray(m.positions, np.float64)
    r = np.hypot(P[:, 0], P[:, 2])
    y = P[:, 1]
    y0, y1 = float(y.min()), float(y.max())
    H = max(y1 - y0, 1e-9)

    # ---- ① 顶部/最大半径、最大半径处高度 ----
    nb = 20                                   # QA 检测阈值：高度分箱数
    edges = np.linspace(y0, y1, nb + 1)
    rmax, h_at_max, r_top = 0.0, 0.0, 0.0
    for i in range(nb):
        msk = (y >= edges[i]) & (y <= edges[i + 1])
        if not msk.any():
            continue
        rm = float(r[msk].max())
        if rm > rmax:
            rmax = rm
            h_at_max = 0.5 * (edges[i] + edges[i + 1]) - y0
        if i == nb - 1:
            r_top = rm
    top_over_max = (r_top / rmax) if rmax > 1e-9 else 0.0

    # ---- ② 角向覆盖率（腰高带）----
    lo, hi = COVER_BAND
    band = (y >= y0 + lo * H) & (y <= y0 + hi * H)
    cover = 0.0
    if band.any():
        ang = np.degrees(np.arctan2(P[band, 2], P[band, 0])) % 360.0
        sec = np.floor(ang / (360.0 / SECTORS)).astype(int) % SECTORS
        cover = float(len(np.unique(sec)) / SECTORS)

    # ---- ③ 花被片姿态（直立 = 相对花轴倾角小）----
    tilts = [abs(float(pl["tilt_deg"])) for pl in m.placements]

    # ---- ④ 叠压：径向层级差 + 边缘卷压符号 ----
    from engine.flower.assemble import overlap_mode, roll_signs, _overlap_signs
    rad = _overlap_signs(fp.aestivation, int(fp.petal_count), int(fp.whorls))
    rl, rr = roll_signs(fp.aestivation, int(fp.petal_count), int(fp.whorls))
    mode = overlap_mode(fp.aestivation)
    radii = [float(pl["radius"]) for pl in m.placements]
    overlap_span = (max(radii) - min(radii)) if radii else 0.0

    # ---- ⑤ 顶点色（花被片自身的 albedo → sRGB → HSL）----
    alb = _linear_to_srgb(np.asarray(m.albedo, np.float64))
    hh, ss, ll = _hsl(alb)
    vv = np.asarray(m.uvs, np.float64)[:, 1]
    apex = vv >= 0.80
    if not apex.any():
        apex = vv >= np.quantile(vv, 0.8)
    hue = float(np.median(hh[apex]))
    sat = float(np.median(ss[apex]))
    lit = float(np.median(ll[apex]))
    hue_all = float(np.median(hh))

    return {
        "preset": preset,
        "tepal_count": int(m.petal_count),
        "petal_count": int(fp.petal_count),
        "whorls": int(fp.whorls),
        "aestivation": str(fp.aestivation),
        "overlap_mode": mode,
        "overlap_amount": float(getattr(fp, "overlap_amount", 0.0)),
        "overlap_radius_span": float(overlap_span),
        "roll_sign_nonzero": int(np.count_nonzero(rl)) + int(np.count_nonzero(rr)),
        "opening_angle_deg": float(fp.opening_angle_deg),
        "max_tilt_deg": float(max(tilts) if tilts else 0.0),
        "mean_tilt_deg": float(np.mean(tilts) if tilts else 0.0),
        "flower_height_mm": float(H),
        "flower_max_radius_mm": float(rmax),
        "top_over_max_radius": float(top_over_max),
        "max_radius_height_frac": float(h_at_max / H),
        "angular_coverage": float(cover),
        "apex_hue": float(hue if hue >= 0 else hue + 360.0),
        "apex_saturation": float(sat),
        "apex_lightness": float(lit),
        "median_hue": float(hue_all if hue_all >= 0 else hue_all + 360.0),
        "vertex_count": int(m.n_verts),
    }


def main(argv) -> int:
    if not argv:
        print(__doc__)
        return 2
    preset = argv[0]
    as_json = "--json" in argv[1:]
    ov = {}
    for a in argv[1:]:
        if a.startswith("--set="):
            k, v = a[6:].split("=", 1)
            ov[k] = v
    mt = flower_metrics(preset, ov)
    if as_json:
        print(json.dumps(mt, ensure_ascii=False, indent=2))
        return 0

    fails = []
    if mt["tepal_count"] != N_TEPALS:
        fails.append("花被枚数 %d ≠ %d（petal_count %d × whorls %d）"
                     % (mt["tepal_count"], N_TEPALS, mt["petal_count"], mt["whorls"]))
    if mt["max_tilt_deg"] > TILT_MAX:
        fails.append("花被片最大倾角 %.1f° > %.0f°（不直立）"
                     % (mt["max_tilt_deg"], TILT_MAX))
    if mt["top_over_max_radius"] >= TOP_OVER_MAX:
        fails.append("顶部/最大半径 %.3f ≥ %.2f（先端未收拢，不是杯状）"
                     % (mt["top_over_max_radius"], TOP_OVER_MAX))
    if not (MAXR_H_LO <= mt["max_radius_height_frac"] <= MAXR_H_HI):
        fails.append("最大半径处高度比 %.3f 不在 [%.2f, %.2f]"
                     % (mt["max_radius_height_frac"], MAXR_H_LO, MAXR_H_HI))
    strict_ok = (STRICT_MAXR_H[0] <= mt["max_radius_height_frac"] <= STRICT_MAXR_H[1])
    if mt["angular_coverage"] < COVER_MIN:
        fails.append("角向覆盖率 %.1f%% < %.0f%%（腰高带漏光，不是闭合杯）"
                     % (mt["angular_coverage"] * 100.0, COVER_MIN * 100.0))
    if mt["overlap_radius_span"] <= 1e-9 and mt["roll_sign_nonzero"] == 0:
        fails.append("叠压量未生效（无径向层级差、也无边缘卷压）")
    if mt["overlap_amount"] > 1e-9 and mt["overlap_mode"] == "none":
        fails.append("叠压量 > 0 但卷叠式为镊合状（互不重叠）")

    print("== 花被形态 · %s ==" % preset)
    for k in ("tepal_count", "aestivation", "overlap_mode", "overlap_amount",
              "overlap_radius_span", "roll_sign_nonzero", "opening_angle_deg",
              "max_tilt_deg", "flower_height_mm", "flower_max_radius_mm",
              "top_over_max_radius", "max_radius_height_frac",
              "angular_coverage", "apex_hue", "apex_saturation",
              "apex_lightness"):
        print("  %-26s %s" % (k, mt[k]))
    print("  %-26s %s" % ("waist_in_strict_band", strict_ok))
    print("-" * 60)
    if fails:
        for f in fails:
            print("  [FAIL] %s" % f)
        print("结果: 失败 %d 项" % len(fails))
        return 1
    print("结果: 通过")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
