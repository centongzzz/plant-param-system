# -*- coding: utf-8 -*-
"""规范零值读取（唯一入口）。

参数缺失时的兜底值放在数据层 schemas/_param_defaults.json，
代码只读不写。禁止在业务代码里散写默认数值。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

__all__ = ["canon", "fv", "iv", "bv"]

_DEFAULTS_PATH = Path(__file__).resolve().parent.parent.parent / "schemas" / "_param_defaults.json"


@lru_cache(maxsize=1)
def _load() -> dict:
    if _DEFAULTS_PATH.exists():
        with open(_DEFAULTS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if not k.startswith("_")}
    return {}


def canon(module: str, key: str, default=0.0):
    """取规范零值。"""
    return _load().get(f"{module}.{key}", default)


def fv(d, module: str, key: str, default=None):
    """取浮点参数；缺失走规范零值。"""
    x = d.get(key) if isinstance(d, dict) else None
    if x is None:
        x = canon(module, key, 0.0 if default is None else default)
    return float(x)


def iv(d, module: str, key: str, default=0):
    """取整型参数；缺失走规范零值。"""
    x = d.get(key) if isinstance(d, dict) else None
    if x is None:
        x = canon(module, key, default)
    return int(x)


def bv(d, key: str, default=False) -> bool:
    x = d.get(key) if isinstance(d, dict) else None
    return bool(default if x is None else x)
