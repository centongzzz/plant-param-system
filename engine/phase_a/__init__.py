# -*- coding: utf-8 -*-
"""Phase A 确定性拆解通路（docs/179）：少量高层输入 → 完整 preset。

对外入口：``decompose``（见 solver.py）。本包只产出 preset 数据，不驱动引擎原语。
"""
from .solver import decompose  # noqa: F401

__all__ = ["decompose"]
