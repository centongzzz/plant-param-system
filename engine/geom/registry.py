# -*- coding: utf-8 -*-
"""器官 code → 生成器实例 的路由表。

依据：docs/01 §4（瓣片类 6 器官共用生成器）+ docs/70 §3.1 几何原语分组。
"""
from __future__ import annotations

from .base import OrganGenerator
from .lamina import LaminaGenerator

__all__ = ["get_generator", "register", "list_supported", "GENERATORS"]

GENERATORS: dict[str, OrganGenerator] = {}


def register(gen: OrganGenerator) -> None:
    for code in gen.organ_codes:
        GENERATORS[code] = gen


def get_generator(organ_code: str) -> OrganGenerator:
    """按器官 code 取生成器；未注册 → 抛错（fail-fast）。"""
    if organ_code not in GENERATORS:
        raise KeyError(
            "器官 %r 暂无生成器。已支持: %s\n"
            "新增生成器：继承 OrganGenerator 并在 engine/geom/registry.py 注册"
            % (organ_code, ", ".join(sorted(GENERATORS))))
    return GENERATORS[organ_code]


def list_supported() -> list[str]:
    return sorted(GENERATORS)


# ---- 注册已实现的生成器 ----
register(LaminaGenerator())
