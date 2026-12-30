# -*- coding: utf-8 -*-
"""A2/A3/A4 方程层（docs/179 §4）：树龄 → 株高/干径/成熟度。

纯标准库 ``math`` 实现，无 numpy 依赖；系数全部来自事实卡 growth 段。
"""
from __future__ import annotations

import math


def _seedling_baseline(card: dict):
    """最幼锚点 (age0, H0)；事实卡无 anchors 时返回 None。"""
    anchors = card.get("anchors") or []
    if not anchors:
        return None
    a0 = min(float(a["age_years"]) for a in anchors)
    for a in anchors:
        if float(a["age_years"]) == a0:
            return a0, float(a["height_mm"])
    return None


def compute_macro(card: dict, age_years: float) -> dict:
    g = card["growth"]
    h = g["height"]
    Hmax = float(h["Hmax_mm"])
    k = float(h["k"])
    t0 = float(h["t0_years"])

    base = _seedling_baseline(card)
    if base is not None and age_years < base[0]:
        # 幼苗段：最幼锚点以下不做 monomolecular 外推——该渐近曲线在早期
        # 已贴近 Hmax，会把一年生苗抬到接近成株高度。改为锚点高度幂律缩放
        # H = H0·(age/age0)^seedling_exp（凹曲线，早期慢长、向锚点加速）。
        a0, H0 = base
        exp = float(h.get("seedling_exp", 0.58))
        H = H0 * (age_years / a0) ** exp
    else:
        H = Hmax * (1.0 - math.exp(-k * max(age_years - t0, 0.0)))
    m = H / Hmax

    b = g["base_diameter"]
    D_base = float(b["a"]) * H ** float(b["b"])
    t = g["tip_diameter"]
    D_tip = float(t["a"]) * H ** float(t["b"])

    return {"H": H, "m": m, "D_base": D_base, "D_tip": D_tip,
            "age_years": float(age_years)}
