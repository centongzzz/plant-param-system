#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**种子化缺省值**：preset 没写的参数不再一律用固定默认，而是按种子在
**合法区间内围绕默认���**取一个值。

背景（用户 2026-11-05）：
    「我们当前生成系统如果依赖默认值，生成出来的一定不会好的 … 如果实在preset
      无法通过 agent 解决，就加一个种子，让这些数值不要完全是默认数值。」

设计约束（铁律 3 参数化优先）：
  · 白名单在**数据层** `schemas/_param_defaults.json`：
      plant.seed_variation.allow  = ["叶片几何类参数名", ...]
      plant.seed_variation.ratio  = 0.15   （围绕默认值的 ± 比例）
  · 抖动是**最终值后处理**：白名单键无论 preset 写没写都抖（围绕最终值 ±ratio）。
  · **确定性**：同 seed + 同参数名 ⇒ 同值（hash 派生，不消耗全局随机数）。
  · **合法**：结果必被 schema 的 [minimum, maximum] 夹住。
  · 只对**连续量**（有 min/max 的数值）生效；枚举/计数类不动。
"""
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

_DEFAULTS = None


def _defaults():
    global _DEFAULTS
    if _DEFAULTS is None:
        import json
        p = os.path.join(ROOT, "schemas", "_param_defaults.json")
        _DEFAULTS = json.load(open(p, encoding="utf-8"))
    return _DEFAULTS


# ── 请求级总开关（docs/220 §4-5）────────────────────────────────────────────
# 数据层 `plant.seed_variation.enabled` 是**全局默认**；前端需要按次开关（调试台/工作台
# 都要能现场看"开随机 vs 关随机"的差），HTTP 层把它设成请求级 override，
# 请求结束（或显式传 None）回落到数据层。None = 未设，走 JSON。
_ENABLED_OVERRIDE = None


def set_enabled(v):
    """请求级覆盖：True/False 覆盖数据层；None 恢复数据层默认。返回生效值。"""
    global _ENABLED_OVERRIDE
    _ENABLED_OVERRIDE = None if v is None else bool(v)
    return is_enabled()


def is_enabled():
    if _ENABLED_OVERRIDE is not None:
        return _ENABLED_OVERRIDE
    return _defaults().get("plant.seed_variation.enabled", True) is not False


def _cfg():
    d = _defaults()
    if "plant.seed_variation.allow" not in d:
        return set(), 0.0
    allow = list(d["plant.seed_variation.allow"])
    ratio = float(d["plant.seed_variation.ratio"])      # 比例只在数据层（铁律3）
    return set(allow), ratio


def _spec_range(name):
    """从 schema 元数据取 [min, max]（有才返回）。"""
    try:
        from engine.qa.preset_schema_check import load_blocks, flat_owner
        owner = flat_owner(load_blocks())
    except Exception:
        return None
    for _b, spec in owner.get(name, []):
        if isinstance(spec, dict) and "minimum" in spec and "maximum" in spec:
            try:
                return float(spec["minimum"]), float(spec["maximum"])
            except Exception:
                pass
    # 数据层回退：plant.seed_variation.range（docs/130 口径，schema 未登记区间的白名单键）
    try:
        r = _defaults().get("plant.seed_variation.range", {}).get(name)
        if r:
            return float(r[0]), float(r[1])
    except Exception:
        pass
    return None


def _u01(seed, name):
    """由 (seed, 参数名) 派生 [0,1) 的确定性伪随机数。"""
    h = hashlib.sha256(("%s|%s" % (seed, name)).encode("utf-8")).digest()
    return int.from_bytes(h[:6], "big") / float(1 << 48)


def _anchors_for(qs):
    """调研锚点清单（presets/<name>_anchors.json，research_sheet --apply 登记）。
    锚点 = 有真实出处（文献/推算/估计）的调研值 ⇒ 不参与 seed 抖动；
    baseline 显式化的默认值与引擎默认 ⇒ 照抖。"""
    import os
    name = (qs.get("preset") or [None])[0] if isinstance(qs, dict) else None
    if not name:
        return set()
    cand = str(name) if os.path.isabs(str(name)) else os.path.join(ROOT, "presets", str(name) + ".json")
    side = os.path.splitext(cand)[0] + "_anchors.json"
    try:
        return set(json.load(open(side, encoding="utf-8")).get("anchors") or [])
    except Exception:
        return set()


def apply_seeded_variation(obj, qs, tag="", set_attr=None):
    """**最终值后处理**：对白名单连续参数的**最终值**（preset 显式写的锚点或引擎默认）
    做种子化抖动 ⇒ 同物种不同 seed = 不同个体（2026-11-25 振东：树干树枝一点没变不行，
    写死的值也要由 seed 负责变化，随机是数值的后处理，不是只兜底默认值）。

    qs     —— 压平后的 preset 字典（键是参数名，值是 list；只用来取 seed）
    tag    —— 器官标签（参与哈希，避免不同器官同名参数取到同一个值）
    返回被改写的参数名列表。
    """
    if not is_enabled():
        return []                      # 总开关（数据层默认 + 请求级覆盖）：随机变异停用 ⇒ 逐字节可复现
    allow, ratio = _cfg()
    rbk = _defaults().get("plant.seed_variation.ratio_by_key", {})
    if not allow:
        return []
    anchors = _anchors_for(qs)
    seed = 0
    try:
        seed = int(qs.get("seed", ["0"])[0])
    except Exception:
        seed = 0
    if not qs.get("seed"):
        return []                      # preset 没给种子 ⇒ 完全用默认（可复现的旧行为）
    changed = []
    _walk(obj, "", allow, qs, seed, tag, changed, set_attr or setattr, ratio, anchors, rbk)
    return changed


def _walk(node, prefix, allow, qs, seed, tag, changed, set_attr, ratio, anchors=frozenset(), rbk=None):
    import dataclasses
    if not dataclasses.is_dataclass(node):
        return
    for f in dataclasses.fields(node):
        v = getattr(node, f.name, None)
        name = f.name
        if dataclasses.is_dataclass(v):
            _walk(v, (prefix + "." + name).strip("."), allow, qs, seed, tag,
                  changed, set_attr, ratio, anchors, rbk)
            continue
        if name in anchors:            # 调研锚点（有出处的物种事实）⇒ 不抖
            continue
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        if name not in allow:
            continue
        # 最终值后处理：preset 写了也抖（围绕写死值 ±ratio），不再是"写了就免疫"
        rng = _spec_range(name)
        if rng is None:
            continue
        ratio_k = float((rbk or {}).get(name, ratio))
        lo, hi = rng
        if hi <= lo:
            continue
        u = _u01(seed, "%s|%s|%s" % (tag, prefix, name))
        val = float(v) * (1.0 + (2.0 * u - 1.0) * ratio_k)
        val = max(lo, min(hi, val))
        if val != float(v):
            set_attr(node, name, val)
            changed.append((prefix + "." + name).strip("."))
