# -*- coding: utf-8 -*-
"""engine.stem.crown · 包络驱动树冠（crownlab 接入引擎的正式子包）。

与旧分枝逻辑并存，由 build_branch_system 的 crown.mode 开关选择：
    legacy   —— 引擎原有局部分枝规则（默认，行为不变）
    envelope —— 本包：全局包络 r(y) + 蓝噪声吸引点 + SCA-lite 生长

模块：
    envelope.py   形态 → 隐式冠包络 r(y)
    attractors.py 包络内确定性泊松盘吸引点
    growth.py     SCA-lite 生长（局部植物学规则保留）
    metrics.py    冠形指纹（剪影 RMSE / 剖面相关 / 越界率等）
    mesh.py       骨架 → 管状网格（预览/体量核算）
"""
from __future__ import annotations

from .envelope import FORMS, CrownEnvelope, form_profile, form_target_ratio
from .attractors import PointGrid, sample_attractors, target_count
from .growth import Branch, CrownParams, Skeleton, grow_crown
from .metrics import crown_metrics
from .mesh import mesh_stats, skeleton_to_mesh

__all__ = [
    "FORMS",
    "CrownEnvelope",
    "form_profile",
    "form_target_ratio",
    "PointGrid",
    "sample_attractors",
    "target_count",
    "Branch",
    "CrownParams",
    "Skeleton",
    "grow_crown",
    "crown_metrics",
    "mesh_stats",
    "skeleton_to_mesh",
]
