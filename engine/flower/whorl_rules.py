# -*- coding: utf-8 -*-
"""**花被轮间自适应**（植物学形态规则）—— 花朵构型的单一事实源。

振东 2026-11-06：
    「增加花瓣数、轮数，不同轮之间能够按照植物学形态以自然的方法计算出应该有的情况」
    2026-11-06 追加：「层数最大到 20；多轮时内部逐轮抬高影响美观，改成按植物学特点安排轮间位置」。

植物学依据（标准教材口径）：
  · **基数（merosity）**：花被每轮枚数 n 常见 3（单子叶）/ 4 / 5（双子叶）。
  · **总枚数** N = n × 轮数；被子植物常见 3,4,5,6,8,10,12（重瓣栽培可达数十枚）。
  · **轮间互生（alternipetalous）**：内轮与外轮**交错半个扇区**（错位角 = 180°/n）。
  · **内轮渐小**：多轮花冠内轮逐轮变小，但不低于外轮的 55%（再小就退化成退化瓣）。
  · **外轮张开、内轮直立**：外轮先张开、内轮靠合（erecto-connivent）⇒ 张开角逐轮递减。
  · **着生高度**：花被片着生在花托上，轮序沿**花托面**的螺旋线排列 ——
    花托平（flat）⇒ 各轮同高；花托隆起（domed）⇒ 内轮**略高**但**总升高很小**；
    杯状花托（cup）⇒ 外轮在杯口下、内轮升上杯壁；交错（staggered）⇒ 奇偶轮错落。
    ⚠ 关键：**总升高必须以「花托高度」为预算**（≤0.14×瓣长），不能逐轮累加到
    1 倍瓣长（20 轮时旧算法把最内轮抬高 1.05×瓣长 ⇒ 内部像台阶「叠罗汉」）。

**预算式分配**（轮数无论 1 还是 20 都自然）：
    缩放：s_min = max(floor, 1 − drop×(w−1))，逐轮几何衰减到 s_min；
    张开：总跨度 span = min(tilt_step×(w−1), tilt_span_cap)，围绕用户张开角上下分布；
    高度：总升高 rise = min(z_step×(w−1), rise_cap)，按 `whorl_z_mode` 分配到各轮。
"""
from __future__ import annotations

import math

import numpy as np

from ._defaults import _d

__all__ = ["derive_whorl_plan", "resolve_aestivation", "resolve_whorl_z_mode",
           "WHORL_Z_MODES", "whorl_plan_text"]

# 轮间着生高度分布（枚举；UI 下拉）
WHORL_Z_MODES = ("flat", "dome", "cup", "staggered")


def _coef(k: str) -> float:
    return float(_d(k))


def resolve_whorl_z_mode(requested: str = None) -> str:
    """解析着生高度分布模式（非法值回落 flat）。"""
    req = (str(requested) if isinstance(requested, str) else "").strip().lower()
    return req if req in WHORL_Z_MODES else "flat"


def _z_profile(mode: str, w: int, rise: float) -> list:
    """把**总升高预算** rise 分配到 w 轮（第 0 轮恒为 0）。"""
    if w <= 1 or rise <= 0.0:
        return [0.0] * max(w, 1)
    u = np.linspace(0.0, 1.0, w)
    m = resolve_whorl_z_mode(mode)
    if m == "flat":
        return [0.0] * w
    if m == "cup":
        f = np.power(u, _coef("flower.coef.whorl_auto_cup_exponent"))  # 杯壁：先快后缓
    elif m == "staggered":
        f = u.copy()
        f[1::2] = np.clip(f[1::2] + 0.5 / max(w - 1, 1), 0.0, 1.0)
    else:                                          # dome：隆起花托（smoothstep）
        f = u * u * (3.0 - 2.0 * u)
    return [float(rise * x) for x in f]


def derive_whorl_plan(petal_count: int, whorls: int,
                      opening_angle_deg: float = None,
                      z_mode: str = None) -> dict:
    """按植物学规则派生**逐轮**参数（预算式，轮数 1…20 通用）。"""
    n = max(1, int(petal_count))
    w_max = int(_coef("flower.coef.whorl_auto_max_whorls"))
    w = int(np.clip(int(whorls), 1, w_max))
    open_deg = 0.0 if opening_angle_deg is None else float(opening_angle_deg)

    half = _coef("flower.coef.whorl_auto_angle_half")           # 0.5 扇区错位
    drop = _coef("flower.coef.whorl_auto_scale_drop")           # 每轮缩放降幅
    floor = _coef("flower.coef.whorl_auto_scale_floor")
    tilt_step = _coef("flower.coef.whorl_auto_tilt_step_deg")
    tilt_span = _coef("flower.coef.whorl_auto_tilt_span_deg")
    z_step = _coef("flower.coef.whorl_auto_z_step")
    rise_cap = _coef("flower.coef.whorl_auto_total_rise")
    ov_step = _coef("flower.coef.whorl_auto_overlap_step")

    sector = 360.0 / n
    # ---- 预算 ----
    s_min = max(floor, 1.0 - drop * (w - 1)) if w > 1 else 1.0
    s_step = s_min ** (1.0 / (w - 1)) if w > 1 else 1.0        # 几何衰减到 s_min
    span = min(tilt_step * (w - 1), tilt_span) if w > 1 else 0.0
    rise = min(z_step * (w - 1), rise_cap) if w > 1 else 0.0
    zs = _z_profile(z_mode or "flat", w, rise)

    plan = []
    for k in range(w):
        ang_off = (half * sector) if (w > 1 and k % 2 == 1) else 0.0
        scale = float(np.clip(s_step ** k, floor, 1.0)) if w > 1 else 1.0
        u = k / max(w - 1, 1)
        tilt = float(np.clip(open_deg + span * (0.5 - u), 0.0, 100.0)) if w > 1 else open_deg
        plan.append({
            "index": k + 1,
            "angle_offset_deg": float(ang_off),
            "scale": float(scale),
            "tilt_deg": float(tilt),
            "z_ratio": float(zs[k]),
            "overlap_gain": float(1.0 + ov_step * k if w > 1 else 1.0),
        })
    return {
        "n": n, "whorls": w, "total": n * w,
        "angle_offset_deg": float(half * sector) if w > 1 else 0.0,
        "aestivation": resolve_aestivation(n, w, None),
        "z_mode": resolve_whorl_z_mode(z_mode),
        "rise_ratio": float(rise), "scale_min": float(s_min),
        "whorls_plan": plan,
        "note": "共 %d 枚 = 每轮 %d × %d 轮；内轮错位 %.1f°、缩放至 %.0f%%、张开 %+.0f°、着生总升高 %.3f×瓣长"%(
            n * w, n, w, (half * sector) if w > 1 else 0.0,
            100.0 * (plan[-1]["scale"] if w > 1 else 1.0),
            (plan[-1]["tilt_deg"] - plan[0]["tilt_deg"]) if w > 1 else 0.0,
            rise),
    }


def resolve_aestivation(petal_count: int, whorls: int, requested: str = None) -> str:
    """按 n / 轮数 解析卷叠式（植物学可行优先，非法组合自动纠正）。"""
    n = max(1, int(petal_count))
    w = max(1, int(whorls))
    n_val = int(_coef("flower.coef.whorl_auto_n_valvate_max"))
    n_con = int(_coef("flower.coef.whorl_auto_n_contorted_min"))
    req = (str(requested) if isinstance(requested, str) else "").strip().lower()
    if req in ("", "auto", "none"):
        req = ""
    if n <= n_val:
        return "valvate"
    if w < 2 and req == "contorted":
        return "imbricate"
    if req in ("valvate", "imbricate", "contorted", "quincuncial", "cochlear"):
        return req
    return "imbricate" if n >= n_con else "valvate"


def whorl_plan_text(plan: dict) -> str:
    return plan.get("note", "") if plan else ""
