# -*- coding: utf-8 -*-
"""算法映射注册表：从 schemas/enums/*.json 读取 value.algorithm。

**这是唯一的属性→算法翻译入口。代码内不得硬编码映射表。**

依据：docs/82 属性映射规范 / docs/80 DP-01。

用法：
    reg = registry()
    a = reg.get("apex", "acuminate")      # -> {"primitive": ..., "params": {...}, ...}
    prim = reg.primitive("apex", "acuminate")   # -> "apex_shape"
    prm  = reg.params("apex", "acuminate")      # -> {"curvature": 2.4, ...}
"""
from __future__ import annotations

import io
import json
from functools import lru_cache
from pathlib import Path

__all__ = ["AlgoRegistry", "registry"]

ENUM_DIR = Path(__file__).resolve().parent.parent.parent / "schemas" / "enums"


class AlgoRegistry:
    """枚举值 → 算法参数的只读注册表。"""

    def __init__(self, enum_dir: Path = ENUM_DIR):
        self._dir = enum_dir
        self._cache: dict[str, dict[str, dict]] = {}

    def _load(self, enum_id: str) -> dict[str, dict]:
        if enum_id in self._cache:
            return self._cache[enum_id]
        p = self._dir / f"{enum_id}.json"
        if not p.exists():
            raise KeyError("词表不存在: %s" % enum_id)
        d = json.load(io.open(p, encoding="utf-8"))
        out: dict[str, dict] = {}
        for v in d.get("values", []):
            if not isinstance(v, dict):
                continue
            algo = v.get("algorithm")
            if algo is not None:
                out[v["value"]] = algo
        self._cache[enum_id] = out
        return out

    def has(self, enum_id: str, value: str) -> bool:
        return value in self._load(enum_id)

    def get(self, enum_id: str, value: str) -> dict:
        """取算法定义；缺失则 fail-fast（不静默兜底）。"""
        m = self._load(enum_id)
        if value not in m:
            raise KeyError(
                "枚举 %s 的值 %r 未登记 algorithm 映射。\n"
                "请在 schemas/enums/%s.json 的该 value 下补 algorithm 字段"
                "（契约见 schemas/_algo_map.schema.json），"
                "或标 \"algorithm\": null 表示纯标签无算法差异。" % (enum_id, value, enum_id))
        return m[value]

    def primitive(self, enum_id: str, value: str) -> str:
        return self.get(enum_id, value)["primitive"]

    def params(self, enum_id: str, value: str) -> dict:
        return dict(self.get(enum_id, value)["params"])

    def source(self, enum_id: str, value: str) -> str:
        return self.get(enum_id, value).get("source", "unknown")

    def coverage(self, enum_id: str) -> tuple[int, int]:
        """返回 (已映射值数, 总值数)。"""
        p = self._dir / f"{enum_id}.json"
        d = json.load(io.open(p, encoding="utf-8"))
        vals = [v for v in d.get("values", []) if isinstance(v, dict)]
        mapped = sum(1 for v in vals if v.get("algorithm") is not None)
        return mapped, len(vals)


@lru_cache(maxsize=1)
def registry() -> AlgoRegistry:
    return AlgoRegistry()
