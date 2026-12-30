# -*- coding: utf-8 -*-
"""花瓣/花朵装配缓存。

**为什么需要**：改颜色滑块时花瓣参数变了但花朵构型没变，
重新解算完全浪费（实测解算占总耗时 96%）。

三级缓存：
  petal   : 花瓣参数 → PetalMesh（一次生成，全部花瓣实例共享）
  solve   : (花瓣几何指纹, 花朵参数) → placements（跳过碰撞解算）
  flower  : (花瓣,fp) → 完整花朵网格
"""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict

__all__ = ["sig", "LRU", "obj_dict", "petal_cache", "solve_cache", "flower_cache",
           "infl_cache", "plant_cache"]


def sig(d: dict) -> str:
    """把参数字典压成稳定短哈希。"""
    try:
        raw = json.dumps(d, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        raw = repr(sorted(d.items()))
    return hashlib.blake2b(raw.encode("utf-8"), digest_size=12).hexdigest()


def obj_dict(o) -> dict:
    """对象 → 可哈希的参数字典（dataclass 用 asdict；普通对象用 __dict__）。"""
    import dataclasses
    if dataclasses.is_dataclass(o):
        return dataclasses.asdict(o)
    d = getattr(o, "__dict__", None)
    if isinstance(d, dict):
        return {k: v for k, v in d.items() if not k.startswith("__")}
    return {"repr": repr(o)}


class LRU:
    def __init__(self, cap=64):
        self.cap = cap
        self.d = OrderedDict()
        self.hits = 0
        self.miss = 0

    def get(self, k):
        if k in self.d:
            self.d.move_to_end(k)
            self.hits += 1
            return self.d[k]
        self.miss += 1
        return None

    def put(self, k, v):
        self.d[k] = v
        self.d.move_to_end(k)
        while len(self.d) > self.cap:
            self.d.popitem(last=False)

    def stats(self):
        t = self.hits + self.miss
        return {"hits": self.hits, "miss": self.miss,
                "hit_rate": (self.hits / t) if t else 0.0, "size": len(self.d)}

    def clear(self):
        self.d.clear(); self.hits = 0; self.miss = 0


petal_cache = LRU(32)
solve_cache = LRU(64)
flower_cache = LRU(16)
# ↓↓↓ **分层模型链**（2026-11-05）：花瓣 → 花朵 → 花序 → 整株
# 每一级都只通过**下一级的缓存产物**造自己的几何 ⇒
# 切 tab / 换视角时**不重新生成**，且各层几何天然一致。
infl_cache = LRU(12)
# 整株条目按"明细部件清单"持有几何（导出器分材质/逐朵实例化必需）；总合并网格
# 不常驻，命中时由 parts 现拼。重几何株单条可达数百万顶点 ⇒ 条数压到 4，避免多株
# 双倍几何把 RSS 顶到数 GB。
plant_cache = LRU(4)
