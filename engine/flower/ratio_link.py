# -*- coding: utf-8 -*-
"""T-13 / O-06：花/株比联动（瓣长 ↔ 株高）。

口径（docs/106 O-06，2026-11-23 定稿）：
  · ``flower_to_plant_ratio`` 默认 0 = 关闭，保留独立标定，基线逐字节不变；
  · 优先级链：显式 ``flower_scale``（最终倍率，独立路径）> 显式 ``length_mm``
    > ratio 推导 ``L × ratio`` > 数据层默认瓣长；
  · 株高闭式 ``L = axis_length × ref_length_mm``（与引擎既有株高口径一致，
    用定稿后的 sp 计算，已含个体系数缩放）。

本模块只做纯计算，不读 qs 之外的全局状态，便于单测三分支：关 / 开 / 显式覆盖。
"""
from __future__ import annotations

from typing import Optional


def derive_petal_length(
    qs: dict,
    plant_L_mm: float,
    ratio: Optional[float] = None,
    default_ratio: float = 0.0,
) -> Optional[float]:
    """按花/株比推导瓣长。

    :param qs: 平铺参数 dict（装配段合并后的 query/preset 视图）。
    :param plant_L_mm: 定稿株高 mm（axis_length × ref_length_mm）。
    :param ratio: 显式 ratio；None 时回退 ``default_ratio``。
    :param default_ratio: 数据层默认 ratio（0 = 关闭）。
    :return: 派生瓣长 mm；不联动（ratio≤0 或已显式给瓣长）返回 ``None``。
    """
    if ratio is None:
        ratio = default_ratio
    if ratio is None or float(ratio) <= 0:
        return None
    # 显式瓣长优先：preset/query 已给 length_mm（平铺或 flower. 前缀）则不覆盖。
    if "length_mm" in qs or "flower.length_mm" in qs:
        return None
    return max(0.0, float(plant_L_mm) * float(ratio))
