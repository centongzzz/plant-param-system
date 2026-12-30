# -*- coding: utf-8 -*-
"""通用策略解释器（docs/179 §5）：macro/ratio/ramp/step/**by_stage** 五类规则。

`by_stage`（2026-11-11 新增）：**按档位年龄**插值（points = [[age_years, value], ...]）。
为什么要有它：旧的 ramp/step 锚在 **拟合量 m**（成熟度）上 ⇒ 生长系数一改，m 变，
插值结果就漂（实测银杏 sub_branch_length_ratio 0.13 → 0.130258），
参考 preset 与 solver 结果对不上。策略是**物种事实**，应锚在**档位年龄**上（事实），
而不是拟合出来的中间量（拟合）。
"""
from __future__ import annotations


_SNAP_EPS = 1e-5


def _interp(x: float, points: list):
    xs = [p[0] for p in points]
    # 标定锚点吸附：代表年龄处精确回到该点，避免浮点尾差把整数槽位插成浮点
    for px, py in points:
        if abs(x - px) <= _SNAP_EPS:
            return py
    if x <= xs[0]:
        return points[0][1]
    if x >= xs[-1]:
        return points[-1][1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            x0, y0 = points[i]
            x1, y1 = points[i + 1]
            if x1 == x0:
                return y0
            f = (x - x0) / (x1 - x0)
            return y0 + (y1 - y0) * f
    return points[-1][1]


def apply_policy(spec: dict, macro: dict):
    rule = spec["rule"]
    if rule == "macro":
        return macro[spec["value"]]
    if rule == "ratio":
        den = macro[spec["denominator"]]
        if den == 0:
            raise ValueError("ratio 规则分母为 0: %s" % spec["denominator"])
        return macro[spec["numerator"]] / den
    if rule == "ramp":
        return _interp(macro["m"], spec["points"])
    if rule == "by_stage":
        # points = [[age_years, value], ...]；按**年龄**插值（与拟合量 m 无关）
        pts = [[float(p[0]), p[1]] for p in spec["points"]]
        pts.sort(key=lambda p: p[0])
        return _interp(float(macro.get("age_years", 0.0)), pts)
    if rule == "step":
        m = macro["m"]
        for i, thr in enumerate(spec["thresholds"]):
            if m < thr:
                return spec["values"][i]
        return spec["values"][-1]
    raise ValueError("未知策略规则: %s" % rule)
