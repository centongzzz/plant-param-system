# -*- coding: utf-8 -*-
"""engine/flower 的数据层默认值访问（docs/00 §4.3 回退链第一级：数据层）。

铁律 3：任何影响观感的数值必须来自档案参数。花朵器官的尺寸 / 颜色 /
形态系数统一放在 `schemas/_param_defaults.json` 的 `flower.coef.*` 下，
本模块只**读取**，不写死数值（QA `param_driven_check` 规则 1）。

并发安全：数据层文件可能被多个进程同时改写，读取时加共享锁（与写入方
`_param_defaults.json` 的排它锁互斥），避免读到截断中的半份 JSON。
"""
from __future__ import annotations

import io
import json
from pathlib import Path

try:
    import fcntl
except ImportError:  # 非 POSIX 平台：退化为无锁读
    fcntl = None

_ROOT = Path(__file__).resolve().parent.parent.parent
_PATH = _ROOT / "schemas/_param_defaults.json"


def _load():
    with io.open(_PATH, encoding="utf-8") as f:
        if fcntl is not None:
            fcntl.flock(f, fcntl.LOCK_SH)
        try:
            return json.load(f)
        finally:
            if fcntl is not None:
                fcntl.flock(f, fcntl.LOCK_UN)


_DEFAULTS = _load()


def _d(key: str, fallback=None):
    """读取数据层默认值（只读；代码里不再写死观感数值）。"""
    return _DEFAULTS.get(key, fallback)
