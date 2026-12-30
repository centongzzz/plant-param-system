# -*- coding: utf-8 -*-
"""T-16 / O-07：花头朝向与自然下垂角。

口径（docs/106 O-07，2026-11-23 定稿）：
  · 花头俯仰相对柄端切线叠加（区别于花梗弯曲 ``pedicel_bend_deg``）；
  · 优先级：显式 ``head_droop_deg`` > ``head_droop_auto=1`` 规则解算 > 0（不俯仰）；
  · 自动规则按花径 D + 柄长 L 解算（重花长柄垂头更多），系数全部在数据层
    ``flower.coef.head_droop_*``；占位零增益，待探针标定后回填；
  · 默认关闭：``head_droop_auto=0`` 且无显式角 ⇒ 花轴原样，基线姿态逐字节不变。

本模块只做纯计算（角度解算 + 罗德里格斯俯仰），不读全局状态，便于单测。
"""
from __future__ import annotations

import numpy as np


def auto_head_droop(D_mm: float, ped_len_mm: float, *,
                    base: float, diameter_gain: float, length_gain: float,
                    diameter_ref_mm: float, length_ref_mm: float,
                    max_deg: float) -> float:
    """按花径 + 柄长自动解算花头下垂角（度），模板对齐 ``_auto_pedicel_droop``。

    :param D_mm: 花径 mm；:param ped_len_mm: 花梗长 mm。
    :return: 夹取到 [0, max_deg] 的下垂角。
    """
    D = max(float(D_mm), 1e-3)
    L = max(float(ped_len_mm), 1e-3)
    tD = D / max(float(diameter_ref_mm), 1e-3)
    tL = L / max(float(length_ref_mm), 1e-3)
    droop = (float(base) + float(diameter_gain) * tD
             + float(length_gain) * tL)
    return float(np.clip(droop, 0.0, float(max_deg)))


def apply_head_droop(flower_axis, droop_deg: float,
                     up=(0.0, 1.0, 0.0)) -> np.ndarray:
    """花轴绕水平横轴向下翻 ``droop_deg``，返回新单位花轴。

    横轴取水平面内垂直于花轴投影的方向；竖直朝上的退化情形取世界 X。
    罗德里格斯旋转（横轴 ⊥ 花轴，故 ``h·y=0``）。
    """
    y = np.asarray(flower_axis, dtype=np.float64)
    n = float(np.linalg.norm(y))
    if n < 1e-12:
        return np.array([0.0, 1.0, 0.0])
    y = y / n
    th = float(np.deg2rad(droop_deg))
    if abs(th) < 1e-12:
        return y
    upv = np.asarray(up, dtype=np.float64)
    y_h = y - upv * float(np.dot(y, upv))
    if float(np.linalg.norm(y_h)) > 1e-9:
        h = np.cross(upv, y_h)
    else:
        h = np.array([1.0, 0.0, 0.0])
    h = h / max(float(np.linalg.norm(h)), 1e-12)
    y2 = y * np.cos(th) + np.cross(h, y) * np.sin(th)
    return y2 / max(float(np.linalg.norm(y2)), 1e-12)
